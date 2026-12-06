"""Minimal YAML-subset front matter parser for md2site."""

from __future__ import annotations

import re
from typing import Any

_KEY_VALUE_RE = re.compile(r"^([A-Za-z0-9_-]+):(?:[ \t]+(.*)|[ \t]*)$")
_INT_RE = re.compile(r"^-?\d+$")
_FLOAT_RE = re.compile(r"^-?\d+\.\d+$")


def _parse_scalar(raw: str) -> tuple[Any, str | None]:
    """Parse a single YAML scalar token (quoted string, bool, number, or string)."""
    val = raw.strip()
    if not val:
        return "", None

    if val[0] in ('"', "'"):
        quote_char = val[0]
        if len(val) < 2 or val[-1] != quote_char:
            return None, f"Unterminated quoted string: {raw}"
        inner = val[1:-1]
        if quote_char == '"':
            try:
                unescaped = _unescape_double_quoted(inner)
            except ValueError as exc:
                return None, str(exc)
            return unescaped, None
        return inner.replace("''", "'"), None

    if val.startswith(("{", "&", "*", "!", "|", ">")):
        return None, f"Unsupported YAML construct: {val}"

    lower = val.lower()
    if lower == "true":
        return True, None
    if lower == "false":
        return False, None
    if lower in ("null", "~"):
        return None, None

    if _INT_RE.match(val):
        return int(val), None
    if _FLOAT_RE.match(val):
        return float(val), None

    if '"' in val or "'" in val:
        return None, f"Unexpected quote in unquoted scalar: {val}"

    return val, None


def _unescape_double_quoted(text: str) -> str:
    """Process basic YAML double-quoted escape sequences."""
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        if i + 1 >= n:
            raise ValueError("Trailing backslash in double-quoted string")
        nxt = text[i + 1]
        escapes = {
            '"': '"',
            "\\": "\\",
            "n": "\n",
            "t": "\t",
            "r": "\r",
            "/": "/",
        }
        if nxt not in escapes:
            raise ValueError(f"Unsupported escape sequence '\\{nxt}' in quoted string")
        out.append(escapes[nxt])
        i += 2
    return "".join(out)


def _parse_inline_list(raw: str) -> tuple[list[Any] | None, str | None]:
    """Parse a YAML inline list such as ``[a, "b, c", 1]``."""
    stripped = raw.strip()
    if not stripped.startswith("[") or not stripped.endswith("]"):
        return None, f"Malformed inline list: {raw}"
    inner = stripped[1:-1].strip()
    if not inner:
        return [], None

    items: list[str] = []
    buf: list[str] = []
    quote_char: str | None = None
    escaped = False

    for ch in inner:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if quote_char == '"' and ch == "\\":
            buf.append(ch)
            escaped = True
            continue
        if quote_char is not None:
            buf.append(ch)
            if ch == quote_char:
                quote_char = None
            continue
        if ch in ('"', "'"):
            quote_char = ch
            buf.append(ch)
            continue
        if ch in ("[", "{"):
            return None, f"Nested collections are not supported in inline list: {raw}"
        if ch == ",":
            items.append("".join(buf).strip())
            buf.clear()
            continue
        buf.append(ch)

    if quote_char is not None:
        return None, f"Unterminated quote in inline list: {raw}"

    last = "".join(buf).strip()
    if not last:
        return None, f"Trailing comma in inline list: {raw}"
    items.append(last)

    parsed: list[Any] = []
    for item in items:
        if not item:
            return None, f"Empty item in inline list: {raw}"
        val, err = _parse_scalar(item)
        if err is not None:
            return None, err
        parsed.append(val)
    return parsed, None


_DEFAULT_MAX_FRONT_MATTER_BYTES = 262_144


def _normalize_newlines(text: str) -> str:
    if "\r" not in text:
        return text
    return text.replace("\r\n", "\n").replace("\r", "\n")


