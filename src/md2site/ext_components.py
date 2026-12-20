"""Token-level transforms and renderers for structure components (steps, compare, timeline)."""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from datetime import date
from typing import Any

from markdown_it.token import Token

from md2site.diagnostics import MD2S021, MD2S025
from md2site.pageheader import FileChip
from md2site.slug import _base_slug as slugify

_LEVEL_CLASSES = frozenset({"danger", "success", "warning", "info"})
_TREND_CLASSES = frozenset({"good", "bad", "neutral"})
_ISO_DATE_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:?\d{2})?)?$"
)
_PROS_CONS_RE = re.compile(r"^(pros|cons):?$", re.IGNORECASE)
_CHIP_ENTRY_RE = re.compile(r"^[A-Za-z0-9_./\\-]+(?::\d+(?:-\d+)?)?$")


def _is_valid_iso_date_label(text: str) -> bool:
    m = _ISO_DATE_RE.match(text.strip())
    if not m:
        return False
    try:
        date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return True
    except ValueError:
        return False


def _inline_plain_text(inline_tok: Token) -> str:
    if not inline_tok.children:
        return inline_tok.content
    parts: list[str] = []
    for child in inline_tok.children:
        if child.type in ("text", "code_inline"):
            parts.append(child.content)
        elif child.type in ("softbreak", "hardbreak"):
            parts.append(" ")
    return "".join(parts)


def _split_top_level_list_items(
    tokens: list[Token], list_open_idx: int, list_close_idx: int
) -> list[tuple[int, int]]:
    """Return ``(item_open_idx, item_close_idx)`` pairs for direct children of a list."""
    items: list[tuple[int, int]] = []
    base_level = tokens[list_open_idx].level + 1
    i = list_open_idx + 1
    while i < list_close_idx:
        tok = tokens[i]
        if tok.type == "list_item_open" and tok.level == base_level:
            start = i
            j = i + 1
            while j < list_close_idx:
                if tokens[j].type == "list_item_close" and tokens[j].level == base_level:
                    items.append((start, j))
                    i = j
                    break
                j += 1
        i += 1
    return items


def _find_matching_close_idx(tokens: list[Token], open_idx: int, close_type: str) -> int:
    base_level = tokens[open_idx].level
    for j in range(open_idx + 1, len(tokens)):
        if tokens[j].type == close_type and tokens[j].level == base_level:
            return j
    return len(tokens) - 1


def _extract_leading_strong(children: list[Token]) -> tuple[list[Token], list[Token]]:
    """Extract leading ``**strong**`` tokens as ``(title_children, rest_children)``."""
    idx = 0
    while (
        idx < len(children) and children[idx].type == "text" and not children[idx].content.strip()
    ):
        idx += 1
    if idx >= len(children) or children[idx].type != "strong_open":
        return [], children
    close_idx = -1
    depth = 0
    for j in range(idx, len(children)):
        if children[j].type == "strong_open":
            depth += 1
        elif children[j].type == "strong_close":
            depth -= 1
            if depth == 0:
                close_idx = j
                break
    if close_idx == -1:
        return [], children
    title_children = children[idx + 1 : close_idx]
    rest = children[close_idx + 1 :]
    if rest and rest[0].type == "text":
        stripped = rest[0].content.lstrip(" \t")
        if stripped:
            tok = Token("text", "", 0)
            tok.content = stripped
            rest = [tok, *rest[1:]]
        else:
            rest = rest[1:]
    return title_children, rest


def _looks_like_file_chip(text: str) -> bool:
    s = text.strip()
    if not s or " " in s or not _CHIP_ENTRY_RE.match(s):
        return False
    return "/" in s or "\\" in s or "." in s or ":" in s


def _extract_trailing_chips(children: list[Token]) -> tuple[list[Token], list[str]]:
    """Pop trailing inline-code file:line spans from ``children``."""
    trimmed = list(children)
    chips_rev: list[str] = []
    while trimmed:
        last = trimmed[-1]
        if last.type == "text" and not last.content.strip():
            trimmed.pop()
            continue
        if last.type == "code_inline" and _looks_like_file_chip(last.content):
            chips_rev.append(last.content.strip())
            trimmed.pop()
            continue
        break
    while trimmed and trimmed[-1].type == "text" and not trimmed[-1].content.strip():
        trimmed.pop()
    chips_rev.reverse()
    return trimmed, chips_rev


def _make_fallback(
    inner_tokens: list[Token],
    *,
    container_line: int,
    message: str,
    target: str,
    block_diags: list[tuple[int, str, str, str | None]],
) -> list[Token]:
    block_diags.append((container_line, MD2S025, message, target))
    fb_open = Token("component_fallback_open", "div", 1)
    fb_open.block = True
    fb_close = Token("component_fallback_close", "div", -1)
    fb_close.block = True
    return [fb_open, *inner_tokens, fb_close]


