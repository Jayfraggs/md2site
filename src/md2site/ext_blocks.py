"""Block Markdown extensions: MkDocs admonitions, VitePress containers, and content tabs."""

from __future__ import annotations

import hashlib
from bisect import bisect_right

from markdown_it import MarkdownIt
from markdown_it.rules_block import StateBlock
from mdit_py_plugins.utils import is_code_block

from md2site.diagnostics import MD2S015, MD2S025

_MAX_BLOCK_HEADER_CHARS = 1024
_MAX_BLOCK_NESTING = 64

CALLOUT_KIND_MAP: dict[str, str] = {
    "note": "note",
    "abstract": "note",
    "summary": "note",
    "info": "info",
    "todo": "note",
    "example": "note",
    "quote": "note",
    "cite": "note",
    "tip": "tip",
    "hint": "tip",
    "success": "tip",
    "check": "tip",
    "done": "tip",
    "question": "important",
    "help": "important",
    "faq": "important",
    "important": "important",
    "warning": "warning",
    "attention": "warning",
    "caution": "warning",
    "failure": "caution",
    "fail": "caution",
    "missing": "caution",
    "danger": "caution",
    "error": "caution",
    "bug": "caution",
}


def callout_kind_for(orig_type: str) -> str:
    """Map an admonition/container type name onto its PRD CSS kind."""
    return CALLOUT_KIND_MAP.get(orig_type.lower(), "note")


def _record_block_diag(
    state: StateBlock,
    line_1based: int,
    message: str,
    target: str | None = None,
    code: str = MD2S015,
) -> None:
    diags: list[tuple[int, str, str, str | None]] = state.env.setdefault("block_diagnostics", [])
    diags.append((line_1based, code, message, target))


def _record_nesting_limit_once(state: StateBlock, startLine: int, target: str) -> None:
    if state.env.get("_md2s_nesting_diag_emitted"):
        return
    state.env["_md2s_nesting_diag_emitted"] = True
    _record_block_diag(
        state,
        startLine + 1,
        "Maximum block nesting depth exceeded; nested block rendered as literal text",
        target,
    )


def _unquote_admon_title(rest: str) -> str | None:
    """Extract a quoted title (allowing escaped quotes) or return None if unquoted."""
    if not rest or rest[0] not in ('"', "'"):
        return None
    q = rest[0]
    chars: list[str] = []
    i = 1
    n = len(rest)
    while i < n:
        ch = rest[i]
        if ch == "\\" and i + 1 < n and rest[i + 1] in (q, "\\"):
            chars.append(rest[i + 1])
            i += 2
            continue
        if ch == q:
            return "".join(chars)
        chars.append(ch)
        i += 1
    return "".join(chars)


def _parse_admon_header(params: str) -> tuple[str, str] | None:
    """Parse ``type [inline|end]* ["Title"|Title]`` from an admonition header line."""
    trimmed = params[:_MAX_BLOCK_HEADER_CHARS].strip()
    if not trimmed:
        return None
    parts = trimmed.split(None, 1)
    orig_type = parts[0]
    if orig_type[0] in ('"', "'"):
        return None
    orig_low = orig_type.lower()
    rest = parts[1].lstrip() if len(parts) > 1 else ""

    while rest:
        if rest in ("inline", "end"):
            rest = ""
            break
        if rest.startswith(("inline ", "inline\t")):
            rest = rest[6:].lstrip()
            continue
        if rest.startswith(("end ", "end\t")):
            rest = rest[3:].lstrip()
            continue
        break

    if not rest:
        return orig_low, orig_low.capitalize()

    quoted = _unquote_admon_title(rest)
    if quoted is not None:
        return orig_low, quoted
    return orig_low, rest


