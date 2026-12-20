"""Per-line code annotations: [!code ...] markers and numbered (N) note callouts."""

from __future__ import annotations

import hashlib
import html
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.token import Token
from pygments.util import ClassNotFound

from md2site.diagnostics import MD2S025
from md2site.model import Diagnostic

MAX_MARKED_LINES = 5000
MAX_NOTES_PER_BLOCK = 99

VALID_MARKER_KINDS: dict[str, str] = {
    "highlight": "highlight",
    "++": "add",
    "--": "remove",
    "warning": "warning",
    "error": "error",
    "focus": "focus",
}

_MARKER_RE = re.compile(r"\[!code(?:\s+([^\s\]]*))?\]")
_ESCAPED_MARKER_RE = re.compile(r"\[\\!code(?=[ \t\]])")
_NOTE_REF_RE = re.compile(r"\((\d+)\)")

# Per-language comment prefixes used ONLY when Pygments has no lexer or block > max_highlight_bytes.
_SLASH_LANGS = frozenset(
    {
        "js",
        "javascript",
        "ts",
        "typescript",
        "tsx",
        "jsx",
        "c",
        "cpp",
        "c++",
        "h",
        "hpp",
        "rs",
        "rust",
        "go",
        "golang",
        "java",
        "kt",
        "kotlin",
        "swift",
        "cs",
        "csharp",
        "php",
        "scss",
        "less",
        "json",
        "jsonc",
        "json5",
        "scala",
        "dart",
        "zig",
        "proto",
    }
)
_HASH_LANGS = frozenset(
    {
        "py",
        "python",
        "sh",
        "bash",
        "zsh",
        "shell",
        "yaml",
        "yml",
        "toml",
        "rb",
        "ruby",
        "pl",
        "perl",
        "r",
        "dockerfile",
        "makefile",
        "ini",
        "conf",
        "nginx",
        "powershell",
        "ps1",
    }
)
_DASH_LANGS = frozenset({"sql", "lua", "hs", "haskell", "elm", "ada", "vhdl", "plsql", "psql"})
_SEMI_LANGS = frozenset({"lisp", "clojure", "clj", "asm", "scheme"})
_PERCENT_LANGS = frozenset({"tex", "latex", "matlab", "erlang"})
_HTML_LANGS = frozenset({"html", "xml", "svg", "md", "markdown", "vue", "svelte"})
_CSS_LANGS = frozenset({"css"})

_SKIP_LANGS = frozenset(
    {"diff", "patch", "mermaid", "math", "chart", "dataview", "dataviewjs", "tasks", "query"}
)


@dataclass
class CodeNotesMeta:
    """Processed per-line marker and numbered-note metadata attached to a fence token."""

    cleaned_code: str
    plain_text: str
    line_kinds: dict[int, str] = field(default_factory=dict)
    has_focus: bool = False
    has_notation: bool = False
    has_notes: bool = False
    eol_notes: dict[int, list[int]] = field(default_factory=dict)
    sentinel_map: dict[str, int] = field(default_factory=dict)
    unescaped_only: bool = False


def _choose_sentinel_prefix(code: str) -> str:
    prefix = "MD2SCN"
    while prefix in code:
        prefix += "X"
    return prefix


def _prefixes_for_lang(lang_lower: str) -> tuple[tuple[str, str | None], ...]:
    """Return ``(start_delim, end_delim_or_None)`` comment styles for fallback scanning."""
    if lang_lower in _SLASH_LANGS:
        return (("//", None), ("/*", "*/"))
    if lang_lower in _HASH_LANGS:
        return (("#", None),)
    if lang_lower in _DASH_LANGS:
        return (("--", None),)
    if lang_lower in _SEMI_LANGS:
        return ((";", None),)
    if lang_lower in _PERCENT_LANGS:
        return (("%", None),)
    if lang_lower in _HTML_LANGS:
        return (("<!--", "-->"),)
    if lang_lower in _CSS_LANGS:
        return (("/*", "*/"),)
    return (("//", None), ("#", None))


