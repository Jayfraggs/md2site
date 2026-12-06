"""Linear-time TeX math parser ($...$, $$...$$, \\(...\\), \\[...\\]) and table pipe guard."""

from __future__ import annotations

from bisect import bisect_right
from typing import Any

from markdown_it import MarkdownIt
from markdown_it.rules_block import StateBlock
from markdown_it.rules_core import StateCore
from markdown_it.rules_inline import StateInline
from markdown_it.token import Token
from mdit_py_plugins.utils import is_code_block

from md2site.diagnostics import MD2S014

_URL_PREFIXES = ("http://", "https://", "www.")


def _trailing_backslashes(src: str, idx: int) -> int:
    count = 0
    j = idx - 1
    while j >= 0 and src[j] == "\\":
        count += 1
        j -= 1
    return count


def _is_escaped(src: str, idx: int) -> bool:
    return (_trailing_backslashes(src, idx) & 1) == 1


def _find_next_unescaped_dollar(src: str, start: int, end: int) -> int:
    pos = start
    while pos < end:
        idx = src.find("$", pos, end)
        if idx == -1:
            return -1
        if not _is_escaped(src, idx):
            return idx
        pos = idx + 1
    return -1


def _find_next_unescaped_seq(src: str, seq: str, start: int, end: int) -> int:
    pos = start
    while pos < end:
        idx = src.find(seq, pos, end)
        if idx == -1:
            return -1
        if not _is_escaped(src, idx):
            return idx
        pos = idx + 1
    return -1


def _inside_bare_url_token(src: str, pos: int) -> bool:
    """Return True if ``pos`` sits inside an unquoted bare URL token on the current line."""
    j = pos - 1
    steps = 0
    while j >= 0 and steps < 512:
        ch = src[j]
        if ch in (" ", "\t", "\n", "\r"):
            break
        j -= 1
        steps += 1
    word = src[j + 1 : pos].lstrip("(\"'<[{")
    low = word.lower()
    return low.startswith(_URL_PREFIXES)


def _scan_double_dollar_closers(state: StateBlock, scan_start: int, scan_end: int) -> list[int]:
    """Scan non-fenced lines ending in unescaped ``$$`` across ``[scan_start, scan_end)``."""
    src = state.src
    b_marks = state.bMarks
    e_marks = state.eMarks
    t_shifts = state.tShift

    closer_lines: list[int] = []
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

        if "$$" in src[pos:maximum]:
            trimmed = src[pos:maximum].rstrip()
            if trimmed.endswith("$$"):
                close_pos = pos + len(trimmed) - 2
                if not _is_escaped(src, close_pos):
                    closer_lines.append(ln)

    return closer_lines


def _get_double_dollar_closers(state: StateBlock, startLine: int, endLine: int) -> list[int]:
    """Precompute closing ``$$`` lines in O(total_lines) per raw or blockquote context."""
    b_marks = state.bMarks
    src = state.src
    bmark = b_marks[startLine]
    is_raw_start = bmark == 0 or src[bmark - 1] == "\n"
    if is_raw_start:
        cached = state.env.get("_md2s_dd_closers")
        if cached is not None:
            return cached  # type: ignore[return-value]
        res = _scan_double_dollar_closers(state, 0, len(b_marks))
        state.env["_md2s_dd_closers"] = res
        return res

    raw_start = src.rfind("\n", 0, bmark) + 1
    bq_depth = src[raw_start:bmark].count(">")
    bq_cache: dict[tuple[int, int], list[int]] = state.env.setdefault("_md2s_bq_dd_closers", {})
    key = (bq_depth, endLine)
    res_bq = bq_cache.get(key)
    if res_bq is None:
        res_bq = _scan_double_dollar_closers(state, startLine, endLine)
        bq_cache[key] = res_bq
    return res_bq


