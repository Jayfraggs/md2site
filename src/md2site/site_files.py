"""Page/site SEO metadata, favicon, image header inspection, and root static site files."""

from __future__ import annotations

import html
import os
import struct
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote

from md2site.config import Config, is_valid_lang_tag
from md2site.model import AssetCopy, Page
from md2site.paths import quote_posix_path

RTL_LANG_SUBTAGS = frozenset({"ar", "he", "fa", "ur", "ps", "sd", "yi"})
_ICON_MIME_TYPES: dict[str, str] = {
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".webp": "image/webp",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
}


@dataclass(frozen=True)
class FaviconSpec:
    """Resolved favicon metadata for HTML ``<head>`` and asset emission."""

    asset_dest: PurePosixPath | None
    asset_src: Path | None
    data_or_url: str | None
    mime_type: str | None


def resolve_favicon(config: Config) -> tuple[FaviconSpec | None, str | None]:
    """Resolve ``config.favicon`` into a template spec and optional warning message.

    Emoji values turn into inline percent-encoded SVG ``data:`` URIs; local files
    are planned under ``assets/``; external/data URLs pass through unchanged.
    """
    raw = config.favicon.strip()
    if not raw:
        return None, None

    low = raw.lower()
    if low.startswith(("http://", "https://", "data:")):
        return FaviconSpec(None, None, raw, None), None

    cleaned = raw.replace("\\", "/").lstrip("./")
    suffix = Path(cleaned).suffix.lower()
    looks_like_path = "/" in cleaned or "\\" in raw or suffix in _ICON_MIME_TYPES
    docs_dir = config.docs_dir.resolve()
    candidate = (docs_dir / cleaned).resolve() if cleaned else None

    if (
        candidate is not None
        and candidate.is_file()
        and (docs_dir in candidate.parents or candidate == docs_dir)
    ):
        dest_rel = PurePosixPath("assets") / candidate.name
        mime = _ICON_MIME_TYPES.get(candidate.suffix.lower())
        return FaviconSpec(dest_rel, candidate, None, mime), None

    if looks_like_path:
        return None, f"Favicon file not found under docs_dir: {raw}"

    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        f'<text y=".9em" font-size="90">{html.escape(raw)}</text></svg>'
    )
    data_uri = "data:image/svg+xml," + quote(svg, safe="")
    return FaviconSpec(None, None, data_uri, None), None


def page_lang_and_dir(
    page_meta: dict[str, Any] | None, default_lang: str
) -> tuple[str, str | None]:
    """Return ``(lang, dir_attr)`` honoring page front matter ``lang`` override and RTL."""
    chosen = default_lang
    if page_meta is not None:
        raw = page_meta.get("lang")
        if isinstance(raw, str) and is_valid_lang_tag(raw):
            chosen = raw.strip()
    primary = chosen.split("-", 1)[0].lower()
    return chosen, ("rtl" if primary in RTL_LANG_SUBTAGS else None)


def truncate_description(text: str, limit: int = 160) -> str:
    """Collapse whitespace and truncate at a word boundary with ellipsis ``…``."""
    collapsed = " ".join(text.split())
    if len(collapsed) <= limit:
        return collapsed
    slice_max = limit - 1
    head = collapsed[:slice_max]
    if collapsed[slice_max] != " " and " " in head:
        head = head.rsplit(" ", 1)[0]
    head = head.rstrip()
    if not head:
        head = collapsed[:slice_max].rstrip()
    return f"{head}\u2026"


def _inline_plain_for_description(inline_tok: Any) -> str:
    children = getattr(inline_tok, "children", None)
    if not children:
        return ""
    parts: list[str] = []
    for child in children:
        ctype = child.type
        if ctype in ("text", "code_inline"):
            parts.append(child.content)
        elif ctype in ("softbreak", "hardbreak"):
            parts.append(" ")
    return " ".join("".join(parts).split())


