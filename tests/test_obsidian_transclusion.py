"""Unit tests for Obsidian transclusion, block IDs, and media/attachment embeds (Commit 1)."""

from __future__ import annotations

import json
from pathlib import Path

from md2site.build import run_pipeline
from md2site.config import Config, SearchConfig
from md2site.diagnostics import MD2S003, MD2S004, MD2S005, MD2S013, MD2S017
from md2site.markdown import make_engine, parse, render
from md2site.model import Page
from md2site.obsidian import _extract_heading_bounds


def _build(
    docs: Path, out: Path, *, obsidian: bool = True, cache: bool = False
) -> tuple[object, dict[str, str]]:
    from md2site.config import CacheConfig

    cfg = Config(
        docs_dir=docs,
        output_dir=out,
        repo_root=docs.parent,
        obsidian=obsidian,
        cache=CacheConfig(enabled=cache),
        search=SearchConfig(enabled=True),
    )
    res = run_pipeline(cfg, write=True)
    htmls = {
        p.relative_to(out).as_posix(): p.read_text(encoding="utf-8") for p in out.rglob("*.html")
    }
    return res, htmls


def test_block_ids_on_all_element_types_and_duplicates(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    md_text = (
        "# Heading Title ^hblk\n\n"
        "Paragraph text ^pblk\n\n"
        "- tight item ^liblk\n\n"
        "> Quoted text ^qblk\n\n"
        "| col1 | col2 |\n"
        "| --- | --- |\n"
        "| val1 | val2 ^rowblk |\n\n"
        "```python\nx = 1\n```\n"
        "^codeblk\n\n"
        "Another paragraph ^pblk\n"
    )
    (docs / "index.md").write_text(md_text, encoding="utf-8")
    (docs / "links.md").write_text(
        "# Links\n\n"
        "- [[index#^hblk]]\n"
        "- [[index#^pblk]]\n"
        "- [[index#^liblk]]\n"
        "- [[index#^qblk]]\n"
        "- [[index#^rowblk]]\n"
        "- [[index#^codeblk]]\n"
        "- [[#Local]]\n"
        "- [[#^localid]]\n\n"
        "## Local\n\n"
        "Local block ^localid\n",
        encoding="utf-8",
    )
    res, htmls = _build(docs, tmp_path / "_site")
    diags = res.diagnostics  # type: ignore[attr-defined]
    dup_diags = [d for d in diags if d.code == MD2S013]
    assert len(dup_diags) == 1
    assert "^pblk" in (dup_diags[0].target or "")

    idx_html = htmls["index.html"]
    for bid in ("^hblk", "^pblk", "^liblk", "^qblk", "^rowblk", "^codeblk"):
        assert f'id="{bid}"' in idx_html, bid
        assert f" {bid}" not in idx_html

    links_html = htmls["links.html"]
    assert 'href="./index.html#^rowblk"' in links_html
    assert 'href="#local"' in links_html
    assert 'href="#^localid"' in links_html
    assert not any(d.code == MD2S005 for d in diags)


def test_heading_extent_extraction_levels_setext_and_fences() -> None:
    eng = make_engine(Config(obsidian=True))
    src = (
        "Setext Top\n"
        "==========\n\n"
        "```markdown\n"
        "# Fake Heading Inside Fence\n"
        "```\n\n"
        "## Sub A\n\n"
        "### Nested\n"
        "nested A body\n\n"
        "## Sub B\n\n"
        "### Nested\n"
        "nested B body\n\n"
        "# Next Top\n"
    )
    bounds_top = _extract_heading_bounds(src, "Setext Top", eng)
    assert bounds_top == (0, len(src.splitlines()) - 1)

    bounds_b_nested = _extract_heading_bounds(src, "Sub B#Nested", eng)
    assert bounds_b_nested is not None
    sliced = "\n".join(src.splitlines()[bounds_b_nested[0] : bounds_b_nested[1]])
    assert "nested B body" in sliced
    assert "nested A body" not in sliced


def test_transclusion_relative_links_nested_heading_and_alias(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    sub = docs / "sub"
    sub.mkdir(parents=True)
    (sub / "pic.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (sub / "sibling.md").write_text("# Sibling\n", encoding="utf-8")
    (sub / "NoteA.md").write_text(
        "# Note A\n\n"
        "## Part One\n\n"
        "### Shared\n\n"
        "From Part One\n\n"
        "## Part Two\n\n"
        "### Shared\n\n"
        "See [sibling](./sibling.md) and ![pic](./pic.png) and [[#^leaf]].\n\n"
        "Leaf line ^leaf\n",
        encoding="utf-8",
    )
    (docs / "index.md").write_text(
        "# Home\n\n![[NoteA#Part Two#Shared|ignored alias]]\n\nLink [[NoteA#Part Two#Shared]]\n",
        encoding="utf-8",
    )
    res, htmls = _build(docs, tmp_path / "_site")
    assert res.diagnostics == []  # type: ignore[attr-defined]
    home = htmls["index.html"]
    assert 'data-source="sub/NoteA.md"' in home
    assert 'data-target="Part Two#Shared"' in home
    assert 'href="sub/sibling.html"' in home
    assert 'src="sub/pic.png"' in home
    assert 'href="sub/NoteA.html#^leaf"' in home
    assert "From Part One" not in home
    assert "ignored alias" not in home
    assert 'href="sub/NoteA.html#shared-1"' in home
    assert (tmp_path / "_site" / "sub" / "pic.png").is_file()


def test_transclusion_depth_cap_cycles_and_missing(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    for i in range(7):
        nxt = f"![[N{i + 1}]]" if i < 6 else "Leaf end"
        (docs / f"N{i}.md").write_text(f"# N{i}\n\n{nxt}\n", encoding="utf-8")
    (docs / "Missing.md").write_text(
        "# Missing\n\n![[Nope]]\n\n![[N6#NoHead]]\n\n![[N6#^noblock]]\n\n[[Nope]]\n",
        encoding="utf-8",
    )
    res, htmls = _build(docs, tmp_path / "_site")
    diags = res.diagnostics  # type: ignore[attr-defined]
    # Depth 5 cap triggers MD2S017 when N0 embeds down to N6
    assert any(
        d.code == MD2S017 and d.file == "N0.md" and "depth" in d.message.lower() for d in diags
    )
    # Plain link fallback in HTML for depth-exceeded N6 inside N0
    assert '<a href="./N6.html">N6</a>' in htmls["N0.html"]
    # Missing embed -> MD2S017; missing wikilink -> MD2S004
    m_diags = [d for d in diags if d.file == "Missing.md"]
    assert sum(1 for d in m_diags if d.code == MD2S017) == 3
    assert sum(1 for d in m_diags if d.code == MD2S004) == 1


def test_media_embeds_sizes_audio_video_pdf_and_ambiguity(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    (docs / "assets").mkdir(parents=True)
    (docs / "deep" / "sub").mkdir(parents=True)
    png = b"\x89PNG\r\n\x1a\n"
    (docs / "assets" / "photo.png").write_bytes(png)
    (docs / "assets" / "dup.png").write_bytes(png)
    (docs / "deep" / "sub" / "dup.png").write_bytes(png)
    (docs / "assets" / "sound.mp3").write_bytes(b"ID3")
    (docs / "assets" / "clip.mp4").write_bytes(b"mp4")
    (docs / "assets" / "manual.pdf").write_bytes(b"%PDF-1.4")
    (docs / "index.md").write_text(
        "# Media\n\n"
        "![[photo.png|300]]\n\n"
        "![[photo.png|300x200]]\n\n"
        "![[sound.mp3]]\n\n"
        "![[clip.mp4]]\n\n"
        "![[manual.pdf#page=4]]\n\n"
        "![[dup.png]]\n",
        encoding="utf-8",
    )
    res, htmls = _build(docs, tmp_path / "_site")
    ambig = [d for d in res.diagnostics if d.code == MD2S003]  # type: ignore[attr-defined]
    assert len(ambig) == 1
    assert "assets/dup.png" in ambig[0].message

    home = htmls["index.html"]
    assert 'width="300"' in home
    assert 'width="300" height="200"' in home
    assert '<audio controls src="assets/sound.mp3"></audio>' in home
    assert '<video controls src="assets/clip.mp4"></video>' in home
    assert 'href="assets/manual.pdf#page=4"' in home
    assert 'src="assets/dup.png"' in home
    assert (tmp_path / "_site" / "assets" / "manual.pdf").is_file()


def test_transcluded_text_not_indexed_twice_in_search_and_warm_cache_invalidates(
    tmp_path: Path,
) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "Source.md").write_text(
        "# Source\n\nUniqueSourceKeywordAlpha inside source.\n",
        encoding="utf-8",
    )
    (docs / "Host.md").write_text("# Host\n\n![[Source]]\n", encoding="utf-8")
    out = tmp_path / "_site"
    _res1, htmls1 = _build(docs, out, cache=True)
    assert "UniqueSourceKeywordAlpha" in htmls1["Host.html"]

    raw_js = (out / "assets" / "search-index.js").read_text(encoding="utf-8")
    entries = json.loads(raw_js.removeprefix("window.__MD2SITE_INDEX__=").removesuffix(";"))
    by_url = {e["u"]: e for e in entries}
    assert "UniqueSourceKeywordAlpha" in by_url["Source.html"]["b"]
    assert "UniqueSourceKeywordAlpha" not in by_url["Host.html"]["b"]

    # Edit Source.md body and verify warm cache rebuilds Host.html
    (docs / "Source.md").write_text(
        "# Source\n\nUpdatedBodyTokenBeta inside source.\n",
        encoding="utf-8",
    )
    _res2, htmls2 = _build(docs, out, cache=True)
    assert "UpdatedBodyTokenBeta" in htmls2["Host.html"]


def test_obsidian_false_leaves_block_ids_and_embeds_unchanged() -> None:
    cfg = Config(obsidian=False)
    eng = make_engine(cfg)
    p = Page(
        src=Path("a.md"),
        rel=Path("a.md"),  # type: ignore[arg-type]
        out_rel=Path("a.html"),  # type: ignore[arg-type]
        title="A",
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta={},
    )
    parse(p, "Hello ^blk1\n", eng)
    out = render(p, eng)
    assert "<p>Hello ^blk1</p>" in out
