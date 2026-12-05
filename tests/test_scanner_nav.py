"""Unit tests for recursive Markdown scanning and navigation building."""

from __future__ import annotations

import json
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


def test_explicit_nav_override_ordering_labels_breadcrumbs_and_diagnostics(tmp_path: Path) -> None:
    from md2site.build import run_pipeline
    from md2site.config import load_config

    docs = tmp_path / "docs"
    (docs / "guide").mkdir(parents=True)
    (docs / "ref").mkdir(parents=True)

    (docs / "index.md").write_text("---\norder: 100\n---\n# Home Title\n", encoding="utf-8")
    (docs / "01_first.md").write_text("---\norder: 1\n---\n# First Page\n", encoding="utf-8")
    (docs / "02_second.md").write_text("---\norder: 2\n---\n# Second Page\n", encoding="utf-8")
    (docs / "unlisted.md").write_text(
        "# Unlisted Extra\n\nStill built and searchable.\n", encoding="utf-8"
    )
    (docs / "guide" / "index.md").write_text("# Guide Root\n", encoding="utf-8")
    (docs / "guide" / "a.md").write_text("# Guide A\n", encoding="utf-8")
    (docs / "guide" / "b.md").write_text("# Guide B\n", encoding="utf-8")
    (docs / "ref" / "cli.md").write_text("# CLI Docs\n", encoding="utf-8")

    (docs / "md2site.config.json").write_text(
        json.dumps(
            {
                "nav": [
                    {"label": "Custom Start", "page": "02_second.md"},
                    "index.md",
                    "guide/",
                    {"label": "Manual Group", "children": ["ref/cli.md", "01_first.md"]},
                ]
            }
        ),
        encoding="utf-8",
    )

    cfg = load_config(docs)
    res = run_pipeline(cfg, write=True)
    assert res.diagnostics == []
    assert [n.label for n in res.site.nav] == [
        "Custom Start",
        "Home Title",
        "Guide Root",
        "Manual Group",
    ]
    assert [c.label for c in res.site.nav[2].children] == ["Guide A", "Guide B"]
    assert [p.rel.as_posix() for p in flatten(res.site.nav)] == [
        "02_second.md",
        "index.md",
        "guide/index.md",
        "guide/a.md",
        "guide/b.md",
        "ref/cli.md",
        "01_first.md",
    ]

    # Active ancestor <details open>, aria-current="page", and prev/next follow explicit nav
    cli_html = (docs / "_site" / "ref" / "cli.html").read_text(encoding="utf-8")
    assert '<details class="nav-group" open>' in cli_html
    assert 'aria-current="page"' in cli_html
    assert 'href="../01_first.html"' in cli_html  # next page in explicit nav

    # Custom label updates nav/breadcrumb without mutating <title> / <h1>
    second_html = (docs / "_site" / "02_second.html").read_text(encoding="utf-8")
    assert "<title>Second Page — Project Documentation</title>" in second_html
    assert ">Custom Start</a>" in second_html

    # Unlisted page is still compiled and included in search index, and breadcrumbs work
    unlisted_page = res.site.by_rel[PurePosixPath("unlisted.md")]
    assert (docs / "_site" / "unlisted.html").is_file()
    assert breadcrumbs(res.site.nav, unlisted_page) == [("Unlisted Extra", unlisted_page)]
    search_js = (docs / "_site" / "assets" / "search-index.js").read_text(encoding="utf-8")
    assert "Unlisted Extra" in search_js


def test_explicit_nav_missing_target_emits_diagnostic(tmp_path: Path) -> None:
    from md2site.build import run_pipeline
    from md2site.config import load_config

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "setup.md").write_text("# Setup\n", encoding="utf-8")
    (docs / "md2site.config.json").write_text(
        json.dumps({"nav": ["setup.md", "setp.md", "missing_dir/"]}),
        encoding="utf-8",
    )

    cfg = load_config(docs)
    res = run_pipeline(cfg, write=False)
    assert len(res.diagnostics) == 2
    assert all(d.code == "MD2S001" for d in res.diagnostics)
    by_target = {d.target: d for d in res.diagnostics}
    assert by_target["setp.md"].suggestion == "setup.md"
    assert [n.label for n in res.site.nav] == ["Setup"]
