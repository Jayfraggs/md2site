"""Tests for backlinks, edit links, git_dates, and tags."""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import subprocess
from pathlib import Path, PurePosixPath

import pytest

try:
    from hypothesis import given, settings
    from hypothesis import strategies as st

    _HAS_HYPOTHESIS = True
except ImportError:  # pragma: no cover - optional [stress] extra
    _HAS_HYPOTHESIS = False

from md2site.build import run_pipeline
from md2site.config import Config, load_config
from md2site.gitdates import collect_git_dates
from md2site.graph import build_link_graph
from md2site.model import Page, Site
from md2site.nav import build_nav
from md2site.render import RenderSession, render_page
from md2site.search import build_index
from md2site.tags import build_tag_index, render_tag_detail_body, render_tags_index_body


def test_backlinks_cap_details_and_5000_hub_html_bound(tmp_path: Path) -> None:
    cfg = Config(
        docs_dir=tmp_path, output_dir=tmp_path / "_site", repo_root=tmp_path, backlinks=True
    )
    hub = Page(
        src=tmp_path / "hub.md",
        rel=PurePosixPath("hub.md"),
        out_rel=PurePosixPath("hub.html"),
        title="Hub Page",
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta={},
    )
    spokes = [
        Page(
            src=tmp_path / f"p{i:04d}.md",
            rel=PurePosixPath(f"p{i:04d}.md"),
            out_rel=PurePosixPath(f"p{i:04d}.html"),
            title=f"Spoke {i}",
            order=None,
            hidden=False,
            draft=False,
            aliases=(),
            tags=(),
            meta={},
        )
        for i in range(5000)
    ]
    all_pages = [hub, *spokes]
    edges = [(s.rel, hub.rel) for s in spokes]
    site = Site(
        config=cfg,
        pages=all_pages,
        nav=build_nav(all_pages),
        by_rel={p.rel: p for p in all_pages},
        assets=[],
        diagnostics=[],
        graph=build_link_graph(all_pages, edges),
    )
    session = RenderSession.create(site)
    hub_html = render_page(site, hub, "<h1>Hub Page</h1>", session=session)

    assert "Backlinks (5000)" in hub_html
    assert "Show 4980 more backlinks" in hub_html
    assert "Showing first 120 of 5000 backlinks." in hub_html
    assert len(hub_html.encode("utf-8")) < 25_000

    # Zero-inbound page omits backlinks panel; backlinks=False suppresses it too.
    spoke_html = render_page(site, spokes[0], "<h1>Spoke 0</h1>", session=session)
    assert "backlinks-panel" not in spoke_html

    cfg_off = Config(
        docs_dir=tmp_path, output_dir=tmp_path / "_site", repo_root=tmp_path, backlinks=False
    )
    site_off = Site(
        config=cfg_off,
        pages=all_pages,
        nav=site.nav,
        by_rel=site.by_rel,
        assets=[],
        diagnostics=[],
        graph=site.graph,
    )
    assert "backlinks-panel" not in render_page(site_off, hub, "<h1>Hub Page</h1>")