def _admonition_rule(state: StateBlock, startLine: int, endLine: int, silent: bool) -> bool:
    if is_code_block(state, startLine):
        return False

    start = state.bMarks[startLine] + state.tShift[startLine]
    maximum = state.eMarks[startLine]
    if start + 4 > maximum:
        return False

    first = state.src[start]
    if first not in ("!", "?"):
        return False

    src = state.src
    if src.startswith("???+", start):
        markup = "???+"
        marker_end = start + 4
    elif src.startswith("???", start):
        markup = "???"
        marker_end = start + 3
    elif src.startswith("!!!", start):
        markup = "!!!"
        marker_end = start + 3
    else:
        return False

    if marker_end >= maximum or src[marker_end] not in (" ", "\t"):
        return False

    parsed = _parse_admon_header(src[marker_end:maximum])
    if parsed is None:
        return False
    orig_low, title = parsed

    if silent:
        return True

    max_nest = min(_MAX_BLOCK_NESTING, int(state.md.options.maxNesting))
    if state.level + 1 >= max_nest:
        _record_nesting_limit_once(state, startLine, f"{markup} {orig_low}")
        return False

    body_indent = state.blkIndent + 4
    last_content = startLine
    scan = startLine + 1
    while scan < endLine:
        if state.isEmpty(scan):
            scan += 1
            continue
        if state.sCount[scan] >= body_indent:
            last_content = scan
            scan += 1
            continue
        break
    next_line = last_content + 1

    old_parent = state.parentType
    old_line_max = state.lineMax
    old_indent = state.blkIndent
    old_level = state.level

    is_details = markup.startswith("?")
    is_open = markup == "???+"
    tag = "details" if is_details else "div"
    kind = callout_kind_for(orig_low)

    tok_open = state.push("callout_open", tag, 1)
    tok_open.markup = markup
    tok_open.block = True
    tok_open.meta = {
        "alert_type": kind,
        "orig_type": orig_low,
        "title": title,
        "is_details": is_details,
        "open": is_open,
    }
    tok_open.map = [startLine, next_line]

    try:
        state.parentType = "container"
        state.blkIndent = body_indent
        state.lineMax = next_line
        state.level = old_level + 1
        if startLine + 1 < next_line:
            state.md.block.tokenize(state, startLine + 1, next_line)
    finally:
        state.parentType = old_parent
        state.blkIndent = old_indent
        state.lineMax = old_line_max
        state.level = old_level

    tok_close = state.push("callout_close", tag, -1)
    tok_close.markup = markup
    tok_close.block = True

    state.line = next_line
    return True


def _scan_colon_closers(
    state: StateBlock, scan_start: int, scan_end: int
) -> tuple[list[int], list[int]]:
    """Scan non-fenced closing ``:::`` lines across ``[scan_start, scan_end)``."""
    src = state.src
    b_marks = state.bMarks
    e_marks = state.eMarks
    t_shifts = state.tShift

    closer_lines: list[int] = []
    closer_counts: list[int] = []
    fence_char: str | None = None
    fence_len = 0

    for ln in range(scan_start, scan_end):
        pos = b_marks[ln] + t_shifts[ln]
        maximum = e_marks[ln]
        if pos >= maximum:
            continue

        ch = src[pos]
        if fence_char is not None:
            if ch == fence_char:
                p = pos
                while p < maximum and src[p] == fence_char:
                    p += 1
                if p - pos >= fence_len and src[p:maximum].strip() == "":
                    fence_char = None
                    fence_len = 0
            continue

        if ch in ("`", "~"):
            p = pos
            while p < maximum and src[p] == ch:
                p += 1
            run = p - pos
            if run >= 3 and (ch == "~" or "`" not in src[p:maximum]):
                fence_char = ch
                fence_len = run
                continue

        if ch == ":":
            p = pos
            while p < maximum and src[p] == ":":
                p += 1
            run = p - pos
            if run >= 3 and src[p:maximum].strip() == "":
                closer_lines.append(ln)
                closer_counts.append(run)

    return closer_lines, closer_counts


def _get_colon_closers(
    state: StateBlock, startLine: int, endLine: int
) -> tuple[list[int], list[int]]:
    """Precompute non-fenced closing ``:::`` lines in O(total_lines) per context."""
    b_marks = state.bMarks
    src = state.src
    bmark = b_marks[startLine]
    is_raw_start = bmark == 0 or src[bmark - 1] == "\n"
    if is_raw_start:
        cached = state.env.get("_md2s_colon_closers")
        if cached is not None:
            return cached  # type: ignore[return-value]
        res = _scan_colon_closers(state, 0, len(b_marks))
        state.env["_md2s_colon_closers"] = res
        return res

    raw_start = src.rfind("\n", 0, bmark) + 1
    bq_depth = src[raw_start:bmark].count(">")
    bq_cache: dict[tuple[int, int], tuple[list[int], list[int]]] = state.env.setdefault(
        "_md2s_bq_colon_closers", {}
    )
    key = (bq_depth, endLine)
    res_bq = bq_cache.get(key)
    if res_bq is None:
        res_bq = _scan_colon_closers(state, startLine, endLine)
        bq_cache[key] = res_bq
    return res_bq


