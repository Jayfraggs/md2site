"""Bounded allowlist HTML sanitizer for untrusted Markdown-authored raw HTML."""

from __future__ import annotations

import base64
import hashlib
import html
from collections import Counter
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import unquote

from markdown_it.token import Token

from md2site.config import Config
from md2site.diagnostics_catalog import MD2S021
from md2site.model import Diagnostic
from md2site.svgsafe import (
    MAX_SVG_BYTES,
    SvgSanitizeResult,
    _has_nonempty_title,
    _serialize_svg_node,
    _SvgCapExceeded,
    _SvgTreeParser,
    sanitize_svg_fragment,
)

DEFAULT_MAX_HTML_BYTES = 1_000_000
DEFAULT_MAX_HTML_DEPTH = 256

ALLOWED_TAGS: frozenset[str] = frozenset(
    {
        "a",
        "abbr",
        "b",
        "bdi",
        "bdo",
        "blockquote",
        "br",
        "caption",
        "cite",
        "code",
        "col",
        "colgroup",
        "dd",
        "del",
        "details",
        "dfn",
        "div",
        "dl",
        "dt",
        "em",
        "figcaption",
        "figure",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "hr",
        "i",
        "img",
        "ins",
        "kbd",
        "li",
        "mark",
        "ol",
        "p",
        "pre",
        "q",
        "rp",
        "rt",
        "ruby",
        "s",
        "samp",
        "small",
        "span",
        "strong",
        "sub",
        "summary",
        "sup",
        "table",
        "tbody",
        "td",
        "tfoot",
        "th",
        "thead",
        "time",
        "tr",
        "u",
        "ul",
        "var",
        "wbr",
    }
)

VOID_TAGS: frozenset[str] = frozenset({"br", "col", "hr", "img", "wbr"})
DROP_CONTENT_TAGS: frozenset[str] = frozenset({"script", "style"})

GLOBAL_ATTRS: frozenset[str] = frozenset({"id", "class", "title", "lang", "dir"})
TAG_ATTRS: dict[str, frozenset[str]] = {
    "a": frozenset({"href", "rel", "target"}),
    "img": frozenset({"src", "alt", "width", "height", "loading"}),
    "td": frozenset({"colspan", "rowspan", "scope"}),
    "th": frozenset({"colspan", "rowspan", "scope"}),
    "time": frozenset({"datetime"}),
    "details": frozenset({"open"}),
}

_ALLOWED_A_SCHEMES: frozenset[str] = frozenset({"http", "https", "mailto", "tel"})
_ALLOWED_DATA_IMG_MIMES: frozenset[str] = frozenset(
    {
        "data:image/png",
        "data:image/jpeg",
        "data:image/gif",
        "data:image/webp",
    }
)


def effective_html_policy(config: Config) -> str:
    """Resolve effective HTML handling policy from ``config.html_policy`` and ``allow_html``."""
    policy = str(getattr(config, "html_policy", "allow")).lower()
    if policy in ("sanitize", "escape"):
        return policy
    if not config.allow_html:
        return "escape"
    return "allow"


class _CapExceeded(Exception):
    """Raised internally when raw HTML exceeds byte or nesting caps."""


@dataclass
class SanitizeStats:
    """Counts of constructs dropped or neutralized during sanitization."""

    dropped_tags: int = 0
    dropped_attrs: int = 0
    decorative_svgs: int = 0
    capped: bool = False


def _strip_controls_for_scheme(raw: str) -> str:
    return "".join(ch for ch in raw if ord(ch) > 0x20 and ord(ch) != 0x7F)


def _extract_scheme(cleaned: str) -> str | None:
    for idx, ch in enumerate(cleaned):
        if ch == ":":
            if idx == 0:
                return ""
            return cleaned[:idx].lower()
        if ch in ("/", "?", "#"):
            return None
    return None


