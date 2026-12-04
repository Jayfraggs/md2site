"""Unit tests for recursive Markdown scanning and navigation building."""

from __future__ import annotations

import os
from pathlib import Path, PurePosixPath

from md2site.config import Config
from md2site.nav import breadcrumbs, build_nav, flatten
from md2site.scanner import scan


def _make_config(docs_dir: Path, **kwargs: object) -> Config:
    defaults: dict[str, object] = {
        "docs_dir": docs_dir,
        "output_dir": docs_dir / "_site",
        "repo_root": docs_dir,
    }
    defaults.update(kwargs)
    return Config(**defaults)  # type: ignore[arg-type]


def test_scan_and_nav_ordering_nesting_and_flags(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Home\n", encoding="utf-8")
    (docs / "02_cli.md").write_text("# CLI Usage\n", encoding="utf-8")
    (docs / "01_intro.md").write_text("---\norder: 10\n---\n# Intro\n", encoding="utf-8")
    (docs / "hidden.md").write_text("---\nhidden: true\n---\n# Secret\n", encoding="utf-8")
    (docs / "draft.md").write_text("---\ndraft: true\n---\n# WIP\n", encoding="utf-8")

    guide = docs / "01_guide"
    guide.mkdir()
    (guide / "index.md").write_text("---\norder: 1\n---\n# Guide Home\n", encoding="utf-8")
    (guide / "README.md").write_text("# Guide Readme\n", encoding="utf-8")
    (guide / "02_advanced.md").write_text("# Advanced\n", encoding="utf-8")
    (guide / "01_setup.md").write_text("# Setup\n", encoding="utf-8")

    # Excluded directories and output dir inside docs
    for skip in (".git", ".hidden_dir", "node_modules", ".venv", "__pycache__", "_site"):
        d = docs / skip
        d.mkdir()
        (d / "ignored.md").write_text("# Should Not Appear\n", encoding="utf-8")

    (docs / "private").mkdir()
    (docs / "private" / "note.md").write_text("# Excluded Glob\n", encoding="utf-8")
    (docs / "scratch.tmp.md").write_text("# Excluded File Glob\n", encoding="utf-8")

    cfg = _make_config(docs, exclude=("private/**", "*.tmp.md"))
    pages, diags = scan(cfg)

    rels = [p.rel.as_posix() for p in pages]
    assert "draft.md" not in rels
    assert "hidden.md" in rels
    assert "private/note.md" not in rels
    assert "scratch.tmp.md" not in rels
    assert all(not r.startswith((".git", ".hidden_dir", "_site")) for r in rels)

    # guide/index.md vs guide/README.md emits MD2S008
    assert any(d.code == "MD2S008" and d.file == "01_guide/README.md" for d in diags)

    # Including drafts exposes draft.md
    pages_with_drafts, _ = scan(cfg, include_drafts=True)
    assert any(p.rel.as_posix() == "draft.md" for p in pages_with_drafts)

    nav = build_nav(pages)
    # Root index first, then Guide (order=1), then 01_intro (order=10), then 02_cli (no order)
    assert [n.label for n in nav] == ["Home", "Guide Home", "Intro", "CLI Usage"]
    guide_node = nav[1]
    assert guide_node.is_dir is True
    assert guide_node.page is not None
    assert guide_node.page.out_rel == PurePosixPath("01_guide/index.html")
    # README.md fell back to README.html so it is a child alongside Setup and Advanced
    assert [c.label for c in guide_node.children] == ["Setup", "Advanced", "Guide Readme"]

    flat = flatten(nav)
    assert [p.title for p in flat] == [
        "Home",
        "Guide Home",
        "Setup",
        "Advanced",
        "Guide Readme",
        "Intro",
        "CLI Usage",
    ]
    assert all(p.rel.as_posix() != "hidden.md" for p in flat)

    setup_page = guide_node.children[0].page
    assert setup_page is not None
    assert breadcrumbs(nav, setup_page) == [
        ("Guide Home", guide_node.page),
        ("Setup", setup_page),
    ]


def test_scan_symlinks_and_collisions_and_determinism(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    outside = tmp_path / "shared.md"
    outside.write_text("# Shared Note\n", encoding="utf-8")

    (docs / "a.md").write_text("# A MD\n", encoding="utf-8")
    (docs / "a.markdown").write_text("# A Markdown\n", encoding="utf-8")
    os.symlink(outside, docs / "linked.md")
    # Symlinked directory loop back to docs
    os.symlink(docs, docs / "loop_dir")

    cfg = _make_config(docs)
    pages1, diags1 = scan(cfg)
    nav1 = build_nav(pages1)
    pages2, diags2 = scan(cfg)
    nav2 = build_nav(pages2)

    assert [p.rel.as_posix() for p in pages1] == ["a.markdown", "a.md", "linked.md"]
    assert any(d.code == "MD2S008" and d.file == "a.md" for d in diags1)
    assert pages1 == pages2
    assert diags1 == diags2
    assert nav1 == nav2