def _container_rule(state: StateBlock, startLine: int, endLine: int, silent: bool) -> bool:
    if is_code_block(state, startLine):
        return False

    start = state.bMarks[startLine] + state.tShift[startLine]
    maximum = state.eMarks[startLine]
    src = state.src
    if start + 3 >= maximum or src[start] != ":":
        return False

    pos = start
    while pos < maximum and src[pos] == ":":
        pos += 1
    marker_count = pos - start
    if marker_count < 3:
        return False

    params = src[pos:maximum][:_MAX_BLOCK_HEADER_CHARS].strip()
    if not params:
        return False

    parts = params.split(None, 1)
    orig_type = parts[0]
    orig_low = orig_type.lower()
    title_raw = parts[1].strip() if len(parts) > 1 else ""

    if silent:
        return True

    max_nest = min(_MAX_BLOCK_NESTING, int(state.md.options.maxNesting))
    if state.level + 1 >= max_nest:
        _record_nesting_limit_once(state, startLine, f"{':' * marker_count} {orig_type}")
        return False

    closer_lines, closer_counts = _get_colon_closers(state, startLine, endLine)
    c_idx = bisect_right(closer_lines, startLine)
    matched_line: int | None = None

    while c_idx < len(closer_lines):
        cand_ln = closer_lines[c_idx]
        if cand_ln >= endLine:
            break
        if closer_counts[c_idx] >= marker_count and not is_code_block(state, cand_ln):
            if state.blkIndent == 0 or state.sCount[cand_ln] >= state.blkIndent:
                matched_line = cand_ln
                break
            # Outdented closer belongs outside parent block
            break
        c_idx += 1

    limit_line = matched_line if matched_line is not None else endLine
    if state.blkIndent > 0:
        for chk in range(startLine + 1, limit_line):
            if not state.isEmpty(chk) and state.sCount[chk] < state.blkIndent:
                matched_line = None
                limit_line = chk
                break

    auto_closed = matched_line is not None
    next_line = limit_line

    if not auto_closed:
        _record_block_diag(
            state,
            startLine + 1,
            f"Unterminated ':::{orig_type}' container (auto-closed at end of document)",
            f":::{orig_type}",
        )

    old_parent = state.parentType
    old_line_max = state.lineMax
    old_level = state.level

    if orig_low == "code-group":
        saved_len = len(state.tokens)
        try:
            state.parentType = "container"
            state.lineMax = next_line
            state.level = old_level + 1
            if startLine + 1 < next_line:
                state.md.block.tokenize(state, startLine + 1, next_line)
        finally:
            state.parentType = old_parent
            state.lineMax = old_line_max
            state.level = old_level

        inner_tokens = state.tokens[saved_len:]
        del state.tokens[saved_len:]
        fences = [tok for tok in inner_tokens if tok.type == "fence"]
        if fences:
            cg_items: list[tuple[str, object]] = []
            for fence_tok in fences:
                cg_label, clean_info = _extract_code_group_label(fence_tok.info)
                fence_tok.info = clean_info
                cg_items.append((cg_label, fence_tok))
            cg_labels = [lbl for lbl, _ in cg_items]
            id_pairs = _tab_group_ids(state, cg_labels)

            tok_tabs_open = state.push("tabs_open", "div", 1)
            tok_tabs_open.markup = ":" * marker_count
            tok_tabs_open.block = True
            tok_tabs_open.meta = {"labels": cg_labels}
            tok_tabs_open.map = [startLine, next_line]

            tok_list_open = state.push("tabs_list_open", "div", 1)
            tok_list_open.block = True
            for idx, (lbl, (tab_id, panel_id)) in enumerate(zip(cg_labels, id_pairs, strict=True)):
                btn = state.push("tab_button", "button", 0)
                btn.block = True
                btn.meta = {
                    "label": lbl,
                    "tab_id": tab_id,
                    "panel_id": panel_id,
                    "selected": idx == 0,
                }
            tok_list_close = state.push("tabs_list_close", "div", -1)
            tok_list_close.block = True

            for idx, ((lbl, fence_tok), (tab_id, panel_id)) in enumerate(
                zip(cg_items, id_pairs, strict=True)
            ):
                p_open = state.push("tab_panel_open", "div", 1)
                p_open.block = True
                p_open.meta = {
                    "label": lbl,
                    "tab_id": tab_id,
                    "panel_id": panel_id,
                    "selected": idx == 0,
                }
                p_open.map = fence_tok.map  # type: ignore[attr-defined]
                state.tokens.append(fence_tok)  # type: ignore[arg-type]
                p_close = state.push("tab_panel_close", "div", -1)
                p_close.block = True

            tok_tabs_close = state.push("tabs_close", "div", -1)
            tok_tabs_close.markup = ":" * marker_count
            tok_tabs_close.block = True

            state.line = next_line + (1 if auto_closed else 0)
            return True

        tok_open = state.push("container_raw_open", "div", 1)
        tok_open.markup = ":" * marker_count
        tok_open.block = True
        tok_open.meta = {"orig_type": orig_low}
        tok_open.map = [startLine, next_line]
        state.tokens.extend(inner_tokens)
        tok_close = state.push("container_raw_close", "div", -1)
        tok_close.markup = ":" * marker_count
        tok_close.block = True
        state.line = next_line + (1 if auto_closed else 0)
        return True

    if orig_low == "tldr":
        saved_len = len(state.tokens)
        try:
            state.parentType = "container"
            state.lineMax = next_line
            state.level = old_level + 1
            if startLine + 1 < next_line:
                state.md.block.tokenize(state, startLine + 1, next_line)
        finally:
            state.parentType = old_parent
            state.lineMax = old_line_max
            state.level = old_level

        inner_tokens = state.tokens[saved_len:]
        del state.tokens[saved_len:]
        if not inner_tokens:
            _record_block_diag(
                state,
                startLine + 1,
                "Empty '::: tldr' container",
                "::: tldr",
                code=MD2S025,
            )
        tldr_title = title_raw if title_raw else "TL;DR"
        tok_open = state.push("tldr_open", "aside", 1)
        tok_open.markup = ":" * marker_count
        tok_open.block = True
        tok_open.meta = {"title": tldr_title}
        tok_open.map = [startLine, next_line]
        state.tokens.extend(inner_tokens)
        tok_close = state.push("tldr_close", "aside", -1)
        tok_close.markup = ":" * marker_count
        tok_close.block = True
        state.line = next_line + (1 if auto_closed else 0)
        return True

    if orig_low in ("steps", "compare", "timeline", "stats", "cards", "gallery", "design-system"):
        tok_open = state.push("component_container_open", "div", 1)
        tok_open.markup = ":" * marker_count
        tok_open.block = True
        tok_open.meta = {
            "kind": orig_low,
            "title": title_raw,
            "line": startLine + 1,
        }
        tok_open.map = [startLine, next_line]
        inner_level = state.level
        try:
            state.parentType = "container"
            state.lineMax = next_line
            if startLine + 1 < next_line:
                state.md.block.tokenize(state, startLine + 1, next_line)
        finally:
            state.parentType = old_parent
            state.lineMax = old_line_max
            state.level = inner_level
        tok_close = state.push("component_container_close", "div", -1)
        tok_close.markup = ":" * marker_count
        tok_close.block = True
        state.line = next_line + (1 if auto_closed else 0)
        return True

    is_raw = orig_low in ("v-pre", "raw")
    is_details = orig_low == "details"

    if is_raw:
        tok_open = state.push("container_raw_open", "div", 1)
        tok_open.markup = ":" * marker_count
        tok_open.block = True
        tok_open.meta = {"orig_type": orig_low}
        tok_open.map = [startLine, next_line]
    else:
        title = title_raw if is_details else (title_raw if title_raw else orig_low.capitalize())
        kind = "note" if is_details else callout_kind_for(orig_low)
        tag = "details" if is_details else "div"
        tok_open = state.push("callout_open", tag, 1)
        tok_open.markup = ":" * marker_count
        tok_open.block = True
        tok_open.meta = {
            "alert_type": kind,
            "orig_type": orig_low,
            "title": title,
            "is_details": is_details,
            "open": False,
        }
        tok_open.map = [startLine, next_line]

    try:
        state.parentType = "container"
        state.lineMax = next_line
        state.level = old_level + 1
        if startLine + 1 < next_line:
            state.md.block.tokenize(state, startLine + 1, next_line)
    finally:
        state.parentType = old_parent
        state.lineMax = old_line_max
        state.level = old_level

    close_name = "container_raw_close" if is_raw else "callout_close"
    close_tag = "div" if (is_raw or not is_details) else "details"
    tok_close = state.push(close_name, close_tag, -1)
    tok_close.markup = ":" * marker_count
    tok_close.block = True

    state.line = next_line + (1 if auto_closed else 0)
    return True


