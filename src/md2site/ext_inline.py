"""Inline Markdown extension rules (bare-URL linkify, mark, emoji, custom IDs, TOC, fence meta)."""

from __future__ import annotations

import html
from collections.abc import Sequence
from dataclasses import dataclass

from markdown_it import MarkdownIt
from markdown_it.rules_core import StateCore
from markdown_it.rules_inline.state_inline import Delimiter, StateInline
from markdown_it.token import Token

from md2site.emoji_data import EMOJI_SHORTCODES
from md2site.model import Heading

_MAX_LINKIFY_CANDIDATE_LEN = 2000
_MAX_EMAIL_LOCAL_LEN = 256
_LINKIFY_PRECEDING = frozenset("(*_~>")
_URL_TRAILING_PUNCT = frozenset("?!.,:*_~'\"")
_EMAIL_LOCAL_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._+-")
_EMAIL_DOMAIN_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-_")


def _is_valid_host(host: str, *, require_two_dots: bool = False) -> bool:
    """Validate an ASCII/Unicode domain host without regex backtracking."""
    if not host:
        return False
    # Strip optional :port suffix if numeric
    if ":" in host and not host.startswith("["):
        host_only, _, port = host.rpartition(":")
        if port and port.isdigit():
            host = host_only
        elif not port:
            return False

    dot_count = host.count(".")
    if dot_count < (2 if require_two_dots else 1):
        return False
    if host.startswith(".") or host.endswith("."):
        return False
    parts = host.split(".")
    if any(not part or part.startswith("-") or part.endswith("-") for part in parts):
        return False
    if any("_" in part for part in parts[-2:]):
        return False
    return any(ch.isalpha() for ch in parts[-1]) or parts[-1].isdigit()


def _extract_url_host(cand: str, prefix_len: int) -> str:
    """Extract the authority/host portion from a URL candidate starting at ``prefix_len``."""
    rest = cand[prefix_len:]
    end = len(rest)
    for sep in ("/", "?", "#"):
        idx = rest.find(sep)
        if idx != -1 and idx < end:
            end = idx
    host = rest[:end]
    if "@" in host:
        host = host.rpartition("@")[2]
    return host


def _trim_trailing_url(cand: str, min_len: int) -> str:
    """Apply GFM trailing punctuation, balanced-parens, and trailing-entity rules."""
    end = len(cand)
    while end > min_len:
        ch = cand[end - 1]
        if ch in _URL_TRAILING_PUNCT:
            end -= 1
            continue
        if ch == ")":
            sub = cand[:end]
            if sub.count(")") > sub.count("("):
                end -= 1
                continue
        if ch == ";":
            amp = cand.rfind("&", max(min_len, end - 34), end - 1)
            if amp != -1 and amp + 1 < end - 1:
                body = cand[amp + 1 : end - 1]
                if all(c.isalnum() or c == "#" for c in body):
                    end = amp
                    continue
        break
    return cand[:end]


def _find_next_trigger(text: str, pos: int) -> tuple[int, str]:
    """Find earliest bare URL or email trigger in ``text`` at/after ``pos``."""
    best_idx = -1
    best_kind = ""
    for marker, kind in (
        ("https://", "https"),
        ("http://", "http"),
        ("www.", "www"),
        ("@", "at"),
    ):
        idx = text.find(marker, pos)
        if idx != -1 and (best_idx == -1 or idx < best_idx):
            best_idx = idx
            best_kind = kind
    return best_idx, best_kind