def _math_block_dollar_rule(state: StateBlock, startLine: int, endLine: int, silent: bool) -> bool:
    if is_code_block(state, startLine):
        return False

    start = state.bMarks[startLine] + state.tShift[startLine]
    maximum = state.eMarks[startLine]
    if start + 2 > maximum:
        return False
    src = state.src
    if src[start] != "$" or src[start + 1] != "$":
        return False

    # Same-line closing $$ check
    same_close = _find_next_unescaped_seq(src, "$$", start + 2, maximum)
    if same_close != -1:
        trailing = src[same_close + 2 : maximum].strip()
        if trailing:
            # Inline $$a$$ followed by other text on the same line belongs to inline rule
            return False
        tex = src[start + 2 : same_close].strip()
        if not tex:
            return False
        if silent:
            return True
        tok = state.push("math_display", "div", 0)
        tok.block = True
        tok.markup = "$$"
        tok.content = tex
        tok.map = [startLine, startLine + 1]
        tok.meta = {"raw": src[start:maximum]}
        state.env["_md2s_saw_math"] = True
        state.line = startLine + 1
        return True

    # Multi-line $$ block: lookup nearest closing $$ line via precomputed index
    closer_lines = _get_double_dollar_closers(state, startLine, endLine)
    c_idx = bisect_right(closer_lines, startLine)
    if c_idx >= len(closer_lines):
        return False
    cand_ln = closer_lines[c_idx]
    if cand_ln >= endLine:
        return False

    for chk in range(startLine + 1, cand_ln):
        if state.isEmpty(chk):
            return False
        if state.blkIndent > 0 and state.sCount[chk] < state.blkIndent:
            return False

    if state.blkIndent > 0 and state.sCount[cand_ln] < state.blkIndent:
        return False

    cand_pos = state.bMarks[cand_ln] + state.tShift[cand_ln]
    cand_max = state.eMarks[cand_ln]
    cand_trimmed = src[cand_pos:cand_max].rstrip()
    close_pos = cand_pos + len(cand_trimmed) - 2
    if cand_pos != close_pos and src[cand_pos:close_pos].strip():
        pass

    parts: list[str] = []
    first_rest = src[start + 2 : maximum]
    if first_rest.strip():
        parts.append(first_rest)
    for ln in range(startLine + 1, cand_ln):
        ln_pos = state.bMarks[ln] + min(state.tShift[ln], state.blkIndent)
        if state.blkIndent == 0:
            ln_pos = state.bMarks[ln]
        parts.append(src[ln_pos : state.eMarks[ln]])
    last_before = src[state.bMarks[cand_ln] : close_pos]
    if state.blkIndent > 0:
        last_pos = state.bMarks[cand_ln] + min(state.tShift[cand_ln], state.blkIndent)
        last_before = src[last_pos:close_pos]
    if last_before.strip():
        parts.append(last_before)

    tex = "\n".join(parts).strip()
    if not tex:
        return False

    if silent:
        return True

    raw_parts = [src[start:maximum]]
    for ln in range(startLine + 1, cand_ln + 1):
        raw_parts.append(src[state.bMarks[ln] : state.eMarks[ln]])
    tok = state.push("math_display", "div", 0)
    tok.block = True
    tok.markup = "$$"
    tok.content = tex
    tok.map = [startLine, cand_ln + 1]
    tok.meta = {"raw": "\n".join(raw_parts)}
    state.env["_md2s_saw_math"] = True
    state.line = cand_ln + 1
    return True