def _is_safe_url(tag: str, attr_name: str, raw_val: str) -> tuple[bool, str]:
    """Validate ``a[href]`` and ``img[src]`` against strict URL allowlists."""
    stripped = "".join(ch for ch in raw_val if ord(ch) >= 0x20 and ord(ch) != 0x7F).strip()
    compact = _strip_controls_for_scheme(raw_val)
    if not compact:
        return True, ""

    # Block protocol-relative //host/... URLs and backslash-obfuscated variants.
    if compact.startswith(("//", "\\\\", "/\\", "\\/")):
        return False, ""

    # Also decode percent-encoded scheme prefixes in case a browser normalizes them.
    decoded_compact = _strip_controls_for_scheme(unquote(compact))
    for candidate in (compact, decoded_compact):
        if candidate.startswith(("//", "\\\\", "/\\", "\\/")):
            return False, ""
        scheme = _extract_scheme(candidate)
        if scheme is not None:
            if tag == "a" and attr_name == "href":
                if scheme not in _ALLOWED_A_SCHEMES:
                    return False, ""
            elif tag == "img" and attr_name == "src":
                if scheme == "https":
                    continue
                if scheme == "data":
                    low = candidate.lower()
                    matched_mime = next(
                        (
                            mime
                            for mime in _ALLOWED_DATA_IMG_MIMES
                            if low.startswith(mime)
                            and len(low) > len(mime)
                            and low[len(mime)] in (";", ",")
                        ),
                        None,
                    )
                    if matched_mime is None:
                        return False, ""
                else:
                    return False, ""
            else:
                return False, ""

    return True, stripped


def _format_safe_attrs(
    tag: str,
    attrs: list[tuple[str, str | None]],
    stats: SanitizeStats,
) -> list[str]:
    allowed_tag_attrs = TAG_ATTRS.get(tag, frozenset())
    kept: dict[str, str | None] = {}

    for raw_name, raw_val in attrs:
        name = raw_name.strip().lower()
        if not name:
            stats.dropped_attrs += 1
            continue
        if ":" in name or name.startswith("on") or name in ("style", "srcdoc", "formaction"):
            stats.dropped_attrs += 1
            continue
        if name not in GLOBAL_ATTRS and name not in allowed_tag_attrs:
            stats.dropped_attrs += 1
            continue
        # First attribute wins per HTML5 parsing semantics
        if name in kept:
            continue

        val = raw_val if raw_val is not None else ""
        if (tag == "a" and name == "href") or (tag == "img" and name == "src"):
            ok, safe_url = _is_safe_url(tag, name, val)
            if not ok:
                stats.dropped_attrs += 1
                continue
            kept[name] = safe_url
        elif name in ("colspan", "rowspan"):
            digits = val.strip()
            if not digits.isdigit() or int(digits) <= 0 or int(digits) > 1000:
                stats.dropped_attrs += 1
                continue
            kept[name] = digits
        elif name == "open":
            kept[name] = None
        else:
            kept[name] = val

    if tag == "a" and str(kept.get("target") or "").strip().lower() == "_blank":
        existing_rel = str(kept.get("rel") or "").split()
        tokens = [t for t in existing_rel if t.lower() not in ("noopener", "noreferrer")]
        tokens.extend(["noopener", "noreferrer"])
        kept["rel"] = " ".join(tokens)

    out_parts: list[str] = []
    for attr_name in sorted(kept):
        attr_val = kept[attr_name]
        if attr_name == "open":
            out_parts.append("open")
        else:
            out_parts.append(f'{attr_name}="{html.escape(str(attr_val or ""), quote=True)}"')
    return out_parts