def transform_steps_tokens(
    inner_tokens: list[Token],
    *,
    title_arg: str,
    container_line: int,
    block_diags: list[tuple[int, str, str, str | None]],
) -> list[Token]:
    """Transform ``::: steps [open]`` inner tokens into structured step tokens."""
    if not inner_tokens:
        return _make_fallback(
            inner_tokens,
            container_line=container_line,
            message="Empty '::: steps' container; expected one ordered list",
            target="::: steps",
            block_diags=block_diags,
        )

    base_level = min(t.level for t in inner_tokens)
    ol_opens = [
        idx
        for idx, t in enumerate(inner_tokens)
        if t.type == "ordered_list_open" and t.level == base_level
    ]
    ul_opens = [
        idx
        for idx, t in enumerate(inner_tokens)
        if t.type == "bullet_list_open" and t.level == base_level
    ]
    if len(ol_opens) != 1 or ul_opens:
        return _make_fallback(
            inner_tokens,
            container_line=container_line,
            message="'::: steps' requires exactly one ordered list",
            target="::: steps",
            block_diags=block_diags,
        )

    ol_open_idx = ol_opens[0]
    ol_close_idx = _find_matching_close_idx(inner_tokens, ol_open_idx, "ordered_list_close")
    items = _split_top_level_list_items(inner_tokens, ol_open_idx, ol_close_idx)
    if not items:
        return _make_fallback(
            inner_tokens,
            container_line=container_line,
            message="'::: steps' ordered list has no items",
            target="::: steps",
            block_diags=block_diags,
        )

    all_open = title_arg.strip().lower() == "open"
    start_attr = inner_tokens[ol_open_idx].attrGet("start")
    try:
        step_num = int(start_attr) if start_attr is not None else 1
    except ValueError:
        step_num = 1

    intro = inner_tokens[:ol_open_idx]
    outro = inner_tokens[ol_close_idx + 1 :]

    out: list[Token] = [*intro]
    steps_open = Token("steps_open", "ol", 1)
    steps_open.block = True
    steps_open.meta = {"start": step_num}
    out.append(steps_open)

    used_ids: set[str] = set()
    for item_open_idx, item_close_idx in items:
        item_open = inner_tokens[item_open_idx]
        item_cls = (item_open.attrGet("class") or "").split()
        is_open = all_open or ("open" in item_cls)
        item_body = list(inner_tokens[item_open_idx + 1 : item_close_idx])
        item_line = (item_open.map[0] + 1) if item_open.map else container_line

        title_children: list[Token] = []
        chip_entries: list[str] = []
        body_tokens: list[Token] = []

        # Inspect first paragraph for leading **Title** and trailing `path:line` chips
        if (
            len(item_body) >= 3
            and item_body[0].type == "paragraph_open"
            and item_body[1].type == "inline"
            and item_body[2].type == "paragraph_close"
        ):
            first_inline = item_body[1]
            all_ch = list(first_inline.children or [])
            sb_idx = next((idx for idx, c in enumerate(all_ch) if c.type == "softbreak"), -1)
            if sb_idx != -1:
                head_ch = all_ch[:sb_idx]
                tail_ch = all_ch[sb_idx + 1 :]
            else:
                head_ch = all_ch
                tail_ch = []

            title_ch, rest_ch = _extract_leading_strong(head_ch)
            if title_ch:
                title_children = title_ch
                rem_ch, chip_entries = _extract_trailing_chips(rest_ch)
            else:
                rem_ch, chip_entries = _extract_trailing_chips(head_ch)
                if rem_ch:
                    title_children = rem_ch
                    rem_ch = []

            combined_body_ch = [*rem_ch, *tail_ch]
            if combined_body_ch:
                new_inline = Token("inline", "", 0)
                new_inline.children = combined_body_ch
                new_inline.content = _inline_plain_text(new_inline)
                body_tokens = [item_body[0], new_inline, item_body[2], *item_body[3:]]
            else:
                body_tokens = item_body[3:]
        else:
            body_tokens = item_body

        title_tok = Token("inline", "", 0)
        title_tok.children = title_children
        title_plain = _inline_plain_text(title_tok).strip() or f"Step {step_num}"
        base_id = f"step-{step_num}-{slugify(title_plain) or 'item'}"
        step_id = base_id
        suffix = 2
        while step_id in used_ids:
            step_id = f"{base_id}-{suffix}"
            suffix += 1
        used_ids.add(step_id)

        st_open = Token("step_open", "li", 1)
        st_open.block = True
        st_open.meta = {"num": step_num, "open": is_open, "id": step_id}
        out.append(st_open)

        sum_open = Token("step_summary_open", "summary", 1)
        sum_open.block = True
        sum_open.meta = {"num": step_num}
        out.append(sum_open)

        st_title_open = Token("step_title_open", "span", 1)
        out.append(st_title_open)
        if title_children:
            title_wrap = Token("inline", "", 0)
            title_wrap.children = title_children
            out.append(title_wrap)
        else:
            fallback_txt = Token("text", "", 0)
            fallback_txt.content = title_plain
            out.append(fallback_txt)
        out.append(Token("step_title_close", "span", -1))

        for entry in chip_entries:
            chip_tok = Token("step_chip", "a", 0)
            chip_tok.meta = {"entry": entry, "line": item_line, "chip": None}
            out.append(chip_tok)

        out.append(Token("step_summary_close", "summary", -1))
        out.extend(body_tokens)
        out.append(Token("step_close", "li", -1))
        step_num += 1

    steps_close = Token("steps_close", "ol", -1)
    steps_close.block = True
    out.append(steps_close)
    out.extend(outro)
    return out


