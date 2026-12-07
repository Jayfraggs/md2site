"""Bounded YAML-subset, TOML, and optional PyYAML front matter parser."""

from __future__ import annotations

import datetime
import tomllib
from dataclasses import dataclass
from typing import Any

DEFAULT_MAX_FRONT_MATTER_BYTES = 262_144
_MAX_YAML_DEPTH = 64

_BOOL_TRUE = frozenset({"true", "True", "TRUE"})
_BOOL_FALSE = frozenset({"false", "False", "FALSE"})
_NULL_VALUES = frozenset({"null", "Null", "NULL", "~"})

_SIMPLE_ESCAPES: dict[str, str] = {
    "0": "\x00",
    "a": "\x07",
    "b": "\x08",
    "t": "\t",
    "n": "\n",
    "v": "\x0b",
    "f": "\x0c",
    "r": "\r",
    "e": "\x1b",
    " ": " ",
    '"': '"',
    "/": "/",
    "\\": "\\",
    "N": "\x85",
    "_": "\xa0",
    "L": "\u2028",
    "P": "\u2029",
}


class FrontMatterParseError(Exception):
    """Internal error carrying exact 1-based file line number."""

    def __init__(self, line: int, message: str) -> None:
        self.line = line
        self.message = message
        super().__init__(f"line {line}: {message}")


@dataclass
class _Line:
    lineno: int
    raw: str
    indent: int
    content: str
    has_tab_indent: bool


def _is_int_literal(s: str) -> bool:
    if not s:
        return False
    i = 1 if s[0] in ("+", "-") else 0
    if i >= len(s):
        return False
    return s[i:].isdigit() and s[i:].isascii()


def _is_float_literal(s: str) -> bool:
    if not s:
        return False
    i = 1 if s[0] in ("+", "-") else 0
    rest = s[i:]
    if not rest:
        return False
    exp_parts = rest.split("e") if "e" in rest else rest.split("E")
    if len(exp_parts) > 2:
        return False
    mantissa = exp_parts[0]
    if len(exp_parts) == 2:
        exp = exp_parts[1]
        ei = 1 if exp and exp[0] in ("+", "-") else 0
        if ei >= len(exp) or not exp[ei:].isdigit() or not exp[ei:].isascii():
            return False
    if "." in mantissa:
        dot_parts = mantissa.split(".")
        if len(dot_parts) != 2:
            return False
        left, right = dot_parts
        if not left and not right:
            return False
        if left and not (left.isdigit() and left.isascii()):
            return False
        return not (right and not (right.isdigit() and right.isascii()))
    # Exponent form without decimal point (e.g. 1e5)
    return len(exp_parts) == 2 and mantissa.isdigit() and mantissa.isascii()


def _parse_scalar(raw: str) -> Any:
    """Convert an unquoted YAML scalar string into its typed Python value."""
    val = raw.strip()
    if not val or val in _NULL_VALUES:
        return None
    if val in _BOOL_TRUE:
        return True
    if val in _BOOL_FALSE:
        return False
    if _is_int_literal(val):
        try:
            return int(val)
        except ValueError:
            return val
    if _is_float_literal(val):
        try:
            return float(val)
        except ValueError:
            return val
    return val


def _strip_yaml_comment_safe(text: str) -> str:
    """Strip an unquoted ``# ...`` comment, preserving ``''`` inside single quotes."""
    in_single = False
    in_double = False
    escaped = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if in_double:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            i += 1
            continue
        if in_single:
            if ch == "'":
                if i + 1 < n and text[i + 1] == "'":
                    i += 2
                    continue
                in_single = False
            i += 1
            continue
        if ch == '"':
            in_double = True
        elif ch == "'":
            in_single = True
        elif ch == "#" and (i == 0 or text[i - 1] in (" ", "\t")):
            return text[:i]
        i += 1
    return text


def _check_unsupported_token(text: str, line: int) -> None:
    """Reject YAML anchors, aliases, tags, and complex keys."""
    s = text.lstrip(" ")
    if not s:
        return
    if s.startswith("&"):
        raise FrontMatterParseError(line, "Unsupported YAML anchor '&'")
    if s.startswith("*"):
        raise FrontMatterParseError(line, "Unsupported YAML alias '*'")
    if s.startswith("!"):
        raise FrontMatterParseError(line, "Unsupported YAML tag '!'")
    if s == "?" or s.startswith("? "):
        raise FrontMatterParseError(line, "Unsupported YAML explicit key '?'")


def _find_key_colon(text: str) -> int:
    """Return the index of the mapping key/value ``:`` separator, or -1."""
    in_single = False
    in_double = False
    escaped = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if in_double:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            i += 1
            continue
        if in_single:
            if ch == "'":
                if i + 1 < n and text[i + 1] == "'":
                    i += 2
                    continue
                in_single = False
            i += 1
            continue
        if ch == '"':
            in_double = True
        elif ch == "'":
            in_single = True
        elif ch == "#" and (i == 0 or text[i - 1] in (" ", "\t")):
            return -1
        elif ch == ":" and (i + 1 == n or text[i + 1] in (" ", "\t")):
            return i
        i += 1
    return -1