def extract_meta_description(page: Page, site_description: str = "") -> str:
    """Resolve page description from front matter, first paragraph after H1, or site fallback."""
    fm_desc = page.meta.get("description")
    if isinstance(fm_desc, str) and fm_desc.strip():
        return " ".join(fm_desc.split())

    tokens = page.tokens
    if tokens:
        in_tldr = False
        for tok in tokens:
            if tok.type == "tldr_open":
                in_tldr = True
            elif tok.type == "tldr_close":
                in_tldr = False
            elif in_tldr and tok.type == "inline":
                plain = _inline_plain_for_description(tok)
                if plain:
                    return plain[:300]
    fm_tldr = page.meta.get("tldr")
    if isinstance(fm_tldr, str) and fm_tldr.strip():
        return " ".join(fm_tldr.split())[:300]

    if not tokens:
        cached_desc = page.meta.get("_cached_desc")
        if isinstance(cached_desc, str):
            if cached_desc:
                return cached_desc
            if site_description.strip():
                return " ".join(site_description.split())
            return ""
    has_h1 = any(t.type == "heading_open" and t.tag == "h1" for t in tokens)
    seen_h1 = not has_h1
    in_h1 = False
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if not seen_h1:
            if tok.type == "heading_open" and tok.tag == "h1":
                in_h1 = True
            elif in_h1 and tok.type == "heading_close" and tok.tag == "h1":
                seen_h1 = True
                in_h1 = False
            i += 1
            continue

        if tok.type == "paragraph_open" and tok.level == 0 and i + 1 < n:
            nxt = tokens[i + 1]
            if nxt.type == "inline":
                plain = _inline_plain_for_description(nxt)
                if plain:
                    return truncate_description(plain, 160)
        i += 1

    if site_description.strip():
        return " ".join(site_description.split())
    return ""


def resolve_social_image_url(
    raw_image: str,
    config: Config,
    docs_asset_dest: PurePosixPath | None = None,
) -> str | None:
    """Resolve ``og:image`` as an absolute URL ONLY when ``config.site_url`` is configured."""
    if not config.site_url:
        return None
    val = raw_image.strip()
    if not val:
        return None
    low = val.lower()
    if low.startswith(("http://", "https://")):
        return val
    if docs_asset_dest is not None:
        return f"{config.site_url}{quote_posix_path(docs_asset_dest)}"
    cleaned = val.replace("\\", "/").lstrip("./")
    if not cleaned:
        return None
    return f"{config.site_url}{quote_posix_path(PurePosixPath(cleaned))}"


def resolve_page_social_asset(
    raw_image: str,
    page: Page | None,
    docs_dir: Path,
) -> tuple[Path, PurePosixPath] | None:
    """Resolve a local front-matter or config social image path inside ``docs_dir``."""
    val = raw_image.strip()
    if not val or val.lower().startswith(("http://", "https://", "data:")):
        return None
    cleaned = val.replace("\\", "/")
    resolved_docs = docs_dir.resolve()
    candidates: list[Path] = []
    if cleaned.startswith("/"):
        candidates.append((resolved_docs / cleaned.lstrip("/")).resolve())
    else:
        if page is not None:
            candidates.append((page.src.parent / cleaned).resolve())
        candidates.append((resolved_docs / cleaned.lstrip("./")).resolve())
    for cand in candidates:
        if cand.is_file() and (resolved_docs in cand.parents or cand == resolved_docs):
            dest_rel = PurePosixPath(os.path.relpath(cand, resolved_docs).replace("\\", "/"))
            return cand, dest_rel
    return None


