"""Page and folder title derivation utilities for md2site."""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Any

ACRONYMS = frozenset(
    {
        "API",
        "CLI",
        "UI",
        "CSS",
        "HTML",
        "JSON",
        "URL",
        "AI",
        "SQL",
        "CI",
        "CD",
        "IDE",
    }
)

_NUMERIC_PREFIX_RE = re.compile(r"^\d+[_\-. ]+")
_FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_H1_RE = re.compile(r"^ {0,3}#[ \t]+(.+?)(?:[ \t]+#+[ \t]*)?$")


def humanize(name: str) -> str:
    """Humanize a file stem or folder name into a display title."""
    stripped = _NUMERIC_PREFIX_RE.sub("", name)
    spaced = stripped.replace("_", " ").replace("-", " ")
    words = spaced.split()
    if not words:
        return name

    formatted: list[str] = []
    for word in words:
        upper = word.upper()
        if upper in ACRONYMS:
            formatted.append(upper)
        else:
            formatted.append(word[:1].upper() + word[1:].lower())
    return " ".join(formatted)


def extract_h1(body: str, *, obsidian: bool = False) -> str | None:
    """Return the first ATX H1 heading text outside fenced code blocks."""
    fence_char: str | None = None
    fence_len = 0

    for raw_line in body.splitlines():
        if fence_char is not None:
            stripped = raw_line.lstrip(" ")
            if len(raw_line) - len(stripped) <= 3:
                token = stripped.rstrip(" \t")
                if len(token) >= fence_len and set(token) == {fence_char}:
                    fence_char = None
                    fence_len = 0
            continue

        fence_match = _FENCE_OPEN_RE.match(raw_line)
        if fence_match:
            marker = fence_match.group(1)
            info = fence_match.group(2)
            # Backtick info strings cannot contain backticks per CommonMark.
            if marker[0] == "~" or "`" not in info:
                fence_char = marker[0]
                fence_len = len(marker)
                continue

        h1_match = _H1_RE.match(raw_line)
        if h1_match:
            from md2site.attrs import parse_trailing_attr_list
            from md2site.ext_inline import extract_trailing_custom_id

            heading = h1_match.group(1).strip()
            if obsidian:
                from md2site.obsidian import strip_trailing_block_id_from_text

                blk_res = strip_trailing_block_id_from_text(heading)
                if blk_res is not None and blk_res[0]:
                    heading = blk_res[0]
            parsed_attr = parse_trailing_attr_list(heading, raw_check_text=heading)
            if parsed_attr is not None:
                heading = parsed_attr[0].strip()
            else:
                heading, _ = extract_trailing_custom_id(heading)
            if heading:
                return heading

    return None


def page_title(meta: dict[str, Any], body: str, filename: str, *, obsidian: bool = False) -> str:
    """Resolve a page's title via front matter -> first H1 -> humanized filename."""
    fm_title = meta.get("title")
    if fm_title is not None and not isinstance(fm_title, (list, dict)):
        text = str(fm_title).strip()
        if text:
            return text

    h1 = extract_h1(body, obsidian=obsidian)
    if h1:
        return h1

    stem = PurePosixPath(filename).stem
    return humanize(stem)