def _unescape_double_content(raw_body: str, line: int) -> str:
    """Decode YAML double-quoted escapes (excluding surrounding quotes)."""
    out: list[str] = []
    i = 0
    n = len(raw_body)
    while i < n:
        ch = raw_body[i]
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        i += 1
        if i >= n:
            raise FrontMatterParseError(line, "Trailing backslash in double-quoted string")
        esc = raw_body[i]
        i += 1
        if esc in _SIMPLE_ESCAPES:
            out.append(_SIMPLE_ESCAPES[esc])
        elif esc == "\n":
            while i < n and raw_body[i] in (" ", "\t"):
                i += 1
        elif esc in ("x", "u", "U"):
            width = {"x": 2, "u": 4, "U": 8}[esc]
            hex_part = raw_body[i : i + width]
            if len(hex_part) != width:
                raise FrontMatterParseError(line, f"Incomplete \\{esc} escape sequence")
            try:
                code = int(hex_part, 16)
            except ValueError as exc:
                raise FrontMatterParseError(
                    line, f"Invalid hex escape '\\{esc}{hex_part}'"
                ) from exc
            if code > 0x10FFFF or (0xD800 <= code <= 0xDFFF):
                raise FrontMatterParseError(line, f"Invalid Unicode scalar '\\{esc}{hex_part}'")
            out.append(chr(code))
            i += width
        else:
            raise FrontMatterParseError(line, f"Unknown escape sequence '\\{esc}'")
    return "".join(out)


def _fold_multiline_lines(lines_raw: list[str]) -> str:
    """Fold YAML plain or quoted continuation lines (blank lines -> \\n, else space)."""
    if len(lines_raw) == 1:
        return lines_raw[0]
    out: list[str] = []
    first = lines_raw[0].rstrip(" \t")
    out.append(first)
    i = 1
    n = len(lines_raw)
    while i < n:
        line_str = lines_raw[i].strip(" \t")
        if not line_str:
            blank_count = 0
            while i < n and not lines_raw[i].strip(" \t"):
                blank_count += 1
                i += 1
            out.append("\n" * blank_count)
            if i < n:
                seg = lines_raw[i].strip(" \t") if i < n - 1 else lines_raw[i].lstrip(" \t")
                out.append(seg)
                i += 1
        else:
            seg = lines_raw[i].strip(" \t") if i < n - 1 else lines_raw[i].lstrip(" \t")
            if out and not out[-1].endswith("\n"):
                out.append(" ")
            out.append(seg)
            i += 1
    return "".join(out)


def _parse_block_quoted(
    lines: list[_Line],
    start_idx: int,
    first_fragment: str,
    start_line: int,
) -> tuple[str, int]:
    """Parse a single-line or multi-line single/double-quoted YAML scalar."""
    quote_char = first_fragment[0]
    segments: list[str] = []
    cur = first_fragment[1:]
    idx = start_idx

    while True:
        # Check for closing quote on current segment
        if quote_char == '"':
            i = 0
            escaped = False
            n = len(cur)
            found_at = -1
            while i < n:
                ch = cur[i]
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    found_at = i
                    break
                i += 1
            if found_at != -1:
                after = _strip_yaml_comment_safe(cur[found_at + 1 :]).strip()
                if after:
                    raise FrontMatterParseError(
                        lines[idx].lineno, f"Unexpected trailing text after quote: {after!r}"
                    )
                segments.append(cur[:found_at])
                break
            # Continuation across newline
            if cur.endswith("\\") and (len(cur) - len(cur.rstrip("\\"))) % 2 == 1:
                # Line-continuation backslash: join directly without inserting a space
                idx += 1
                if idx >= len(lines):
                    raise FrontMatterParseError(start_line, "Unterminated double-quoted string")
                if lines[idx].has_tab_indent:
                    raise FrontMatterParseError(
                        lines[idx].lineno, "Tabs are not allowed in YAML indentation"
                    )
                cur = cur[:-1] + lines[idx].raw.lstrip(" \t")
                continue
        else:
            i = 0
            n = len(cur)
            found_at = -1
            while i < n:
                if cur[i] == "'":
                    if i + 1 < n and cur[i + 1] == "'":
                        i += 2
                        continue
                    found_at = i
                    break
                i += 1
            if found_at != -1:
                after = _strip_yaml_comment_safe(cur[found_at + 1 :]).strip()
                if after:
                    raise FrontMatterParseError(
                        lines[idx].lineno, f"Unexpected trailing text after quote: {after!r}"
                    )
                segments.append(cur[:found_at])
                break

        segments.append(cur)
        idx += 1
        if idx >= len(lines):
            kind = "double-quoted" if quote_char == '"' else "single-quoted"
            raise FrontMatterParseError(start_line, f"Unterminated {kind} string")
        if lines[idx].has_tab_indent:
            raise FrontMatterParseError(
                lines[idx].lineno, "Tabs are not allowed in YAML indentation"
            )
        cur = lines[idx].raw

    raw_text = segments[0] if len(segments) == 1 else _fold_quoted_segments(segments, quote_char)

    if quote_char == '"':
        return _unescape_double_content(raw_text, start_line), idx + 1
    return raw_text.replace("''", "'"), idx + 1


def _fold_quoted_segments(segments: list[str], quote_char: str) -> str:
    """Join multi-line quoted scalar segments according to YAML line folding."""
    if len(segments) == 1:
        return segments[0]
    out: list[str] = [segments[0].rstrip(" \t")]
    i = 1
    n = len(segments)
    while i < n:
        seg = segments[i]
        is_last = i == n - 1
        stripped = seg.strip(" \t") if not is_last else seg.lstrip(" \t")
        if not seg.strip(" \t") and not is_last:
            blank_count = 0
            while i < n - 1 and not segments[i].strip(" \t"):
                blank_count += 1
                i += 1
            out.append("\n" * blank_count)
        else:
            if out and not out[-1].endswith("\n"):
                out.append(" ")
            if quote_char == '"' and seg.endswith("\\") and not is_last:
                # Already stripped in caller when trailing \, so here normal fold
                out.append(stripped)
            else:
                out.append(stripped)
            i += 1
    return "".join(out)