def split_front_matter(
    text: str,
    *,
    max_bytes: int = _DEFAULT_MAX_FRONT_MATTER_BYTES,
) -> tuple[dict[str, Any], str, int, str | None]:
    """Split optional YAML-subset front matter from a Markdown document.

    Returns ``(meta, body, body_line_offset, error)``. Tolerates UTF-8 BOM and
    CRLF line endings. Scans line-by-line up to ``max_bytes`` (0 disables cap);
    if front matter starts with ``---`` and does not close within ``max_bytes``,
    aborts scanning and emits an error without scanning the rest of the file.
    """
    pos = 1 if text.startswith("\ufeff") else 0
    n = len(text)
    if pos >= n:
        return {}, "", 0, None

    # Inspect first line only before deciding to scan front matter.
    nl = text.find("\n", pos)
    cr = text.find("\r", pos, nl if nl != -1 else n)
    if cr != -1:
        first_end = cr
        eol_end = cr + 2 if (cr + 1 < n and text[cr + 1] == "\n") else cr + 1
    elif nl != -1:
        first_end = nl
        eol_end = nl + 1
    else:
        first_end = n
        eol_end = n

    if text[pos:first_end].rstrip(" \t") != "---":
        return {}, _normalize_newlines(text[pos:]), 0, None

    if first_end == n or eol_end >= n:
        return (
            {},
            _normalize_newlines(text[pos:]),
            0,
            ("Unterminated front matter block (missing closing '---')"),
        )

    fm_lines: list[tuple[int, str]] = []
    first_seg = text[pos:eol_end]
    fm_bytes = len(first_seg) if first_seg.isascii() else len(first_seg.encode("utf-8"))
    if max_bytes > 0 and fm_bytes > max_bytes:
        return (
            {},
            "",
            0,
            f"Unterminated front matter block (exceeded {max_bytes} bytes without closing '---')",
        )

    cur = eol_end
    line_idx = 1
    close_idx: int | None = None
    body_start = n

    while cur < n:
        limit = min(n, cur + max(1, max_bytes - fm_bytes) + 2) if max_bytes > 0 else n
        nl = text.find("\n", cur, limit)
        cr = text.find("\r", cur, nl if nl != -1 else limit)
        if cr != -1:
            line_end = cr
            next_cur = cr + 2 if (cr + 1 < n and text[cr + 1] == "\n") else cr + 1
        elif nl != -1:
            line_end = nl
            next_cur = nl + 1
        elif limit < n:
            return (
                {},
                "",
                0,
                f"Unterminated front matter block (exceeded {max_bytes} bytes "
                "without closing '---')",
            )
        else:
            line_end = n
            next_cur = n

        raw_line = text[cur:line_end]
        if raw_line.rstrip(" \t") in ("---", "..."):
            close_idx = line_idx
            body_start = next_cur
            break

        seg = text[cur:next_cur]
        fm_bytes += len(seg) if seg.isascii() else len(seg.encode("utf-8"))
        if max_bytes > 0 and fm_bytes > max_bytes:
            return (
                {},
                "",
                0,
                f"Unterminated front matter block (exceeded {max_bytes} bytes "
                "without closing '---')",
            )

        fm_lines.append((line_idx, raw_line))
        line_idx += 1
        cur = next_cur

    if close_idx is None:
        return (
            {},
            _normalize_newlines(text[pos:]),
            0,
            ("Unterminated front matter block (missing closing '---')"),
        )

    body = _normalize_newlines(text[body_start:])
    body_line_offset = close_idx + 1

    meta: dict[str, Any] = {}
    current_list_key: str | None = None

    for line_idx, raw_line in fm_lines:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        if stripped.startswith("- ") or stripped == "-":
            if current_list_key is None:
                return (
                    {},
                    body,
                    body_line_offset,
                    f"Unexpected list item at front matter line {line_idx + 1}",
                )
            item_raw = stripped[1:].strip()
            if not item_raw:
                return (
                    {},
                    body,
                    body_line_offset,
                    f"Empty list item at front matter line {line_idx + 1}",
                )
            item_val, err = _parse_scalar(item_raw)
            if err is not None:
                return {}, body, body_line_offset, f"Front matter line {line_idx + 1}: {err}"
            existing = meta[current_list_key]
            if existing is None:
                meta[current_list_key] = [item_val]
            elif isinstance(existing, list):
                existing.append(item_val)
            else:
                return (
                    {},
                    body,
                    body_line_offset,
                    f"Invalid list item under non-list key '{current_list_key}' "
                    f"at line {line_idx + 1}",
                )
            continue

        if raw_line[0] in (" ", "\t"):
            return (
                {},
                body,
                body_line_offset,
                f"Unsupported indented syntax at front matter line {line_idx + 1}",
            )

        match = _KEY_VALUE_RE.match(raw_line)
        if not match:
            return (
                {},
                body,
                body_line_offset,
                f"Invalid front matter syntax at line {line_idx + 1}: {raw_line}",
            )

        key, val_raw = match.group(1), match.group(2)
        if val_raw is None or not val_raw.strip():
            meta[key] = None
            current_list_key = key
            continue

        current_list_key = None
        val_stripped = val_raw.strip()
        if val_stripped.startswith("["):
            parsed_list, err = _parse_inline_list(val_stripped)
            if err is not None:
                return {}, body, body_line_offset, f"Front matter line {line_idx + 1}: {err}"
            meta[key] = parsed_list
        else:
            parsed_val, err = _parse_scalar(val_stripped)
            if err is not None:
                return {}, body, body_line_offset, f"Front matter line {line_idx + 1}: {err}"
            meta[key] = parsed_val

    return meta, body, body_line_offset, None