def _find_trailing_comment_fallback(
    line: str,
    lang_lower: str,
) -> tuple[int, int, str] | None:
    """Scan ``line`` outside quotes to find a trailing comment ``(start, end, text)``."""
    styles = _prefixes_for_lang(lang_lower)
    n = len(line)
    in_quote: str | None = None
    escaped = False
    i = 0
    while i < n:
        ch = line[i]
        if in_quote is not None:
            if escaped:
                escaped = False
            elif ch == "\\" and in_quote != "`":
                escaped = True
            elif ch == in_quote:
                in_quote = None
            i += 1
            continue
        if ch in ('"', "'", "`"):
            in_quote = ch
            i += 1
            continue
        for start_d, end_d in styles:
            if line.startswith(start_d, i):
                if end_d is None:
                    return (i, n, line[i:n])
                close_idx = line.find(end_d, i + len(start_d))
                if close_idx != -1:
                    end_pos = close_idx + len(end_d)
                    if not line[end_pos:].strip():
                        return (i, end_pos, line[i:end_pos])
                return None
        i += 1
    return None


def _is_comment_token(ttype: Any) -> bool:
    if ttype not in Token.Comment:
        return False
    return not (
        ttype in Token.Comment.Preproc
        or ttype in Token.Comment.PreprocFile
        or ttype in Token.Comment.Hashbang
    )


def _extract_comments_with_lexer(
    lines: list[str],
    lexer: Any,
    lang_lower: str,
) -> dict[int, tuple[int, int, str]]:
    """Use Pygments token stream to find trailing comment ``(start, end, text)`` per line."""
    code = "\n".join(lines)
    # Build per-line token spans.
    per_line: list[list[tuple[Any, int, int, str]]] = [[] for _ in lines]
    line_idx = 0
    col = 0
    for _, ttype, value in lexer.get_tokens_unprocessed(code + "\n"):
        parts = value.split("\n")
        for p_idx, part in enumerate(parts):
            if p_idx > 0:
                line_idx += 1
                col = 0
            if part and line_idx < len(per_line):
                end_col = col + len(part)
                per_line[line_idx].append((ttype, col, end_col, part))
                col = end_col

    result: dict[int, tuple[int, int, str]] = {}
    for idx, tok_list in enumerate(per_line):
        if not tok_list:
            continue
        # Find last non-whitespace token on this line.
        last_tok: tuple[Any, int, int, str] | None = None
        last_pos = -1
        for k in range(len(tok_list) - 1, -1, -1):
            ttype, start, end, text = tok_list[k]
            if text.strip():
                last_tok = (ttype, start, end, text)
                last_pos = k
                break
        if last_tok is None:
            continue
        ttype, start, end, text = last_tok
        if _is_comment_token(ttype):
            # Merge adjacent preceding comment tokens on the same line (e.g. `//` + ` text`).
            merged_start = start
            j = last_pos - 1
            while j >= 0 and _is_comment_token(tok_list[j][0]):
                merged_start = tok_list[j][1]
                j -= 1
            result[idx] = (merged_start, end, lines[idx][merged_start:end])
        elif lang_lower in ("json", "jsonc", "json5"):
            fb = _find_trailing_comment_fallback(lines[idx], lang_lower)
            if fb is not None:
                result[idx] = fb
    return result


def _is_empty_comment(text: str) -> bool:
    s = text.strip()
    return s in (
        "",
        "//",
        "#",
        "--",
        ";",
        "%",
        "/*",
        "/**/",
        "/* */",
        "<!--",
        "<!---->",
        "<!-- -->",
    )


def _strip_comment_body(comment_text: str, start_rel: int, end_rel: int) -> str:
    before = comment_text[:start_rel]
    after = comment_text[end_rel:]
    if before.endswith(" ") and after.startswith(" "):
        return before + after[1:]
    return (
        (before.rstrip(" ") + " " + after.lstrip(" ")).strip() if after.strip() else before.rstrip()
    )