def _parse_block_scalar_header(header: str, line: int) -> tuple[str, str, int | None]:
    """Parse ``|`` / ``>`` block scalar indicator, chomping flag, and indent."""
    style = header[0]
    rest = _strip_yaml_comment_safe(header[1:]).strip()
    chomp = ""
    explicit_indent: int | None = None
    for ch in rest:
        if ch in ("-", "+") and not chomp:
            chomp = ch
        elif "1" <= ch <= "9" and explicit_indent is None:
            explicit_indent = int(ch)
        else:
            raise FrontMatterParseError(line, f"Invalid block scalar header {header!r}")
    return style, chomp, explicit_indent


def _parse_block_scalar(
    lines: list[_Line],
    start_idx: int,
    header: str,
    header_line: int,
    parent_indent: int,
) -> tuple[str, int]:
    """Parse YAML literal (``|``) or folded (``>``) block scalar."""
    style, chomp, explicit_indent = _parse_block_scalar_header(header, header_line)
    min_indent = parent_indent + 1
    n = len(lines)

    # First pass to determine content indent if not explicit
    content_indent: int | None = (parent_indent + explicit_indent) if explicit_indent else None
    max_blank_indent = 0
    probe = start_idx
    while probe < n:
        ln = lines[probe]
        if ln.has_tab_indent:
            raise FrontMatterParseError(ln.lineno, "Tabs are not allowed in YAML indentation")
        if not ln.raw.strip(" "):
            max_blank_indent = max(max_blank_indent, len(ln.raw))
            probe += 1
            continue
        if ln.indent < min_indent:
            # Empty block scalar
            return ("", start_idx)
        if content_indent is None:
            content_indent = ln.indent
        elif ln.indent < content_indent:
            # Explicit indent specified, first non-blank line is less indented -> empty
            return ("", start_idx)
        if max_blank_indent > content_indent:
            raise FrontMatterParseError(
                ln.lineno, "Leading blank line in block scalar exceeds block indentation"
            )
        break

    if content_indent is None:
        return ("", n)

    raw_lines: list[str] = []
    idx = start_idx
    while idx < n:
        ln = lines[idx]
        if not ln.raw.strip(" "):
            if len(ln.raw) > content_indent:
                raw_lines.append(ln.raw[content_indent:])
            else:
                raw_lines.append("")
            idx += 1
            continue
        if ln.has_tab_indent:
            raise FrontMatterParseError(ln.lineno, "Tabs are not allowed in YAML indentation")
        if ln.indent < content_indent:
            break
        raw_lines.append(ln.raw[content_indent:])
        idx += 1

    # Separate trailing empty/whitespace lines (note: whitespace inside >indent already kept)
    trail_count = 0
    while trail_count < len(raw_lines) and raw_lines[-1 - trail_count] == "":
        trail_count += 1
    core_len = len(raw_lines) - trail_count
    core = raw_lines[:core_len]

    if core_len == 0:
        if chomp == "+" and trail_count > 0:
            return ("\n" * trail_count, idx)
        return ("", idx)

    if style == "|":
        body = "\n".join(core)
    else:
        # Folded block scalar '>' (YAML 1.2 exact folding between blank & indented lines)
        chunks: list[str] = []
        i = 0
        # Leading blank lines before first content line stay literal newlines
        while i < core_len and core[i] == "":
            chunks.append("\n")
            i += 1
        prev_indented: bool | None = None
        while i < core_len:
            blank_run = 0
            while i < core_len and core[i] == "":
                blank_run += 1
                i += 1
            if i >= core_len:
                break
            line_text = core[i]
            cur_indented = line_text.startswith((" ", "\t"))
            if prev_indented is not None:
                if not prev_indented and not cur_indented:
                    chunks.append(" " if blank_run == 0 else "\n" * blank_run)
                else:
                    chunks.append("\n" * (1 + blank_run))
            chunks.append(line_text)
            prev_indented = cur_indented
            i += 1
        body = "".join(chunks)

    if chomp == "-":
        return (body, idx)
    if chomp == "+":
        return (body + "\n" * (1 + trail_count), idx)
    return (body + "\n", idx)


def _skip_non_content(lines: list[_Line], idx: int) -> int:
    """Advance ``idx`` past blank or comment-only lines."""
    n = len(lines)
    while idx < n:
        ln = lines[idx]
        if ln.has_tab_indent:
            raise FrontMatterParseError(ln.lineno, "Tabs are not allowed in YAML indentation")
        if not ln.content or ln.content.startswith("#"):
            idx += 1
            continue
        break
    return idx