def _parse_tab_header(params: str) -> str | None:
    """Parse ``"Label"`` or ``'Label'`` following ``===`` on a tab header line."""
    trimmed = params[:_MAX_BLOCK_HEADER_CHARS].strip()
    if len(trimmed) < 2 or trimmed[0] not in ('"', "'"):
        return None
    q = trimmed[0]
    chars: list[str] = []
    i = 1
    n = len(trimmed)
    while i < n:
        ch = trimmed[i]
        if ch == "\\" and i + 1 < n and trimmed[i + 1] in (q, "\\"):
            chars.append(trimmed[i + 1])
            i += 2
            continue
        if ch == q:
            if trimmed[i + 1 :].strip():
                return None
            return "".join(chars)
        chars.append(ch)
        i += 1
    return None


def _tab_group_ids(state: StateBlock, labels: list[str]) -> list[tuple[str, str]]:
    """Generate deterministic ``(tab_id, panel_id)`` pairs for a tab group."""
    group_idx = int(state.env.get("_md2s_tab_group_idx", 0))
    state.env["_md2s_tab_group_idx"] = group_idx + 1
    page_rel = str(state.env.get("page_rel", ""))

    seen: dict[str, int] = {}
    pairs: list[tuple[str, str]] = []
    for label in labels:
        digest = hashlib.sha1(f"{page_rel}:{group_idx}:{label}".encode()).hexdigest()[:8]
        count = seen.get(digest, 0) + 1
        seen[digest] = count
        suffix = digest if count == 1 else f"{digest}-{count}"
        pairs.append((f"tab-{suffix}", f"panel-{suffix}"))
    return pairs