class _SanitizingHTMLParser(HTMLParser):
    """Linear allowlist parser using stdlib ``html.parser`` with depth tracking."""

    def __init__(
        self,
        *,
        open_stack: list[str],
        max_depth: int,
        stats: SanitizeStats,
        suppress_comment_drops: bool = False,
    ) -> None:
        super().__init__(convert_charrefs=True)
        self.open_stack = open_stack
        self.max_depth = max_depth
        self.stats = stats
        self.suppress_comment_drops = suppress_comment_drops
        self.drop_content_stack: list[str] = []
        self.out: list[str] = []
        self._svg_parser: _SvgTreeParser | None = None
        self._svg_res: SvgSanitizeResult | None = None
        self._svg_depth: int = 0

    def _finalize_svg(self) -> None:
        if self._svg_parser is not None and self._svg_res is not None:
            root = self._svg_parser.root
            if root is not None:
                has_name = (
                    _has_nonempty_title(root)
                    or bool(root.attrs.get("aria-label", "").strip())
                    or bool(root.attrs.get("aria-labelledby", "").strip())
                )
                if not has_name:
                    root.attrs["aria-hidden"] = "true"
                    root.attrs["focusable"] = "false"
                    self._svg_res.decorative_svgs += 1
                elif "role" not in root.attrs:
                    root.attrs["role"] = "img"
                self.out.append(_serialize_svg_node(root))
            self.stats.dropped_tags += self._svg_res.dropped_tags
            self.stats.dropped_attrs += self._svg_res.dropped_attrs
            self.stats.decorative_svgs += self._svg_res.decorative_svgs
        self._svg_parser = None
        self._svg_res = None
        self._svg_depth = 0

    def _emit_start(self, tag: str, attrs: list[tuple[str, str | None]], self_close: bool) -> None:
        tag_l = tag.strip().lower()
        if self._svg_parser is not None:
            try:
                self._svg_parser._handle_open(tag, attrs, self_close=self_close)
                if tag_l == "svg" and not self_close:
                    self._svg_depth += 1
            except _SvgCapExceeded:
                self.stats.capped = True
                self.stats.dropped_tags += 1
                self._svg_parser = None
                self._svg_res = None
                self._svg_depth = 0
            return

        if tag_l == "svg" and not self.drop_content_stack:
            self._svg_res = SvgSanitizeResult(html="")
            self._svg_parser = _SvgTreeParser(self._svg_res)
            try:
                self._svg_parser._handle_open(tag, attrs, self_close=self_close)
                if self_close:
                    self._finalize_svg()
                else:
                    self._svg_depth = 1
            except _SvgCapExceeded:
                self.stats.capped = True
                self.stats.dropped_tags += 1
                self._svg_parser = None
                self._svg_res = None
                self._svg_depth = 0
            return

        if tag_l in DROP_CONTENT_TAGS:
            self.stats.dropped_tags += 1
            if not self_close:
                self.drop_content_stack.append(tag_l)
            return

        if self.drop_content_stack:
            return

        if tag_l not in ALLOWED_TAGS:
            self.stats.dropped_tags += 1
            return

        if not self_close and tag_l not in VOID_TAGS:
            if len(self.open_stack) >= self.max_depth:
                raise _CapExceeded("HTML nesting depth cap exceeded")
            self.open_stack.append(tag_l)

        formatted_attrs = _format_safe_attrs(tag_l, attrs, self.stats)
        if formatted_attrs:
            self.out.append(f"<{tag_l} {' '.join(formatted_attrs)}>")
        else:
            self.out.append(f"<{tag_l}>")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._emit_start(tag, attrs, self_close=False)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._emit_start(tag, attrs, self_close=True)

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.strip().lower()
        if self._svg_parser is not None:
            self._svg_parser.handle_endtag(tag)
            if tag_l == "svg" and not self._svg_parser.drop_stack:
                self._svg_depth -= 1
                if self._svg_depth <= 0:
                    self._finalize_svg()
            return

        if tag_l in DROP_CONTENT_TAGS:
            for idx in range(len(self.drop_content_stack) - 1, -1, -1):
                if self.drop_content_stack[idx] == tag_l:
                    del self.drop_content_stack[idx:]
                    return
            # Stray </script> or </style> without opener in this fragment
            self.stats.dropped_tags += 1
            return

        if self.drop_content_stack:
            return

        if tag_l not in ALLOWED_TAGS:
            return

        if tag_l in VOID_TAGS:
            self.stats.dropped_tags += 1
            return

        # Pop matching tag (closing any intermediate open allowed tags cleanly)
        for idx in range(len(self.open_stack) - 1, -1, -1):
            if self.open_stack[idx] == tag_l:
                while len(self.open_stack) > idx:
                    closed = self.open_stack.pop()
                    self.out.append(f"</{closed}>")
                return

        # Stray unmatched closing tag for an allowed element
        self.stats.dropped_tags += 1

    def handle_data(self, data: str) -> None:
        if self._svg_parser is not None:
            self._svg_parser.handle_data(data)
            return
        if self.drop_content_stack:
            return
        self.out.append(html.escape(data, quote=False))

    def handle_comment(self, data: str) -> None:
        if self._svg_parser is not None:
            self._svg_parser.handle_comment(data)
            return
        if self.drop_content_stack:
            return
        if not self.suppress_comment_drops or "md2site-ignore" not in data:
            self.stats.dropped_tags += 1

    def handle_decl(self, decl: str) -> None:
        if self._svg_parser is not None:
            self._svg_parser.handle_decl(decl)
            return
        _ = decl
        if not self.drop_content_stack:
            self.stats.dropped_tags += 1

    def unknown_decl(self, data: str) -> None:
        if self._svg_parser is not None:
            self._svg_parser.unknown_decl(data)
            return
        _ = data
        if not self.drop_content_stack:
            self.stats.dropped_tags += 1

    def handle_pi(self, data: str) -> None:
        if self._svg_parser is not None:
            self._svg_parser.handle_pi(data)
            return
        _ = data
        if not self.drop_content_stack:
            self.stats.dropped_tags += 1