def _parse_flow_collection(
    lines: list[_Line],
    start_idx: int,
    first_fragment: str,
    start_line: int,
    dup_warnings: list[tuple[int, str]],
) -> tuple[Any, int]:
    """Parse a single-line or multi-line YAML flow list ``[...]`` or map ``{...}``."""
    # Build a bounded linear character stream with line-number mapping
    buf_chars: list[str] = [first_fragment]
    seg_ends: list[tuple[int, int]] = [(len(first_fragment), lines[start_idx].lineno)]
    total_len = len(first_fragment)

    # Walk line-by-line until balanced bracket depth reaches 0
    idx = start_idx
    depth = 0
    in_single = False
    in_double = False
    escaped = False

    def _scan_bracket_delta(s: str) -> tuple[int, bool]:
        nonlocal depth, in_single, in_double, escaped
        i = 0
        m = len(s)
        while i < m:
            ch = s[i]
            if in_double:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_double = False
                i += 1
                continue
            if in_single:
                if ch == "'":
                    if i + 1 < m and s[i + 1] == "'":
                        i += 2
                        continue
                    in_single = False
                i += 1
                continue
            if ch == '"':
                in_double = True
            elif ch == "'":
                in_single = True
            elif ch == "#" and (i == 0 or s[i - 1] in (" ", "\t", "\n")):
                return i, False
            elif ch in ("[", "{"):
                depth += 1
            elif ch in ("]", "}"):
                depth -= 1
                if depth == 0:
                    return i + 1, True
            i += 1
        return m, False

    used_len, closed = _scan_bracket_delta(first_fragment)
    if closed:
        trailing = _strip_yaml_comment_safe(first_fragment[used_len:]).strip()
        if trailing:
            raise FrontMatterParseError(
                lines[idx].lineno, f"Unexpected text after flow collection: {trailing!r}"
            )
        stream = first_fragment[:used_len]
        next_idx = idx + 1
    else:
        while not closed:
            idx += 1
            if idx >= len(lines):
                raise FrontMatterParseError(start_line, "Unclosed YAML flow collection")
            ln = lines[idx]
            if ln.has_tab_indent:
                raise FrontMatterParseError(ln.lineno, "Tabs are not allowed in YAML indentation")
            part = "\n" + ln.raw
            used_p, closed = _scan_bracket_delta(part)
            if closed:
                buf_chars.append(part[:used_p])
                total_len += used_p
                seg_ends.append((total_len, ln.lineno))
                trailing = _strip_yaml_comment_safe(part[used_p:]).strip()
                if trailing:
                    raise FrontMatterParseError(
                        ln.lineno, f"Unexpected text after flow collection: {trailing!r}"
                    )
            else:
                buf_chars.append(part)
                total_len += len(part)
                seg_ends.append((total_len, ln.lineno))
        stream = "".join(buf_chars)
        next_idx = idx + 1

    def _lineno_at(pos: int) -> int:
        for end_off, lno in seg_ends:
            if pos < end_off:
                return lno
        return seg_ends[-1][1]

    pos = 0
    slen = len(stream)

    def _skip_ws_comments() -> None:
        nonlocal pos
        while pos < slen:
            ch = stream[pos]
            if ch in (" ", "\t", "\n"):
                pos += 1
                continue
            if ch == "#" and (pos == 0 or stream[pos - 1] in (" ", "\t", "\n")):
                while pos < slen and stream[pos] != "\n":
                    pos += 1
                continue
            break

    def _parse_flow_quoted() -> str:
        nonlocal pos
        q_pos = pos
        q_line = _lineno_at(q_pos)
        quote = stream[pos]
        pos += 1
        raw_chars: list[str] = []
        if quote == '"':
            while pos < slen:
                ch = stream[pos]
                if ch == "\\":
                    if pos + 1 < slen and stream[pos + 1] == "\n":
                        pos += 2
                        while pos < slen and stream[pos] in (" ", "\t"):
                            pos += 1
                        continue
                    raw_chars.append(ch)
                    pos += 1
                    if pos < slen:
                        raw_chars.append(stream[pos])
                        pos += 1
                    continue
                if ch == '"':
                    pos += 1
                    return _unescape_double_content("".join(raw_chars), q_line)
                raw_chars.append(ch)
                pos += 1
            raise FrontMatterParseError(q_line, "Unterminated double-quoted string in flow")
        while pos < slen:
            ch = stream[pos]
            if ch == "'":
                if pos + 1 < slen and stream[pos + 1] == "'":
                    raw_chars.append("'")
                    pos += 2
                    continue
                pos += 1
                return "".join(raw_chars)
            raw_chars.append(ch)
            pos += 1
        raise FrontMatterParseError(q_line, "Unterminated single-quoted string in flow")

    def _parse_flow_plain(stop_chars: str) -> str:
        nonlocal pos
        start_p = pos
        while pos < slen:
            ch = stream[pos]
            if ch in stop_chars:
                break
            if ch == "#" and (pos == 0 or stream[pos - 1] in (" ", "\t", "\n")):
                break
            if (
                ch == ":"
                and ":" in stop_chars
                and (pos + 1 == slen or stream[pos + 1] in (" ", "\t", "\n", ",", "}", "]"))
            ):
                break
            pos += 1
        raw = stream[start_p:pos]
        lines_part = raw.splitlines()
        cleaned = " ".join(part.strip(" \t") for part in lines_part if part.strip(" \t"))
        return cleaned

    def _parse_flow_value(in_map: bool, depth: int) -> Any:
        _skip_ws_comments()
        if pos >= slen:
            raise FrontMatterParseError(_lineno_at(pos), "Unexpected end of flow collection")
        cur_line = _lineno_at(pos)
        ch = stream[pos]
        if ch == "[":
            return _parse_flow_list(depth + 1)
        if ch == "{":
            return _parse_flow_map(depth + 1)
        if ch in ('"', "'"):
            return _parse_flow_quoted()
        if ch in ("&", "*", "!"):
            raise FrontMatterParseError(cur_line, f"Unsupported YAML construct '{ch}' in flow")
        if ch == "?" and (pos + 1 == slen or stream[pos + 1] in (" ", "\t", "\n")):
            raise FrontMatterParseError(cur_line, "Unsupported YAML explicit key '?' in flow")
        stops = ",}" if in_map else ",]"
        plain = _parse_flow_plain(stops)
        _check_unsupported_token(plain, cur_line)
        return _parse_scalar(plain)

    def _parse_flow_list(depth: int = 1) -> list[Any]:
        nonlocal pos
        open_line = _lineno_at(pos)
        if depth > _MAX_YAML_DEPTH:
            raise FrontMatterParseError(
                open_line, f"YAML nesting depth exceeds limit ({_MAX_YAML_DEPTH})"
            )
        pos += 1  # consume '['
        items: list[Any] = []
        _skip_ws_comments()
        if pos < slen and stream[pos] == "]":
            pos += 1
            return items
        while pos < slen:
            _skip_ws_comments()
            if pos >= slen:
                break
            if stream[pos] == "]":
                pos += 1
                return items
            if stream[pos] == ",":
                raise FrontMatterParseError(_lineno_at(pos), "Unexpected ',' in flow sequence")
            items.append(_parse_flow_value(in_map=False, depth=depth))
            _skip_ws_comments()
            if pos >= slen:
                break
            if stream[pos] == ",":
                pos += 1
                _skip_ws_comments()
                if pos < slen and stream[pos] == "]":
                    pos += 1
                    return items
                continue
            if stream[pos] == "]":
                pos += 1
                return items
            raise FrontMatterParseError(
                _lineno_at(pos), f"Expected ',' or ']' in flow sequence, got {stream[pos]!r}"
            )
        raise FrontMatterParseError(open_line, "Unclosed '[' in flow sequence")

    def _parse_flow_map(depth: int = 1) -> dict[str, Any]:
        nonlocal pos
        open_line = _lineno_at(pos)
        if depth > _MAX_YAML_DEPTH:
            raise FrontMatterParseError(
                open_line, f"YAML nesting depth exceeds limit ({_MAX_YAML_DEPTH})"
            )
        pos += 1  # consume '{'
        mapping: dict[str, Any] = {}
        _skip_ws_comments()
        if pos < slen and stream[pos] == "}":
            pos += 1
            return mapping
        while pos < slen:
            _skip_ws_comments()
            if pos >= slen:
                break
            if stream[pos] == "}":
                pos += 1
                return mapping
            key_line = _lineno_at(pos)
            ch = stream[pos]
            if ch in ('"', "'"):
                key_str = _parse_flow_quoted()
            elif ch in ("&", "*", "!"):
                raise FrontMatterParseError(key_line, f"Unsupported YAML construct '{ch}' in flow")
            elif ch == "?" and (pos + 1 == slen or stream[pos + 1] in (" ", "\t", "\n")):
                raise FrontMatterParseError(key_line, "Unsupported YAML explicit key '?' in flow")
            elif ch in (",", "{", "[", "]", "}"):
                raise FrontMatterParseError(key_line, f"Invalid key character {ch!r} in flow map")
            else:
                key_str = _parse_flow_plain(":,}")
                _check_unsupported_token(key_str, key_line)
                if not key_str:
                    raise FrontMatterParseError(key_line, "Empty key in flow map")
            if key_str == "<<":
                raise FrontMatterParseError(key_line, "Unsupported YAML merge key '<<'")
            _skip_ws_comments()
            if pos < slen and stream[pos] == ":":
                pos += 1
                _skip_ws_comments()
                if pos < slen and stream[pos] in (",", "}"):
                    val: Any = None
                else:
                    val = _parse_flow_value(in_map=True, depth=depth)
            else:
                val = None
            if key_str in mapping:
                dup_warnings.append((key_line, key_str))
            mapping[key_str] = val
            _skip_ws_comments()
            if pos >= slen:
                break
            if stream[pos] == ",":
                pos += 1
                _skip_ws_comments()
                if pos < slen and stream[pos] == "}":
                    pos += 1
                    return mapping
                continue
            if stream[pos] == "}":
                pos += 1
                return mapping
            raise FrontMatterParseError(
                _lineno_at(pos), f"Expected ',' or '}}' in flow map, got {stream[pos]!r}"
            )
        raise FrontMatterParseError(open_line, "Unclosed '{' in flow map")

    result = _parse_flow_list(1) if stream[0] == "[" else _parse_flow_map(1)
    return result, next_idx