def _analyze_fence(
    code: str,
    *,
    lang: str,
    fence_start_line_1based: int,
    file_rel: str,
    markers_enabled: bool,
    notes_enabled: bool,
    available_notes: set[int],
    max_highlight_bytes: int,
) -> tuple[CodeNotesMeta | None, list[Diagnostic]]:
    lang_lower = lang.strip().lower()
    if lang_lower in _SKIP_LANGS:
        return None, []

    has_marker_candidate = markers_enabled and ("[!code" in code or "[\\!code" in code)
    has_note_candidate = notes_enabled and bool(available_notes) and "(" in code
    if not has_marker_candidate and not has_note_candidate:
        return None, []

    has_trailing_nl = code.endswith("\n")
    raw_lines = (code[:-1] if has_trailing_nl else code).split("\n")

    within_budget = max_highlight_bytes == 0 or len(code.encode("utf-8")) <= max_highlight_bytes
    lexer = None
    if lang and within_budget:
        try:
            lexer = get_lexer_by_name(lang, stripall=False)
        except ClassNotFound:
            lexer = None

    if lexer is not None:
        comments_by_line = _extract_comments_with_lexer(raw_lines, lexer, lang_lower)
    else:
        comments_by_line = {}
        for idx, line in enumerate(raw_lines):
            fb = _find_trailing_comment_fallback(line, lang_lower)
            if fb is not None:
                comments_by_line[idx] = fb

    diags: list[Diagnostic] = []
    line_kinds: dict[int, str] = {}
    eol_notes: dict[int, list[int]] = {}
    sentinel_map: dict[str, int] = {}
    sentinel_prefix = _choose_sentinel_prefix(code)
    out_lines = list(raw_lines)
    plain_lines = list(raw_lines)

    marked_count = 0
    cap_warned = False
    has_notation = False
    has_notes = False
    unescaped_any = False

    for idx, line in enumerate(raw_lines):
        c_span = comments_by_line.get(idx)
        if c_span is None:
            continue
        c_start, c_end, c_text = c_span
        code_file_line = fence_start_line_1based + 1 + idx
        working_comment = c_text

        # 1. Escaped [!code ...] markers inside comments render literally.
        if markers_enabled and "[\\!code" in working_comment:
            new_c = _ESCAPED_MARKER_RE.sub("[!code", working_comment)
            if new_c != working_comment:
                working_comment = new_c
                unescaped_any = True

        # 2. Unescaped [!code KIND[:N]] markers (one per line).
        if markers_enabled and "[!code" in working_comment:
            # Skip any that were just unescaped from [\!code by checking original c_text.
            # Note: only unescaped occurrences in c_text are active markers.
            orig_matches = list(_MARKER_RE.finditer(c_text))
            # Filter out matches that started with [\!code in c_text (they didn't match _MARKER_RE).
            if len(orig_matches) > 1:
                diags.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S025,
                        file=file_rel,
                        line=code_file_line,
                        message="Multiple [!code] markers on one line; keeping comment literal.",
                    )
                )
            elif len(orig_matches) == 1:
                m = orig_matches[0]
                spec = (m.group(1) or "").strip()
                kind_raw, _, count_str = spec.partition(":")
                mapped_kind = VALID_MARKER_KINDS.get(kind_raw)
                range_count = 1
                valid_count = True
                if count_str:
                    if count_str.isdigit() and int(count_str) >= 1:
                        range_count = int(count_str)
                    else:
                        valid_count = False
                if mapped_kind is None or not valid_count:
                    diags.append(
                        Diagnostic(
                            level="warning",
                            code=MD2S025,
                            file=file_rel,
                            line=code_file_line,
                            message=f"Unknown or invalid code marker '[!code {spec}]'.",
                        )
                    )
                elif marked_count >= MAX_MARKED_LINES:
                    if not cap_warned:
                        cap_warned = True
                        diags.append(
                            Diagnostic(
                                level="warning",
                                code=MD2S025,
                                file=file_rel,
                                line=code_file_line,
                                message=(
                                    f"Code block exceeds {MAX_MARKED_LINES} marked lines; "
                                    "remaining markers kept literal."
                                ),
                            )
                        )
                else:
                    marked_count += 1
                    has_notation = True
                    end_idx = min(len(raw_lines), idx + range_count)
                    for target_idx in range(idx, end_idx):
                        line_kinds[target_idx] = mapped_kind
                    # Remove the marker from working_comment.
                    working_comment = _strip_comment_body(
                        working_comment,
                        m.start()
                        if working_comment == c_text
                        else working_comment.find(m.group(0)),
                        (
                            m.end()
                            if working_comment == c_text
                            else working_comment.find(m.group(0)) + len(m.group(0))
                        ),
                    )

        # 3. Numbered notes (N) inside comments when an ordered list immediately follows.
        line_eol_notes: list[int] = []
        if notes_enabled and available_notes and "(" in working_comment:
            note_matches = [
                nm for nm in _NOTE_REF_RE.finditer(working_comment) if 1 <= int(nm.group(1)) <= 99
            ]
            if note_matches:
                rebuilt_parts: list[str] = []
                plain_parts: list[str] = []
                cursor = 0
                matched_valid: list[int] = []
                for nm in note_matches:
                    num = int(nm.group(1))
                    rebuilt_parts.append(working_comment[cursor : nm.start()])
                    plain_parts.append(working_comment[cursor : nm.start()])
                    if num not in available_notes:
                        diags.append(
                            Diagnostic(
                                level="warning",
                                code=MD2S025,
                                file=file_rel,
                                line=code_file_line,
                                message=(
                                    f"Code note ({num}) has no matching item in following list."
                                ),
                            )
                        )
                        rebuilt_parts.append(nm.group(0))
                        plain_parts.append(nm.group(0))
                    else:
                        has_notation = True
                        has_notes = True
                        matched_valid.append(num)
                        token_str = f"{sentinel_prefix}_{idx}_{len(sentinel_map)}_{num}"
                        sentinel_map[token_str] = num
                        rebuilt_parts.append(token_str)
                    cursor = nm.end()
                rebuilt_parts.append(working_comment[cursor:])
                plain_parts.append(working_comment[cursor:])

                if matched_valid:
                    # Check if comment was purely markers (optionally followed by `!`).
                    test_empty = "".join(plain_parts).strip()
                    if test_empty.endswith("!"):
                        test_empty = test_empty[:-1].strip()
                    if _is_empty_comment(test_empty):
                        working_comment = ""
                        line_eol_notes.extend(matched_valid)
                        for k in list(sentinel_map):
                            if k.startswith(f"{sentinel_prefix}_{idx}_"):
                                sentinel_map.pop(k, None)
                    else:
                        working_comment = "".join(rebuilt_parts)

        if line_eol_notes:
            eol_notes[idx] = line_eol_notes

        # Apply updated comment (or remove empty comment + preceding whitespace).
        if working_comment != c_text:
            prefix_code = line[:c_start]
            suffix_code = line[c_end:]
            if _is_empty_comment(working_comment):
                out_lines[idx] = prefix_code.rstrip(" \t") + suffix_code
                plain_lines[idx] = prefix_code.rstrip(" \t") + suffix_code
            else:
                out_lines[idx] = prefix_code + working_comment + suffix_code
                # Strip sentinels from plain_text for search indexing.
                plain_c = working_comment
                for s_tok in sentinel_map:
                    plain_c = plain_c.replace(s_tok, "")
                plain_lines[idx] = prefix_code + plain_c + suffix_code

    if not has_notation and not unescaped_any:
        return None, diags

    cleaned_code = "\n".join(out_lines) + ("\n" if has_trailing_nl else "")
    plain_text = "\n".join(plain_lines) + ("\n" if has_trailing_nl else "")
    has_focus = any(k == "focus" for k in line_kinds.values())
    return (
        CodeNotesMeta(
            cleaned_code=cleaned_code,
            plain_text=plain_text,
            line_kinds=line_kinds,
            has_focus=has_focus,
            has_notation=has_notation,
            has_notes=has_notes,
            eol_notes=eol_notes,
            sentinel_map=sentinel_map,
            unescaped_only=(not has_notation and unescaped_any),
        ),
        diags,
    )


