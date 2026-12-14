"""Sortable and filterable Markdown table token enhancement (Prompt 48)."""

from __future__ import annotations

from typing import Any

from markdown_it.token import Token

from md2site.diagnostics import MD2S021


def _find_table_close(tokens: list[Token], open_idx: int) -> int:
    base_level = tokens[open_idx].level
    for j in range(open_idx + 1, len(tokens)):
        if tokens[j].type == "table_close" and tokens[j].level == base_level:
            return j
    return len(tokens) - 1


def sortable_tables_core_rule(state: Any) -> None:
    """Enhance ``{ .sortable }`` / ``{ .sortable .filterable }`` tables."""
    if "sortable" not in state.src:
        return

    max_rows = int(state.md.options.get("md2site_sortable_max_rows", 5000))
    tokens: list[Token] = state.tokens
    block_diags: list[tuple[int, str, str, str | None]] = state.env.setdefault(
        "block_diagnostics", []
    )

    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if tok.type != "table_open":
            i += 1
            continue

        cls_tokens = [c for c in (tok.attrGet("class") or "").split() if c]
        if "sortable" not in cls_tokens:
            i += 1
            continue

        close_idx = _find_table_close(tokens, i)
        in_tbody = False
        row_count = 0
        for j in range(i + 1, close_idx):
            jt = tokens[j].type
            if jt == "tbody_open":
                in_tbody = True
            elif jt == "tbody_close":
                in_tbody = False
            elif in_tbody and jt == "tr_open":
                row_count += 1

        if row_count > max_rows:
            line_no = (tok.map[0] + 1) if tok.map else 1
            block_diags.append(
                (
                    line_no,
                    MD2S021,
                    f"Sortable table has {row_count} rows (> {max_rows}); left static",
                    "table",
                )
            )
            i = close_idx + 1
            continue

        tok.attrSet("data-sortable", "true")
        if "filterable" in cls_tokens:
            tok.attrSet("data-filterable", "true")
            tok.meta["filterable"] = True

        in_thead = False
        for j in range(i + 1, close_idx):
            jt = tokens[j].type
            if jt == "thead_open":
                in_thead = True
            elif jt == "thead_close":
                in_thead = False
            elif in_thead and jt == "th_open":
                existing = dict(tokens[j].attrs or {})
                existing.pop("scope", None)
                tokens[j].attrs = {"scope": "col", **existing}

        state.env["_md2s_needs_components_js"] = True
        i = close_idx + 1