def _math_dollar_inline_rule(state: StateInline, silent: bool) -> bool:
    pos = state.pos
    posMax = state.posMax
    src = state.src
    if src[pos] != "$":
        return False
    if _is_escaped(src, pos):
        return False
    if pos + 1 >= posMax:
        return False

    env = state.env
    if env.get("_md2s_url_hint_src") is not src:
        env["_md2s_url_hint_src"] = src
        env["_md2s_url_hint"] = "://" in src or "www." in src or "WWW." in src
    if env["_md2s_url_hint"] and _inside_bare_url_token(src, pos):
        return False

    # Runs of 3+ '$' (e.g. "$$$$...") are never valid math delimiters -> consume literally
    if src[pos + 1] == "$" and pos + 2 < posMax and src[pos + 2] == "$":
        end_run = pos + 3
        while end_run < posMax and src[end_run] == "$":
            end_run += 1
        if not silent:
            state.append_pending(src[pos:end_run])
        state.pos = end_run
        return True

    # Inline $$...$$ form
    if src[pos + 1] == "$":
        if env.get("_md2s_dd_inline_src") is src and env.get("_md2s_dd_inline_max") == posMax:
            no_dd_from = env.get("_md2s_dd_no_from")
            if no_dd_from is not None and pos + 2 >= no_dd_from:
                return False
        else:
            env["_md2s_dd_inline_src"] = src
            env["_md2s_dd_inline_max"] = posMax
            env["_md2s_dd_no_from"] = None

        close_idx = _find_next_unescaped_seq(src, "$$", pos + 2, posMax)
        if close_idx == -1:
            env["_md2s_dd_no_from"] = pos + 2
            return False
        tex = src[pos + 2 : close_idx].strip()
        if not tex:
            return False
        if not silent:
            tok = state.push("math_display", "div", 0)
            tok.markup = "$$"
            tok.content = tex
            tok.meta = {"raw": src[pos : close_idx + 2], "pos": pos}
            env["_md2s_saw_math"] = True
        state.pos = close_idx + 2
        return True

    # Single-dollar $...$ Pandoc delimiter rules
    nxt = src[pos + 1]
    if nxt in (" ", "\t", "\n", "\r"):
        return False

    env = state.env
    if env.get("_md2s_sd_src") is not src or env.get("_md2s_sd_max") != posMax:
        env["_md2s_sd_src"] = src
        env["_md2s_sd_max"] = posMax
        env["_md2s_sd_no_from"] = None

    no_sd_from = env.get("_md2s_sd_no_from")
    if no_sd_from is not None and pos + 1 >= no_sd_from:
        return False

    close_idx = _find_next_unescaped_dollar(src, pos + 1, posMax)
    if close_idx == -1:
        env["_md2s_sd_no_from"] = pos + 1
        return False

    if src[close_idx - 1] in (" ", "\t", "\n", "\r"):
        return False
    if close_idx + 1 < posMax and src[close_idx + 1].isdigit():
        return False

    tex = src[pos + 1 : close_idx]
    if not tex:
        return False

    if not silent:
        tok = state.push("math_inline", "span", 0)
        tok.markup = "$"
        tok.content = tex
        tok.meta = {"raw": src[pos : close_idx + 1], "pos": pos}
        env["_md2s_saw_math"] = True
    state.pos = close_idx + 1
    return True


def _math_paren_inline_rule(state: StateInline, silent: bool) -> bool:
    """Parse ``\\(...\\)`` inline math and ``\\[...\\]`` display math before escape rule."""
    pos = state.pos
    posMax = state.posMax
    src = state.src
    if src[pos] != "\\" or pos + 1 >= posMax:
        return False

    opener = src[pos + 1]
    if opener == "(":
        is_display = False
        close_seq = "\\)"
        cache_key = "_md2s_paren_no_from"
    elif opener == "[":
        is_display = True
        close_seq = "\\]"
        cache_key = "_md2s_brack_no_from"
    else:
        return False

    env = state.env
    if env.get("_md2s_esc_src") is not src or env.get("_md2s_esc_max") != posMax:
        env["_md2s_esc_src"] = src
        env["_md2s_esc_max"] = posMax
        env["_md2s_paren_no_from"] = None
        env["_md2s_brack_no_from"] = None

    no_from = env.get(cache_key)
    if no_from is not None and pos + 2 >= no_from:
        return False

    close_idx = _find_next_unescaped_seq(src, close_seq, pos + 2, posMax)
    if close_idx == -1:
        env[cache_key] = pos + 2
        return False

    raw_tex = src[pos + 2 : close_idx]
    tex = raw_tex.strip() if is_display else raw_tex
    if not tex or (not is_display and not tex.strip()):
        return False

    if not silent:
        tok = state.push(
            "math_display" if is_display else "math_inline", "div" if is_display else "span", 0
        )
        tok.markup = "\\" + opener
        tok.content = tex
        tok.meta = {"raw": src[pos : close_idx + 2], "pos": pos}
        env["_md2s_saw_math"] = True
    state.pos = close_idx + 2
    return True