def _wrap_pros_cons(option_tokens: list[Token]) -> list[Token]:
    """Wrap ``**Pros**``/``**Cons**`` and the following list in ``.compare-pros``/``-cons``."""
    out: list[Token] = []
    i = 0
    n = len(option_tokens)
    while i < n:
        if (
            i + 3 < n
            and option_tokens[i].type == "paragraph_open"
            and option_tokens[i + 1].type == "inline"
            and option_tokens[i + 2].type == "paragraph_close"
            and option_tokens[i + 3].type in ("bullet_list_open", "ordered_list_open")
        ):
            children = [
                c
                for c in (option_tokens[i + 1].children or [])
                if not (c.type == "text" and not c.content.strip())
            ]
            is_bold_only = (
                len(children) >= 3
                and children[0].type == "strong_open"
                and children[-1].type == "strong_close"
            )
            plain = _inline_plain_text(option_tokens[i + 1]).strip()
            m = _PROS_CONS_RE.match(plain) if is_bold_only else None
            if m:
                kind = m.group(1).lower()
                list_close_type = (
                    "bullet_list_close"
                    if option_tokens[i + 3].type == "bullet_list_open"
                    else "ordered_list_close"
                )
                list_end = _find_matching_close_idx(option_tokens, i + 3, list_close_type)
                wrap_open = Token("compare_group_open", "div", 1)
                wrap_open.block = True
                wrap_open.meta = {"kind": kind}
                wrap_close = Token("compare_group_close", "div", -1)
                wrap_close.block = True
                out.append(wrap_open)
                out.extend(option_tokens[i : list_end + 1])
                out.append(wrap_close)
                i = list_end + 1
                continue
        out.append(option_tokens[i])
        i += 1
    return out


def transform_compare_tokens(
    inner_tokens: list[Token],
    *,
    title: str,
    container_line: int,
    block_diags: list[tuple[int, str, str, str | None]],
) -> list[Token]:
    """Transform ``::: compare [Title]`` inner tokens into structured compare tokens."""
    if not inner_tokens:
        return _make_fallback(
            inner_tokens,
            container_line=container_line,
            message="Empty '::: compare' container; expected headings for options",
            target="::: compare",
            block_diags=block_diags,
        )

    base_level = min(t.level for t in inner_tokens)
    first_heading_tag: str | None = None
    for tok in inner_tokens:
        if tok.type == "heading_open" and tok.level == base_level:
            first_heading_tag = tok.tag
            break

    if first_heading_tag is None:
        return _make_fallback(
            inner_tokens,
            container_line=container_line,
            message="'::: compare' requires at least one heading",
            target="::: compare",
            block_diags=block_diags,
        )

    split_indices = [
        idx
        for idx, tok in enumerate(inner_tokens)
        if tok.type == "heading_open" and tok.level == base_level and tok.tag == first_heading_tag
    ]
    if len(split_indices) > 6:
        block_diags.append(
            (
                container_line,
                MD2S021,
                f"'::: compare' has {len(split_indices)} options (> 6 may wrap awkwardly)",
                "::: compare",
            )
        )

    intro = inner_tokens[: split_indices[0]]
    out: list[Token] = [*intro]

    cmp_open = Token("compare_open", "div", 1)
    cmp_open.block = True
    cmp_open.meta = {"title": title, "columns": len(split_indices)}
    out.append(cmp_open)

    for idx, start in enumerate(split_indices):
        end = split_indices[idx + 1] if idx + 1 < len(split_indices) else len(inner_tokens)
        slice_toks = list(inner_tokens[start:end])
        h_open = slice_toks[0]
        cls_tokens = [c for c in (h_open.attrGet("class") or "").split() if c]
        recommended = "recommended" in cls_tokens
        if recommended:
            remaining_cls = [c for c in cls_tokens if c != "recommended"]
            if remaining_cls:
                h_open.attrSet("class", " ".join(remaining_cls))
            elif h_open.attrs and "class" in h_open.attrs:
                del h_open.attrs["class"]

        heading_text = ""
        if len(slice_toks) > 1 and slice_toks[1].type == "inline":
            heading_text = _inline_plain_text(slice_toks[1]).strip()

        opt_open = Token("compare_option_open", "section", 1)
        opt_open.block = True
        opt_open.meta = {"recommended": recommended, "heading_text": heading_text}
        opt_close = Token("compare_option_close", "section", -1)
        opt_close.block = True
        out.append(opt_open)
        out.extend(_wrap_pros_cons(slice_toks))
        out.append(opt_close)

    cmp_close = Token("compare_close", "div", -1)
    cmp_close.block = True
    out.append(cmp_close)
    return out


