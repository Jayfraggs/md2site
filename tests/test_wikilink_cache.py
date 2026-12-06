"""Unit tests for wikilink and embed resolution memoization and nearest tie-breaking."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from md2site.model import Page
from md2site.wikilinks import (
    build_embed_index,
    build_wikilink_index,
    resolve_wikilink_embed,
    resolve_wikilink_page,
)


def _page(rel: str, *, title: str = "", aliases: tuple[str, ...] = ()) -> Page:
    rel_p = PurePosixPath(rel)
    out_p = rel_p.with_suffix(".html")
    return Page(
        src=Path(f"/docs/{rel}"),
        rel=rel_p,
        out_rel=out_p,
        title=title or rel_p.stem,
        order=None,
        hidden=False,
        draft=False,
        aliases=aliases,
        tags=(),
        meta={},
        headings=[],
        tokens=[],
        text="",
    )


def test_wikilink_resolution_memoized_and_preserves_nearest_tiebreak() -> None:
    pages = [
        _page("guide/a.md"),
        _page("guide/b.md"),
        _page("guide/sub/common.md"),
        _page("api/common.md"),
        _page("common.md"),
    ]
    index = build_wikilink_index(pages)

    winner1, others1, mis1 = resolve_wikilink_page(pages[0], "common", index)
    assert winner1 is pages[2]
    assert others1 == ["common.md", "api/common.md"]
    assert mis1 is None
    assert (".", "common") not in index.resolve_cache
    assert ("guide", "common") in index.resolve_cache

    # Mutating returned others list must not corrupt cached result, and sibling page hits cache
    others1.append("tampered.md")
    winner2, others2, mis2 = resolve_wikilink_page(pages[1], "common", index)
    assert winner2 is pages[2]
    assert others2 == ["common.md", "api/common.md"]
    assert mis2 is None

    # Root-level page resolves to root common.md first
    winner3, others3, _ = resolve_wikilink_page(pages[4], "common", index)
    assert winner3 is pages[4]
    assert others3 == ["api/common.md", "guide/sub/common.md"]


def test_embed_index_memoization_and_tiebreak() -> None:
    docs_files = [
        PurePosixPath("assets/logo.png"),
        PurePosixPath("guide/assets/logo.png"),
    ]
    embed_idx = build_embed_index(docs_files)
    guide_page = _page("guide/intro.md")
    other_guide_page = _page("guide/other.md")

    winner1, others1, mis1 = resolve_wikilink_embed(
        guide_page, "logo.png", docs_files, embed_index=embed_idx
    )
    assert winner1 == PurePosixPath("guide/assets/logo.png")
    assert others1 == ["assets/logo.png"]
    assert mis1 is None
    assert ("guide", "logo.png") in embed_idx.resolve_cache

    others1.append("tampered.png")
    winner2, others2, mis2 = resolve_wikilink_embed(
        other_guide_page, "logo.png", docs_files, embed_index=embed_idx
    )
    assert winner2 == PurePosixPath("guide/assets/logo.png")
    assert others2 == ["assets/logo.png"]
    assert mis2 is None