def _extract_code_group_label(info: str) -> tuple[str, str]:
    """Extract optional ``[label]`` from code-group fence info and return cleaned info."""
    raw = info[:_MAX_BLOCK_HEADER_CHARS].strip()
    in_quote: str | None = None
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if in_quote is not None:
            if ch == in_quote and (i == 0 or raw[i - 1] != "\\"):
                in_quote = None
            i += 1
            continue
        if ch in ('"', "'"):
            in_quote = ch
            i += 1
            continue
        if ch == "[" and (i == 0 or raw[i - 1] in (" ", "\t")):
            close_idx = raw.find("]", i + 1)
            if close_idx != -1:
                label = raw[i + 1 : close_idx].strip()
                before = raw[:i].rstrip()
                after = raw[close_idx + 1 :].lstrip()
                clean = f"{before} {after}".strip() if (before and after) else (before or after)
                if label:
                    return label, clean
                raw = clean
                n = len(raw)
                continue
        i += 1

    fallback = "Code"
    for part in raw.split():
        if not part.startswith("{") and "=" not in part:
            fallback = part
            break
    return fallback, raw


def _match_tab_line(state: StateBlock, line: int) -> str | None:
    """Return tab label if ``line`` is a valid ``=== "Label"`` line, else ``None``."""
    start = state.bMarks[line] + state.tShift[line]
    maximum = state.eMarks[line]
    if start + 5 > maximum:
        return None
    src = state.src
    if not src.startswith("===", start) or src[start + 3] not in (" ", "\t"):
        return None
    return _parse_tab_header(src[start + 3 : maximum])