def _parse_multiline_plain(
    lines: list[_Line],
    start_idx: int,
    first_fragment: str,
    min_cont_indent: int,
) -> tuple[str, int]:
    """Parse a possibly multi-line unquoted YAML plain scalar."""
    parts = [first_fragment]
    idx = start_idx + 1
    n = len(lines)
    pending_blanks = 0
    while idx < n:
        ln = lines[idx]
        if ln.has_tab_indent:
            raise FrontMatterParseError(ln.lineno, "Tabs are not allowed in YAML indentation")
        if not ln.content:
            pending_blanks += 1
            idx += 1
            continue
        if ln.content.startswith("#"):
            break
        if ln.indent < min_cont_indent:
            break
        # A continuation line cannot introduce a mapping key or sequence dash
        no_comment = _strip_yaml_comment_safe(ln.content).strip()
        if no_comment == "-" or no_comment.startswith("- ") or _find_key_colon(no_comment) != -1:
            raise FrontMatterParseError(
                ln.lineno, "Invalid mapping or sequence syntax inside plain scalar"
            )
        for _ in range(pending_blanks):
            parts.append("")
        pending_blanks = 0
        parts.append(no_comment)
        idx += 1
    if len(parts) == 1:
        return parts[0], start_idx + 1
    return _fold_multiline_lines(parts), idx


def _parse_key_and_rest(raw_text: str, line: int) -> tuple[str, str]:
    """Split ``key: rest`` into normalized string key and unstripped value fragment."""
    colon_pos = _find_key_colon(raw_text)
    if colon_pos == -1:
        raise FrontMatterParseError(line, f"Expected 'key: value' mapping entry, got {raw_text!r}")
    key_raw = raw_text[:colon_pos].strip()
    if not key_raw:
        raise FrontMatterParseError(line, "Empty mapping key")
    if key_raw.startswith('"') and key_raw.endswith('"') and len(key_raw) >= 2:
        key = _unescape_double_content(key_raw[1:-1], line)
    elif key_raw.startswith("'") and key_raw.endswith("'") and len(key_raw) >= 2:
        key = key_raw[1:-1].replace("''", "'")
    else:
        _check_unsupported_token(key_raw, line)
        key = key_raw
    if key == "<<":
        raise FrontMatterParseError(line, "Unsupported YAML merge key '<<'")
    rest = raw_text[colon_pos + 1 :]
    if rest.startswith((" ", "\t")):
        rest = rest.lstrip(" ")
    return key, rest