def _linkify_text_to_tokens(text: str, level: int) -> list[Token] | None:
    """Split ``text`` into text and link_open/text/link_close tokens, or None if unchanged."""
    if "://" not in text and "www." not in text and "@" not in text:
        return None

    n = len(text)
    pos = 0
    last_emit = 0
    out: list[Token] = []

    def _emit_plain(chunk: str) -> None:
        if chunk:
            tok = Token("text", "", 0)
            tok.content = chunk
            tok.level = level
            out.append(tok)

    def _emit_link(href: str, label: str) -> None:
        t_open = Token("link_open", "a", 1, markup="linkify")
        t_open.attrSet("href", href)
        t_open.level = level
        t_txt = Token("text", "", 0)
        t_txt.content = label
        t_txt.level = level + 1
        t_close = Token("link_close", "a", -1, markup="linkify")
        t_close.level = level
        out.extend((t_open, t_txt, t_close))

    while pos < n:
        idx, kind = _find_next_trigger(text, pos)
        if idx == -1:
            break

        if kind in ("https", "http", "www"):
            if idx > last_emit:
                prev = text[idx - 1]
                if not (prev.isspace() or prev in _LINKIFY_PRECEDING):
                    pos = idx + 1
                    continue

            end = idx
            while end < n and not text[end].isspace() and text[end] != "<":
                end += 1
            if end - idx > _MAX_LINKIFY_CANDIDATE_LEN:
                pos = end
                continue

            prefix_len = 8 if kind == "https" else (7 if kind == "http" else 4)
            trimmed = _trim_trailing_url(text[idx:end], prefix_len)
            if len(trimmed) <= prefix_len:
                pos = end
                continue

            host = _extract_url_host(trimmed, 0 if kind == "www" else prefix_len)
            if not _is_valid_host(host, require_two_dots=(kind == "www")):
                pos = idx + prefix_len
                continue

            _emit_plain(text[last_emit:idx])
            href = f"https://{trimmed}" if kind == "www" else trimmed
            _emit_link(href, trimmed)
            last_emit = idx + len(trimmed)
            pos = last_emit
            continue

        # kind == "at": email candidate
        local_start = idx
        floor = max(last_emit, idx - _MAX_EMAIL_LOCAL_LEN)
        while local_start > floor and text[local_start - 1] in _EMAIL_LOCAL_CHARS:
            local_start -= 1

        local = text[local_start:idx]
        if (
            not local
            or (local_start == last_emit and idx - local_start >= _MAX_EMAIL_LOCAL_LEN)
            or local.startswith(".")
            or local.endswith(".")
        ):
            pos = idx + 1
            continue

        if local_start > 0:
            prev = text[local_start - 1]
            if not (prev.isspace() or prev in _LINKIFY_PRECEDING):
                pos = idx + 1
                continue

        dom_end = idx + 1
        limit = min(n, local_start + _MAX_LINKIFY_CANDIDATE_LEN + 1)
        while dom_end < limit and text[dom_end] in _EMAIL_DOMAIN_CHARS:
            dom_end += 1

        if dom_end - local_start > _MAX_LINKIFY_CANDIDATE_LEN:
            pos = dom_end
            continue

        # Strip trailing domain punctuation like '.' or '-' or '_'
        while dom_end > idx + 1 and text[dom_end - 1] in ".-_":
            dom_end -= 1

        domain = text[idx + 1 : dom_end]
        if not domain or not _is_valid_host(domain, require_two_dots=False):
            pos = idx + 1
            continue

        # Must terminate cleanly (end, whitespace, <, or delimiter punctuation)
        if dom_end < n:
            nxt = text[dom_end]
            if not (nxt.isspace() or nxt == "<" or nxt in _URL_TRAILING_PUNCT or nxt in ")>]"):
                pos = idx + 1
                continue

        email = text[local_start:dom_end]
        _emit_plain(text[last_emit:local_start])
        _emit_link(f"mailto:{email}", email)
        last_emit = dom_end
        pos = dom_end

    if not out:
        return None

    _emit_plain(text[last_emit:])
    return out


