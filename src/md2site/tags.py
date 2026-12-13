"""Tag indexing, deterministic slug deduplication, and synthetic tag HTML bodies."""

from __future__ import annotations

import html
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath

from md2site.config import Config
from md2site.diagnostics import MD2S008
from md2site.model import Diagnostic, Page
from md2site.paths import rel_url
from md2site.slug import _base_slug


@dataclass(frozen=True)
class TagInfo:
    """Metadata and member pages for a single normalized tag."""

    name: str
    slug: str
    out_rel: PurePosixPath
    pages: tuple[Page, ...]


@dataclass(frozen=True)
class TagIndex:
    """Deterministic collection of site tags and generated tag index paths."""

    tags: tuple[TagInfo, ...]
    by_name: dict[str, TagInfo]
    index_out_rel: PurePosixPath | None


def _tag_sort_key(name: str) -> tuple[str, str]:
    return (name.casefold(), name)


def build_tag_index(
    pages: Sequence[Page],
    config: Config,
    diagnostics: list[Diagnostic],
) -> TagIndex:
    """Collect front-matter tags across non-draft pages and assign unique slugs."""
    if not config.tags:
        return TagIndex(tags=(), by_name={}, index_out_rel=None)

    has_any_tag = False
    for page in pages:
        if not page.draft and page.tags:
            has_any_tag = True
            break
    if not has_any_tag:
        return TagIndex(tags=(), by_name={}, index_out_rel=None)

    grouped: dict[str, list[Page]] = defaultdict(list)
    seen_page_tag: set[tuple[str, str]] = set()
    existing_out_rel_strs = {p.out_rel.as_posix() for p in pages}

    for page in sorted(pages, key=lambda p: p.rel.as_posix()):
        if page.draft or not page.tags:
            continue
        rel_str = page.rel.as_posix()
        for raw_tag in page.tags:
            clean = raw_tag.strip()
            if not clean:
                continue
            key = (clean, rel_str)
            if key in seen_page_tag:
                continue
            seen_page_tag.add(key)
            grouped[clean].append(page)

    if not grouped:
        return TagIndex(tags=(), by_name={}, index_out_rel=None)

    used_slugs: set[str] = set()
    tag_infos: list[TagInfo] = []
    by_name: dict[str, TagInfo] = {}

    for name in sorted(grouped, key=_tag_sort_key):
        member_pages = tuple(
            sorted(grouped[name], key=lambda p: (p.title.casefold(), p.rel.as_posix()))
        )
        base = _base_slug(name.replace("/", "-")) or "tag"
        candidate = base
        counter = 2
        collided = False
        while candidate in used_slugs or f"tags/{candidate}.html" in existing_out_rel_strs:
            collided = True
            candidate = f"{base}-{counter}"
            counter += 1
        used_slugs.add(candidate)

        out_rel = PurePosixPath(f"tags/{candidate}.html")
        if collided:
            diagnostics.append(
                Diagnostic(
                    level="warning",
                    code=MD2S008,
                    file=member_pages[0].rel.as_posix(),
                    line=None,
                    message=f"Tag slug collision for '{name}'; mapped to '{out_rel.as_posix()}'",
                    target=name,
                    suggestion=out_rel.as_posix(),
                )
            )

        info = TagInfo(
            name=name,
            slug=candidate,
            out_rel=out_rel,
            pages=member_pages,
        )
        tag_infos.append(info)
        by_name[name] = info

    tags_index_rel = PurePosixPath("tags/index.html")
    index_out_rel = None if "tags/index.html" in existing_out_rel_strs else tags_index_rel

    return TagIndex(
        tags=tuple(tag_infos),
        by_name=by_name,
        index_out_rel=index_out_rel,
    )


def page_tag_links(page: Page, tag_index: TagIndex) -> list[dict[str, str]]:
    """Build deterministic ``{label, href}`` tag chip descriptors for a page."""
    if not tag_index.by_name or not page.tags:
        return []
    chips: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in page.tags:
        clean = raw.strip()
        if not clean or clean in seen:
            continue
        info = tag_index.by_name.get(clean)
        if info is None:
            continue
        seen.add(clean)
        chips.append({"label": info.name, "href": rel_url(page.out_rel, info.out_rel)})
    return chips


def render_tags_index_body(tag_index: TagIndex, from_out: PurePosixPath) -> str:
    """Render HTML article body listing all site tags and page counts."""
    lines = ["<h1>Tags</h1>", '<ul class="tags-index-list">']
    for info in tag_index.tags:
        href = html.escape(rel_url(from_out, info.out_rel), quote=True)
        label = html.escape(info.name, quote=True)
        count = len(info.pages)
        noun = "page" if count == 1 else "pages"
        lines.append(
            f'  <li><a class="tag-chip" href="{href}">{label}</a> '
            f'<span class="tag-count">({count} {noun})</span></li>'
        )
    lines.append("</ul>")
    return "\n".join(lines) + "\n"


def render_tag_detail_body(
    info: TagInfo,
    from_out: PurePosixPath,
    index_out_rel: PurePosixPath | None,
) -> str:
    """Render HTML article body listing pages matching a single tag."""
    safe_name = html.escape(info.name, quote=True)
    lines = [f"<h1>Tag: {safe_name}</h1>"]
    if index_out_rel is not None:
        all_href = html.escape(rel_url(from_out, index_out_rel), quote=True)
        lines.append(f'<p class="tags-back"><a href="{all_href}">All tags</a></p>')
    lines.append('<ul class="tag-pages-list">')
    for page in info.pages:
        href = html.escape(rel_url(from_out, page.out_rel), quote=True)
        title = html.escape(page.title or page.rel.as_posix(), quote=True)
        lines.append(f'  <li><a href="{href}">{title}</a></li>')
    lines.append("</ul>")
    return "\n".join(lines) + "\n"


__all__ = [
    "TagIndex",
    "TagInfo",
    "build_tag_index",
    "page_tag_links",
    "render_tag_detail_body",
    "render_tags_index_body",
]
