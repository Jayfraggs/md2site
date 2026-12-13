"""Unit tests for Obsidian syntax: tags, comments, foldable callouts, canvas, queries."""

from __future__ import annotations

import shutil
from pathlib import Path, PurePosixPath

from md2site.build import run_pipeline
from md2site.config import CacheConfig, Config, SearchConfig
from md2site.diagnostics import MD2S016
from md2site.graph import graph_to_dict
from md2site.markdown import make_engine, parse, render
from md2site.model import Page


def _build(
    docs: Path,
    out: Path,
    *,
    obsidian: bool = True,
    cache: bool = False,
    jobs: int = 1,
    graph: bool = True,
    tags: bool = True,
    search: bool = True,
) -> tuple[object, dict[str, str]]:
    cfg = Config(
        docs_dir=docs,
        output_dir=out,
        repo_root=docs.parent,
        obsidian=obsidian,
        jobs=jobs,
        cache=CacheConfig(enabled=cache),
        search=SearchConfig(enabled=search),
        backlinks=graph,
        tags=tags,
    )
    res = run_pipeline(cfg, write=True)
    htmls = {
        p.relative_to(out).as_posix(): p.read_text(encoding="utf-8") for p in out.rglob("*.html")
    }
    return res, htmls


def test_inline_tags_matrix_hierarchy_and_search_index(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir()
    (docs / "index.md").write_text(
        "---\n"
        "tag: fm-single\n"
        "tags: [project/alpha, plain]\n"
        "aliases: [HomeAlias]\n"
        "---\n\n"
        "# Home\n\n"
        "Recognized: #tag #nested/tag #deep/sub/tag #tag-with-dash #café (#paren) #2026/notes.\n\n"
        "Rejected: #123 #42-1 #1/2 foo#bar `#in-code` https://example.com/#frag "
        '[link](other.md#sec) <span data-x="#in-html">x</span>\n\n'
        "```python\n"
        "# #in-fence\n"
        "```\n",
        encoding="utf-8",
    )
    (docs / "other.md").write_text("# Other\n\n## Sec\n\nBody.\n", encoding="utf-8")

    res, htmls = _build(docs, out)
    page_by_rel = {p.rel.as_posix(): p for p in res.site.pages}
    idx_page = page_by_rel["index.md"]

    # Expected expanded tag set (front-matter + inline + parent segments)
    expected_tags = {
        "fm-single",
        "project",
        "project/alpha",
        "plain",
        "tag",
        "nested",
        "nested/tag",
        "deep",
        "deep/sub",
        "deep/sub/tag",
        "tag-with-dash",
        "café",
        "paren",
        "2026",
        "2026/notes",
    }
    assert expected_tags.issubset(set(idx_page.tags))
    for rejected in ("123", "42-1", "1/2", "bar", "in-code", "frag", "sec", "in-html", "in-fence"):
        assert rejected not in idx_page.tags

    # Inline tag anchors in rendered HTML
    idx_html = htmls["index.html"]
    assert 'class="tag"' in idx_html
    assert 'href="tags/project-alpha.html"' in idx_html or 'href="tags/nested-tag.html"' in idx_html
    assert 'href="tags/nested-tag.html"' in idx_html
    assert 'href="tags/deep-sub-tag.html"' in idx_html
    assert 'href="tags/2026-notes.html"' in idx_html

    # Tag index pages generated for parents and leaves
    assert "tags/index.html" in htmls
    assert "tags/nested.html" in htmls
    assert "tags/nested-tag.html" in htmls
    assert "tags/deep.html" in htmls
    assert "tags/deep-sub.html" in htmls
    assert "tags/deep-sub-tag.html" in htmls
    assert "tags/project.html" in htmls
    assert "tags/project-alpha.html" in htmls
    assert "tags/fm-single.html" in htmls

    # Search index carries keywords ("k") including tags & parent tags & aliases
    from md2site.search import build_index as build_search_index

    search_docs = build_search_index(res.site)
    home_entry = next(d for d in search_docs if d["u"] == "index.html")
    kw_text = (
        " ".join(home_entry.get("k", []))
        if isinstance(home_entry.get("k"), list)
        else str(home_entry.get("k", ""))
    )
    for token in ("nested/tag", "nested", "project/alpha", "project", "fm-single"):
        assert token in kw_text
    assert "HomeAlias" in home_entry.get("a", [])


def test_obsidian_comments_stripping_line_numbers_and_escapes(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir()

    (docs / "target.md").write_text(
        "# Target\n\nVisible %%secret inside target%% text.\n",
        encoding="utf-8",
    )
    (docs / "main.md").write_text(
        "# Main\n\n"
        "Inline %%gone%% kept.\n\n"
        "Adjacent %%first%%%%second%% here.\n\n"
        "Nested look %% secret_outer %% kept_between %% secret_inner %% end.\n\n"
        "Multi\n"
        "%%\n"
        "line two\n"
        "line three\n"
        "%%\n"
        "after.\n\n"
        "| col1 | col2 |\n"
        "| --- | --- |\n"
        "| a %%secret_table_cell%% b | c |\n\n"
        "Escaped \\%%literal\\%% and inline `%%code%%`.\n\n"
        "```md\n"
        "%%fenced%%\n"
        "```\n\n"
        "![[target]]\n\n"
        "[broken](missing_after_multiline.md)\n",
        encoding="utf-8",
    )

    res, htmls = _build(docs, out)
    main_html = htmls["main.html"]

    assert "gone" not in main_html
    assert "first" not in main_html
    assert "second" not in main_html
    assert "secret_outer" not in main_html
    assert "secret_inner" not in main_html
    assert "kept_between" in main_html
    assert "line two" not in main_html
    assert "line three" not in main_html
    assert "secret_table_cell" not in main_html
    assert "secret inside target" not in main_html
    assert "Visible" in main_html
    assert "%%literal%%" in main_html
    assert "%%code%%" in main_html
    assert "%%fenced%%" in main_html

    # Multi-line comment must preserve subsequent line numbers for diagnostics
    missing_diags = [d for d in res.site.diagnostics if d.target == "missing_after_multiline.md"]
    assert len(missing_diags) == 1
    assert missing_diags[0].line == 28


def test_unterminated_obsidian_comment_emits_info_and_leaves_literal(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir()
    (docs / "index.md").write_text(
        "# Unterminated\n\nHello %% never closed\nStill literal\n", encoding="utf-8"
    )

    res, htmls = _build(docs, out)
    html = htmls["index.html"]
    assert "%% never closed" in html
    assert "Hello" in html
    infos = [d for d in res.site.diagnostics if d.code == MD2S016 and d.level == "info"]
    assert len(infos) == 1
    assert "comment" in infos[0].message.lower()


def test_foldable_custom_nested_callouts_and_inline_features(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir()
    (docs / "index.md").write_text(
        "# Callouts\n\n"
        "> [!note]- Collapsed Note\n"
        "> Hidden by default with ==highlight== and $x^2$ and [^fn1].\n"
        ">\n"
        "> > [!tip]+ Inner Open Tip\n"
        "> > - [x] Done task\n\n"
        "> [!custom_type] Custom Title\n"
        "> Custom body.\n\n"
        "[^fn1]: Footnote body.\n",
        encoding="utf-8",
    )

    _res, htmls = _build(docs, out)
    html = htmls["index.html"]

    assert '<details class="callout callout-note" data-callout="note">' in html
    assert "Collapsed Note" in html
    assert '<details class="callout callout-tip" data-callout="tip" open>' in html
    assert "Inner Open Tip" in html
    assert 'data-callout="custom_type"' in html
    assert "Custom Title" in html
    assert "<mark>highlight</mark>" in html
    assert "footnote" in html.lower()
    assert "checkbox" in html or "task-list" in html
    assert "x^2" in html


def test_canvas_and_unsupported_query_fences_emit_md2s016_info(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir()
    (docs / "board.canvas").write_text('{"nodes":[],"edges":[]}', encoding="utf-8")
    (docs / "index.md").write_text(
        "# Queries\n\n"
        "```dataview\nTABLE file.name FROM #tag\n```\n\n"
        "```tasks\nnot done\n```\n\n"
        "```query\npath:notes\n```\n",
        encoding="utf-8",
    )

    res, htmls = _build(docs, out)
    info_diags = [d for d in res.site.diagnostics if d.code == MD2S016 and d.level == "info"]
    msgs = "\n".join(d.message.lower() for d in info_diags)
    assert "canvas" in msgs
    assert "dataview" in msgs
    assert "tasks" in msgs
    assert "query" in msgs

    html = htmls["index.html"]
    assert "TABLE file.name FROM #tag" in html
    assert "not done" in html
    assert "path:notes" in html


def test_graph_embed_edge_type_and_backlink_type(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir()
    (docs / "index.md").write_text("# Index\n\n![[target]]\n\n[[linked]]\n", encoding="utf-8")
    (docs / "target.md").write_text("# Target\n\nBody.\n", encoding="utf-8")
    (docs / "linked.md").write_text("# Linked\n\nBody.\n", encoding="utf-8")

    res, htmls = _build(docs, out, graph=True)
    gdict = graph_to_dict(res.site)

    embed_edges = [e for e in gdict["edges"] if e.get("type") == "embed"]
    assert len(embed_edges) == 1
    assert embed_edges[0]["source"] == "index.md"
    assert embed_edges[0]["target"] == "target.md"

    link_edges = [e for e in gdict["edges"] if e["target"] == "linked.md"]
    assert len(link_edges) == 1
    assert "type" not in link_edges[0]

    assert 'data-backlink-type="embed"' in htmls["target.html"]
    assert 'data-backlink-type="embed"' not in htmls["linked.html"]


def test_parallel_and_warm_cache_preserve_inline_tags(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir()
    (docs / "index.md").write_text("# Home\n\nSee [[note1]] #root/tag.\n", encoding="utf-8")
    for i in range(1, 5):
        (docs / f"note{i}.md").write_text(f"# Note {i}\n\nTagged #grp/sub{i}.\n", encoding="utf-8")

    res1, htmls1 = _build(docs, out, cache=True, jobs=4)
    assert "tags/grp-sub1.html" in htmls1
    assert "tags/root-tag.html" in htmls1

    # Warm cache rebuild
    res2, htmls2 = _build(docs, out, cache=True, jobs=4)
    by_rel2 = {p.rel.as_posix(): p for p in res2.site.pages}
    assert "grp/sub1" in by_rel2["note1.md"].tags
    assert "grp" in by_rel2["note1.md"].tags
    assert "root/tag" in by_rel2["index.md"].tags
    assert htmls1["tags/grp-sub1.html"] == htmls2["tags/grp-sub1.html"]
    assert res1.site.diagnostics == res2.site.diagnostics


def test_obsidian_false_keeps_non_obsidian_fixture_byte_identical(tmp_path: Path) -> None:
    fixture_docs = Path(__file__).resolve().parent / "fixtures" / "site_full" / "docs"
    docs_copy = tmp_path / "docs"
    shutil.copytree(fixture_docs, docs_copy)

    out_default = tmp_path / "_site_default"
    out_explicit = tmp_path / "_site_explicit"

    cfg_a = Config(docs_dir=docs_copy, output_dir=out_default, repo_root=tmp_path)
    cfg_b = Config(docs_dir=docs_copy, output_dir=out_explicit, repo_root=tmp_path, obsidian=False)
    assert cfg_a.obsidian is False

    run_pipeline(cfg_a, write=True)
    run_pipeline(cfg_b, write=True)

    files_a = {
        p.relative_to(out_default).as_posix(): p.read_bytes()
        for p in sorted(out_default.rglob("*"))
        if p.is_file() and ".md2site-cache/" not in p.relative_to(out_default).as_posix()
    }
    files_b = {
        p.relative_to(out_explicit).as_posix(): p.read_bytes()
        for p in sorted(out_explicit.rglob("*"))
        if p.is_file() and ".md2site-cache/" not in p.relative_to(out_explicit).as_posix()
    }
    assert files_a == files_b

    # Also verify %% and #tag are NOT stripped/parsed as Obsidian syntax when obsidian=False
    engine = make_engine(Config(docs_dir=docs_copy, obsidian=False))

    p = Page(
        src=docs_copy / "t.md",
        rel=PurePosixPath("t.md"),
        out_rel=PurePosixPath("t.html"),
        title="t",
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta={},
    )
    parse(p, "Keep %%comments%% and #notatag.\n", engine, body_line_offset=0)
    rendered = render(p, engine)
    assert "%%comments%%" in rendered
    assert 'class="tag"' not in rendered
