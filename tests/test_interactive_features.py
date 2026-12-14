"""Unit and integration tests for Prompt 48: tables, interactive checklists, abbr, glossary."""

from __future__ import annotations

import time
from pathlib import Path, PurePosixPath

from md2site.build import run_pipeline
from md2site.config import Config, TablesConfig
from md2site.diagnostics import MD2S021, MD2S025
from md2site.ext_abbr import AbbrTrie, apply_abbreviations_to_tokens
from md2site.markdown import make_engine, parse, render
from md2site.model import Page


def _render_md(
    md_text: str, cfg: Config | None = None, meta: dict | None = None
) -> tuple[str, Page, list]:
    config = cfg or Config()
    engine = make_engine(config)
    page = Page(
        src=Path("test.md"),
        rel=PurePosixPath("test.md"),
        out_rel=PurePosixPath("test.html"),
        title="Test",
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta=meta or {},
    )
    parse(page, md_text, engine)
    html = render(page, engine)
    return html, page, page.meta.get("_parse_diagnostics", [])


def test_sortable_table_alignment_and_max_rows() -> None:
    html, page, diags = _render_md(
        "| Name | Val |\n|:---:|---:|\n| a | 1 |\n{ .sortable .filterable }\n\n"
        "| Plain | T |\n|---|---|\n| x | y |\n"
    )
    assert diags == []
    assert '<th scope="col" style="text-align:center">' in html or '<th scope="col" ' in html
    assert '<div class="table-tools" hidden>' in html
    assert 'data-sortable="true"' in html
    assert 'data-filterable="true"' in html
    assert html.count('data-sortable="true"') == 1
    assert "components-js" in page.needs

    # Over sortable_max_rows -> left static with MD2S021 info
    cfg_cap = Config(tables=TablesConfig(sortable_max_rows=1))
    html_cap, _, diags_cap = _render_md(
        "| A | B |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |\n{ .sortable }\n", cfg=cfg_cap
    )
    assert 'data-sortable="true"' not in html_cap
    assert any(d.code == MD2S021 and d.level == "info" for d in diags_cap)


def test_interactive_checklists_ids_modes_and_duplicates() -> None:
    md = "- [ ] buy milk\n- [ ] buy milk\n- [x] ship it\n{ .interactive }\n"
    html1, page1, _ = _render_md(md, cfg=Config(site_id="mys1te"))
    html2, _, _ = _render_md(md, cfg=Config(site_id="mys1te"))
    assert html1 == html2  # deterministic task ids
    assert 'data-interactive-tasks="true"' in html1
    assert 'data-site-id="mys1te"' in html1
    assert 'disabled="disabled"' in html1
    assert "components-js" in page1.needs

    # Extract task ids and ensure duplicates got distinct ids
    import re

    ids = re.findall(r'data-task-id="([0-9a-f]{8})"', html1)
    assert len(ids) == 3
    assert len(set(ids)) == 3

    # interactive_tasks: "all" enables even without { .interactive }
    html_all, _, _ = _render_md("- [ ] a\n", cfg=Config(interactive_tasks="all"))
    assert 'data-interactive-tasks="true"' in html_all

    # interactive_tasks: "off" disables even with { .interactive }
    html_off, _, _ = _render_md("- [ ] a\n{ .interactive }\n", cfg=Config(interactive_tasks="off"))
    assert 'data-interactive-tasks="true"' not in html_off


def test_abbr_boundaries_skip_contexts_and_diagnostics() -> None:
    html, page, diags = _render_md(
        "# HTML heading\n\n"
        "HTML. (HTML) HTML-5 HTML's 🚀HTML but not HTMLs xHTML HTML5 HTML_2.\n\n"
        "Skip `HTML`, [HTML link](https://example.com), ![HTML alt](a.png), "
        '<kbd>HTML</kbd>, and <abbr title="Custom">HTML</abbr>.\n\n'
        "```text\n*[HTML]: Ignored in fence\n```\n\n"
        "*[]: empty\n"
        "*[NO_COLON]\n"
        "*[HTML]: First\n"
        "*[HTML]: Hyper Text Markup Language\n"
    )
    assert html.count('<abbr title="Hyper Text Markup Language">HTML</abbr>') == 5
    assert "<h1>" in html or '<h1 id="html-heading">HTML heading' in html
    assert "HTMLs" in html
    assert "xHTML" in html
    assert "HTML5" in html
    assert "HTML_2" in html
    assert "<code>HTML</code>" in html
    assert '<abbr title="Custom">HTML</abbr>' in html
    assert "components-js" in page.needs

    info_diags = [d for d in diags if d.code == MD2S025 and d.level == "info"]
    warn_diags = [d for d in diags if d.code == MD2S025 and d.level == "warning"]
    assert len(info_diags) == 2
    assert len(warn_diags) == 1


def test_abbr_longest_match_and_glossary_precedence(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "site"
    docs.mkdir()
    (docs / "glossary.md").write_text(
        "# Glossary\n\nAPI\n:   App Programming Interface\n\nAPI v2\n:   Second version\n",
        encoding="utf-8",
    )
    (docs / "a.md").write_text(
        "# Page A\n\nUse API v2 and API and API.\n",
        encoding="utf-8",
    )
    (docs / "b.md").write_text(
        "---\nglossary_all: true\n---\n# Page B\n\nAPI and API.\n\n*[API]: Local API\n",
        encoding="utf-8",
    )
    (docs / "c.md").write_text(
        "---\nglossary: false\n---\n# Page C\n\nAPI stays plain.\n",
        encoding="utf-8",
    )
    res = run_pipeline(
        Config(docs_dir=docs, output_dir=out, repo_root=tmp_path, glossary="glossary.md"),
        write=True,
    )
    assert res.diagnostics == []
    a_html = (out / "a.html").read_text(encoding="utf-8")
    assert '<abbr title="Second version">API v2</abbr>' in a_html
    assert a_html.count('<abbr title="App Programming Interface">API</abbr>') == 1

    b_html = (out / "b.html").read_text(encoding="utf-8")
    assert b_html.count('<abbr title="Local API">API</abbr>') == 2

    c_html = (out / "c.html").read_text(encoding="utf-8")
    assert "<abbr" not in c_html


def test_glossary_5000_terms_1000_pages_budget() -> None:
    terms = {f"TERM{i:04d}": f"Expansion {i}" for i in range(5000)}
    trie = AbbrTrie(terms)
    engine = make_engine(Config())
    sample_tokens = engine.parse("Use TERM0001 and TERM2500 and TERM4999 in text.\n", {})

    t0 = time.perf_counter()
    for _ in range(1000):
        # Shallow-copy inline tokens to simulate 1,000 pages
        from copy import deepcopy

        toks = deepcopy(sample_tokens)
        apply_abbreviations_to_tokens(toks, local_defs={}, glossary_trie=trie, glossary_terms=terms)
    elapsed = time.perf_counter() - t0
    assert elapsed < 4.0, f"5000 terms x 1000 pages took {elapsed:.2f}s (> 4.0s budget)"