def linkify_core_rule(state: StateCore) -> None:
    """Core rule converting bare URLs and emails in text tokens into links."""
    src = state.src
    if "://" not in src and "www." not in src and "@" not in src:
        return
    for token in state.tokens:
        if token.type != "inline" or not token.children:
            continue
        raw = token.content
        if "://" not in raw and "www." not in raw and "@" not in raw:
            continue

        changed = False
        new_children: list[Token] = []
        link_depth = 0
        for child in token.children:
            if child.type == "link_open":
                link_depth += 1
                new_children.append(child)
            elif child.type == "link_close":
                link_depth = max(0, link_depth - 1)
                new_children.append(child)
            elif child.type == "text" and link_depth == 0:
                replacement = _linkify_text_to_tokens(child.content, child.level)
                if replacement is not None:
                    new_children.extend(replacement)
                    changed = True
                else:
                    new_children.append(child)
            else:
                new_children.append(child)

        if changed:
            token.children = new_children


_EQUAL_ORD = ord("=")


def _mark_tokenize(state: StateInline, silent: bool) -> bool:
    """Tokenize ``==`` mark delimiters without consuming single ``=`` or 3+ runs."""
    if silent or state.src[state.pos] != "=":
        return False

    scanned = state.scanDelims(state.pos, True)
    length = scanned.length
    if length < 2:
        return False
    if length > 2:
        token = state.push("text", "", 0)
        token.content = "=" * length
        state.pos += length
        return True

    token = state.push("text", "", 0)
    token.content = "=="
    state.delimiters.append(
        Delimiter(
            marker=_EQUAL_ORD,
            length=0,
            token=len(state.tokens) - 1,
            end=-1,
            open=scanned.can_open,
            close=scanned.can_close,
        )
    )
    state.pos += 2
    return True


def _mark_process_delimiters(state: StateInline, delimiters: list[Delimiter]) -> None:
    for start_delim in delimiters:
        if start_delim.marker != _EQUAL_ORD or start_delim.end == -1:
            continue
        end_delim = delimiters[start_delim.end]

        open_tok = state.tokens[start_delim.token]
        open_tok.type = "mark_open"
        open_tok.tag = "mark"
        open_tok.nesting = 1
        open_tok.markup = "=="
        open_tok.content = ""

        close_tok = state.tokens[end_delim.token]
        close_tok.type = "mark_close"
        close_tok.tag = "mark"
        close_tok.nesting = -1
        close_tok.markup = "=="
        close_tok.content = ""


def _mark_post_process(state: StateInline) -> None:
    if "=" not in state.src:
        return
    if state.delimiters:
        _mark_process_delimiters(state, state.delimiters)
    for meta in state.tokens_meta:
        if meta and "delimiters" in meta:
            _mark_process_delimiters(state, meta["delimiters"])


def mark_plugin(md: MarkdownIt) -> None:
    """Enable Pandoc/MkDocs-style ``==mark==`` highlighting."""
    md.inline.ruler.after("autolink", "mark", _mark_tokenize)
    md.inline.ruler2.after("balance_pairs", "mark", _mark_post_process)


_MAX_EMOJI_NAME_LEN = 32


def _replace_emojis_in_text(text: str) -> str:
    """Replace ``:shortcode:`` occurrences in ``text`` in a single O(N) pass."""
    if ":" not in text:
        return text

    n = len(text)
    pos = 0
    last_emit = 0
    parts: list[str] | None = None

    while pos < n:
        open_idx = text.find(":", pos)
        if open_idx == -1:
            break
        close_idx = text.find(":", open_idx + 1, open_idx + 1 + _MAX_EMOJI_NAME_LEN + 1)
        if close_idx == -1:
            pos = open_idx + 1
            continue
        name = text[open_idx + 1 : close_idx]
        glyph = EMOJI_SHORTCODES.get(name) if name else None
        if glyph is None:
            pos = open_idx + 1
            continue
        if parts is None:
            parts = []
        if open_idx > last_emit:
            parts.append(text[last_emit:open_idx])
        parts.append(glyph)
        last_emit = close_idx + 1
        pos = last_emit

    if parts is None:
        return text
    if last_emit < n:
        parts.append(text[last_emit:])
    return "".join(parts)