def _find_matching_list_close(tokens: Sequence[Any], ol_open_idx: int) -> int:
    depth = 0
    for j in range(ol_open_idx, len(tokens)):
        t = tokens[j].type
        if t == "ordered_list_open":
            depth += 1
        elif t == "ordered_list_close":
            depth -= 1
            if depth == 0:
                return j
    return -1


def _tag_note_list_items(
    tokens: Sequence[Any],
    ol_open_idx: int,
    ol_close_idx: int,
    *,
    id_prefix: str,
) -> set[int]:
    """Attach ``class="code-notes"`` and deterministic IDs to top-level list items."""
    ol_tok = tokens[ol_open_idx]
    existing_cls = ol_tok.attrGet("class")
    ol_tok.attrSet("class", f"{existing_cls} code-notes" if existing_cls else "code-notes")

    start_raw = ol_tok.attrGet("start")
    try:
        current_num = int(start_raw) if start_raw is not None else 1
    except ValueError:
        current_num = 1

    available: set[int] = set()
    depth = 0
    for j in range(ol_open_idx + 1, ol_close_idx):
        ttype = tokens[j].type
        if ttype in ("ordered_list_open", "bullet_list_open"):
            depth += 1
        elif ttype in ("ordered_list_close", "bullet_list_close"):
            depth -= 1
        elif ttype == "list_item_open" and depth == 0:
            available.add(current_num)
            tokens[j].attrSet("id", f"{id_prefix}-note-{current_num}")
            tokens[j].attrSet("data-note-item", str(current_num))
            current_num += 1
    return available