def read_image_dimensions(path: Path) -> tuple[int, int] | None:
    """Read ``(width, height)`` from local PNG/GIF/JPEG/WebP/SVG headers without Pillow."""
    try:
        with open(path, "rb") as fh:
            data = fh.read(65536)
    except OSError:
        return None

    if len(data) < 10:
        return None

    # PNG
    if len(data) >= 24 and data.startswith(b"\x89PNG\r\n\x1a\n"):
        w, h = struct.unpack(">II", data[16:24])
        return (w, h) if (w > 0 and h > 0) else None

    # GIF
    if data[:6] in (b"GIF87a", b"GIF89a"):
        w, h = struct.unpack("<HH", data[6:10])
        return (w, h) if (w > 0 and h > 0) else None

    # WebP (RIFF....WEBP)
    if len(data) >= 30 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8 " and len(data) >= 30 and data[23:26] == b"\x9d\x01\x2a":
            raw_w, raw_h = struct.unpack("<HH", data[26:30])
            w, h = raw_w & 0x3FFF, raw_h & 0x3FFF
            return (w, h) if (w > 0 and h > 0) else None
        if chunk == b"VP8L" and len(data) >= 25 and data[20] == 0x2F:
            bits = struct.unpack("<I", data[21:25])[0]
            w = (bits & 0x3FFF) + 1
            h = ((bits >> 14) & 0x3FFF) + 1
            return (w, h)
        if chunk == b"VP8X" and len(data) >= 30:
            w = int.from_bytes(data[24:27], "little") + 1
            h = int.from_bytes(data[27:30], "little") + 1
            return (w, h)

    # JPEG SOF markers
    if data.startswith(b"\xff\xd8"):
        pos = 2
        n = len(data)
        while pos + 4 <= n:
            if data[pos] != 0xFF:
                break
            while pos < n and data[pos] == 0xFF:
                pos += 1
            if pos >= n:
                break
            marker = data[pos]
            pos += 1
            if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7 or marker == 0x01:
                continue
            if pos + 2 > n:
                break
            seg_len = struct.unpack(">H", data[pos : pos + 2])[0]
            if seg_len < 2 or pos + seg_len > n:
                break
            if marker in (
                0xC0,
                0xC1,
                0xC2,
                0xC3,
                0xC5,
                0xC6,
                0xC7,
                0xC9,
                0xCA,
                0xCB,
                0xCD,
                0xCE,
                0xCF,
            ):
                if pos + 7 <= n:
                    h, w = struct.unpack(">HH", data[pos + 3 : pos + 7])
                    return (w, h) if (w > 0 and h > 0) else None
                break
            pos += seg_len

    # SVG fallback (first 2 KB bounded, regex-free)
    if path.suffix.lower() == ".svg":
        snippet = data[:2048].decode("utf-8", errors="ignore")
        low = snippet.lower()
        svg_start = low.find("<svg")
        if svg_start != -1:
            tag_end = snippet.find(">", svg_start)
            head_tag = snippet[svg_start : tag_end + 1] if tag_end != -1 else snippet[svg_start:]
            w_val = _extract_svg_numeric_attr(head_tag, "width")
            h_val = _extract_svg_numeric_attr(head_tag, "height")
            if w_val is not None and h_val is not None:
                return (w_val, h_val)

    return None


def _extract_svg_numeric_attr(head_tag: str, name: str) -> int | None:
    low = head_tag.lower()
    idx = 0
    target = name.lower()
    n = len(low)
    while idx < n:
        pos = low.find(target, idx)
        if pos == -1:
            return None
        if pos > 0 and (low[pos - 1].isalnum() or low[pos - 1] in ("-", "_")):
            idx = pos + len(target)
            continue
        cur = pos + len(target)
        while cur < n and head_tag[cur].isspace():
            cur += 1
        if cur >= n or head_tag[cur] != "=":
            idx = pos + len(target)
            continue
        cur += 1
        while cur < n and head_tag[cur].isspace():
            cur += 1
        if cur >= n or head_tag[cur] not in ('"', "'"):
            idx = pos + len(target)
            continue
        q = head_tag[cur]
        end_q = head_tag.find(q, cur + 1)
        if end_q == -1:
            return None
        raw_val = head_tag[cur + 1 : end_q].strip().lower()
        if raw_val.endswith("px"):
            raw_val = raw_val[:-2].strip()
        try:
            num = int(round(float(raw_val)))
            return num if num > 0 else None
        except ValueError:
            return None
    return None


def collect_meta_assets(
    config: Config, pages: list[Page]
) -> tuple[dict[PurePosixPath, AssetCopy], list[str]]:
    """Collect favicon and social images referenced by front matter or site config."""
    extras: dict[PurePosixPath, AssetCopy] = {}
    warnings: list[str] = []

    fav_spec, fav_warn = resolve_favicon(config)
    if fav_warn:
        warnings.append(fav_warn)
    elif (
        fav_spec is not None and fav_spec.asset_src is not None and fav_spec.asset_dest is not None
    ):
        extras[fav_spec.asset_dest] = AssetCopy(
            src=fav_spec.asset_src, dest_rel=fav_spec.asset_dest
        )

    if config.social_image:
        resolved = resolve_page_social_asset(config.social_image, None, config.docs_dir)
        if resolved is not None:
            src_p, dest_p = resolved
            extras.setdefault(dest_p, AssetCopy(src=src_p, dest_rel=dest_p))

    for page in pages:
        raw_img = page.meta.get("image")
        if isinstance(raw_img, str) and raw_img.strip():
            resolved = resolve_page_social_asset(raw_img, page, config.docs_dir)
            if resolved is not None:
                src_p, dest_p = resolved
                page.meta["_resolved_social_image"] = dest_p
                extras.setdefault(dest_p, AssetCopy(src=src_p, dest_rel=dest_p))

    return extras, warnings