def _parse_value_after_key(
    lines: list[_Line],
    key_idx: int,
    rest_raw: str,
    key_indent: int,
    parent_indent: int,
    dup_warnings: list[tuple[int, str]],
    depth: int = 0,
) -> tuple[Any, int]:
    """Parse the YAML value belonging to a mapping key at ``key_idx``."""
    cur_line = lines[key_idx].lineno
    if depth > _MAX_YAML_DEPTH:
        raise FrontMatterParseError(
            cur_line, f"YAML nesting depth exceeds limit ({_MAX_YAML_DEPTH})"
        )
    trimmed = _strip_yaml_comment_safe(rest_raw).strip(" ")
    if trimmed:
        _check_unsupported_token(trimmed, cur_line)
        if trimmed[0] in ("|", ">"):
            return _parse_block_scalar(lines, key_idx + 1, trimmed, cur_line, parent_indent)
        if trimmed[0] in ("[", "{"):
            # Pass raw fragment without stripping comment-in-quotes prematurely
            raw_clean = rest_raw.lstrip(" ")
            return _parse_flow_collection(lines, key_idx, raw_clean, cur_line, dup_warnings)
        if trimmed[0] in ('"', "'"):
            raw_clean = rest_raw.lstrip(" ")
            return _parse_block_quoted(lines, key_idx, raw_clean, cur_line)
        plain_str, next_idx = _parse_multiline_plain(lines, key_idx, trimmed, key_indent + 1)
        if next_idx > key_idx + 1:
            return plain_str, next_idx
        return _parse_scalar(plain_str), next_idx

    # Value starts on a subsequent line
    next_idx = _skip_non_content(lines, key_idx + 1)
    if next_idx >= len(lines):
        return None, next_idx
    nxt = lines[next_idx]
    if nxt.indent < key_indent:
        return None, next_idx
    if nxt.indent == key_indent:
        if nxt.content == "-" or nxt.content.startswith("- "):
            return _parse_block_sequence(lines, next_idx, nxt.indent, dup_warnings, depth + 1)
        return None, next_idx

    # nxt.indent > key_indent
    nxt_clean = _strip_yaml_comment_safe(nxt.content).strip(" ")
    _check_unsupported_token(nxt_clean, nxt.lineno)
    if nxt_clean == "-" or nxt_clean.startswith("- "):
        return _parse_block_sequence(lines, next_idx, nxt.indent, dup_warnings, depth + 1)
    if nxt_clean.startswith(("[", "{")):
        return _parse_flow_collection(lines, next_idx, nxt.content, nxt.lineno, dup_warnings)
    if nxt_clean.startswith(('"', "'")):
        return _parse_block_quoted(lines, next_idx, nxt.content, nxt.lineno)
    if _find_key_colon(nxt.content) != -1:
        return _parse_block_map(lines, next_idx, nxt.indent, dup_warnings, depth + 1)
    # Indented multi-line plain scalar
    plain_str, end_idx = _parse_multiline_plain(lines, next_idx, nxt_clean, nxt.indent)
    if end_idx > next_idx + 1:
        return plain_str, end_idx
    return _parse_scalar(plain_str), end_idx


def _parse_block_sequence(
    lines: list[_Line],
    start_idx: int,
    expected_indent: int,
    dup_warnings: list[tuple[int, str]],
    depth: int = 0,
) -> tuple[list[Any], int]:
    """Parse a YAML block sequence (``- ...``) at ``expected_indent``."""
    if depth > _MAX_YAML_DEPTH and start_idx < len(lines):
        raise FrontMatterParseError(
            lines[start_idx].lineno, f"YAML nesting depth exceeds limit ({_MAX_YAML_DEPTH})"
        )
    items: list[Any] = []
    idx = start_idx
    n = len(lines)
    while idx < n:
        idx = _skip_non_content(lines, idx)
        if idx >= n:
            break
        ln = lines[idx]
        if ln.indent < expected_indent:
            break
        if ln.indent > expected_indent:
            raise FrontMatterParseError(ln.lineno, "Unexpected indentation inside block sequence")
        if not (ln.content == "-" or ln.content.startswith("- ") or ln.content.startswith("-\t")):
            break
        if ln.content.startswith("-\t"):
            raise FrontMatterParseError(ln.lineno, "Tabs are not allowed in YAML indentation")

        raw_after_dash = ln.content[1:]
        spaces_after = len(raw_after_dash) - len(raw_after_dash.lstrip(" "))
        rest_raw = raw_after_dash.lstrip(" ")
        trimmed = _strip_yaml_comment_safe(rest_raw).strip(" ")

        if not trimmed:
            # Empty item or nested block on following line
            next_idx = _skip_non_content(lines, idx + 1)
            if next_idx >= n or lines[next_idx].indent <= expected_indent:
                items.append(None)
                idx = next_idx
                continue
            nxt = lines[next_idx]
            nxt_clean = _strip_yaml_comment_safe(nxt.content).strip(" ")
            _check_unsupported_token(nxt_clean, nxt.lineno)
            if nxt_clean == "-" or nxt_clean.startswith("- "):
                val, idx = _parse_block_sequence(
                    lines, next_idx, nxt.indent, dup_warnings, depth + 1
                )
            elif nxt_clean.startswith(("[", "{")):
                val, idx = _parse_flow_collection(
                    lines, next_idx, nxt.content, nxt.lineno, dup_warnings
                )
            elif nxt_clean.startswith(('"', "'")):
                val, idx = _parse_block_quoted(lines, next_idx, nxt.content, nxt.lineno)
            elif _find_key_colon(nxt.content) != -1:
                val, idx = _parse_block_map(lines, next_idx, nxt.indent, dup_warnings, depth + 1)
            else:
                plain_s, idx = _parse_multiline_plain(lines, next_idx, nxt_clean, nxt.indent)
                val = plain_s if idx > next_idx + 1 else _parse_scalar(plain_s)
            items.append(val)
            continue

        _check_unsupported_token(trimmed, ln.lineno)
        if trimmed[0] in ("|", ">"):
            val, idx = _parse_block_scalar(lines, idx + 1, trimmed, ln.lineno, expected_indent)
            items.append(val)
            continue
        if trimmed[0] in ("[", "{"):
            val, idx = _parse_flow_collection(lines, idx, rest_raw, ln.lineno, dup_warnings)
            items.append(val)
            continue
        if trimmed[0] in ('"', "'"):
            val, idx = _parse_block_quoted(lines, idx, rest_raw, ln.lineno)
            items.append(val)
            continue
        if _find_key_colon(rest_raw) != -1:
            # Inline mapping inside sequence item (`- name: Alice\n  role: Admin`)
            item_indent = expected_indent + 1 + spaces_after
            key, key_rest = _parse_key_and_rest(rest_raw, ln.lineno)
            val, next_idx = _parse_value_after_key(
                lines, idx, key_rest, item_indent, expected_indent, dup_warnings, depth + 1
            )
            item_map: dict[str, Any] = {key: val}
            rest_map, idx = _parse_block_map(lines, next_idx, item_indent, dup_warnings, depth + 1)
            for k, v in rest_map.items():
                if k in item_map:
                    dup_warnings.append((ln.lineno, k))
                item_map[k] = v
            items.append(item_map)
            continue

        seq_line_idx = idx
        plain_s, idx = _parse_multiline_plain(lines, seq_line_idx, trimmed, expected_indent + 1)
        if idx > seq_line_idx + 1:
            items.append(plain_s)
        else:
            items.append(_parse_scalar(plain_s))
    return items, idx