def emoji_core_rule(state: StateCore) -> None:
    """Core rule replacing known ``:shortcode:`` tokens outside code and autolinks."""
    if ":" not in state.src:
        return
    for token in state.tokens:
        if token.type != "inline" or not token.children or ":" not in token.content:
            continue

        auto_link_depth = 0
        for child in token.children:
            if child.type == "link_open":
                if child.markup in ("linkify", "autolink"):
                    auto_link_depth += 1
            elif child.type == "link_close":
                if child.markup in ("linkify", "autolink"):
                    auto_link_depth = max(0, auto_link_depth - 1)
            elif child.type == "text" and auto_link_depth == 0:
                replaced = _replace_emojis_in_text(child.content)
                if replaced != child.content:
                    child.content = replaced


_CUSTOM_ID_PUNCT = frozenset("_-:.")


def _has_odd_trailing_backslashes(text: str, before_idx: int) -> bool:
    count = 0
    idx = before_idx - 1
    while idx >= 0 and text[idx] == "\\":
        count += 1
        idx -= 1
    return (count % 2) == 1


def extract_trailing_custom_id(raw_text: str) -> tuple[str, str | None]:
    """Parse trailing unescaped ``{#id}`` from heading text without regex backtracking."""
    stripped = raw_text.rstrip(" \t")
    if not stripped.endswith("}"):
        return raw_text, None
    if _has_odd_trailing_backslashes(stripped, len(stripped) - 1):
        return raw_text, None

    open_idx = stripped.rfind("{#")
    if open_idx == -1:
        return raw_text, None
    if _has_odd_trailing_backslashes(stripped, open_idx):
        return raw_text, None

    hid = stripped[open_idx + 2 : -1]
    if not hid or not all(ch.isalnum() or ch in _CUSTOM_ID_PUNCT for ch in hid):
        return raw_text, None

    cleaned = stripped[:open_idx].rstrip(" \t")
    return cleaned, hid


def strip_heading_custom_id(inline_token: Token) -> str | None:
    """Strip valid trailing ``{#id}`` from a heading inline token and return the id."""
    cleaned_raw, raw_hid = extract_trailing_custom_id(inline_token.content)
    if raw_hid is None:
        return None

    marker = f"{{#{raw_hid}}}"
    if inline_token.children:
        last_tok = inline_token.children[-1]
        if last_tok.type != "text":
            return None
        rstripped = last_tok.content.rstrip(" \t")
        if not rstripped.endswith(marker):
            return None
        last_tok.content = rstripped[: -len(marker)].rstrip(" \t")
        if not last_tok.content and len(inline_token.children) > 1:
            inline_token.children.pop()
            # Also strip trailing space on preceding text token if any
            if inline_token.children[-1].type == "text":
                inline_token.children[-1].content = inline_token.children[-1].content.rstrip(" \t")

    inline_token.content = cleaned_raw
    return raw_hid


def toc_marker_core_rule(state: StateCore) -> None:
    """Replace standalone ``[TOC]`` paragraphs with ``toc_inline`` block tokens."""
    src = state.src
    if "[t" not in src and "[T" not in src:
        return
    tokens = state.tokens
    n = len(tokens)
    if n < 3:
        return

    new_tokens: list[Token] | None = None
    idx = 0
    while idx < n:
        if (
            idx + 2 < n
            and tokens[idx].type == "paragraph_open"
            and tokens[idx + 1].type == "inline"
            and tokens[idx + 2].type == "paragraph_close"
        ):
            inl = tokens[idx + 1]
            stripped = inl.content.strip()
            if len(stripped) == 5 and stripped.lower() == "[toc]":
                children = inl.children or []
                if (
                    len(children) == 1
                    and children[0].type == "text"
                    and children[0].content.strip().lower() == "[toc]"
                ):
                    if new_tokens is None:
                        new_tokens = tokens[:idx]
                    toc_tok = Token("toc_inline", "nav", 0)
                    toc_tok.map = tokens[idx].map
                    new_tokens.append(toc_tok)
                    idx += 3
                    continue
        if new_tokens is not None:
            new_tokens.append(tokens[idx])
        idx += 1

    if new_tokens is not None:
        state.tokens = new_tokens


