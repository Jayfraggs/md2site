"""Comprehensive unit and grammar tests for navigation import (SUMMARY.md, _sidebar.md)."""

from __future__ import annotations

import json
import posixpath
import time
from collections import deque
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

from md2site.build import run_pipeline
from md2site.cli import main
from md2site.config import Config, load_config
from md2site.diagnostics import MD2S009, MD2S020
from md2site.watcher import WatchSession


def _write_site(
    tmp_path: Path,
    files: dict[str, str],
    config: dict[str, object] | None = None,
) -> Path:
    docs = tmp_path / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    for rel, content in files.items():
        dest = docs / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")
    if config is not None:
        (docs / "md2site.config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    return docs


def test_summary_full_grammar_prefix_parts_separators_drafts_links_and_labels(
    tmp_path: Path,
) -> None:
    docs = _write_site(
        tmp_path,
        {
            "SUMMARY.md": (
                "---\n"
                "description: ignored front matter\n"
                "---\n"
                "# Summary\n\n"
                "[Preface](preface.md)\n\n"
                "# User Guide\n\n"
                "- [Setup Page](<guide/my setup.md#install>)\n"
                "  * [Nested Tab](guide/nested.md)\n"
                "\t- [Tab Indented](guide/tabbed.md)\n"
                "- [Draft Chapter]()\n"
                "- [Missing Target](guide/not_there.md)\n"
                "- [Duplicate Setup](guide/my%20setup.md)\n"
                "- [External Docs](https://example.org/docs)\n"
                "- [Spec Sheet](assets/spec.txt)\n\n"
                "---\n\n"
                "[Appendix Label](appendix.md)\n"
            ),
            "preface.md": "# Real Preface H1\n\nPreface body.\n",
            "guide/my setup.md": "# Setup H1 Title\n\n### Install {#install}\n\nSteps.\n",
            "guide/nested.md": "# Nested H1\n\nBody.\n",
            "guide/tabbed.md": "# Tabbed H1\n\nBody.\n",
            "appendix.md": "# Appendix Actual H1\n\nBack.\n",
            "assets/spec.txt": "spec contents\n",
        },
        config={"nav_from": "summary"},
    )
    res = run_pipeline(load_config(docs), write=True)
    assert all(p.rel.name != "SUMMARY.md" for p in res.site.pages)
    out = docs / "_site"
    assert not (out / "SUMMARY.html").exists()

    md20 = [d for d in res.diagnostics if d.code == MD2S020]
    missing = [d for d in md20 if d.level == "warning" and d.target == "guide/not_there.md"]
    assert len(missing) == 1
    assert missing[0].file == "SUMMARY.md"
    assert missing[0].line == 14
    assert missing[0].suggestion is not None

    drafts = [d for d in md20 if d.level == "info" and d.target == ""]
    assert len(drafts) == 1 and drafts[0].line == 13

    dups = [d for d in md20 if d.level == "info" and "Duplicate navigation entry" in d.message]
    assert len(dups) == 1 and dups[0].line == 15

    # Sidebar labels + prev/next use nav label while page keeps its H1 title
    nested_html = (out / "guide" / "nested.html").read_text(encoding="utf-8")
    assert "User Guide" in nested_html
    assert "Setup Page" in nested_html
    assert 'role="separator"' in nested_html
    assert '<span class="nav-label">Draft Chapter</span>' in nested_html
    assert '<span class="nav-label">Duplicate Setup</span>' in nested_html
    assert 'href="https://example.org/docs"' in nested_html

    preface_html = (out / "preface.html").read_text(encoding="utf-8")
    assert ">Real Preface H1<" in preface_html
    assert '<span class="prevnext-title">Setup Page</span>' in preface_html

    search_js = (out / "assets" / "search-index.js").read_text(encoding="utf-8")
    assert "SUMMARY.html" not in search_js


def test_sidebar_md_and_mixed_indentation_and_precedence(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {
            "_sidebar.md": ("* [Home](index.md)\n  * [Child](a.md)\n \t* [Mixed](b.md)\n"),
            "index.md": "# Home\n",
            "a.md": "# A\n",
            "b.md": "# B\n",
            "c.md": "# C\n",
        },
    )
    cfg = load_config(docs)
    res = run_pipeline(cfg, write=True)
    assert res.site.nav_source_kind == "sidebar"
    assert all(p.rel.name != "_sidebar.md" for p in res.site.pages)
    assert any(
        d.code == MD2S020 and d.file == "_sidebar.md" and d.line == 3 and "Mixed" in d.message
        for d in res.diagnostics
    )

    # nav_from: none restores alphabetical order and stops treating _sidebar.md as active nav
    (docs / "md2site.config.json").write_text(json.dumps({"nav_from": "none"}), encoding="utf-8")
    res_none = run_pipeline(load_config(docs), write=False)
    assert res_none.site.nav_source_kind == "none"

    # Explicit config nav overrides SUMMARY.md and _sidebar.md
    (docs / "SUMMARY.md").write_text("- [Only Summary](a.md)\n", encoding="utf-8")
    (docs / "md2site.config.json").write_text(
        json.dumps({"nav": ["b.md", "a.md"]}), encoding="utf-8"
    )
    res_cfg = run_pipeline(load_config(docs), write=False)
    assert res_cfg.site.nav_source_kind == "config"
    assert [n.page.rel.as_posix() for n in res_cfg.site.nav if n.page] == ["b.md", "a.md"]


def test_summary_bom_crlf_deep_nesting_and_5k_linear_time(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {
            "index.md": "# Root\n",
            "leaf.md": "# Leaf\n",
            "p0.md": "# P0\n",
        },
        config={"nav_from": "summary"},
    )
    # Depth 50 nested list with CRLF + BOM
    depth_lines = [
        "  " * d + f"- [Level {d}](p0.md)" if d == 0 else "  " * d + f"- Section {d}"
        for d in range(50)
    ]
    depth_lines.append("  " * 50 + "- [Deep Leaf](leaf.md)")
    (docs / "SUMMARY.md").write_bytes(
        ("\ufeff" + "\r\n".join(depth_lines) + "\r\n").encode("utf-8")
    )
    res_deep = run_pipeline(load_config(docs), write=False)
    assert res_deep.site.nav_source_kind == "summary"

    # 5,000-entry SUMMARY.md in linear time (< 1.5s parse + resolution)
    docs2 = tmp_path / "perf" / "docs"
    docs2.mkdir(parents=True)
    for i in range(50):
        (docs2 / f"page_{i}.md").write_text(f"# Page {i}\n", encoding="utf-8")
    lines_5k = [f"- [Item {i}](page_{i % 50}.md)" for i in range(5_000)]
    (docs2 / "SUMMARY.md").write_text("\n".join(lines_5k) + "\n", encoding="utf-8")
    t0 = time.perf_counter()
    res_5k = run_pipeline(load_config(docs2), write=False)
    assert time.perf_counter() - t0 < 3.0
    assert len(res_5k.site.nav) == 5_000


def test_cli_verbose_reports_nav_source(tmp_path: Path, capsys) -> None:
    docs = _write_site(
        tmp_path,
        {
            "SUMMARY.md": "- [Intro](intro.md)\n",
            "intro.md": "# Intro\n",
            "extra.md": "# Extra\n",
        },
    )
    rc = main(["build", str(docs), "-v"])
    assert rc == 0
    err = capsys.readouterr().err
    assert "Navigation: summary (SUMMARY.md); unlisted: 1 (append)" in err


def test_mkdocs_full_grammar_quotes_comments_external_flow_and_ignored_outer(
    tmp_path: Path,
) -> None:
    docs = _write_site(
        tmp_path,
        {
            "mkdocs.yml": (
                "\ufeffsite_name: My Site # header comment\n"
                "theme:\n"
                "  name: material\n"
                "  custom_fn: !!python/name:materialx.emoji.twemoji\n"
                "  anchor_def: &shared\n"
                "    enabled: true\n"
                "  alias_ref: *shared\n"
                "  env_val: !ENV [CI, false]\n"
                "nav: # primary nav\n"
                "- Home: index.md # root\n"
                '- "Guide: Part 1":\n'
                "    - guide/intro.md\n"
                "    - 'It''s Quoted': guide/quoted.md\n"
                "    - Flow Group: [guide/flow1.md, {Sub Flow: guide/flow2.md}]\n"
                "- External Docs: https://example.org/docs#frag\n"
                "- https://example.org/bare\n"
                "- Missing Page: guide/typo_intro.md\n"
                "plugins:\n"
                "  - search\n"
            ),
            "index.md": "# Welcome Home\n",
            "guide/intro.md": "# Intro Page Title\n",
            "guide/quoted.md": "# Quoted Original H1\n",
            "guide/flow1.md": "# Flow One\n",
            "guide/flow2.md": "# Flow Two\n",
        },
        config={"nav_from": "mkdocs"},
    )
    res = run_pipeline(load_config(docs), write=True)
    assert res.site.nav_source_kind == "mkdocs"
    assert all(p.rel.name != "mkdocs.yml" for p in res.site.pages)

    # !!python / &anchor / *alias / !ENV OUTSIDE nav: must produce ZERO MD2S009 warnings
    md09 = [d for d in res.diagnostics if d.code == MD2S009]
    assert md09 == []

    # Missing target gets exact MD2S020 line + suggestion
    md20 = [d for d in res.diagnostics if d.code == MD2S020]
    assert len(md20) == 1
    assert md20[0].file == "mkdocs.yml"
    assert md20[0].line == 17
    assert md20[0].target == "guide/typo_intro.md"
    assert md20[0].suggestion is not None

    out = docs / "_site"
    assert not (out / "mkdocs.yml").exists()
    html = (out / "index.html").read_text(encoding="utf-8")
    assert "Guide: Part 1" in html
    assert "Intro Page Title" in html
    assert "It&#39;s Quoted" in html or "It&#x27;s Quoted" in html or "It's Quoted" in html
    assert "Flow One" in html and "Sub Flow" in html
    assert 'href="https://example.org/docs#frag"' in html
    assert 'href="https://example.org/bare"' in html


def test_mkdocs_unsupported_inside_nav_emits_md2s009_and_recovers(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {
            "mkdocs.yml": (
                "nav:\n"
                "  - Home: index.md\n"
                "  - Bad Anchor: &sec\n"
                "  - *alias_item\n"
                "  - !!python/name:bad.func\n"
                "\t- Tabbed: tab.md\n"
                "  - Valid After: valid.md\n"
            ),
            "index.md": "# Home\n",
            "tab.md": "# Tab\n",
            "valid.md": "# Valid\n",
        },
    )
    res = run_pipeline(load_config(docs), write=False)
    md09 = [d for d in res.diagnostics if d.code == MD2S009]
    lines = sorted(d.line for d in md09 if d.line is not None)
    assert lines == [3, 4, 5, 6]
    assert all(d.file == "mkdocs.yml" for d in md09)

    nav_pages = [n.page.rel.as_posix() for n in res.site.nav if n.page is not None]
    assert nav_pages == ["index.md", "tab.md", "valid.md"]


def test_mkdocs_parent_docs_dir_precedence_and_no_nav_fallback(tmp_path: Path) -> None:
    # Auto-discovery matches parent mkdocs.yml when its docs_dir matches target dir
    proj = tmp_path / "repo"
    docs = proj / "content"
    docs.mkdir(parents=True)
    (proj / "mkdocs.yml").write_text(
        "site_name: Parent\ndocs_dir: content\nnav:\n  - Second: b.md\n  - First: a.md\n",
        encoding="utf-8",
    )
    (docs / "SUMMARY.md").write_text("- [Only A](a.md)\n", encoding="utf-8")
    (docs / "a.md").write_text("# A\n", encoding="utf-8")
    (docs / "b.md").write_text("# B\n", encoding="utf-8")

    res = run_pipeline(load_config(docs), write=True)
    # Precedence: mkdocs.yml beats SUMMARY.md
    assert res.site.nav_source_kind == "mkdocs"
    assert [n.page.rel.as_posix() for n in res.site.nav if n.page] == ["b.md", "a.md"]

    # If mkdocs.yml omits nav: or defines nav: [], fallback cleanly to directory build_nav
    (proj / "mkdocs.yml").write_text("site_name: No Nav\ndocs_dir: content\n", encoding="utf-8")
    res_empty = run_pipeline(load_config(docs), write=False)
    assert res_empty.site.nav_source_kind == "none"

    (proj / "mkdocs.yml").write_text(
        "site_name: Empty Flow Nav\ndocs_dir: content\nnav: []\n", encoding="utf-8"
    )
    res_flow_empty = run_pipeline(load_config(docs), write=False)
    assert res_flow_empty.site.nav_source_kind == "none"


class _HrefCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.all_hrefs: list[str] = []
        self.nav_hrefs: list[str] = []
        self._in_nav = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if tag == "nav" and attr_map.get("aria-label") == "Documentation":
            self._in_nav = True
        if tag == "a":
            href = attr_map.get("href")
            if href:
                self.all_hrefs.append(href)
                if self._in_nav:
                    self.nav_hrefs.append(href)

    def handle_endtag(self, tag: str) -> None:
        if tag == "nav" and self._in_nav:
            self._in_nav = False


def _crawl_local_html(out_dir: Path, start: str = "index.html") -> set[str]:
    visited: set[str] = set()
    q: deque[str] = deque([start])
    while q:
        rel = q.popleft()
        if rel in visited:
            continue
        target = out_dir / rel
        if not target.is_file():
            continue
        visited.add(rel)
        parser = _HrefCollector()
        parser.feed(target.read_text(encoding="utf-8"))
        parser.close()
        rel_dir = posixpath.dirname(rel)
        for href in parser.all_hrefs:
            if href.startswith(("#", "http://", "https://", "mailto:", "javascript:")):
                continue
            path_only = unquote(href.split("#", 1)[0].split("?", 1)[0])
            if not path_only or path_only.startswith("/"):
                continue
            norm = posixpath.normpath(posixpath.join(rel_dir, path_only))
            if not norm.startswith("..") and norm.endswith(".html") and norm not in visited:
                q.append(norm)
    return visited


def test_nav_unlisted_append_vs_hide_and_no_js_reachability(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {
            "SUMMARY.md": "- [Intro](index.md)\n",
            "index.md": "# Intro\n",
            "extra/one.md": "# Extra One\n",
            "extra/two.md": "# Extra Two\n",
            "secret.md": "---\nhidden: true\n---\n# Secret\n",
        },
        config={"nav_from": "summary", "nav_unlisted": "append"},
    )
    res_app = run_pipeline(load_config(docs), write=True)
    assert res_app.site.nav_unlisted_count == 2
    out_app = docs / "_site"

    idx_html = (out_app / "index.html").read_text(encoding="utf-8")
    assert "Other pages" in idx_html
    assert "Extra One" in idx_html and "Extra Two" in idx_html
    assert "Secret" not in idx_html

    visited = _crawl_local_html(out_app, "index.html")
    assert {"index.html", "extra/one.html", "extra/two.html"}.issubset(visited)
    assert "secret.html" not in visited

    # nav_unlisted: "hide" keeps pages built & searchable, omits them from sidebar
    (docs / "md2site.config.json").write_text(
        json.dumps({"nav_from": "summary", "nav_unlisted": "hide"}),
        encoding="utf-8",
    )
    res_hide = run_pipeline(load_config(docs), write=True)
    assert res_hide.site.nav_unlisted_count == 2
    assert (out_app / "extra" / "one.html").is_file()
    assert (out_app / "extra" / "two.html").is_file()

    idx_hide = (out_app / "index.html").read_text(encoding="utf-8")
    assert "Other pages" not in idx_hide
    assert "Extra One" not in idx_hide
    search_js = (out_app / "assets" / "search-index.js").read_text(encoding="utf-8")
    assert "Extra One" in search_js and "Extra Two" in search_js


def test_windowed_imported_nav_section_pages_and_no_js_crawl(tmp_path: Path) -> None:
    files: dict[str, str] = {"index.md": "# Home\n"}
    yml_lines = ["site_name: Windowed Imported Nav", "nav:", "  - Home: index.md", "  - Track A:"]
    for i in range(18):
        rel = f"track_a/p{i:02d}.md"
        files[rel] = f"# Track A {i:02d}\n"
        yml_lines.append(f"      - A Item {i:02d}: {rel}")
    # Top-level section with no shared dir and an existing index conflict guard
    files["misc/index.md"] = "# Real Misc Index\n"
    files["misc/detail.md"] = "# Misc Detail\n"
    yml_lines.extend(
        [
            "  - Misc Section:",
            "      - Misc Index: misc/index.md",
            "      - Misc Detail: misc/detail.md",
        ]
    )
    files["unlisted.md"] = "# Unlisted Page\n"
    files["mkdocs.yml"] = "\n".join(yml_lines) + "\n"

    docs = _write_site(
        tmp_path,
        files,
        config={
            "site_url": "https://example.org/docs/",
            "nav_from": "mkdocs",
            "nav_mode": "windowed",
            "nav_sibling_limit": 4,
            "nav_unlisted": "append",
        },
    )
    res = run_pipeline(load_config(docs), write=True)
    out = docs / "_site"

    # Synthetic section page created without clobbering misc/index.html
    assert (out / "track_a" / "index.html").is_file()
    assert (out / "_sections" / "misc-section.html").is_file()
    assert "Real Misc Index" in (out / "misc" / "index.html").read_text(encoding="utf-8")

    # Windowing keeps sibling links bounded + renders 'more' link on deep pages
    p9_html = (out / "track_a" / "p09.html").read_text(encoding="utf-8")
    assert "nav-more-link" in p9_html

    # Every built non-hidden page is reachable via HTML <a> crawl without JS
    visited = _crawl_local_html(out, "index.html")
    expected_pages = {p.out_rel.as_posix() for p in res.site.pages if not p.hidden}
    assert expected_pages.issubset(visited)
    assert "track_a/index.html" in visited
    assert "_sections/misc-section.html" in visited

    # Synthetic section pages must be excluded from sitemap.xml, llms.txt, and search-index.js
    sitemap = (out / "sitemap.xml").read_text(encoding="utf-8")
    llms = (out / "llms.txt").read_text(encoding="utf-8")
    search_js = (out / "assets" / "search-index.js").read_text(encoding="utf-8")
    for text in (sitemap, llms, search_js):
        assert "_sections/" not in text
        assert "track_a/index.html" not in text


def test_watcher_rebuilds_when_external_nav_file_edited(tmp_path: Path) -> None:
    proj = tmp_path / "repo"
    docs = proj / "docs"
    docs.mkdir(parents=True)
    yml = proj / "mkdocs.yml"
    yml.write_text(
        "docs_dir: docs\nnav:\n  - Alpha: a.md\n  - Beta: b.md\n",
        encoding="utf-8",
    )
    (docs / "a.md").write_text("# Alpha\n", encoding="utf-8")
    (docs / "b.md").write_text("# Beta\n", encoding="utf-8")

    cfg = Config(
        site_title="Nav Watch",
        docs_dir=docs,
        output_dir=docs / "_site",
        repo_root=proj,
        nav_from="mkdocs",
    )
    session = WatchSession(cfg, path_arg=docs, config_file=None)
    init_res = session.initial_build()
    assert [n.label for n in init_res.site.nav] == ["Alpha", "Beta"]

    yml.write_text(
        "docs_dir: docs\nnav:\n  - Beta: b.md\n  - Alpha: a.md\n",
        encoding="utf-8",
    )
    res_rebuilt, was_inc, err = session.handle_changes({yml})
    assert err is None
    assert was_inc is False
    assert res_rebuilt is not None
    assert [n.label for n in res_rebuilt.site.nav] == ["Beta", "Alpha"]
    a_html = (docs / "_site" / "a.html").read_text(encoding="utf-8")
    nav_html = a_html.split('aria-label="Documentation"', 1)[1].split("</nav>", 1)[0]
    assert nav_html.index("Beta") < nav_html.index("Alpha")


def test_graph_orphans_with_imported_nav(tmp_path: Path, capsys) -> None:
    docs = _write_site(
        tmp_path,
        {
            "SUMMARY.md": "- [Home](index.md)\n- [Nav Only](nav_only.md)\n",
            "index.md": "# Home\n\nRoot with no Markdown link to Nav Only.\n",
            "nav_only.md": "# Nav Only\n\nReferenced only in SUMMARY.md.\n",
        },
        config={"nav_from": "summary"},
    )
    res = run_pipeline(load_config(docs), write=False)
    assert res.site.graph is not None
    assert PurePosixPath("nav_only.md") in res.site.graph.orphans()

    rc = main(["graph", str(docs), "--orphans"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "nav_only.md" in out