def _mask_table_line_math_pipes(line: str) -> str:
    """Replace unescaped ``|`` inside inline ``$...$`` or ``\\(...\\)`` on a table line with NUL."""
    if "|" not in line or ("$" not in line and "\\(" not in line and "\\[" not in line):
        return line

    chars = list(line)
    n = len(chars)
    i = 0
    changed = False

    while i < n:
        ch = line[i]
        # Skip inline code spans first so `$5` inside prose before `` `|` `` doesn't leak
        if ch == "`":
            run = 1
            while i + run < n and line[i + run] == "`":
                run += 1
            close = line.find("`" * run, i + run)
            if close != -1:
                i = close + run
                continue
            i += run
            continue

        if ch == "\\":
            if i + 1 < n and line[i + 1] in ("(", "["):
                seq = "\\)" if line[i + 1] == "(" else "\\]"
                close = _find_next_unescaped_seq(line, seq, i + 2, n)
                if close != -1:
                    for k in range(i + 2, close):
                        if chars[k] == "|" and not _is_escaped(line, k):
                            chars[k] = "\x00"
                            changed = True
                    i = close + 2
                    continue
            i += 2
            continue

        if ch == "$":
            if i + 1 < n and line[i + 1] == "$":
                close = _find_next_unescaped_seq(line, "$$", i + 2, n)
                if close != -1:
                    for k in range(i + 2, close):
                        if chars[k] == "|" and not _is_escaped(line, k):
                            chars[k] = "\x00"
                            changed = True
                    i = close + 2
                    continue
                i += 2
                continue

            if i + 1 < n and line[i + 1] not in (" ", "\t"):
                close = _find_next_unescaped_dollar(line, i + 1, n)
                if (
                    close != -1
                    and line[close - 1] not in (" ", "\t")
                    and (close + 1 >= n or not line[close + 1].isdigit())
                ):
                    for k in range(i + 1, close):
                        if chars[k] == "|" and not _is_escaped(line, k):
                            chars[k] = "\x00"
                            changed = True
                    i = close + 1
                    continue

        i += 1

    return "".join(chars) if changed else line


def _restore_table_pipes(tokens: list[Token]) -> None:
    for tok in tokens:
        if tok.type == "inline" and "\x00" in tok.content:
            tok.content = tok.content.replace("\x00", "|")


def _make_table_wrapper(orig_table: Any) -> Any:
    def _table_with_math_pipes(
        state: StateBlock, startLine: int, endLine: int, silent: bool
    ) -> bool:
        if startLine + 1 >= endLine:
            return bool(orig_table(state, startLine, endLine, silent))

        sep_start = state.bMarks[startLine + 1] + state.tShift[startLine + 1]
        sep_end = state.eMarks[startLine + 1]
        sep_line = state.src[sep_start:sep_end]
        if "-" not in sep_line or "|" not in sep_line:
            return bool(orig_table(state, startLine, endLine, silent))

        src = state.src
        b_marks = state.bMarks
        e_marks = state.eMarks
        t_shifts = state.tShift

        has_math_pipe = False
        stop_ln = startLine
        while stop_ln < endLine:
            if state.isEmpty(stop_ln):
                break
            if state.sCount[stop_ln] < state.blkIndent:
                break
            ln_slice = src[b_marks[stop_ln] + t_shifts[stop_ln] : e_marks[stop_ln]]
            if stop_ln > startLine + 1 and "|" not in ln_slice:
                break
            if "|" in ln_slice and ("$" in ln_slice or "\\(" in ln_slice or "\\[" in ln_slice):
                has_math_pipe = True
            stop_ln += 1

        if not has_math_pipe:
            return bool(orig_table(state, startLine, endLine, silent))

        # Build patched src preserving exact character offsets & length
        buf: list[str] | None = None
        cursor = 0
        for ln in range(startLine, stop_ln):
            if ln == startLine + 1:
                continue
            s0 = b_marks[ln] + t_shifts[ln]
            s1 = e_marks[ln]
            seg = src[s0:s1]
            masked = _mask_table_line_math_pipes(seg)
            if masked is not seg:
                if buf is None:
                    buf = []
                buf.append(src[cursor:s0])
                buf.append(masked)
                cursor = s1
        if buf is None:
            return bool(orig_table(state, startLine, endLine, silent))

        buf.append(src[cursor:])
        patched = "".join(buf)

        saved_len = len(state.tokens)
        state.src = patched
        try:
            ok = bool(orig_table(state, startLine, endLine, silent))
        finally:
            state.src = src

        if ok and not silent:
            _restore_table_pipes(state.tokens[saved_len:])
        return ok

    return _table_with_math_pipes


def _wrap_table_for_math_pipes(md: MarkdownIt) -> None:
    """Protect ``|`` inside inline math spans from splitting GFM table cells."""
    for rule in md.block.ruler.__rules__:
        if rule.name == "table":
            rule.fn = _make_table_wrapper(rule.fn)
            break