def build_inline_toc_html(headings: Sequence[Heading], toc_depth: Sequence[int]) -> str:
    """Render nested ``<nav class="toc-inline"><ul>...</ul></nav>`` for matching headings."""
    allowed = frozenset(toc_depth)
    filtered = [h for h in headings if h.level in allowed]
    if not filtered:
        return ""

    parts: list[str] = ['<nav class="toc-inline" aria-label="Table of contents">\n']
    level_stack: list[int] = []

    for heading in filtered:
        href = html.escape(heading.id, quote=True)
        label = html.escape(heading.text)
        item = f'<a href="#{href}">{label}</a>'

        if not level_stack or heading.level > level_stack[-1]:
            level_stack.append(heading.level)
            parts.append(f"<ul>\n<li>{item}")
        elif heading.level == level_stack[-1]:
            parts.append(f"</li>\n<li>{item}")
        else:
            while level_stack and level_stack[-1] > heading.level:
                level_stack.pop()
                parts.append("</li>\n</ul>")
            if level_stack and level_stack[-1] == heading.level:
                parts.append(f"</li>\n<li>{item}")
            else:
                level_stack.append(heading.level)
                parts.append(f"<ul>\n<li>{item}")

    while level_stack:
        level_stack.pop()
        parts.append("</li>\n</ul>\n")

    parts.append("</nav>\n")
    return "".join(parts)


_MAX_FENCE_INFO_CHARS = 4096
_MAX_FENCE_TOKENS = 128
_MAX_HL_SEGMENTS = 256


@dataclass(frozen=True)
class FenceMeta:
    """Parsed fenced code block metadata."""

    lang: str = ""
    title: str | None = None
    hl_intervals: tuple[tuple[int, int], ...] = ()
    line_numbers: bool = False
    line_start: int | None = None


def _tokenize_fence_info(raw: str) -> list[str]:
    """Split fence info string into tokens respecting single/double quotes."""
    tokens: list[str] = []
    n = len(raw)
    i = 0
    while i < n and len(tokens) < _MAX_FENCE_TOKENS:
        while i < n and raw[i].isspace():
            i += 1
        if i >= n:
            break
        start = i
        quote: str | None = None
        while i < n:
            ch = raw[i]
            if quote is not None:
                if ch == "\\" and i + 1 < n:
                    i += 2
                    continue
                if ch == quote:
                    quote = None
            else:
                if ch in ('"', "'"):
                    quote = ch
                elif ch.isspace():
                    break
            i += 1
        tokens.append(raw[start:i])
    return tokens


def _unquote(val: str) -> str:
    if len(val) >= 2 and val[0] in ('"', "'") and val[-1] == val[0]:
        inner = val[1:-1]
        if "\\" in inner:
            inner = inner.replace('\\"', '"').replace("\\'", "'")
        return inner
    return val