def _parse_block_map(
    lines: list[_Line],
    start_idx: int,
    expected_indent: int,
    dup_warnings: list[tuple[int, str]],
    depth: int = 0,
) -> tuple[dict[str, Any], int]:
    """Parse a YAML block mapping at ``expected_indent``."""
    if depth > _MAX_YAML_DEPTH and start_idx < len(lines):
        raise FrontMatterParseError(
            lines[start_idx].lineno, f"YAML nesting depth exceeds limit ({_MAX_YAML_DEPTH})"
        )
    mapping: dict[str, Any] = {}
    idx = start_idx
    n = len(lines)
    while idx < n:
        idx = _skip_non_content(lines, idx)
        if idx >= n:
            break
        ln = lines[idx]
        if ln.indent < expected_indent:
            break
        if ln.indent > expected_indent:
            raise FrontMatterParseError(ln.lineno, "Unexpected indentation in YAML mapping")
        if ln.content == "-" or ln.content.startswith("- "):
            raise FrontMatterParseError(
                ln.lineno, "Unexpected sequence item '-' inside YAML mapping"
            )

        key, rest = _parse_key_and_rest(ln.content, ln.lineno)
        val, idx = _parse_value_after_key(
            lines, idx, rest, expected_indent, expected_indent, dup_warnings, depth + 1
        )
        if key in mapping:
            dup_warnings.append((ln.lineno, key))
        mapping[key] = val
    return mapping, idx


def _parse_yaml_subset(raw_yaml: str, *, line_offset: int = 2) -> tuple[dict[str, Any], str | None]:
    """Parse the supported YAML subset with exact line diagnostics.

    Returns ``(meta, diagnostic_message_or_None)``. On duplicate keys, returns
    parsed ``meta`` (last-wins) alongside the duplicate-key diagnostic string.
    """
    raw_lines = raw_yaml.splitlines()
    lines: list[_Line] = []
    for i, raw in enumerate(raw_lines):
        # Preserve raw without \r; detect leading tabs as indentation error
        stripped_spaces = raw.lstrip(" ")
        has_tab_indent = stripped_spaces.startswith("\t")
        indent = len(raw) - len(stripped_spaces)
        lines.append(
            _Line(
                lineno=line_offset + i,
                raw=raw,
                indent=indent,
                content=stripped_spaces,
                has_tab_indent=has_tab_indent,
            )
        )

    dup_warnings: list[tuple[int, str]] = []
    try:
        idx = _skip_non_content(lines, 0)
        if idx >= len(lines):
            return {}, None
        first = lines[idx]
        if first.indent != 0:
            raise FrontMatterParseError(
                first.lineno, "Top-level YAML front matter keys must not be indented"
            )
        if first.content == "-" or first.content.startswith("- "):
            raise FrontMatterParseError(
                first.lineno, "Top-level YAML front matter must be a mapping"
            )
        if first.content.startswith("{"):
            parsed, next_idx = _parse_flow_collection(
                lines, idx, first.content, first.lineno, dup_warnings
            )
            rem = _skip_non_content(lines, next_idx)
            if rem < len(lines):
                raise FrontMatterParseError(
                    lines[rem].lineno, "Unexpected trailing content after flow mapping"
                )
            if not isinstance(parsed, dict):
                raise FrontMatterParseError(
                    first.lineno, "Top-level YAML front matter must be a mapping"
                )
            meta = parsed
        else:
            meta, _ = _parse_block_map(lines, idx, 0, dup_warnings)
    except FrontMatterParseError as exc:
        return {}, str(exc)

    if dup_warnings:
        dup_line, dup_key = dup_warnings[0]
        return meta, f"line {dup_line}: Duplicate YAML key {dup_key!r}"
    return meta, None


