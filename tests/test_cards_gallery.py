"""Unit, integration, and realistic-corpus tests for Prompt 52 (cards & galleries)."""

from __future__ import annotations

import json
from pathlib import Path

from md2site.build import run_pipeline
from md2site.cli import main
from md2site.config import load_config
from md2site.diagnostics import MD2S007, MD2S021, MD2S025
from md2site.ext_gallery import normalize_gallery_dir, parse_gallery_params


def test_cards_non_link_nested_links_and_misuse(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "target.md").write_text("# Target\n", encoding="utf-8")
    (docs / "index.md").write_text(
        "# Cards\n\n"
        "::: cards cols=2\n\n"
        "- [Go](target.md) Desc with [nested](target.md) link.\n"
        "- Static card without link.\n\n"
        ":::\n\n"
        "::: cards\nNot a list\n:::\n",
        encoding="utf-8",
    )
    out = tmp_path / "_site"
    rc = main(["build", str(docs), "--out", str(out), "--quiet"])
    assert rc == 0

    idx_html = (out / "index.html").read_text(encoding="utf-8")
    assert 'class="cards" data-columns="2"' in idx_html
    assert 'class="card"' in idx_html
    assert "./target.html" in idx_html
    assert '<div class="card">' in idx_html
    assert 'class="component-fallback"' in idx_html

    res = run_pipeline(load_config(docs), write=False)
    assert any(d.code == MD2S025 for d in res.diagnostics)


def test_gallery_param_parser_and_path_normalization() -> None:
    spec, diags = parse_gallery_params('from="./artifacts/" group=status sort=date limit=5 cols=3')
    assert spec.from_dir == "./artifacts/"
    assert spec.group == "status"
    assert spec.sort == "date"
    assert spec.limit == 5
    assert spec.cols == 3
    assert diags == []

    _, bad_diags = parse_gallery_params("from=a bogus=1 group=bogus cols=99")
    assert len(bad_diags) == 3

    assert normalize_gallery_dir("./artifacts/") == ("artifacts", False)
    assert normalize_gallery_dir(r"a\b\c") == ("a/b/c", False)
    assert normalize_gallery_dir("../outside") == ("../outside", True)


def test_gallery_grouping_unicode_sorting_and_exclusions(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    (docs / "items" / "sub").mkdir(parents=True)
    (docs / "items" / "a.md").write_text(
        "---\ntitle: Alpha\norder: 2\ntags: [Café, Engineering]\n"
        "status: accepted\ndate: 2026-12-01\n---\n\n# Alpha\n\nUniqueAlphaDesc.\n",
        encoding="utf-8",
    )
    (docs / "items" / "sub" / "b.md").write_text(
        "---\ntitle: Beta\norder: 1\ntags: [cafe\u0301]\n"
        "status: wip\ndate: 2026-12-02\n---\n\n# Beta\n\nUniqueBetaDesc.\n",
        encoding="utf-8",
    )
    (docs / "items" / "c.md").write_text(
        "---\ntitle: Gamma\n---\n\n# Gamma\n\nUntagged.\n",
        encoding="utf-8",
    )
    (docs / "items" / "hidden.md").write_text(
        "---\ntitle: Secret\nhidden: true\ntags: [Engineering]\n---\n\n# Secret\n",
        encoding="utf-8",
    )
    (docs / "items" / "index.md").write_text(
        "# Items Gallery\n\n"
        "::: gallery from=items group=tag sort=order\n:::\n\n"
        "::: gallery from=items group=folder\n:::\n\n"
        "::: gallery from=items group=status\n:::\n\n"
        "::: gallery from=items group=none limit=2\n:::\n\n"
        "::: gallery from=../escape\n:::\n\n"
        "::: gallery from=empty_dir\n:::\n",
        encoding="utf-8",
    )

    out = tmp_path / "_site"
    rc = main(["build", str(docs), "--out", str(out), "--quiet"])
    assert rc == 0

    gal_html = (out / "items" / "index.html").read_text(encoding="utf-8")
    assert "Secret" not in gal_html
    # NFC + NFD "Café" / "cafe\u0301" merged under first spelling with count 2
    assert "Café" in gal_html
    assert 'class="gallery-count">2<' in gal_html
    assert 'class="badge badge-success">accepted<' in gal_html
    assert 'class="badge badge-warning">wip<' in gal_html
    assert 'class="gallery-empty"' in gal_html

    res = run_pipeline(load_config(docs), write=False)
    codes = {d.code for d in res.diagnostics}
    assert MD2S007 in codes
    assert MD2S025 in codes

    # Search index on gallery page includes card titles, NOT UniqueAlphaDesc
    gal_page = next(p for p in res.site.pages if p.rel.as_posix() == "items/index.md")
    assert "Alpha" in gal_page.text
    assert "UniqueAlphaDesc" not in gal_page.text

    # Backlinks excluded by default, inbound graph edge present
    alpha_page = next(p for p in res.site.pages if p.rel.as_posix() == "items/a.md")
    assert res.site.graph is not None
    assert gal_page.rel in res.site.graph.inbound_for(alpha_page.rel)
    assert "backlinks-panel" not in (out / "items" / "a.html").read_text(encoding="utf-8")


def test_gallery_backlinks_opt_in_and_500_cap(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    (docs / "many").mkdir(parents=True)
    for i in range(505):
        (docs / "many" / f"p{i:03d}.md").write_text(f"# P{i:03d}\n", encoding="utf-8")
    (docs / "index.md").write_text(
        "# Many\n\n::: gallery from=many group=none\n:::\n", encoding="utf-8"
    )
    (docs / "md2site.config.json").write_text(
        json.dumps({"gallery": {"backlinks_from_galleries": True}}),
        encoding="utf-8",
    )

    out = tmp_path / "_site"
    rc = main(["build", str(docs), "--out", str(out), "--quiet"])
    assert rc == 0

    idx_html = (out / "index.html").read_text(encoding="utf-8")
    assert idx_html.count('class="card"') == 500
    assert "backlinks-panel" in (out / "many" / "p000.html").read_text(encoding="utf-8")

    res = run_pipeline(load_config(docs), write=False)
    assert any(d.code == MD2S021 for d in res.diagnostics)


def test_realistic_artifact_corpus_gallery_counts(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    corpus_docs = repo_root / "tests" / "fixtures" / "artifacts_realistic" / "docs"
    out = tmp_path / "_site"
    rc = main(["build", str(corpus_docs), "--out", str(out), "--quiet"])
    assert rc == 0

    idx_html = (out / "index.html").read_text(encoding="utf-8")
    assert 'class="gallery"' in idx_html
    assert idx_html.count('class="card"') >= 10