def test_edit_links_template_remote_derived_and_opt_out(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    sub = docs / "guide"
    sub.mkdir(parents=True)
    (docs / "index.md").write_text("# Home\n", encoding="utf-8")
    (sub / "my guide.md").write_text("# My Guide\n", encoding="utf-8")
    (docs / "locked.md").write_text("---\nedit: false\n---\n\n# Locked\n", encoding="utf-8")

    # 1. Derived from remote_repo_url + remote_branch
    (docs / "md2site.config.json").write_text(
        json.dumps(
            {
                "remote_repo_url": "https://github.com/org/repo",
                "remote_branch": "develop",
                "repo_root": "..",
            }
        ),
        encoding="utf-8",
    )
    res = run_pipeline(load_config(docs), write=True)
    guide_html = (res.site.config.output_dir / "guide" / "my guide.html").read_text(
        encoding="utf-8"
    )
    assert 'href="https://github.com/org/repo/edit/develop/docs/guide/my%20guide.md"' in guide_html
    assert 'target="_blank" rel="noopener"' in guide_html
    locked_html = (res.site.config.output_dir / "locked.html").read_text(encoding="utf-8")
    assert "edit-page-link" not in locked_html

    # 2. Explicit edit_url template with {path}
    (docs / "md2site.config.json").write_text(
        json.dumps(
            {
                "edit_url": "https://gitlab.com/org/repo/-/edit/main/{path}",
                "repo_root": "..",
            }
        ),
        encoding="utf-8",
    )
    res2 = run_pipeline(load_config(docs), write=True)
    guide_html2 = (res2.site.config.output_dir / "guide" / "my guide.html").read_text(
        encoding="utf-8"
    )
    assert 'href="https://gitlab.com/org/repo/-/edit/main/docs/guide/my%20guide.md"' in guide_html2

    # 3. Non-HTTP scheme blocked safely
    (docs / "md2site.config.json").write_text(
        json.dumps({"edit_url": "javascript:alert(1)/{path}"}),
        encoding="utf-8",
    )
    res3 = run_pipeline(load_config(docs), write=True)
    idx_html3 = (res3.site.config.output_dir / "index.html").read_text(encoding="utf-8")
    assert "edit-page-link" not in idx_html3


def test_git_dates_single_pass_sitemap_and_disabled_no_subprocess(
    tmp_path: Path, monkeypatch
) -> None:
    repo = tmp_path / "gitrepo"
    docs = repo / "docs"
    docs.mkdir(parents=True)
    p_a = docs / "a.md"
    p_b = docs / "b.md"
    p_override = docs / "override.md"
    p_a.write_text("# A\n", encoding="utf-8")
    p_b.write_text("# B\n", encoding="utf-8")
    p_override.write_text("---\nupdated: 2026-01-02\n---\n\n# Override\n", encoding="utf-8")

    env_base = os.environ.copy()
    env_base.update(
        {
            "GIT_AUTHOR_NAME": "Tester",
            "GIT_AUTHOR_EMAIL": "tester@example.com",
            "GIT_COMMITTER_NAME": "Tester",
            "GIT_COMMITTER_EMAIL": "tester@example.com",
        }
    )

    subprocess.run(["git", "init"], cwd=repo, check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["git", "add", "docs/a.md"], cwd=repo, check=True, stdout=subprocess.DEVNULL)
    env1 = {
        **env_base,
        "GIT_AUTHOR_DATE": "2024-03-10T08:00:00+00:00",
        "GIT_COMMITTER_DATE": "2024-03-10T08:00:00+00:00",
    }
    subprocess.run(
        ["git", "commit", "-m", "add a"],
        cwd=repo,
        env=env1,
        check=True,
        stdout=subprocess.DEVNULL,
    )

    subprocess.run(
        ["git", "add", "docs/b.md", "docs/override.md"],
        cwd=repo,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    env2 = {
        **env_base,
        "GIT_AUTHOR_DATE": "2025-07-22T15:30:00+00:00",
        "GIT_COMMITTER_DATE": "2025-07-22T15:30:00+00:00",
    }
    subprocess.run(
        ["git", "commit", "-m", "add b and override"],
        cwd=repo,
        env=env2,
        check=True,
        stdout=subprocess.DEVNULL,
    )

    (docs / "md2site.config.json").write_text(
        json.dumps({"site_url": "https://docs.example.com", "git_dates": True}),
        encoding="utf-8",
    )
    res = run_pipeline(load_config(docs), write=True)
    out = res.site.config.output_dir
    html_a = (out / "a.html").read_text(encoding="utf-8")
    html_ovr = (out / "override.html").read_text(encoding="utf-8")
    sitemap = (out / "sitemap.xml").read_text(encoding="utf-8")

    assert '<time datetime="2024-03-10T08:00:00Z">2024-03-10</time>' in html_a
    assert '<time datetime="2026-01-02">2026-01-02</time>' in html_ovr
    assert "<lastmod>2024-03-10T08:00:00Z</lastmod>" in sitemap
    assert "<lastmod>2025-07-22T15:30:00Z</lastmod>" in sitemap
    assert "<lastmod>2026-01-02</lastmod>" in sitemap

    # Non-git directory with git_dates=True falls back silently
    no_git_docs = tmp_path / "plain"
    no_git_docs.mkdir()
    (no_git_docs / "index.md").write_text("# Plain\n", encoding="utf-8")
    (no_git_docs / "md2site.config.json").write_text(
        json.dumps({"git_dates": True}), encoding="utf-8"
    )
    res_plain = run_pipeline(load_config(no_git_docs), write=True)
    assert res_plain.diagnostics == []

    # Ensure zero git subprocesses are spawned when git_dates=False
    def _forbid_popen(*args, **kwargs):
        raise AssertionError("git subprocess must not be invoked when git_dates=False")

    monkeypatch.setattr(subprocess, "Popen", _forbid_popen)
    cfg_off = Config(docs_dir=docs, output_dir=out, repo_root=repo, git_dates=False)
    assert collect_git_dates(cfg_off, res.site.pages) == {}


def test_tags_index_detail_collisions_search_and_absent_when_unused(tmp_path: Path) -> None:
    # 1. Absent when no tags exist anywhere
    docs_empty = tmp_path / "no_tags"
    docs_empty.mkdir()
    (docs_empty / "index.md").write_text("# Home\n", encoding="utf-8")
    res_empty = run_pipeline(load_config(docs_empty), write=True)
    assert not (res_empty.site.config.output_dir / "tags").exists()

    # 2. Tags index, detail, chips, search inclusion, and slug collision diagnostic
    docs = tmp_path / "with_tags"
    sub = docs / "guide"
    sub.mkdir(parents=True)
    (docs / "index.md").write_text("---\ntags: [C++, guides]\n---\n\n# Home\n", encoding="utf-8")
    (sub / "intro.md").write_text(
        "---\ntags: [C, guides]\n---\n\n# Guide Intro\n", encoding="utf-8"
    )

    res = run_pipeline(load_config(docs), write=True)
    out = res.site.config.output_dir
    assert (out / "tags" / "index.html").is_file()
    assert (out / "tags" / "c.html").is_file()
    assert (out / "tags" / "c-2.html").is_file()
    assert (out / "tags" / "guides.html").is_file()
    assert any(d.code == "MD2S008" for d in res.diagnostics)

    idx_html = (out / "index.html").read_text(encoding="utf-8")
    intro_html = (out / "guide" / "intro.html").read_text(encoding="utf-8")
    assert 'href="tags/guides.html"' in idx_html
    assert 'href="../tags/guides.html"' in intro_html
    assert 'class="tag-chip"' in idx_html

    guides_tag_html = (out / "tags" / "guides.html").read_text(encoding="utf-8")
    assert 'href="../guide/intro.html"' in guides_tag_html
    assert 'href="./index.html"' in guides_tag_html

    search_entries = build_index(res.site)
    urls = {e["u"] for e in search_entries}
    assert "tags/index.html" in urls
    assert "tags/guides.html" in urls

    # Excluded from sitemap.xml and llms.txt
    assert "tags/" not in (out / "llms.txt").read_text(encoding="utf-8")


def test_tags_disabled_by_config(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("---\ntags: [Alpha]\n---\n\n# Home\n", encoding="utf-8")
    (docs / "md2site.config.json").write_text(json.dumps({"tags": False}), encoding="utf-8")
    res = run_pipeline(load_config(docs), write=True)
    assert not (res.site.config.output_dir / "tags").exists()
    assert "tag-chip" not in (res.site.config.output_dir / "index.html").read_text(encoding="utf-8")


if _HAS_HYPOTHESIS:

    @settings(max_examples=40, deadline=None)
    @given(raw_tag=st.text(min_size=1, max_size=40))
    def test_tags_html_attribute_escaping_property(raw_tag: str) -> None:
        stripped = raw_tag.strip()
        if not stripped:
            return
        cfg = Config()
        page = Page(
            src=Path("/tmp/a.md"),
            rel=PurePosixPath("a.md"),
            out_rel=PurePosixPath("a.html"),
            title='Page "<title>"',
            order=None,
            hidden=False,
            draft=False,
            aliases=(),
            tags=(raw_tag,),
            meta={"updated": dt.date(2026, 1, 1)},
        )
        diags = []
        idx = build_tag_index([page], cfg, diags)
        if not idx.tags:
            return
        info = idx.tags[0]
        escaped = html.escape(stripped, quote=True)
        idx_body = render_tags_index_body(idx, PurePosixPath("tags/index.html"))
        detail_body = render_tag_detail_body(info, info.out_rel, idx.index_out_rel)
        assert escaped in idx_body
        assert escaped in detail_body
        assert "<script" not in idx_body.lower()
        assert "<script" not in detail_body.lower()
else:

    @pytest.mark.skip(reason="hypothesis not installed")
    def test_tags_html_attribute_escaping_property() -> None:
        pass


def test_lightbox_config_attribute_and_js_size_budget(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Home\n", encoding="utf-8")
    res_on = run_pipeline(load_config(docs), write=True)
    assert 'data-lightbox="true"' in (res_on.site.config.output_dir / "index.html").read_text(
        encoding="utf-8"
    )

    (docs / "md2site.config.json").write_text(json.dumps({"lightbox": False}), encoding="utf-8")
    res_off = run_pipeline(load_config(docs), write=True)
    assert 'data-lightbox="false"' in (res_off.site.config.output_dir / "index.html").read_text(
        encoding="utf-8"
    )

    static_js = Path(__file__).resolve().parent.parent / "src" / "md2site" / "static" / "js"
    app_js = (static_js / "app.js").read_text(encoding="utf-8")
    search_js = (static_js / "search.js").read_text(encoding="utf-8")
    assert "initLightbox" in app_js and "initAnchorCopy" in app_js
    assert "Link copied" in app_js
    assert "isEditableTarget" in search_js
    assert len(app_js.encode("utf-8")) < 17_000


def test_search_js_tag_scoring_via_node() -> None:
    import shutil

    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    search_js = (
        Path(__file__).resolve().parent.parent / "src" / "md2site" / "static" / "js" / "search.js"
    )
    script = f"""
const {{ searchEntries }} = require({json.dumps(str(search_js))});
const entries = [
  {{ t: "Guide", u: "guide.html", h: [], b: "plain body", k: ["security", "oauth"] }},
  {{ t: "Other", u: "other.html", h: [], b: "plain body", k: ["basics"] }}
];
const hits = searchEntries(entries, "oauth");
console.log(JSON.stringify(hits.map(h => h.url)));
"""
    proc = subprocess.run([node, "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(proc.stdout) == ["guide.html"]
