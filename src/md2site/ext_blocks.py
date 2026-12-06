"""Block Markdown extensions: MkDocs admonitions, VitePress containers, and content tabs."""

from __future__ import annotations

from bisect import bisect_right

from markdown_it import MarkdownIt
from markdown_it.rules_block import StateBlock
from mdit_py_plugins.utils import is_code_block

from md2site.diagnostics import MD2S015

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
    state: StateBlock, line_1based: int, message: str, target: str | None = None
) -> None:
    diags: list[tuple[int, str, str, str | None]] = state.env.setdefault("block_diagnostics", [])
    diags.append((line_1based, MD2S015, message, target))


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


def admonitions_and_containers_plugin(md: MarkdownIt) -> None:
    """Register MkDocs admonitions (``!!!``/``???``) and VitePress containers (``:::``)."""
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


__all__ = [
    "CALLOUT_KIND_MAP",
    "admonitions_and_containers_plugin",
    "callout_kind_for",
]