def sanitize_html_fragment(
    raw_html: str,
    *,
    max_bytes: int = DEFAULT_MAX_HTML_BYTES,
    max_depth: int = DEFAULT_MAX_HTML_DEPTH,
    open_stack: list[str] | None = None,
    close_unclosed: bool = True,
    suppress_ignore_comment_drops: bool = False,
) -> tuple[str, SanitizeStats]:
    """Sanitize a raw HTML fragment under size and nesting caps (fail closed)."""
    stats = SanitizeStats()
    if not raw_html:
        return "", stats

    if len(raw_html) > max_bytes:
        stats.capped = True
        stats.dropped_tags += 1
        return html.escape(raw_html, quote=False), stats

    stack = open_stack if open_stack is not None else []
    parser = _SanitizingHTMLParser(
        open_stack=stack,
        max_depth=max_depth,
        stats=stats,
        suppress_comment_drops=suppress_ignore_comment_drops,
    )
    try:
        parser.feed(raw_html)
        unparsed_tail = parser.rawdata
        in_dropped_cdata = bool(parser.cdata_elem) and (
            parser.cdata_elem.lower() in DROP_CONTENT_TAGS
        )
        parser.close()
    except (AssertionError, ValueError, _CapExceeded):
        stats.capped = True
        stats.dropped_tags += 1
        stack.clear()
        return html.escape(raw_html, quote=False), stats

    if unparsed_tail and not in_dropped_cdata and not parser.drop_content_stack:
        stats.dropped_tags += 1
        parser.out.append(html.escape(unparsed_tail, quote=False))

    if parser._svg_parser is not None:
        parser._finalize_svg()

    if close_unclosed:
        while stack:
            tag = stack.pop()
            parser.out.append(f"</{tag}>")

    return "".join(parser.out), stats


def _consume_trusted_mdx_tag(content: str, trusted_mdx_tags: Counter[str] | None) -> str | None:
    if not trusted_mdx_tags:
        return None
    stripped = content.strip()
    if trusted_mdx_tags.get(stripped, 0) > 0:
        trusted_mdx_tags[stripped] -= 1
        if stripped.startswith("<div "):
            return "div"
        if stripped.startswith("<span "):
            return "span"
        if stripped.startswith("<button "):
            return "button"
    return None