def transform_timeline_tokens(
    inner_tokens: list[Token],
    *,
    title: str,
    container_line: int,
    block_diags: list[tuple[int, str, str, str | None]],
) -> list[Token]:
    """Transform ``::: timeline [Title]`` inner tokens into structured timeline tokens."""
    if not inner_tokens:
        return _make_fallback(
            inner_tokens,
            container_line=container_line,
            message="Empty '::: timeline' container; expected a list of events",
            target="::: timeline",
            block_diags=block_diags,
        )

    base_level = min(t.level for t in inner_tokens)
    list_opens = [
        idx
        for idx, t in enumerate(inner_tokens)
        if t.type in ("bullet_list_open", "ordered_list_open") and t.level == base_level
    ]
    if len(list_opens) != 1:
        return _make_fallback(
            inner_tokens,
            container_line=container_line,
            message="'::: timeline' requires exactly one list",
            target="::: timeline",
            block_diags=block_diags,
        )

    list_open_idx = list_opens[0]
    close_type = (
        "bullet_list_close"
        if inner_tokens[list_open_idx].type == "bullet_list_open"
        else "ordered_list_close"
    )
    list_close_idx = _find_matching_close_idx(inner_tokens, list_open_idx, close_type)
    items = _split_top_level_list_items(inner_tokens, list_open_idx, list_close_idx)
    if not items:
        return _make_fallback(
            inner_tokens,
            container_line=container_line,
            message="'::: timeline' list has no items",
            target="::: timeline",
            block_diags=block_diags,
        )

    out: list[Token] = []
    wrap_open = Token("timeline_wrap_open", "div", 1)
    wrap_open.block = True
    wrap_open.meta = {"title": title}
    out.append(wrap_open)

    ol_open = Token("timeline_open", "ol", 1)
    ol_open.block = True
    out.append(ol_open)

    for item_open_idx, item_close_idx in items:
        item_open = inner_tokens[item_open_idx]
        item_line = (item_open.map[0] + 1) if item_open.map else container_line
        cls_tokens = [c for c in (item_open.attrGet("class") or "").split() if c]
        level_val: str | None = None
        for cls_name in cls_tokens:
            if cls_name in _LEVEL_CLASSES:
                if level_val is None:
                    level_val = cls_name
            else:
                block_diags.append(
                    (
                        item_line,
                        MD2S021,
                        f"Ignored unknown timeline item class '.{cls_name}'",
                        cls_name,
                    )
                )

        item_body = list(inner_tokens[item_open_idx + 1 : item_close_idx])
        when_children: list[Token] = []
        body_tokens: list[Token] = item_body

        if (
            len(item_body) >= 3
            and item_body[0].type == "paragraph_open"
            and item_body[1].type == "inline"
            and item_body[2].type == "paragraph_close"
        ):
            when_ch, rest_ch = _extract_leading_strong(list(item_body[1].children or []))
            if when_ch:
                when_children = when_ch
                if rest_ch:
                    new_inline = Token("inline", "", 0)
                    new_inline.children = rest_ch
                    new_inline.content = _inline_plain_text(new_inline)
                    body_tokens = [item_body[0], new_inline, item_body[2], *item_body[3:]]
                else:
                    body_tokens = item_body[3:]

        when_inline = Token("inline", "", 0)
        when_inline.children = when_children
        when_plain = _inline_plain_text(when_inline).strip()
        is_iso = _is_valid_iso_date_label(when_plain)

        tl_item_open = Token("timeline_item_open", "li", 1)
        tl_item_open.block = True
        tl_item_open.meta = {"level": level_val}
        out.append(tl_item_open)

        when_open = Token("timeline_when_open", "time" if is_iso else "span", 1)
        when_open.meta = {"is_iso": is_iso, "datetime": when_plain}
        out.append(when_open)
        if when_children:
            out.append(when_inline)
        out.append(Token("timeline_when_close", "time" if is_iso else "span", -1))

        body_open = Token("timeline_body_open", "div", 1)
        body_open.block = True
        out.append(body_open)
        out.extend(body_tokens)
        body_close = Token("timeline_body_close", "div", -1)
        body_close.block = True
        out.append(body_close)

        tl_item_close = Token("timeline_item_close", "li", -1)
        tl_item_close.block = True
        out.append(tl_item_close)

    ol_close = Token("timeline_close", "ol", -1)
    ol_close.block = True
    out.append(ol_close)

    wrap_close = Token("timeline_wrap_close", "div", -1)
    wrap_close.block = True
    out.append(wrap_close)
    return out


