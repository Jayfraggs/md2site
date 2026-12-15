"""Strict allowlist SVG sanitizer for untrusted raw HTML and inline SVG figures."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from html.parser import HTMLParser

MAX_SVG_BYTES = 500_000
MAX_SVG_ELEMENTS = 5000
MAX_SVG_DEPTH = 64

SVG_ALLOWED_TAGS: frozenset[str] = frozenset(
    {
        "svg",
        "g",
        "path",
        "rect",
        "circle",
        "ellipse",
        "line",
        "polyline",
        "polygon",
        "text",
        "tspan",
        "title",
        "desc",
        "defs",
        "lineargradient",
        "radialgradient",
        "stop",
        "clippath",
        "mask",
        "marker",
        "symbol",
        "pattern",
        "use",
    }
)

SVG_VOID_TAGS: frozenset[str] = frozenset(
    {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "stop", "use"}
)

SVG_DROP_SUBTREE_TAGS: frozenset[str] = frozenset(
    {
        "script",
        "style",
        "foreignobject",
        "iframe",
        "object",
        "embed",
        "image",
        "a",
        "animate",
        "animatetransform",
        "animatemotion",
        "set",
        "switch",
        "filter",
        "cursor",
        "view",
    }
)

CANONICAL_TAG_CASE: dict[str, str] = {
    "lineargradient": "linearGradient",
    "radialgradient": "radialGradient",
    "clippath": "clipPath",
}

CANONICAL_ATTR_CASE: dict[str, str] = {
    "viewbox": "viewBox",
    "preserveaspectratio": "preserveAspectRatio",
    "gradientunits": "gradientUnits",
    "gradienttransform": "gradientTransform",
    "spreadmethod": "spreadMethod",
    "clippathunits": "clipPathUnits",
    "maskunits": "maskUnits",
    "maskcontentunits": "maskContentUnits",
    "markerunits": "markerUnits",
    "markerwidth": "markerWidth",
    "markerheight": "markerHeight",
    "refx": "refX",
    "refy": "refY",
    "patternunits": "patternUnits",
    "patterncontentunits": "patternContentUnits",
    "patterntransform": "patternTransform",
    "textlength": "textLength",
    "lengthadjust": "lengthAdjust",
    "startoffset": "startOffset",
    "basefrequency": "baseFrequency",
}

SVG_PRESENTATION_ATTRS: frozenset[str] = frozenset(
    {
        "fill",
        "stroke",
        "stroke-width",
        "stroke-linecap",
        "stroke-linejoin",
        "stroke-dasharray",
        "stroke-dashoffset",
        "stroke-miterlimit",
        "stroke-opacity",
        "fill-opacity",
        "fill-rule",
        "clip-rule",
        "opacity",
        "font-size",
        "font-family",
        "font-weight",
        "font-style",
        "text-anchor",
        "dominant-baseline",
        "letter-spacing",
        "stop-color",
        "stop-opacity",
    }
)

SVG_ALLOWED_ATTRS: frozenset[str] = SVG_PRESENTATION_ATTRS | frozenset(
    {
        "x",
        "y",
        "cx",
        "cy",
        "r",
        "rx",
        "ry",
        "x1",
        "y1",
        "x2",
        "y2",
        "width",
        "height",
        "points",
        "d",
        "transform",
        "viewbox",
        "preserveaspectratio",
        "textlength",
        "lengthadjust",
        "id",
        "class",
        "role",
        "xmlns",
        "lang",
        "focusable",
        "gradientunits",
        "gradienttransform",
        "spreadmethod",
        "offset",
        "fx",
        "fy",
        "fr",
        "clippathunits",
        "maskunits",
        "maskcontentunits",
        "markerunits",
        "markerwidth",
        "markerheight",
        "refx",
        "refy",
        "orient",
        "patternunits",
        "patterncontentunits",
        "patterntransform",
        "marker-start",
        "marker-mid",
        "marker-end",
        "clip-path",
        "mask",
        "style",
        "startoffset",
        "basefrequency",
    }
)

_LOCAL_REF_RE = re.compile(r"^#[A-Za-z_][A-Za-z0-9_.:-]*$")
_URL_LOCAL_RE = re.compile(r"^url\(\s*#([A-Za-z_][A-Za-z0-9_.:-]*)\s*\)$", re.IGNORECASE)
_ARIA_ATTR_RE = re.compile(r"^aria-[a-z0-9-]+$")
_VAR_RE = re.compile(r"^var\(\s*--[A-Za-z0-9_-]+\s*\)$")
_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_FUNC_COLOR_RE = re.compile(r"^(?:rgb|rgba|hsl|hsla)\(\s*[0-9.,%\s+-]+\)$", re.IGNORECASE)
_LENGTH_OR_NUM_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:%|px|em|rem|pt|cm|mm|in)?$")
_IDENT_VAL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9-]*$")
_DANGEROUS_CSS_SUBSTRS = (
    "\\",
    "/*",
    "*/",
    "!important",
    "expression",
    "@import",
    "behavior",
    "-moz-binding",
    "javascript:",
    "data:",
    "vbscript:",
)
_TRANSFORM_RE = re.compile(
    r"^(?:\s*(?:translate|scale|rotate|skewX|skewY|matrix)\(\s*[0-9eE.,+\-\s]+\))+\s*$"
)


@dataclass
class SvgSanitizeResult:
    """Sanitized SVG HTML and diagnostic counts."""

    html: str
    dropped_tags: int = 0
    dropped_attrs: int = 0
    decorative_svgs: int = 0
    capped: bool = False


class _SvgCapExceeded(Exception):
    """Raised internally when an SVG exceeds element, byte, or depth limits."""


def _is_dropped_svg_subtree(tag_l: str) -> bool:
    if tag_l in SVG_DROP_SUBTREE_TAGS:
        return True
    return tag_l.startswith(("fe", "font"))


def is_safe_svg_style_value(val: str) -> bool:
    """Validate a single CSS declaration value for SVG ``style`` attributes."""
    s = val.strip()
    if not s:
        return False
    low = s.lower()
    if any(bad in low for bad in _DANGEROUS_CSS_SUBSTRS):
        return False
    if "url(" in low:
        return bool(_URL_LOCAL_RE.match(s))
    if "var(" in low:
        return bool(_VAR_RE.match(s))
    if _HEX_COLOR_RE.match(s) or _FUNC_COLOR_RE.match(s) or _LENGTH_OR_NUM_RE.match(s):
        return True
    if _IDENT_VAL_RE.match(s):
        return True
    # Allow comma/space-separated numbers/lengths (e.g. stroke-dasharray: 4 2)
    parts = [p for p in re.split(r"[\s,]+", s) if p]
    return bool(parts) and all(_LENGTH_OR_NUM_RE.match(p) for p in parts)


def sanitize_svg_style(raw_style: str) -> tuple[str, int]:
    """Sanitize an SVG ``style`` attribute value; return ``(cleaned, dropped_count)``."""
    low = raw_style.lower()
    if any(bad in low for bad in _DANGEROUS_CSS_SUBSTRS):
        return "", 1
    kept: list[str] = []
    dropped = 0
    for decl in raw_style.split(";"):
        item = decl.strip()
        if not item:
            continue
        if ":" not in item:
            dropped += 1
            continue
        prop_raw, val_raw = item.split(":", 1)
        prop = prop_raw.strip().lower()
        val = val_raw.strip()
        if prop not in SVG_PRESENTATION_ATTRS or not is_safe_svg_style_value(val):
            dropped += 1
            continue
        kept.append(f"{prop}:{val}")
    return ";".join(kept), dropped


def _is_safe_paint_or_ref(val: str) -> bool:
    s = val.strip()
    if not s:
        return False
    low = s.lower()
    if any(bad in low for bad in _DANGEROUS_CSS_SUBSTRS):
        return False
    if "url(" in low:
        return bool(_URL_LOCAL_RE.match(s))
    if "var(" in low:
        return bool(_VAR_RE.match(s))
    return True


def _sanitize_svg_attrs(
    tag_l: str,
    attrs: list[tuple[str, str | None]],
    res: SvgSanitizeResult,
) -> dict[str, str]:
    kept: dict[str, str] = {}
    for raw_name, raw_val in attrs:
        name = raw_name.strip().lower()
        val = "" if raw_val is None else raw_val
        if name.startswith("on") or name.startswith("data-"):
            res.dropped_attrs += 1
            continue
        if name in ("href", "xlink:href"):
            if tag_l == "use" and _LOCAL_REF_RE.match(val.strip()):
                kept[name] = val.strip()
            else:
                res.dropped_attrs += 1
            continue
        if name.startswith("aria-"):
            if _ARIA_ATTR_RE.match(name):
                kept[name] = val
            else:
                res.dropped_attrs += 1
            continue
        if name not in SVG_ALLOWED_ATTRS:
            res.dropped_attrs += 1
            continue
        if name == "xmlns" and tag_l != "svg":
            res.dropped_attrs += 1
            continue
        if name == "xmlns" and val.strip() not in ("", "http://www.w3.org/2000/svg"):
            res.dropped_attrs += 1
            continue
        if name == "style":
            cleaned_style, dropped_decls = sanitize_svg_style(val)
            res.dropped_attrs += dropped_decls
            if cleaned_style:
                kept["style"] = cleaned_style
            continue
        if name == "transform":
            if not _TRANSFORM_RE.match(val):
                res.dropped_attrs += 1
                continue
            kept["transform"] = " ".join(val.split())
            continue
        if name in (
            "fill",
            "stroke",
            "clip-path",
            "mask",
            "marker-start",
            "marker-mid",
            "marker-end",
        ) and not _is_safe_paint_or_ref(val):
            res.dropped_attrs += 1
            continue

        canon_name = CANONICAL_ATTR_CASE.get(name, name)
        kept[canon_name] = val
    return kept


@dataclass
class _SvgNode:
    tag: str
    attrs: dict[str, str]
    children: list[_SvgNode | str]
    self_closing: bool = False


class _SvgTreeParser(HTMLParser):
    """Build a bounded, allowlisted SVG node tree."""

    def __init__(self, res: SvgSanitizeResult) -> None:
        super().__init__(convert_charrefs=True)
        self.res = res
        self.root: _SvgNode | None = None
        self.stack: list[_SvgNode] = []
        self.drop_stack: list[str] = []
        self.element_count = 0

    def _handle_open(self, tag: str, attrs: list[tuple[str, str | None]], self_close: bool) -> None:
        tag_l = tag.strip().lower()
        if self.drop_stack:
            if not self_close:
                self.drop_stack.append(tag_l)
            return

        if _is_dropped_svg_subtree(tag_l):
            self.res.dropped_tags += 1
            if not self_close:
                self.drop_stack.append(tag_l)
            return

        if tag_l not in SVG_ALLOWED_TAGS:
            self.res.dropped_tags += 1
            return

        if self.root is None and tag_l != "svg":
            self.res.dropped_tags += 1
            return

        self.element_count += 1
        if self.element_count > MAX_SVG_ELEMENTS:
            raise _SvgCapExceeded("SVG element cap exceeded")

        if len(self.stack) >= MAX_SVG_DEPTH:
            raise _SvgCapExceeded("SVG nesting depth cap exceeded")

        canon_tag = CANONICAL_TAG_CASE.get(tag_l, tag_l)
        cleaned_attrs = _sanitize_svg_attrs(tag_l, attrs, self.res)
        if tag_l == "use" and "href" not in cleaned_attrs and "xlink:href" not in cleaned_attrs:
            self.res.dropped_tags += 1
            if not self_close:
                self.drop_stack.append(tag_l)
            return
        node = _SvgNode(
            tag=canon_tag,
            attrs=cleaned_attrs,
            children=[],
            self_closing=self_close or tag_l in SVG_VOID_TAGS,
        )

        if self.root is None:
            self.root = node
        elif self.stack:
            self.stack[-1].children.append(node)

        if not self_close and tag_l not in SVG_VOID_TAGS:
            self.stack.append(node)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._handle_open(tag, attrs, self_close=False)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._handle_open(tag, attrs, self_close=True)

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.strip().lower()
        if self.drop_stack:
            for idx in range(len(self.drop_stack) - 1, -1, -1):
                if self.drop_stack[idx] == tag_l:
                    del self.drop_stack[idx:]
                    return
            return

        if tag_l not in SVG_ALLOWED_TAGS or tag_l in SVG_VOID_TAGS:
            return

        canon_tag = CANONICAL_TAG_CASE.get(tag_l, tag_l)
        for idx in range(len(self.stack) - 1, -1, -1):
            if self.stack[idx].tag == canon_tag:
                del self.stack[idx:]
                return

    def handle_data(self, data: str) -> None:
        if self.drop_stack or not self.stack:
            return
        if data:
            self.stack[-1].children.append(data)

    def handle_comment(self, data: str) -> None:
        _ = data
        if not self.drop_stack:
            self.res.dropped_tags += 1

    def handle_decl(self, decl: str) -> None:
        _ = decl
        if not self.drop_stack:
            self.res.dropped_tags += 1

    def unknown_decl(self, data: str) -> None:
        _ = data
        if not self.drop_stack:
            self.res.dropped_tags += 1

    def handle_pi(self, data: str) -> None:
        _ = data
        if not self.drop_stack:
            self.res.dropped_tags += 1


def _has_nonempty_title(node: _SvgNode) -> bool:
    for ch in node.children:
        if isinstance(ch, _SvgNode):
            if ch.tag == "title":
                txt = "".join(c for c in ch.children if isinstance(c, str)).strip()
                if txt:
                    return True
            elif _has_nonempty_title(ch):
                return True
    return False


def _serialize_svg_node(node: _SvgNode) -> str:
    attrs_str = ""
    if node.attrs:
        parts = [f'{k}="{html.escape(v, quote=True)}"' for k, v in sorted(node.attrs.items())]
        attrs_str = " " + " ".join(parts)

    if not node.children and (node.self_closing or node.tag.lower() in SVG_VOID_TAGS):
        return f"<{node.tag}{attrs_str}/>"

    inner: list[str] = []
    for ch in node.children:
        if isinstance(ch, _SvgNode):
            inner.append(_serialize_svg_node(ch))
        else:
            inner.append(html.escape(ch, quote=False))
    return f"<{node.tag}{attrs_str}>{''.join(inner)}</{node.tag}>"


def sanitize_svg_fragment(
    raw_svg: str,
    *,
    max_bytes: int = MAX_SVG_BYTES,
    title_fallback: str = "",
) -> SvgSanitizeResult:
    """Sanitize a single ``<svg>...</svg>`` fragment using a strict allowlist."""
    res = SvgSanitizeResult(html="")
    if not raw_svg or not raw_svg.strip():
        return res

    if len(raw_svg.encode("utf-8", errors="replace")) > max_bytes:
        res.capped = True
        res.dropped_tags += 1
        return res

    parser = _SvgTreeParser(res)
    try:
        parser.feed(raw_svg)
        parser.close()
    except _SvgCapExceeded:
        res.capped = True
        res.dropped_tags += 1
        return res

    root = parser.root
    if root is None:
        return res

    has_name = (
        _has_nonempty_title(root)
        or bool(root.attrs.get("aria-label", "").strip())
        or bool(root.attrs.get("aria-labelledby", "").strip())
    )
    if not has_name and title_fallback.strip():
        root.children.insert(0, _SvgNode(tag="title", attrs={}, children=[title_fallback.strip()]))
        has_name = True

    if not has_name:
        root.attrs["aria-hidden"] = "true"
        root.attrs["focusable"] = "false"
        res.decorative_svgs += 1
    elif "role" not in root.attrs:
        root.attrs["role"] = "img"

    res.html = _serialize_svg_node(root)
    return res