def _sanitize_html_block_with_mdx(
    raw_block: str,
    trusted_mdx_tags: Counter[str] | None,
    open_stack: list[str],
    *,
    max_bytes: int,
    max_depth: int,
) -> tuple[str, SanitizeStats]:
    if not trusted_mdx_tags:
        return sanitize_html_fragment(
            raw_block,
            max_bytes=max_bytes,
            max_depth=max_depth,
            open_stack=open_stack,
            close_unclosed=False,
            suppress_ignore_comment_drops=_is_pure_ignore_comment(raw_block),
        )

    # Check line-by-line so synthesized MDX <Tabs>/<button>/<div.tab-panel> lines
    # stay untouched while any user-authored raw HTML lines still get sanitized.
    out_parts: list[str] = []
    agg_stats = SanitizeStats()
    untrusted_buf: list[str] = []

    def _flush_untrusted() -> None:
        if not untrusted_buf:
            return
        chunk = "".join(untrusted_buf)
        untrusted_buf.clear()
        cleaned, st = sanitize_html_fragment(
            chunk,
            max_bytes=max_bytes,
            max_depth=max_depth,
            open_stack=open_stack,
            close_unclosed=False,
            suppress_ignore_comment_drops=_is_pure_ignore_comment(chunk),
        )
        out_parts.append(cleaned)
        agg_stats.dropped_tags += st.dropped_tags
        agg_stats.dropped_attrs += st.dropped_attrs
        agg_stats.capped = agg_stats.capped or st.capped

    for line in raw_block.splitlines(keepends=True):
        s = line.strip()
        if s and trusted_mdx_tags.get(s, 0) > 0:
            _flush_untrusted()
            trusted_mdx_tags[s] -= 1
            if s.startswith("<div ") and not s.endswith("</div>"):
                open_stack.append("div")
            elif s.startswith("<span ") and not s.endswith("</span>"):
                open_stack.append("span")
            out_parts.append(line)
        elif s in ("</div>", "</span>") and open_stack and open_stack[-1] == s[2:-1]:
            _flush_untrusted()
            open_stack.pop()
            out_parts.append(line)
        else:
            untrusted_buf.append(line)

    _flush_untrusted()
    return "".join(out_parts), agg_stats


def _is_pure_ignore_comment(raw: str) -> bool:
    s = raw.strip()
    return s.startswith("<!--") and s.endswith("-->") and "md2site-ignore" in s