def _normalize_value(val: Any) -> Any:
    """Normalize TOML / PyYAML dates and keys recursively into JSON-safe types."""
    if isinstance(val, dict):
        return {str(k): _normalize_value(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_normalize_value(item) for item in val]
    if isinstance(val, (datetime.datetime, datetime.date, datetime.time)):
        return val.isoformat()
    return val


def _parse_with_pyyaml(raw_yaml: str) -> tuple[dict[str, Any], str | None, bool]:
    """Try parsing with PyYAML if importable. Returns ``(meta, err, available)``."""
    try:
        import yaml
    except ImportError:
        return {}, None, False

    try:
        loaded = yaml.safe_load(raw_yaml)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        if mark is not None and isinstance(getattr(mark, "line", None), int):
            line_no = int(mark.line) + 2
            return {}, f"line {line_no}: YAML parse error: {exc}", True
        return {}, f"YAML parse error: {exc}", True

    if loaded is None:
        return {}, None, True
    if not isinstance(loaded, dict):
        return {}, "line 2: Top-level YAML front matter must be a mapping", True
    normalized = _normalize_value(loaded)
    assert isinstance(normalized, dict)
    return normalized, None, True


def _parse_toml_front_matter(raw_toml: str) -> tuple[dict[str, Any], str | None]:
    """Parse ``+++ ... +++`` TOML front matter using stdlib ``tomllib``."""
    try:
        loaded = tomllib.loads(raw_toml)
    except tomllib.TOMLDecodeError as exc:
        msg = str(exc)
        lineno = getattr(exc, "lineno", None)
        if not isinstance(lineno, int):
            marker = "(at line "
            idx = msg.find(marker)
            if idx != -1:
                rest = msg[idx + len(marker) :]
                digits = []
                for ch in rest:
                    if ch.isdigit():
                        digits.append(ch)
                    else:
                        break
                if digits:
                    lineno = int("".join(digits))
        if isinstance(lineno, int) and lineno >= 1:
            return {}, f"line {lineno + 1}: Invalid TOML front matter: {msg}"
        return {}, f"Invalid TOML front matter: {msg}"
    normalized = _normalize_value(loaded)
    assert isinstance(normalized, dict)
    return normalized, None


def extract_error_line(err: str | None) -> int | None:
    """Extract the 1-based file line number from a front matter error message if present."""
    if not err or not err.startswith("line "):
        return None
    rest = err[5:]
    colon = rest.find(":")
    if colon <= 0:
        return None
    num_str = rest[:colon].strip()
    return int(num_str) if num_str.isdigit() else None


def split_front_matter(
    text: str,
    *,
    max_bytes: int = DEFAULT_MAX_FRONT_MATTER_BYTES,
    parser: str = "builtin",
) -> tuple[dict[str, Any], str, int, str | None]:
    """Extract and parse leading YAML (``---``) or TOML (``+++``) front matter.

    Returns ``(meta, body, body_line_offset, error_message)``.
    """
    if not text:
        return {}, text, 0, None

    start = 1 if text.startswith("\ufeff") else 0
    if start >= len(text):
        return {}, text, 0, None

    # Fast O(len(first_line)) check: skip scanning whole document if line 1 isn't --- or +++
    first_nl = text.find("\n", start)
    first_cr = text.find("\r", start, len(text) if first_nl == -1 else first_nl)
    if first_cr != -1:
        first_eol = first_cr
        step = 2 if (first_cr + 1 < len(text) and text[first_cr + 1] == "\n") else 1
    else:
        first_eol = first_nl
        step = 1

    first_line = (text[start:] if first_eol == -1 else text[start:first_eol]).rstrip(" \t")
    if first_line == "---":
        kind = "yaml"
        close_marker = "---"
    elif first_line == "+++":
        kind = "toml"
        close_marker = "+++"
    else:
        return {}, text, 0, None

    if first_eol == -1:
        return (
            {},
            text,
            0,
            f"line 1: {kind.upper()} front matter is missing closing '{close_marker}' delimiter",
        )

    pos = first_eol + step
    n = len(text)
    fm_start = pos
    line_num = 1
    close_line_start: int | None = None
    body_start = n
    byte_count = 0

    while pos < n:
        nl = text.find("\n", pos)
        cr = text.find("\r", pos, n if nl == -1 else nl)
        if cr != -1:
            eol = cr
            eol_step = 2 if (cr + 1 < n and text[cr + 1] == "\n") else 1
        else:
            eol = nl
            eol_step = 1

        line_end = n if eol == -1 else eol
        next_pos = n if eol == -1 else eol + eol_step
        line_clean = text[pos:line_end].rstrip(" \t")
        if line_clean == close_marker or (kind == "yaml" and line_clean == "..."):
            close_line_start = pos
            body_start = next_pos
            break

        byte_count += len(text[pos:next_pos].encode("utf-8"))
        if max_bytes > 0 and byte_count > max_bytes:
            return (
                {},
                "",
                0,
                f"line 1: Front matter exceeds max_front_matter_bytes ({max_bytes})",
            )
        line_num += 1
        pos = next_pos

    if close_line_start is None:
        return (
            {},
            text,
            0,
            f"line 1: {kind.upper()} front matter is missing closing '{close_marker}' delimiter",
        )

    raw_fm = text[fm_start:close_line_start]
    if "\r" in raw_fm:
        raw_fm = raw_fm.replace("\r\n", "\n").replace("\r", "\n")
    body = text[body_start:]
    if "\r" in body:
        body = body.replace("\r\n", "\n").replace("\r", "\n")
    body_offset = line_num + 1

    if kind == "toml":
        meta, err = _parse_toml_front_matter(raw_fm)
        return meta, body, body_offset, err

    if parser == "auto":
        meta, err, available = _parse_with_pyyaml(raw_fm)
        if available:
            return meta, body, body_offset, err

    meta, err = _parse_yaml_subset(raw_fm, line_offset=2)
    return meta, body, body_offset, err
