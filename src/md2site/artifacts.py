"""Discovery, metadata, search text, and link/resource extraction for HTML artifacts."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit

from md2site.config import Config
from md2site.globs import CompiledGlob, compile_glob
from md2site.model import Heading
from md2site.slug import _base_slug as slugify

MAX_ARTIFACT_HEAD_BYTES = 262_144
MAX_ARTIFACT_ELEMENTS = 200_000
MAX_ARTIFACT_DEPTH = 512
MAX_TOTAL_ARTIFACT_BYTES = 50_000_000

_SKIP_TEXT_TAGS = frozenset({"script", "style", "template", "noscript", "svg", "head"})
_RESOURCE_LINK_RELS = frozenset(
    {"stylesheet", "icon", "shortcut", "preload", "prefetch", "manifest", "apple-touch-icon"}
)
_VOID_HTML_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)
_HEADING_TAGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})


@dataclass(frozen=True, slots=True)
class ArtifactLink:
    """A link or resource reference extracted from an HTML artifact."""

    kind: str  # "nav" | "resource"
    tag: str
    attr: str
    target: str
    line: int


@dataclass
class ArtifactParseResult:
    """Extracted metadata, search text, anchors, headings, and links for an HTML artifact."""

    title: str = ""
    description: str = ""
    tags: tuple[str, ...] = ()
    order: float | None = None
    hidden: bool = False
    draft: bool = False
    trust: bool = False
    date: str = ""
    mode: str | None = None
    thumbnail: str = ""
    status: str = ""
    aliases: tuple[str, ...] = ()
    is_artifact_marker: bool = False
    headings: list[Heading] = field(default_factory=list)
    anchors: set[str] = field(default_factory=set)
    text: str = ""
    first_paragraph: str = ""
    links: list[ArtifactLink] = field(default_factory=list)
    has_base: bool = False
    base_line: int | None = None
    remote_refresh_hosts: list[str] = field(default_factory=list)
    error: str | None = None


class _ArtifactCapExceeded(Exception):
    """Raised internally when an HTML artifact exceeds element or nesting limits."""


def _humanize_filename(path: Path) -> str:
    stem = path.stem
    cleaned = re.sub(r"[-_]+", " ", stem).strip()
    return cleaned.capitalize() if cleaned else "Untitled Artifact"


def _parse_bool_meta(val: str) -> bool:
    return val.strip().lower() in ("true", "1", "yes", "on")


def _parse_srcset_urls(raw: str) -> list[str]:
    urls: list[str] = []
    for candidate in raw.split(","):
        part = candidate.strip()
        if not part:
            continue
        url = part.split(None, 1)[0].strip()
        if url:
            urls.append(url)
    return urls


def decode_artifact_bytes(raw_bytes: bytes) -> tuple[str | None, str | None]:
    """Decode artifact bytes as UTF-8, rejecting UTF-16/binary inputs."""
    if raw_bytes.startswith((b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff", b"\xff\xfe\x00\x00")):
        return None, "UTF-16/UTF-32 encoding is not supported for HTML artifacts"
    if b"\x00" in raw_bytes[:4096]:
        return None, "Binary NUL bytes found in HTML file"
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        return None, f"HTML file is not valid UTF-8 ({exc.reason})"
    return text, None


class _HeadMarkerParser(HTMLParser):
    """Fast bounded scanner for ``<meta name="md2site:artifact" content="true">``."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.marked = False
        self.done = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.strip().lower()
        if tag_l == "body":
            self.done = True
            return
        if tag_l == "meta":
            attr_map = {k.strip().lower(): (v or "").strip() for k, v in attrs}
            if attr_map.get("name", "").lower() == "md2site:artifact" and _parse_bool_meta(
                attr_map.get("content", "")
            ):
                self.marked = True
                self.done = True

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)


def has_artifact_meta_marker(head_text: str) -> bool:
    """Return True if ``head_text`` contains ``<meta name="md2site:artifact" content="true">``."""
    parser = _HeadMarkerParser()
    try:
        parser.feed(head_text[:MAX_ARTIFACT_HEAD_BYTES])
        parser.close()
    except (AssertionError, ValueError):
        return parser.marked
    return parser.marked


def compile_artifact_globs(config: Config) -> tuple[CompiledGlob, ...]:
    """Compile ``config.artifacts.paths`` globs once per build."""
    return tuple(compile_glob(p) for p in config.artifacts.paths if p.strip())


def is_artifact_path_match(rel: PurePosixPath, globs: tuple[CompiledGlob, ...]) -> bool:
    """Return True if ``rel`` matches any configured ``artifacts.paths`` glob."""
    rel_s = rel.as_posix()
    return any(g.match(rel_s) for g in globs)