def transform_stats_tokens(
    inner_tokens: list[Token],
    *,
    container_line: int,
    block_diags: list[tuple[int, str, str | None]],
) -> list[Token]:
    """Transform ``::: stats`` inner tokens into metric card tokens."""
    if not inner_tokens:
        return _make_fallback(
            inner_tokens,
            container_line=container_line,
            message="'::: stats' requires a bullet list of metric items",
            target="::: stats",
            block_diags=block_diags,
        )

    base_level = min(t.level for t in inner_tokens)
    list_opens = [
        idx
        for idx, t in enumerate(inner_tokens)
        if t.type == "bullet_list_open" and t.level == base_level
    ]
    if len(list_opens) != 1:
        return _make_fallback(
            inner_tokens,
            container_line=container_line,
            message="'::: stats' requires a single bullet list",
            target="::: stats",
            block_diags=block_diags,
        )

    list_open_idx = list_opens[0]
    list_close_idx = _find_matching_close_idx(inner_tokens, list_open_idx, "bullet_list_close")
    items = _split_top_level_list_items(inner_tokens, list_open_idx, list_close_idx)
    if not items:
        return _make_fallback(
            inner_tokens,
            container_line=container_line,
            message="'::: stats' list has no items",
            target="::: stats",
            block_diags=block_diags,
        )

    out: list[Token] = []
    stats_open = Token("stats_open", "div", 1)
    stats_open.block = True
    out.append(stats_open)

    for item_open_idx, item_close_idx in items:
        item_open = inner_tokens[item_open_idx]
        item_line = (item_open.map[0] + 1) if item_open.map else container_line
        cls_tokens = [c for c in (item_open.attrGet("class") or "").split() if c]
        trend_val: str | None = None
        for cls_name in cls_tokens:
            if cls_name in _TREND_CLASSES:
                if trend_val is None:
                    trend_val = cls_name
            else:
                block_diags.append(
                    (
                        item_line,
                        MD2S021,
                        f"Ignored unknown stat item class '.{cls_name}'",
                        cls_name,
                    )
                )

        item_body = list(inner_tokens[item_open_idx + 1 : item_close_idx])
        if (
            len(item_body) < 3
            or item_body[0].type != "paragraph_open"
            or item_body[1].type != "inline"
            or item_body[2].type != "paragraph_close"
        ):
            return _make_fallback(
                inner_tokens,
                container_line=container_line,
                message="Each '::: stats' item must start with '**value** label'",
                target="::: stats",
                block_diags=block_diags,
            )

        value_ch, rest_ch = _extract_leading_strong(list(item_body[1].children or []))
        if not value_ch:
            return _make_fallback(
                inner_tokens,
                container_line=item_line,
                message="Each '::: stats' item must begin with a '**value**'",
                target="::: stats",
                block_diags=block_diags,
            )

        # Split rest_ch at the first softbreak / hardbreak
        label_ch: list[Token] = []
        delta_ch: list[Token] = []
        seen_break = False
        for ch in rest_ch:
            if not seen_break and ch.type in ("softbreak", "hardbreak"):
                seen_break = True
                continue
            if seen_break:
                delta_ch.append(ch)
            else:
                label_ch.append(ch)

        if label_ch and label_ch[0].type == "text":
            stripped = label_ch[0].content.lstrip()
            if stripped:
                t_copy = Token("text", "", 0)
                t_copy.content = stripped
                label_ch[0] = t_copy
            else:
                label_ch = label_ch[1:]

        stat_open = Token("stat_open", "div", 1)
        stat_open.block = True
        stat_open.meta = {"trend": trend_val}
        out.append(stat_open)

        val_open = Token("stat_value_open", "div", 1)
        val_open.block = True
        out.append(val_open)
        val_inline = Token("inline", "", 0)
        val_inline.children = value_ch
        val_inline.content = _inline_plain_text(val_inline)
        out.append(val_inline)
        out.append(Token("stat_value_close", "div", -1))

        lbl_open = Token("stat_label_open", "div", 1)
        lbl_open.block = True
        out.append(lbl_open)
        lbl_inline = Token("inline", "", 0)
        lbl_inline.children = label_ch
        lbl_inline.content = _inline_plain_text(lbl_inline)
        out.append(lbl_inline)
        out.append(Token("stat_label_close", "div", -1))

        if delta_ch:
            d_open = Token("stat_delta_open", "div", 1)
            d_open.block = True
            d_open.meta = {"trend": trend_val}
            out.append(d_open)
            d_inline = Token("inline", "", 0)
            d_inline.children = delta_ch
            d_inline.content = _inline_plain_text(d_inline)
            out.append(d_inline)
            d_close = Token("stat_delta_close", "div", -1)
            d_close.meta = {"trend": trend_val}
            out.append(d_close)

        out.append(Token("stat_close", "div", -1))

    out.append(Token("stats_close", "div", -1))
    return out


def _strip_nested_links(children: list[Token]) -> list[Token]:
    return [c for c in children if c.type not in ("link_open", "link_close")]