def transform_codenote_tokens(
    tokens: list[Any],
    *,
    file_rel: str,
    markers_enabled: bool,
    notes_enabled: bool,
    max_highlight_bytes: int,
    parse_fence_info: Any,
) -> tuple[list[Diagnostic], bool]:
    """Analyze fence tokens in-place, wrapping annotated fence+list pairs when matched."""
    from markdown_it.token import Token as MdToken

    diags: list[Diagnostic] = []
    needs_components_js = False
    block_idx = 0

    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.type != "fence":
            i += 1
            continue

        meta_info = parse_fence_info(tok.info)
        lang = meta_info.lang
        fence_line = (tok.map[0] + 1) if tok.map else 1

        # Check if an ordered list immediately follows this fence.
        ol_open_idx = (
            i + 1 if (i + 1 < len(tokens) and tokens[i + 1].type == "ordered_list_open") else -1
        )
        ol_close_idx = _find_matching_list_close(tokens, ol_open_idx) if ol_open_idx != -1 else -1

        available_notes: set[int] = set()
        if notes_enabled and ol_open_idx != -1 and ol_close_idx != -1:
            # Peek available item numbers without mutating until we know notes are used.
            start_raw = tokens[ol_open_idx].attrGet("start")
            try:
                cur_n = int(start_raw) if start_raw is not None else 1
            except ValueError:
                cur_n = 1
            depth = 0
            for j in range(ol_open_idx + 1, ol_close_idx):
                tt = tokens[j].type
                if tt in ("ordered_list_open", "bullet_list_open"):
                    depth += 1
                elif tt in ("ordered_list_close", "bullet_list_close"):
                    depth -= 1
                elif tt == "list_item_open" and depth == 0:
                    available_notes.add(cur_n)
                    cur_n += 1

        cn_meta, f_diags = _analyze_fence(
            tok.content,
            lang=lang,
            fence_start_line_1based=fence_line,
            file_rel=file_rel,
            markers_enabled=markers_enabled,
            notes_enabled=notes_enabled,
            available_notes=available_notes,
            max_highlight_bytes=max_highlight_bytes,
        )
        diags.extend(f_diags)

        if cn_meta is not None:
            tok.meta = dict(tok.meta or {})
            tok.meta["codenotes"] = cn_meta
            tok.meta["codenotes_plain_text"] = cn_meta.plain_text

            if cn_meta.has_notes and ol_open_idx != -1 and ol_close_idx != -1:
                needs_components_js = True
                block_hash = hashlib.sha256(f"{file_rel}:{block_idx}".encode()).hexdigest()[:8]
                id_prefix = f"cn-{block_hash}"
                _tag_note_list_items(tokens, ol_open_idx, ol_close_idx, id_prefix=id_prefix)
                tok.meta["codenotes_id_prefix"] = id_prefix

                open_wrap = MdToken("code_annotated_open", "div", 1)
                open_wrap.attrSet("class", "code-annotated")
                close_wrap = MdToken("code_annotated_close", "div", -1)
                tokens.insert(ol_close_idx + 1, close_wrap)
                tokens.insert(i, open_wrap)
                i = ol_close_idx + 3
                block_idx += 1
                continue

        block_idx += 1
        i += 1

    return diags, needs_components_js


def _replace_sentinels_html(line_html: str, sentinel_map: dict[str, int], id_prefix: str) -> str:
    if not sentinel_map:
        return line_html
    for tok_str, note_num in sentinel_map.items():
        if tok_str in line_html:
            ref_html = (
                f'<span class="code-note-ref" data-note="{note_num}"'
                f' data-note-target="{id_prefix}-note-{note_num}">{note_num}</span>'
            )
            line_html = line_html.replace(tok_str, ref_html)
    return line_html