def _is_math_fence_info(info: str) -> bool:
    stripped = info.strip()
    if not stripped:
        return False
    lang = stripped.split(None, 1)[0]
    brace = lang.find("{")
    if brace != -1:
        lang = lang[:brace]
    return lang.lower() == "math"


def _make_math_enforce_core_rule(max_length: int):
    """Enforce ``math.max_length`` uniformly across block, inline, and fenced math tokens."""

    def _enforce_math_core_rule(state: StateCore) -> None:
        has_valid = False
        diags: list[tuple[int, str, str, str | None]] = state.env.setdefault(
            "block_diagnostics", []
        )
        tokens = state.tokens

        for idx, tok in enumerate(tokens):
            if tok.type == "math_display":
                tex = tok.content
                if max_length > 0 and len(tex) > max_length:
                    line_no = (tok.map[0] + 1) if tok.map is not None else 1
                    diags.append(
                        (
                            line_no,
                            MD2S014,
                            f"Math expression exceeds math.max_length ({len(tex)} > {max_length}); "
                            "rendered as literal text",
                            tex[:40],
                        )
                    )
                    raw_src = str((tok.meta or {}).get("raw") or f"$${tex}$$")
                    p_open = Token("paragraph_open", "p", 1)
                    p_open.map = tok.map
                    p_inline = Token("inline", "", 0)
                    p_inline.content = raw_src
                    p_inline.map = tok.map
                    text_child = Token("text", "", 0)
                    text_child.content = raw_src
                    p_inline.children = [text_child]
                    p_close = Token("paragraph_close", "p", -1)
                    tokens[idx : idx + 1] = [p_open, p_inline, p_close]
                else:
                    has_valid = True
                continue

            if tok.type == "fence" and _is_math_fence_info(tok.info):
                tex = tok.content.rstrip("\n")
                if max_length > 0 and len(tex) > max_length:
                    line_no = (tok.map[0] + 1) if tok.map is not None else 1
                    diags.append(
                        (
                            line_no,
                            MD2S014,
                            f"Math block exceeds math.max_length ({len(tex)} > {max_length}); "
                            "rendered as literal code block",
                            tex[:40],
                        )
                    )
                    tok.meta = dict(tok.meta or {})
                    tok.meta["math_over_limit"] = True
                else:
                    has_valid = True
                continue

            if tok.type == "inline" and tok.children:
                base_line = (tok.map[0] + 1) if tok.map is not None else 1
                new_children: list[Token] | None = None
                for c_idx, child in enumerate(tok.children):
                    if child.type not in ("math_inline", "math_display"):
                        if new_children is not None:
                            new_children.append(child)
                        continue

                    tex = child.content
                    if max_length > 0 and len(tex) > max_length:
                        meta: dict[str, Any] = child.meta or {}
                        pos = int(meta.get("pos", 0))
                        line_off = tok.content[:pos].count("\n")
                        diags.append(
                            (
                                base_line + line_off,
                                MD2S014,
                                f"Math expression exceeds math.max_length ({len(tex)} > "
                                f"{max_length}); rendered as literal text",
                                tex[:40],
                            )
                        )
                        if new_children is None:
                            new_children = list(tok.children[:c_idx])
                        lit = Token("text", "", 0)
                        lit.content = str(meta.get("raw") or tex)
                        new_children.append(lit)
                    else:
                        has_valid = True
                        if new_children is not None:
                            new_children.append(child)
                if new_children is not None:
                    tok.children = new_children

        if has_valid:
            state.env["_md2s_has_valid_math"] = True

    return _enforce_math_core_rule


def math_plugin(md: MarkdownIt, *, max_length: int = 4000) -> None:
    """Register linear-time TeX math block and inline rules on ``md``."""
    _wrap_table_for_math_pipes(md)
    md.block.ruler.before(
        "fence",
        "md2site_math_block",
        _math_block_dollar_rule,
        {"alt": ["paragraph", "reference", "blockquote", "list"]},
    )
    md.inline.ruler.before("escape", "md2site_math_paren", _math_paren_inline_rule)
    md.inline.ruler.after("backticks", "md2site_math_dollar", _math_dollar_inline_rule)
    md.core.ruler.after("inline", "md2site_math_enforce", _make_math_enforce_core_rule(max_length))


__all__ = ["math_plugin"]