class _ArtifactFullParser(HTMLParser):
    """Single-pass bounded HTML parser extracting metadata, text, anchors, headings, and links."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.element_count = 0
        self.depth = 0
        self.skip_stack: list[str] = []

        self.in_title = False
        self.title_buf: list[str] = []
        self.doc_title = ""

        self.in_h1 = False
        self.h1_buf: list[str] = []
        self.first_h1 = ""

        self.active_heading: tuple[int, str, list[str]] | None = None
        self.headings: list[Heading] = []
        self.seen_heading_ids: set[str] = set()

        self.in_first_p = False
        self.first_p_done = False
        self.first_p_buf: list[str] = []

        self.meta_kv: dict[str, str] = {}
        self.description = ""
        self.anchors: set[str] = set()
        self.text_parts: list[str] = []
        self.links: list[ArtifactLink] = []
        self.has_base = False
        self.base_line: int | None = None
        self.remote_refresh_hosts: list[str] = []

    def _on_open(self, tag: str, attrs: list[tuple[str, str | None]], self_close: bool) -> None:
        self.element_count += 1
        if self.element_count > MAX_ARTIFACT_ELEMENTS:
            raise _ArtifactCapExceeded("Artifact exceeds 200,000 elements")

        tag_l = tag.strip().lower()
        line_no = self.getpos()[0]

        if not self_close and tag_l not in _VOID_HTML_TAGS:
            self.depth += 1
            if self.depth > MAX_ARTIFACT_DEPTH:
                raise _ArtifactCapExceeded("Artifact exceeds 512 nesting depth")

        attr_map: dict[str, str] = {}
        for k, v in attrs:
            kl = k.strip().lower()
            if kl not in attr_map and v is not None:
                attr_map[kl] = v

        # Record id / name anchors anywhere in the document
        for a_key in ("id", "name"):
            a_val = attr_map.get(a_key, "").strip()
            if a_val:
                self.anchors.add(a_val)

        if tag_l == "base" and "href" in attr_map:
            self.has_base = True
            if self.base_line is None:
                self.base_line = line_no

        if tag_l == "meta":
            name_l = attr_map.get("name", "").strip().lower()
            content = attr_map.get("content", "").strip()
            if name_l == "description" and content and not self.description:
                self.description = content
            elif name_l.startswith("md2site:"):
                key = name_l[8:].strip()
                if key:
                    self.meta_kv[key] = content
            http_eq = attr_map.get("http-equiv", "").strip().lower()
            if http_eq == "refresh" and content:
                m = re.search(r"url\s*=\s*['\"]?([^'\"\s;]+)", content, re.IGNORECASE)
                if m:
                    parsed = urlsplit(m.group(1))
                    if parsed.scheme.lower() in ("http", "https") and parsed.netloc:
                        self.remote_refresh_hosts.append(parsed.netloc.lower())

        if tag_l in _SKIP_TEXT_TAGS:
            if not self_close and tag_l not in _VOID_HTML_TAGS:
                self.skip_stack.append(tag_l)
            if tag_l == "title" and not self.doc_title:
                self.in_title = True

        # Extract resource and nav links (even in <head> for link/script/base!)
        if tag_l in ("a", "area") and "href" in attr_map:
            self.links.append(ArtifactLink("nav", tag_l, "href", attr_map["href"].strip(), line_no))
        elif tag_l == "form" and "action" in attr_map:
            self.links.append(
                ArtifactLink("nav", tag_l, "action", attr_map["action"].strip(), line_no)
            )
        elif tag_l == "link" and "href" in attr_map:
            rels = {r.lower() for r in attr_map.get("rel", "").split()}
            if not rels or (rels & _RESOURCE_LINK_RELS):
                self.links.append(
                    ArtifactLink("resource", tag_l, "href", attr_map["href"].strip(), line_no)
                )
        elif tag_l in ("img", "source"):
            if "src" in attr_map:
                self.links.append(
                    ArtifactLink("resource", tag_l, "src", attr_map["src"].strip(), line_no)
                )
            if "srcset" in attr_map:
                for u in _parse_srcset_urls(attr_map["srcset"]):
                    self.links.append(ArtifactLink("resource", tag_l, "srcset", u, line_no))
            if tag_l == "img" and not self.skip_stack:
                alt = attr_map.get("alt", "").strip()
                if alt:
                    self.text_parts.append(alt)
        elif (
            tag_l in ("video", "audio", "track", "script", "iframe", "embed") and "src" in attr_map
        ):
            self.links.append(
                ArtifactLink("resource", tag_l, "src", attr_map["src"].strip(), line_no)
            )
        elif tag_l == "object" and "data" in attr_map:
            self.links.append(
                ArtifactLink("resource", tag_l, "data", attr_map["data"].strip(), line_no)
            )

        if self.skip_stack:
            return

        if tag_l in _HEADING_TAGS:
            lvl = int(tag_l[1])
            hid = attr_map.get("id", "").strip()
            self.active_heading = (lvl, hid, [])
            if lvl == 1 and not self.first_h1:
                self.in_h1 = True
        elif tag_l == "p" and not self.first_p_done and not self.in_first_p:
            self.in_first_p = True

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._on_open(tag, attrs, self_close=False)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._on_open(tag, attrs, self_close=True)

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.strip().lower()
        if tag_l not in _VOID_HTML_TAGS and self.depth > 0:
            self.depth -= 1

        if tag_l == "title" and self.in_title:
            self.in_title = False
            if not self.doc_title:
                self.doc_title = " ".join("".join(self.title_buf).split())
            self.title_buf.clear()

        if self.skip_stack:
            if tag_l == self.skip_stack[-1]:
                self.skip_stack.pop()
            return

        if tag_l == "h1" and self.in_h1:
            self.in_h1 = False
            if not self.first_h1:
                self.first_h1 = " ".join("".join(self.h1_buf).split())
            self.h1_buf.clear()

        if tag_l in _HEADING_TAGS and self.active_heading is not None:
            lvl, hid, buf = self.active_heading
            if int(tag_l[1]) == lvl:
                htext = " ".join("".join(buf).split())
                if htext:
                    if not hid:
                        hid = slugify(htext)
                        base = hid
                        suffix = 2
                        while hid in self.seen_heading_ids:
                            hid = f"{base}-{suffix}"
                            suffix += 1
                    self.seen_heading_ids.add(hid)
                    self.headings.append(Heading(level=lvl, text=htext, id=hid))
                self.active_heading = None

        if tag_l == "p" and self.in_first_p:
            self.in_first_p = False
            self.first_p_done = True

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_buf.append(data)
        if self.skip_stack:
            return
        if self.in_h1:
            self.h1_buf.append(data)
        if self.active_heading is not None:
            self.active_heading[2].append(data)
        if self.in_first_p:
            self.first_p_buf.append(data)
        if data and not data.isspace():
            self.text_parts.append(data)
        elif data:
            self.text_parts.append(" ")


def parse_artifact_html(raw_html: str, path: Path) -> ArtifactParseResult:
    """Parse an HTML artifact string into metadata, search text, anchors, and links."""
    res = ArtifactParseResult()
    parser = _ArtifactFullParser()
    try:
        parser.feed(raw_html)
        parser.close()
    except _ArtifactCapExceeded as exc:
        res.error = str(exc)
        return res
    except (AssertionError, ValueError) as exc:
        res.error = f"Malformed HTML ({exc})"
        return res

    kv = parser.meta_kv
    res.is_artifact_marker = _parse_bool_meta(kv.get("artifact", ""))
    res.title = (
        kv.get("title", "").strip()
        or parser.doc_title
        or parser.first_h1
        or _humanize_filename(path)
    )
    res.description = parser.description
    res.date = kv.get("date", "").strip()
    res.thumbnail = kv.get("thumbnail", "").strip()
    res.status = kv.get("status", "").strip()
    res.hidden = _parse_bool_meta(kv.get("hidden", ""))
    res.draft = _parse_bool_meta(kv.get("draft", ""))
    res.trust = _parse_bool_meta(kv.get("trust", ""))

    mode_raw = kv.get("mode", "").strip().lower()
    if mode_raw in ("embed", "standalone"):
        res.mode = mode_raw

    order_raw = kv.get("order", "").strip()
    if order_raw:
        try:
            res.order = float(order_raw)
        except ValueError:
            res.order = None

    tags_raw = kv.get("tags", "")
    if tags_raw:
        seen_tags: set[str] = set()
        tag_list: list[str] = []
        for t in tags_raw.split(","):
            ts = t.strip()
            if ts and ts not in seen_tags:
                seen_tags.add(ts)
                tag_list.append(ts)
        res.tags = tuple(tag_list)

    aliases_raw = kv.get("aliases", "")
    if aliases_raw:
        res.aliases = tuple(a.strip() for a in aliases_raw.split(",") if a.strip())

    res.headings = parser.headings
    res.anchors = parser.anchors
    res.text = " ".join("".join(parser.text_parts).split())
    res.first_paragraph = " ".join("".join(parser.first_p_buf).split())
    res.links = parser.links
    res.has_base = parser.has_base
    res.base_line = parser.base_line
    res.remote_refresh_hosts = parser.remote_refresh_hosts
    return res


def artifact_raw_out_rel(out_rel: PurePosixPath) -> PurePosixPath:
    """Return the sibling ``name.raw.html`` output path for an embedded artifact."""
    stem = out_rel.stem
    return out_rel.parent / f"{stem}.raw.html"


def effective_artifact_mode(page_meta: dict[str, Any], config: Config) -> str:
    """Return ``'embed'`` or ``'standalone'`` for an artifact page."""
    override = str(page_meta.get("_artifact_mode") or "").lower()
    if override in ("embed", "standalone"):
        return override
    return config.artifacts.mode


def build_artifact_iframe_attrs(
    *,
    raw_href: str,
    title: str,
    config: Config,
    page_trust: bool,
) -> tuple[str, str]:
    """Build ``(sandbox_attr, style_attr)`` for an embedded artifact iframe."""
    tokens = list(config.artifacts.sandbox)
    if (config.artifacts.trust or page_trust) and "allow-same-origin" not in tokens:
        tokens.append("allow-same-origin")
    sandbox_attr = " ".join(tokens)
    height = html.escape(config.artifacts.height, quote=True)
    return sandbox_attr, f"height:{height};min-height:480px"