def render_annotated_code_block(
    cn_meta: CodeNotesMeta,
    *,
    cb_cls: str,
    id_attr: str,
    escaped_lang: str,
    lexer: Any,
    formatter: HtmlFormatter,
    hl_intervals: tuple[tuple[int, int], ...],
    line_numbers: bool,
    line_start: int | None,
    title_html: str,
    id_prefix: str = "cn",
    clamped_line_set_fn: Any,
) -> str:
    """Render a code block with ``data-notation="true"`` and ``.code-line`` wrappers."""
    attrs = [f'class="{cb_cls}"']
    if id_attr:
        attrs.append(id_attr.strip())
    attrs.append(f'data-lang="{escaped_lang}"')
    attrs.append('data-notation="true"')
    if cn_meta.has_focus:
        attrs.append('data-has-focus="true"')
    if line_numbers:
        attrs.append('data-line-numbers="true"')
    if line_start is not None:
        attrs.append(f'data-line-start="{line_start}"')

    raw_code = cn_meta.cleaned_code
    has_trailing_nl = raw_code.endswith("\n")
    num_lines = raw_code.count("\n") + (1 if raw_code and not has_trailing_nl else 0)
    hl_set = clamped_line_set_fn(hl_intervals, num_lines)

    if lexer is not None:
        highlighted = highlight(raw_code, lexer, formatter)
        prefix = '<div class="highlight"><pre><span></span>'
        suffix = "</pre></div>\n"
        if highlighted.startswith(prefix) and highlighted.endswith(suffix):
            inner = highlighted[len(prefix) : -len(suffix)]
            inner_no_nl = inner[:-1] if inner.endswith("\n") else inner
            raw_html_lines = inner_no_nl.split("\n") if inner_no_nl or num_lines > 0 else []
            wrapped_lines: list[str] = []
            for idx, l_html in enumerate(raw_html_lines):
                l_html = _replace_sentinels_html(l_html, cn_meta.sentinel_map, id_prefix)
                eol = cn_meta.eol_notes.get(idx)
                if eol:
                    refs = "".join(
                        f'<span class="code-note-ref" data-note="{n}"'
                        f' data-note-target="{id_prefix}-note-{n}">{n}</span>'
                        for n in eol
                    )
                    l_html = f"{l_html} {refs}" if l_html else refs
                kind = cn_meta.line_kinds.get(idx)
                if kind == "highlight" or (idx + 1) in hl_set:
                    l_html = f'<span class="hll">{l_html}</span>'
                kind_attr = f' data-kind="{kind}"' if kind else ""
                wrapped_lines.append(f'<span class="code-line"{kind_attr}>{l_html}</span>')
            nl_tail = "\n" if inner.endswith("\n") else ""
            joined_lines = "\n".join(wrapped_lines)
            body_html = f"{prefix}{joined_lines}{nl_tail}{suffix}"
        else:
            body_html = highlighted
    else:
        plain_lines = (raw_code[:-1] if has_trailing_nl else raw_code).split("\n")
        wrapped_lines = []
        for idx, p_line in enumerate(plain_lines):
            l_html = html.escape(p_line, quote=False)
            l_html = _replace_sentinels_html(l_html, cn_meta.sentinel_map, id_prefix)
            eol = cn_meta.eol_notes.get(idx)
            if eol:
                refs = "".join(
                    f'<span class="code-note-ref" data-note="{n}"'
                    f' data-note-target="{id_prefix}-note-{n}">{n}</span>'
                    for n in eol
                )
                l_html = f"{l_html} {refs}" if l_html else refs
            kind = cn_meta.line_kinds.get(idx)
            if kind == "highlight" or (idx + 1) in hl_set:
                l_html = f'<span class="hll">{l_html}</span>'
            kind_attr = f' data-kind="{kind}"' if kind else ""
            wrapped_lines.append(f'<span class="code-line"{kind_attr}>{l_html}</span>')
        nl_tail = "\n" if has_trailing_nl else ""
        joined_lines = "\n".join(wrapped_lines)
        body_html = f"<pre><code>{joined_lines}{nl_tail}</code></pre>"

    return f"<div {' '.join(attrs)}>{title_html}{body_html}</div>\n"