def sanitize_page_tokens(
    tokens: list[Token],
    page_rel: str,
    *,
    offset: int = 0,
    trusted_mdx_tags: Counter[str] | None = None,
    max_bytes: int = DEFAULT_MAX_HTML_BYTES,
    max_depth: int = DEFAULT_MAX_HTML_DEPTH,
) -> list[Diagnostic]:
    """Sanitize raw ``html_block`` and ``html_inline`` tokens in place; emit <=1 MD2S021 info."""
    total_dropped_tags = 0
    total_dropped_attrs = 0
    total_decorative_svgs = 0
    capped_any = False
    first_drop_line: int | None = None

    block_open_stack: list[str] = []

    def _note_stats(stats: SanitizeStats, line_no: int) -> None:
        nonlocal total_dropped_tags, total_dropped_attrs, total_decorative_svgs
        nonlocal capped_any, first_drop_line
        if stats.dropped_tags or stats.dropped_attrs or stats.decorative_svgs or stats.capped:
            total_dropped_tags += stats.dropped_tags
            total_dropped_attrs += stats.dropped_attrs
            total_decorative_svgs += stats.decorative_svgs
            if stats.capped:
                capped_any = True
            if first_drop_line is None:
                first_drop_line = line_no

    for tok in tokens:
        tok_line = (tok.map[0] + 1) if tok.map is not None else (offset + 1)
        if tok.type == "html_block":
            if tok.meta.get("md2s_trusted_html"):
                continue
            cleaned, stats = _sanitize_html_block_with_mdx(
                tok.content,
                trusted_mdx_tags,
                block_open_stack,
                max_bytes=max_bytes,
                max_depth=max_depth,
            )
            tok.content = cleaned
            _note_stats(stats, tok_line)
            continue

        if tok.type == "inline" and tok.children:
            inline_open_stack: list[str] = []
            drop_content_stack: list[str] = []
            svg_inline_buf: list[str] | None = None
            svg_inline_bytes = 0
            new_children: list[Token] = []

            for child in tok.children:
                if svg_inline_buf is not None:
                    frag = ""
                    if child.type == "html_inline":
                        frag = child.content
                    elif child.type in ("text", "code_inline"):
                        frag = html.escape(child.content, quote=False)
                    elif child.type in ("softbreak", "hardbreak"):
                        frag = "\n"
                    svg_inline_buf.append(frag)
                    svg_inline_bytes += len(frag.encode("utf-8", errors="replace"))
                    if svg_inline_bytes > MAX_SVG_BYTES:
                        esc_tok = Token("text", "", 0)
                        esc_tok.content = "".join(svg_inline_buf)
                        new_children.append(esc_tok)
                        _note_stats(SanitizeStats(dropped_tags=1, capped=True), tok_line)
                        svg_inline_buf = None
                        svg_inline_bytes = 0
                        continue
                    if child.type == "html_inline" and "</svg" in child.content.lower():
                        raw_svg = "".join(svg_inline_buf)
                        svg_res = sanitize_svg_fragment(raw_svg)
                        _note_stats(
                            SanitizeStats(
                                dropped_tags=svg_res.dropped_tags,
                                dropped_attrs=svg_res.dropped_attrs,
                                decorative_svgs=svg_res.decorative_svgs,
                                capped=svg_res.capped,
                            ),
                            tok_line,
                        )
                        if svg_res.html:
                            svg_tok = Token("html_inline", "", 0)
                            svg_tok.content = svg_res.html
                            new_children.append(svg_tok)
                        svg_inline_buf = None
                        svg_inline_bytes = 0
                    continue

                if child.type == "html_inline":
                    if child.meta.get("md2s_trusted_html"):
                        if not drop_content_stack:
                            new_children.append(child)
                        continue

                    trusted_kind = _consume_trusted_mdx_tag(child.content, trusted_mdx_tags)
                    if trusted_kind is not None:
                        if not drop_content_stack:
                            if not child.content.strip().endswith(f"</{trusted_kind}>"):
                                inline_open_stack.append(trusted_kind)
                            new_children.append(child)
                        continue

                    raw_frag = child.content
                    low = raw_frag.strip().lower()

                    if drop_content_stack:
                        target_end = f"</{drop_content_stack[-1]}"
                        if low.startswith(target_end):
                            drop_content_stack.pop()
                        continue

                    is_script_open = low.startswith("<script") and (
                        len(low) == 7 or not (low[7].isalnum() or low[7] in ("_", "-"))
                    )
                    is_style_open = low.startswith("<style") and (
                        len(low) == 6 or not (low[6].isalnum() or low[6] in ("_", "-"))
                    )
                    if (is_script_open and "</script" not in low and "/>" not in low) or (
                        is_style_open and "</style" not in low and "/>" not in low
                    ):
                        drop_content_stack.append("script" if is_script_open else "style")
                        _note_stats(SanitizeStats(dropped_tags=1), tok_line)
                        continue

                    is_svg_open = low.startswith("<svg") and (
                        len(low) == 4 or not (low[4].isalnum() or low[4] in ("_", "-"))
                    )
                    if is_svg_open and "</svg" not in low and not low.endswith("/>"):
                        svg_inline_buf = [raw_frag]
                        svg_inline_bytes = len(raw_frag.encode("utf-8", errors="replace"))
                        continue

                    cleaned, stats = sanitize_html_fragment(
                        raw_frag,
                        max_bytes=max_bytes,
                        max_depth=max_depth,
                        open_stack=inline_open_stack,
                        close_unclosed=False,
                        suppress_ignore_comment_drops=_is_pure_ignore_comment(raw_frag),
                    )
                    _note_stats(stats, tok_line)
                    if cleaned:
                        child.content = cleaned
                        new_children.append(child)
                else:
                    if not drop_content_stack:
                        new_children.append(child)

            if svg_inline_buf is not None:
                # Unclosed inline <svg>: fail closed (escape as text)
                esc_tok = Token("text", "", 0)
                esc_tok.content = "".join(svg_inline_buf)
                new_children.append(esc_tok)
                _note_stats(SanitizeStats(dropped_tags=1), tok_line)

            while inline_open_stack:
                unclosed = inline_open_stack.pop()
                close_tok = Token("html_inline", "", 0)
                close_tok.content = f"</{unclosed}>"
                new_children.append(close_tok)

            tok.children = new_children

    if block_open_stack:
        closing = "".join(f"</{tag}>" for tag in reversed(block_open_stack))
        end_tok = Token("html_block", "", 0)
        end_tok.content = closing
        tokens.append(end_tok)

    if (
        total_dropped_tags == 0
        and total_dropped_attrs == 0
        and total_decorative_svgs == 0
        and not capped_any
    ):
        return []

    parts: list[str] = []
    if total_dropped_tags:
        parts.append(f"{total_dropped_tags} disallowed element(s)/construct(s)")
    if total_dropped_attrs:
        parts.append(f"{total_dropped_attrs} disallowed/unsafe attribute(s)")
    if total_decorative_svgs:
        parts.append(f"{total_decorative_svgs} decorative svg(s) marked aria-hidden")
    if capped_any:
        parts.append("size/nesting cap exceeded (escaped)")
    return [
        Diagnostic(
            level="info",
            code=MD2S021,
            file=page_rel,
            line=first_drop_line,
            message=f"HTML sanitizer dropped {', '.join(parts)}",
            target="html_policy",
        )
    ]


