"""Persistent interactive task-list enhancement (Prompt 48)."""

from __future__ import annotations

import hashlib
from typing import Any

from markdown_it.token import Token


def _find_list_close(tokens: list[Token], open_idx: int, close_type: str) -> int:
    base_level = tokens[open_idx].level
    for j in range(open_idx + 1, len(tokens)):
        if tokens[j].type == close_type and tokens[j].level == base_level:
            return j
    return len(tokens) - 1


def _inline_task_text(inline_tok: Token) -> str:
    parts: list[str] = []
    for ch in inline_tok.children or ():
        if ch.type in ("text", "code_inline"):
            parts.append(ch.content)
        elif ch.type in ("softbreak", "hardbreak"):
            parts.append(" ")
    return " ".join("".join(parts).split()).lower()


def _split_tight_interactive_lists(tokens: list[Token]) -> list[Token]:
    """Handle ``{ .interactive }`` attached to the last item of a merged CommonMark list."""
    out: list[Token] = []
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if tok.type != "bullet_list_open":
            out.append(tok)
            i += 1
            continue

        cls_tokens = [c for c in (tok.attrGet("class") or "").split() if c]
        if "contains-task-list" not in cls_tokens:
            out.append(tok)
            i += 1
            continue

        close_idx = _find_list_close(tokens, i, "bullet_list_close")
        base_item_level = tok.level + 1
        split_after_item_close: int | None = None

        cur_item_open: int | None = None
        for j in range(i + 1, close_idx):
            jt = tokens[j]
            if jt.type == "list_item_open" and jt.level == base_item_level:
                cur_item_open = j
            elif jt.type in ("paragraph_open", "list_item_open"):
                p_cls = [c for c in (jt.attrGet("class") or "").split() if c]
                if "interactive" in p_cls:
                    rem = [c for c in p_cls if c != "interactive"]
                    if rem:
                        jt.attrSet("class", " ".join(rem))
                    elif jt.attrs and "class" in jt.attrs:
                        del jt.attrs["class"]
                    if cur_item_open is not None:
                        # Find matching list_item_close
                        for k in range(j + 1, close_idx):
                            if (
                                tokens[k].type == "list_item_close"
                                and tokens[k].level == base_item_level
                            ):
                                split_after_item_close = k
                                break
                    break

        if split_after_item_close is None:
            out.extend(tokens[i : close_idx + 1])
            i = close_idx + 1
            continue

        # Mark this list interactive
        first_open = tok
        if "interactive" not in cls_tokens:
            first_open.attrJoin("class", "interactive")
        out.append(first_open)
        out.extend(tokens[i + 1 : split_after_item_close + 1])
        first_close = Token("bullet_list_close", "ul", -1)
        first_close.level = tok.level
        first_close.markup = tok.markup
        first_close.block = True
        out.append(first_close)

        # If more items remain after the split, emit a second non-interactive task list
        if split_after_item_close + 1 < close_idx:
            second_open = Token("bullet_list_open", "ul", 1)
            second_open.level = tok.level
            second_open.markup = tok.markup
            second_open.block = True
            second_open.attrSet("class", "contains-task-list")
            out.append(second_open)
            out.extend(tokens[split_after_item_close + 1 : close_idx + 1])

        i = close_idx + 1

    return out


def interactive_tasks_core_rule(state: Any) -> None:
    """Add ``data-interactive-tasks`` and deterministic ``data-task-id`` to opted-in task lists."""
    mode = str(state.md.options.get("md2site_interactive_tasks", "opt-in"))
    if mode == "off":
        return
    if mode == "opt-in" and "interactive" not in state.src:
        return

    if mode == "opt-in":
        state.tokens = _split_tight_interactive_lists(state.tokens)

    tokens: list[Token] = state.tokens
    page_rel = str(state.env.get("page_rel", ""))
    page_out_rel = str(state.env.get("page_out_rel", page_rel))
    site_id = str(state.md.options.get("md2site_site_id", ""))

    list_idx = 0
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if tok.type not in ("bullet_list_open", "ordered_list_open"):
            i += 1
            continue

        cls_tokens = [c for c in (tok.attrGet("class") or "").split() if c]
        if "contains-task-list" not in cls_tokens:
            i += 1
            continue

        close_type = "bullet_list_close" if tok.type == "bullet_list_open" else "ordered_list_close"
        close_idx = _find_list_close(tokens, i, close_type)

        is_interactive = mode == "all" or ("interactive" in cls_tokens)
        if is_interactive:
            if "interactive" not in cls_tokens:
                tok.attrJoin("class", "interactive")
            tok.attrSet("data-interactive-tasks", "true")
            if site_id:
                tok.attrSet("data-site-id", site_id)
            if page_out_rel:
                tok.attrSet("data-page-key", page_out_rel)

            seen_occ: dict[str, int] = {}
            for j in range(i + 1, close_idx):
                itok = tokens[j]
                if itok.type != "inline" or not itok.children:
                    continue
                first = itok.children[0]
                if first.type == "html_inline" and "task-list-item-checkbox" in first.content:
                    norm_text = _inline_task_text(itok)
                    occ = seen_occ.get(norm_text, 0)
                    seen_occ[norm_text] = occ + 1
                    raw_key = f"{page_rel}\0{list_idx}\0{norm_text}\0{occ}"
                    task_id = hashlib.sha1(raw_key.encode("utf-8")).hexdigest()[:8]
                    if "data-task-id=" not in first.content:
                        first.content = first.content.replace(
                            'type="checkbox">',
                            f'type="checkbox" data-task-id="{task_id}">',
                            1,
                        )
            state.env["_md2s_needs_components_js"] = True

        list_idx += 1
        i = close_idx + 1