PASSTHROUGH_ROOT_FILES: frozenset[str] = frozenset(
    {
        "CNAME",
        "robots.txt",
        "favicon.ico",
        "_headers",
        "_redirects",
        "humans.txt",
        "ads.txt",
    }
)


def collect_passthrough_files(config: Config) -> list[AssetCopy]:
    """Collect root passthrough files and ``.well-known/**`` assets deterministically."""
    resolved_docs = config.docs_dir.resolve()
    items: list[AssetCopy] = []

    for name in sorted(PASSTHROUGH_ROOT_FILES):
        cand = config.docs_dir / name
        if cand.is_file():
            try:
                res = cand.resolve()
            except OSError:
                continue
            if resolved_docs in res.parents or res == resolved_docs:
                items.append(AssetCopy(src=res, dest_rel=PurePosixPath(name)))

    well_known = config.docs_dir / ".well-known"
    if well_known.is_dir():
        try:
            wk_res = well_known.resolve()
        except OSError:
            wk_res = None
        if wk_res is not None and (resolved_docs in wk_res.parents or wk_res == resolved_docs):
            for root_str, dirnames, filenames in os.walk(wk_res, followlinks=False):
                dirnames.sort()
                filenames.sort()
                root_path = Path(root_str)
                for fname in filenames:
                    src_file = root_path / fname
                    if not src_file.is_file():
                        continue
                    try:
                        res_file = src_file.resolve()
                    except OSError:
                        continue
                    if resolved_docs not in res_file.parents and res_file != resolved_docs:
                        continue
                    rel_posix = PurePosixPath(os.path.relpath(src_file, wk_res).replace("\\", "/"))
                    items.append(
                        AssetCopy(src=res_file, dest_rel=PurePosixPath(".well-known") / rel_posix)
                    )

    items.sort(key=lambda item: item.dest_rel.as_posix())
    return items


def extract_page_updated(meta: dict[str, Any]) -> tuple[str, str] | None:
    """Return ``(iso_value, display_date)`` from ``updated``, ``date``, or ``_git_updated``."""
    import datetime as _dt

    raw = meta.get("updated") or meta.get("date") or meta.get("_git_updated")
    if isinstance(raw, dict):
        raw = raw.get("updated") or raw.get("created")
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, _dt.datetime):
        return raw.isoformat(), raw.date().isoformat()
    if isinstance(raw, _dt.date):
        iso = raw.isoformat()
        return iso, iso
    if isinstance(raw, str):
        cleaned = raw.strip()
        if not cleaned:
            return None
        display = (
            cleaned[:10]
            if len(cleaned) >= 10
            and cleaned[:4].isdigit()
            and cleaned[4] == "-"
            and cleaned[7] == "-"
            else cleaned
        )
        return cleaned, display
    return None


def _extract_lastmod(meta: dict[str, Any]) -> str | None:
    extracted = extract_page_updated(meta)
    return extracted[0] if extracted is not None else None


def build_sitemap_xml(config: Config, pages: list[Page]) -> str | None:
    """Build deterministic ``sitemap.xml`` content when ``config.site_url`` is configured."""
    from xml.sax.saxutils import escape as xml_escape

    if not config.site_url:
        return None

    entries: list[Page] = [
        p
        for p in pages
        if not p.draft
        and not bool(p.meta.get("noindex", False))
        and p.out_rel != PurePosixPath("404.html")
    ]
    entries.sort(key=lambda p: p.out_rel.as_posix())

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for page in entries:
        loc = f"{config.site_url}{quote_posix_path(page.out_rel)}"
        lines.append("  <url>")
        lines.append(f"    <loc>{xml_escape(loc)}</loc>")
        lastmod = _extract_lastmod(page.meta)
        if lastmod is not None:
            lines.append(f"    <lastmod>{xml_escape(lastmod)}</lastmod>")
        lines.append("  </url>")
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def build_robots_txt(config: Config) -> str | None:
    """Build default ``robots.txt`` when ``config.site_url`` is set."""
    if not config.site_url:
        return None
    return f"User-agent: *\nAllow: /\nSitemap: {config.site_url}sitemap.xml\n"