def transform_cards_tokens(
    inner_tokens: list[Token],
    *,
    title_arg: str,
    container_line: int,
    block_diags: list[tuple[int, str, str | None]],
) -> list[Token]:
    """Transform ``::: cards [cols=N]`` inner tokens into card grid tokens."""
    cols: int | None = None
    for part in title_arg.split():
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip().lower() == "cols":
                try:
                    c_val = int(v.strip())
                    if 1 <= c_val <= 12:
                        cols = c_val
                    else:
                        block_diags.append(
                            (
                                container_line,
                                MD2S025,
                                f"Invalid cards cols={v!r}; expected 1..12",
                                "::: cards",
                            )
                        )
                except ValueError:
                    block_diags.append(
                        (
                            container_line,
                            MD2S025,
                            f"Invalid cards cols={v!r}; expected integer",
                            "::: cards",
                        )
                    )
            else:
                block_diags.append(
                    (
                        container_line,
                        MD2S021,
                        f"Unknown cards parameter {k!r} ignored",
                        k,
                    )
                )
        elif part.strip():
            block_diags.append(
                (
                    container_line,
                    MD2S021,
                    f"Unknown cards argument {part!r} ignored",
                    part,
                )
            )

    if not inner_tokens:
        return _make_fallback(
            inner_tokens,
            container_line=container_line,
            message="'::: cards' requires a bullet list",
            target="::: cards",
            block_diags=block_diags,
        )

    base_level = min(t.level for t in inner_tokens)
    list_opens = [
        idx
        for idx, t in enumerate(inner_tokens)
        if t.type == "bullet_list_open" and t.level == base_level
    ]
    if len(list_opens) != 1:
        return _make_fallback(
            inner_tokens,
            container_line=container_line,
            message="'::: cards' requires a single bullet list",
            target="::: cards",
            block_diags=block_diags,
        )

    list_open_idx = list_opens[0]
    list_close_idx = _find_matching_close_idx(inner_tokens, list_open_idx, "bullet_list_close")
    items = _split_top_level_list_items(inner_tokens, list_open_idx, list_close_idx)
    if not items:
        return _make_fallback(
            inner_tokens,
            container_line=container_line,
            message="'::: cards' list has no items",
            target="::: cards",
            block_diags=block_diags,
        )

    out: list[Token] = []
    cards_open = Token("cards_open", "div", 1)
    cards_open.block = True
    cards_open.meta = {"columns": cols}
    out.append(cards_open)

    for item_open_idx, item_close_idx in items:
        item_body = list(inner_tokens[item_open_idx + 1 : item_close_idx])
        first_inline: Token | None = None
        for t in item_body:
            if t.type == "inline":
                first_inline = t
                break

        children = list(first_inline.children or []) if first_inline is not None else []
        if children and children[0].type == "link_open":
            link_open = children[0]
            link_close_idx = -1
            depth = 0
            for ci, ch in enumerate(children):
                if ch.type == "link_open":
                    depth += 1
                elif ch.type == "link_close":
                    depth -= 1
                    if depth == 0:
                        link_close_idx = ci
                        break
            if link_close_idx != -1:
                title_ch = children[1:link_close_idx]
                rest_ch = children[link_close_idx + 1 :]
                while rest_ch and rest_ch[0].type in ("softbreak", "hardbreak"):
                    rest_ch = rest_ch[1:]
                if rest_ch and rest_ch[0].type == "text" and not rest_ch[0].content.strip():
                    rest_ch = rest_ch[1:]

                thumb_tok: Token | None = None
                filtered_rest: list[Token] = []
                for rc in _strip_nested_links(rest_ch):
                    if thumb_tok is None and rc.type == "image":
                        thumb_tok = rc
                        thumb_tok.attrSet("class", "card-thumb")
                        thumb_tok.attrSet("loading", "lazy")
                        thumb_tok.content = ""
                    else:
                        filtered_rest.append(rc)

                card_link_open = Token("link_open", "a", 1)
                card_link_open.attrs = dict(link_open.attrs or {})
                existing_cls = str(card_link_open.attrGet("class") or "").strip()
                card_link_open.attrSet("class", f"card {existing_cls}".strip())
                card_link_open.map = link_open.map

                card_inline = Token("inline", "", 0)
                inline_kids: list[Token] = [card_link_open]
                if thumb_tok is not None:
                    inline_kids.append(thumb_tok)
                t_open = Token("card_title_open", "span", 1)
                inline_kids.append(t_open)
                inline_kids.extend(title_ch)
                inline_kids.append(Token("card_title_close", "span", -1))

                if filtered_rest:
                    inline_kids.append(Token("card_desc_open", "span", 1))
                    inline_kids.extend(filtered_rest)
                    inline_kids.append(Token("card_desc_close", "span", -1))

                inline_kids.append(Token("link_close", "a", -1))
                card_inline.children = inline_kids
                card_inline.content = _inline_plain_text(card_inline)
                out.append(card_inline)
                continue

        card_div_open = Token("card_div_open", "div", 1)
        card_div_open.block = True
        out.append(card_div_open)
        out.extend(item_body)
        out.append(Token("card_div_close", "div", -1))

    out.append(Token("cards_close", "div", -1))
    return out