def _parse_line_intervals(spec: str) -> tuple[tuple[int, int], ...]:
    """Parse ``1,3-5`` or ``2 4-6`` into sorted non-overlapping 1-based intervals."""
    raw_items: list[tuple[int, int]] = []
    # Split on whitespace and commas with a strict segment cap
    normalized = spec.replace(",", " ")
    parts = normalized.split()
    for part in parts[:_MAX_HL_SEGMENTS]:
        if "-" in part:
            a_str, _, b_str = part.partition("-")
            if a_str.isdigit() and b_str.isdigit():
                a = max(1, int(a_str))
                b = max(1, int(b_str))
                raw_items.append((min(a, b), max(a, b)))
        elif part.isdigit():
            val = int(part)
            if val >= 1:
                raw_items.append((val, val))

    if not raw_items:
        return ()

    raw_items.sort()
    merged: list[tuple[int, int]] = [raw_items[0]]
    for start, end in raw_items[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end + 1:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return tuple(merged)


def parse_fence_info(info: str) -> FenceMeta:
    """Parse fence info string in bounded O(1) time without regex backtracking."""
    bounded = info.lstrip()[:_MAX_FENCE_INFO_CHARS].strip()
    if not bounded:
        return FenceMeta()

    tokens = _tokenize_fence_info(bounded)
    if not tokens:
        return FenceMeta()

    first = tokens[0]
    lang = first
    extra_hl: list[tuple[int, int]] = []
    brace_idx = first.find("{")
    if brace_idx != -1:
        lang = first[:brace_idx]
        suffix = first[brace_idx:]
        if suffix.startswith("{") and suffix.endswith("}"):
            extra_hl.extend(_parse_line_intervals(suffix[1:-1]))

    title: str | None = None
    line_numbers = False
    line_start: int | None = None

    for tok in tokens[1:]:
        if tok.startswith("{") and tok.endswith("}"):
            extra_hl.extend(_parse_line_intervals(tok[1:-1]))
            continue
        if tok.lower() == "showlinenumbers":
            line_numbers = True
            continue
        if tok.lower() == "linenums":
            line_numbers = True
            continue
        if "=" in tok:
            key, _, raw_val = tok.partition("=")
            key_low = key.lower()
            val = _unquote(raw_val)
            if key_low == "title":
                if val:
                    title = val
            elif key_low == "hl_lines":
                extra_hl.extend(_parse_line_intervals(val))
            elif key_low == "linenums":
                line_numbers = True
                if val.isdigit() and int(val) >= 1:
                    line_start = int(val)
            elif key_low == "showlinenumbers":
                low_val = val.lower()
                if low_val in ("true", "1", ""):
                    line_numbers = True
                elif low_val in ("false", "0"):
                    line_numbers = False
                elif val.isdigit() and int(val) >= 1:
                    line_numbers = True
                    line_start = int(val)

    # Merge any combined intervals from lang{...} + {...} + hl_lines=...
    merged_hl: tuple[tuple[int, int], ...] = ()
    if extra_hl:
        extra_hl.sort()
        merged_list: list[tuple[int, int]] = [extra_hl[0]]
        for s, e in extra_hl[1:]:
            ps, pe = merged_list[-1]
            if s <= pe + 1:
                merged_list[-1] = (ps, max(pe, e))
            else:
                merged_list.append((s, e))
        merged_hl = tuple(merged_list)

    return FenceMeta(
        lang=lang,
        title=title,
        hl_intervals=merged_hl,
        line_numbers=line_numbers,
        line_start=line_start,
    )


def clamped_line_set(intervals: Sequence[tuple[int, int]], max_lines: int) -> set[int]:
    """Expand intervals clamped strictly to ``[1, max_lines]`` (never over-allocates)."""
    if not intervals or max_lines <= 0:
        return set()
    out: set[int] = set()
    for start, end in intervals:
        lo = max(1, start)
        hi = min(max_lines, end)
        if lo <= hi:
            out.update(range(lo, hi + 1))
    return out


def is_line_highlighted(line_no: int, intervals: Sequence[tuple[int, int]]) -> bool:
    """Return True if 1-based ``line_no`` falls within any highlight interval."""
    return any(start <= line_no <= end for start, end in intervals)


__all__ = [
    "FenceMeta",
    "build_inline_toc_html",
    "clamped_line_set",
    "emoji_core_rule",
    "extract_trailing_custom_id",
    "is_line_highlighted",
    "linkify_core_rule",
    "mark_plugin",
    "parse_fence_info",
    "strip_heading_custom_id",
    "toc_marker_core_rule",
]