def _tab_rule(state: StateBlock, startLine: int, endLine: int, silent: bool) -> bool:
    if is_code_block(state, startLine):
        return False

    label = _match_tab_line(state, startLine)
    if label is None:
        return False

    if silent:
        return True

    max_nest = min(_MAX_BLOCK_NESTING, int(state.md.options.maxNesting))
    if state.level + 1 >= max_nest:
        _record_nesting_limit_once(state, startLine, f'=== "{label[:24]}"')
        return False

    base_indent = state.blkIndent
    body_indent = base_indent + 4

    tabs: list[tuple[str, int, int, int]] = []
    cur_label = label
    cur_header_ln = startLine
    last_content = startLine
    scan = startLine + 1

    while scan < endLine:
        if state.isEmpty(scan):
            scan += 1
            continue
        indent = state.sCount[scan]
        if indent >= body_indent:
            last_content = scan
            scan += 1
            continue
        if indent < base_indent:
            break
        next_label = _match_tab_line(state, scan)
        if next_label is not None:
            tabs.append((cur_label, cur_header_ln, cur_header_ln + 1, last_content + 1))
            cur_label = next_label
            cur_header_ln = scan
            last_content = scan
            scan += 1
            continue
        break

    tabs.append((cur_label, cur_header_ln, cur_header_ln + 1, last_content + 1))
    group_end_line = last_content + 1

    labels = [item[0] for item in tabs]
    id_pairs = _tab_group_ids(state, labels)

    tok_open = state.push("tabs_open", "div", 1)
    tok_open.markup = "==="
    tok_open.block = True
    tok_open.meta = {"labels": labels}
    tok_open.map = [startLine, group_end_line]

    tok_list_open = state.push("tabs_list_open", "div", 1)
    tok_list_open.block = True
    for idx, (tab_lbl, (tab_id, panel_id)) in enumerate(zip(labels, id_pairs, strict=True)):
        btn = state.push("tab_button", "button", 0)
        btn.block = True
        btn.meta = {
            "label": tab_lbl,
            "tab_id": tab_id,
            "panel_id": panel_id,
            "selected": idx == 0,
        }
    tok_list_close = state.push("tabs_list_close", "div", -1)
    tok_list_close.block = True

    old_parent = state.parentType
    old_line_max = state.lineMax
    old_indent = state.blkIndent
    old_level = state.level

    for idx, ((tab_lbl, hdr_ln, b_start, b_end), (tab_id, panel_id)) in enumerate(
        zip(tabs, id_pairs, strict=True)
    ):
        p_open = state.push("tab_panel_open", "div", 1)
        p_open.markup = "==="
        p_open.block = True
        p_open.meta = {
            "label": tab_lbl,
            "tab_id": tab_id,
            "panel_id": panel_id,
            "selected": idx == 0,
        }
        p_open.map = [hdr_ln, b_end]
        if b_start < b_end:
            try:
                state.parentType = "container"
                state.blkIndent = body_indent
                state.lineMax = b_end
                state.level = old_level + 1
                state.md.block.tokenize(state, b_start, b_end)
            finally:
                state.parentType = old_parent
                state.blkIndent = old_indent
                state.lineMax = old_line_max
                state.level = old_level
        p_close = state.push("tab_panel_close", "div", -1)
        p_close.markup = "==="
        p_close.block = True

    tok_close = state.push("tabs_close", "div", -1)
    tok_close.markup = "==="
    tok_close.block = True

    state.line = group_end_line
    return True


def admonitions_and_containers_plugin(md: MarkdownIt) -> None:
    """Register MkDocs admonitions (``!!!``/``???``), containers (``:::``), and tabs (``===``)."""
    md.block.ruler.before(
        "fence",
        "md2site_admonition",
        _admonition_rule,
        {"alt": ["paragraph", "reference", "blockquote", "list"]},
    )
    md.block.ruler.before(
        "fence",
        "md2site_container",
        _container_rule,
        {"alt": ["paragraph", "reference", "blockquote", "list"]},
    )
    md.block.ruler.before(
        "fence",
        "md2site_tab",
        _tab_rule,
        {"alt": ["paragraph", "reference", "blockquote", "list"]},
    )


__all__ = [
    "CALLOUT_KIND_MAP",
    "admonitions_and_containers_plugin",
    "callout_kind_for",
]