def components_core_rule(state: Any) -> None:
    """Transform ``component_container_open``..``component_container_close`` blocks."""
    tokens: list[Token] = state.tokens
    if not any(t.type == "component_container_open" for t in tokens):
        return
    block_diags: list[tuple[int, str, str, str | None]] = state.env.setdefault(
        "block_diagnostics", []
    )

    out: list[Token] = []
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if tok.type == "component_container_open":
            close_idx = _find_matching_close_idx(tokens, i, "component_container_close")
            kind = str(tok.meta.get("kind", ""))
            title = str(tok.meta.get("title", ""))
            c_line = int(tok.meta.get("line", 1))
            inner = tokens[i + 1 : close_idx]
            if kind == "steps":
                out.extend(
                    transform_steps_tokens(
                        inner, title_arg=title, container_line=c_line, block_diags=block_diags
                    )
                )
            elif kind == "compare":
                out.extend(
                    transform_compare_tokens(
                        inner, title=title, container_line=c_line, block_diags=block_diags
                    )
                )
            elif kind == "timeline":
                out.extend(
                    transform_timeline_tokens(
                        inner, title=title, container_line=c_line, block_diags=block_diags
                    )
                )
            elif kind == "stats":
                out.extend(
                    transform_stats_tokens(inner, container_line=c_line, block_diags=block_diags)
                )
            elif kind == "cards":
                out.extend(
                    transform_cards_tokens(
                        inner, title_arg=title, container_line=c_line, block_diags=block_diags
                    )
                )
            elif kind == "gallery":
                gal_tok = Token("gallery_block", "div", 0)
                gal_tok.block = True
                gal_tok.meta = {"params": title, "line": c_line}
                gal_tok.map = tok.map
                out.append(gal_tok)
            elif kind == "design-system":
                ds_tok = Token("design_system_block", "div", 0)
                ds_tok.block = True
                ds_tok.meta = {"params": title, "line": c_line}
                ds_tok.map = tok.map
                out.append(ds_tok)
            else:
                out.extend(inner)
            i = close_idx + 1
            continue
        out.append(tok)
        i += 1
    state.tokens = out