def csp_sha256_token(body: str) -> str:
    """Return a CSP ``'sha256-...'`` source expression for an inline block body."""
    digest = hashlib.sha256(body.encode("utf-8")).digest()
    encoded = base64.b64encode(digest).decode("ascii")
    return f"'sha256-{encoded}'"


def build_csp_content(
    *,
    script_hashes: tuple[str, ...] = (),
    style_hashes: tuple[str, ...] = (),
    style_unsafe_inline: bool = False,
    extra_script_origins: tuple[str, ...] = (),
    extra_style_origins: tuple[str, ...] = (),
    allow_self_scripts: bool = True,
    allow_self_styles: bool = True,
    allow_media_self: bool = True,
) -> str:
    """Build a deterministic strict Content-Security-Policy directive string."""
    script_tokens: list[str] = []
    if allow_self_scripts:
        script_tokens.append("'self'")
    script_tokens.extend(script_hashes)
    script_tokens.extend(sorted(set(extra_script_origins)))
    script_src = " ".join(script_tokens) if script_tokens else "'none'"

    style_tokens: list[str] = []
    if allow_self_styles:
        style_tokens.append("'self'")
    if style_unsafe_inline:
        style_tokens.append("'unsafe-inline'")
    else:
        style_tokens.extend(style_hashes)
    style_tokens.extend(sorted(set(extra_style_origins)))
    style_src = " ".join(style_tokens) if style_tokens else "'none'"

    directives = [
        "default-src 'none'",
        f"script-src {script_src}",
        f"style-src {style_src}",
        "img-src 'self' data:",
    ]
    if allow_media_self:
        directives.append("media-src 'self'")
    directives.extend(
        [
            "font-src 'none'",
            "object-src 'none'",
            "base-uri 'none'",
            "form-action 'none'",
            "connect-src 'none'",
        ]
    )
    return "; ".join(directives)