def register_component_renderers(md: Any) -> None:
    """Register markdown-it renderer rules for steps, compare, and timeline tokens."""

    def _r_fallback_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return '<div class="component-fallback">\n'

    def _r_fallback_close(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return "</div>\n"

    def _r_steps_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        start = int(tokens[idx].meta.get("start", 1))
        start_attr = f' start="{start}"' if start != 1 else ""
        return f'<ol class="steps"{start_attr}>\n'

    def _r_steps_close(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return "</ol>\n"

    def _r_step_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        meta = tokens[idx].meta
        sid = html.escape(str(meta.get("id", "step")), quote=True)
        open_attr = " open" if meta.get("open") else ""
        return f'<li class="step"><details class="step-details" id="{sid}"{open_attr}>\n'

    def _r_step_close(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return "</details></li>\n"

    def _r_step_sum_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        num = int(tokens[idx].meta.get("num", 1))
        return f'<summary><span class="step-num">{num}</span> '

    def _r_step_sum_close(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return "</summary>\n"

    def _r_step_title_open(
        tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]
    ) -> str:
        return '<span class="step-title">'

    def _r_step_title_close(
        tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]
    ) -> str:
        return "</span>"

    def _r_step_chip(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        meta = tokens[idx].meta
        chip: FileChip | None = meta.get("chip")
        if chip is None:
            entry = html.escape(str(meta.get("entry", "")))
            return f' <span class="file-chip">{entry}</span>'
        label_esc = html.escape(chip.label)
        if chip.missing or chip.href is None:
            return f' <span class="file-chip" data-missing="true">{label_esc}</span>'
        href_esc = html.escape(chip.href, quote=True)
        remote_attr = (
            f' data-remote="{html.escape(chip.remote_href, quote=True)}"'
            if chip.remote_href
            else ""
        )
        return f' <a class="file-chip" href="{href_esc}"{remote_attr}>{label_esc}</a>'

    def _r_cmp_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        meta = tokens[idx].meta
        cols = int(meta.get("columns", 1))
        title = str(meta.get("title", "")).strip()
        title_html = f'<p class="compare-title">{html.escape(title)}</p>\n' if title else ""
        return f'<div class="compare" data-columns="{cols}">\n{title_html}'

    def _r_cmp_close(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return "</div>\n"

    def _r_cmp_opt_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        meta = tokens[idx].meta
        if meta.get("recommended"):
            heading_text = str(meta.get("heading_text", "")).strip()
            aria = html.escape(
                f"{heading_text} (Recommended)" if heading_text else "Recommended", quote=True
            )
            return f'<section class="compare-option" data-recommended="true" aria-label="{aria}">\n'
        return '<section class="compare-option">\n'

    def _r_cmp_opt_close(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return "</section>\n"

    def _r_cmp_grp_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        kind = html.escape(str(tokens[idx].meta.get("kind", "pros")), quote=True)
        return f'<div class="compare-{kind}">\n'

    def _r_cmp_grp_close(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return "</div>\n"

    def _r_tl_wrap_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        title = str(tokens[idx].meta.get("title", "")).strip()
        title_html = f'<p class="timeline-title">{html.escape(title)}</p>\n' if title else ""
        return f'<div class="timeline-wrap">\n{title_html}'

    def _r_tl_wrap_close(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return "</div>\n"

    def _r_tl_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return '<ol class="timeline">\n'

    def _r_tl_close(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return "</ol>\n"

    def _r_tl_item_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        lvl = tokens[idx].meta.get("level")
        lvl_attr = f' data-level="{html.escape(str(lvl), quote=True)}"' if lvl else ""
        return f'<li class="timeline-item"{lvl_attr}>'

    def _r_tl_item_close(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return "</li>\n"

    def _r_tl_when_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        meta = tokens[idx].meta
        if meta.get("is_iso"):
            dt = html.escape(str(meta.get("datetime", "")), quote=True)
            return f'<time datetime="{dt}" class="timeline-when">'
        return '<span class="timeline-when">'

    def _r_tl_when_close(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return "</time>" if tokens[idx].tag == "time" else "</span>"

    def _r_tl_body_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return '<div class="timeline-body">'

    def _r_tl_body_close(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return "</div>"

    def _r_stats_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return '<div class="stats">\n'

    def _r_stats_close(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return "</div>\n"

    def _r_stat_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        trend = tokens[idx].meta.get("trend")
        t_attr = f' data-trend="{html.escape(str(trend), quote=True)}"' if trend else ""
        return f'<div class="stat"{t_attr}>\n'

    def _r_stat_close(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return "</div>\n"

    def _r_stat_val_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return '<div class="stat-value">'

    def _r_stat_lbl_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return '<div class="stat-label">'

    def _r_stat_delta_open(
        tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]
    ) -> str:
        return '<div class="stat-delta">'

    def _r_stat_delta_close(
        tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]
    ) -> str:
        trend = tokens[idx].meta.get("trend")
        sr = ""
        if trend == "good":
            sr = '<span class="sr-only"> (improving)</span>'
        elif trend == "bad":
            sr = '<span class="sr-only"> (worsening)</span>'
        return f"{sr}</div>\n"

    def _r_div_close(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return "</div>\n"

    def _r_cards_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        cols = tokens[idx].meta.get("columns")
        c_attr = f' data-columns="{int(cols)}"' if cols else ""
        return f'<div class="cards"{c_attr}>\n'

    def _r_card_div_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return '<div class="card">\n'

    def _r_card_title_open(
        tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]
    ) -> str:
        return '<span class="card-title">'

    def _r_card_desc_open(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return '<span class="card-desc">'

    def _r_span_close(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return "</span>"

    def _r_gallery_block(tokens: Sequence[Token], idx: int, opts: Any, env: dict[str, Any]) -> str:
        return str(tokens[idx].content)

    rules = md.renderer.rules
    rules["component_fallback_open"] = _r_fallback_open
    rules["component_fallback_close"] = _r_fallback_close
    rules["steps_open"] = _r_steps_open
    rules["steps_close"] = _r_steps_close
    rules["step_open"] = _r_step_open
    rules["step_close"] = _r_step_close
    rules["step_summary_open"] = _r_step_sum_open
    rules["step_summary_close"] = _r_step_sum_close
    rules["step_title_open"] = _r_step_title_open
    rules["step_title_close"] = _r_step_title_close
    rules["step_chip"] = _r_step_chip
    rules["compare_open"] = _r_cmp_open
    rules["compare_close"] = _r_cmp_close
    rules["compare_option_open"] = _r_cmp_opt_open
    rules["compare_option_close"] = _r_cmp_opt_close
    rules["compare_group_open"] = _r_cmp_grp_open
    rules["compare_group_close"] = _r_cmp_grp_close
    rules["timeline_wrap_open"] = _r_tl_wrap_open
    rules["timeline_wrap_close"] = _r_tl_wrap_close
    rules["timeline_open"] = _r_tl_open
    rules["timeline_close"] = _r_tl_close
    rules["timeline_item_open"] = _r_tl_item_open
    rules["timeline_item_close"] = _r_tl_item_close
    rules["timeline_when_open"] = _r_tl_when_open
    rules["timeline_when_close"] = _r_tl_when_close
    rules["timeline_body_open"] = _r_tl_body_open
    rules["timeline_body_close"] = _r_tl_body_close
    rules["stats_open"] = _r_stats_open
    rules["stats_close"] = _r_stats_close
    rules["stat_open"] = _r_stat_open
    rules["stat_close"] = _r_stat_close
    rules["stat_value_open"] = _r_stat_val_open
    rules["stat_value_close"] = _r_div_close
    rules["stat_label_open"] = _r_stat_lbl_open
    rules["stat_label_close"] = _r_div_close
    rules["stat_delta_open"] = _r_stat_delta_open
    rules["stat_delta_close"] = _r_stat_delta_close
    rules["cards_open"] = _r_cards_open
    rules["cards_close"] = _r_div_close
    rules["card_div_open"] = _r_card_div_open
    rules["card_div_close"] = _r_div_close
    rules["card_title_open"] = _r_card_title_open
    rules["card_title_close"] = _r_span_close
    rules["card_desc_open"] = _r_card_desc_open
    rules["card_desc_close"] = _r_span_close
    rules["gallery_block"] = _r_gallery_block
