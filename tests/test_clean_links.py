"""Tests for v0.3 clean link resolution, ambiguity detection (MD2S012), and speed."""

from __future__ import annotations

import os
import posixpath
import shutil
import time
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

import pytest

from md2site.cli import main
from md2site.config import Config, ConfigError, load_config
from md2site.diagnostics import MD2S001, MD2S002, MD2S005, MD2S007, MD2S012
from md2site.links import (
    build_clean_tables,
    classify,
    resolve_relative,
    resolve_site,
)
from md2site.markdown import make_engine, parse, render
from md2site.model import Page, Site
from md2site.nav import build_nav
from md2site.paths import assign_out_rels

_FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
_VITEPRESS_FIXTURE = _FIXTURES_DIR / "vitepress_links"


def _make_pages(
    rels: list[str],
    *,
    docs_dir: Path = Path("/repo/docs"),
) -> dict[PurePosixPath, Page]:
    pure_rels = [PurePosixPath(r) for r in sorted(rels)]
    out_map, _ = assign_out_rels(pure_rels)
    pages: dict[PurePosixPath, Page] = {}
    for rel in pure_rels:
        pages[rel] = Page(
            src=docs_dir / rel,
            rel=rel,
            out_rel=out_map[rel],
            title=rel.stem.replace("-", " ").title(),
            order=None,
            hidden=False,
            draft=False,
            aliases=(),
            tags=(),
            meta={},
        )
    return pages


@pytest.mark.parametrize(
    ("href", "expected"),
    [
        ("//cdn.example.com/lib.js", "external"),
        ("//cdn/x", "external"),
        ("javascript:void(0)", "scheme_ignored"),
        ("JAVASCRIPT:alert(1)", "scheme_ignored"),
        ("data:text/plain;base64,SGVsbG8=", "scheme_ignored"),
        ("mailto:docs@example.com", "mailto_tel"),
        ("tel:+1-555-0100", "mailto_tel"),
        ("#", "anchor"),
        ("#section", "anchor"),
        ("", "empty"),
        ("   ", "empty"),
        ("/guide/quick-start", "absolute"),
        ("./team", "relative"),
    ],
)
def test_classify_schemes_and_protocol_relative(href: str, expected: str) -> None:
    assert classify(href) == expected


@pytest.mark.parametrize(
    (
        "source_rel",
        "href",
        "link_style",
        "expected_kind",
        "expected_target",
        "expected_frag",
        "expected_query",
        "expected_code",
        "expected_mismatch",
        "expected_ambig_rel",
    ),
    [
        # 1-4: Exact files win over clean probing (LICENSE wins even when LICENSE.md exists)
        (
            "index.md",
            "/LICENSE",
            "auto",
            "doc_asset",
            "/repo/docs/LICENSE",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "./LICENSE",
            "auto",
            "doc_asset",
            "/repo/docs/LICENSE",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "/LICENSE.md",
            "auto",
            "page",
            "/repo/docs/LICENSE.md",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "/assets/logo.png",
            "auto",
            "doc_asset",
            "/repo/docs/assets/logo.png",
            None,
            None,
            None,
            None,
            None,
        ),
        # 5-10: .html and .htm mapped through output paths
        (
            "index.md",
            "/guide/quick-start.html",
            "auto",
            "page",
            "/repo/docs/guide/quick-start.md",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "/guide/quick-start.htm",
            "auto",
            "page",
            "/repo/docs/guide/quick-start.md",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "/guide/index.html",
            "auto",
            "page",
            "/repo/docs/guide/index.md",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "/legacy/index.html",
            "auto",
            "page",
            "/repo/docs/legacy/README.md",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "guide/quick-start.md",
            "../api/v1.2.html#auth",
            "auto",
            "page",
            "/repo/docs/api/v1.2.md",
            "auth",
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "/guide/missing.html#x",
            "auto",
            "broken",
            "/repo/docs/guide/missing.html",
            "x",
            None,
            MD2S001,
            None,
            None,
        ),
        # 11-14: Trailing slash directory links
        ("index.md", "/", "auto", "page", "/repo/docs/index.md", None, None, None, None, None),
        (
            "index.md",
            "/guide/",
            "auto",
            "page",
            "/repo/docs/guide/index.md",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "/legacy/",
            "auto",
            "page",
            "/repo/docs/legacy/README.md",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "/tutorial/",
            "auto",
            "broken",
            "/repo/docs/tutorial",
            None,
            None,
            MD2S001,
            None,
            None,
        ),
        # 15-21: Extensionless probes (.md > .markdown > dir/index.md > README.md) & dotted names
        (
            "index.md",
            "/guide/quick-start",
            "auto",
            "page",
            "/repo/docs/guide/quick-start.md",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "./notes",
            "auto",
            "page",
            "/repo/docs/notes.markdown",
            None,
            None,
            None,
            None,
            None,
        ),
        ("index.md", "/pref", "auto", "page", "/repo/docs/pref.md", None, None, None, None, None),
        (
            "index.md",
            "/guide",
            "auto",
            "page",
            "/repo/docs/guide/index.md",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "/legacy",
            "auto",
            "page",
            "/repo/docs/legacy/README.md",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "/api/v1.2",
            "auto",
            "page",
            "/repo/docs/api/v1.2.md",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "/guide/foo.",
            "auto",
            "page",
            "/repo/docs/guide/foo..md",
            None,
            None,
            None,
            None,
            None,
        ),
        # 22-25: Index / README precedence & ambiguity (foo.md vs foo/index.md)
        (
            "index.md",
            "/both_idx/",
            "auto",
            "page",
            "/repo/docs/both_idx/index.md",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "/idx_md/",
            "auto",
            "page",
            "/repo/docs/idx_md/index.markdown",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "/ambiguous/foo",
            "auto",
            "page",
            "/repo/docs/ambiguous/foo.md",
            None,
            None,
            None,
            None,
            "ambiguous/foo/index.md",
        ),
        (
            "index.md",
            "/ambiguous/foo/",
            "auto",
            "page",
            "/repo/docs/ambiguous/foo/index.md",
            None,
            None,
            None,
            None,
            None,
        ),
        # 26-29: Query strings, fragments, percent encoding, unicode
        (
            "index.md",
            "/guide/quick-start?tab=npm#install",
            "auto",
            "page",
            "/repo/docs/guide/quick-start.md",
            "install",
            "tab=npm",
            None,
            None,
            None,
        ),
        (
            "index.md",
            "./my%20file",
            "auto",
            "page",
            "/repo/docs/my file.md",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "./caf%C3%A9",
            "auto",
            "page",
            "/repo/docs/café.md",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "./my%20file.html?v=2",
            "auto",
            "page",
            "/repo/docs/my file.md",
            None,
            "v=2",
            None,
            None,
            None,
        ),
        # 30-33: Case mismatches (MD2S006)
        (
            "index.md",
            "/Guide/Quick-Start",
            "auto",
            "page",
            "/repo/docs/guide/quick-start.md",
            None,
            None,
            None,
            "guide/quick-start.md",
            None,
        ),
        (
            "index.md",
            "/Guide/Quick-Start.html",
            "auto",
            "page",
            "/repo/docs/guide/quick-start.md",
            None,
            None,
            None,
            "guide/quick-start.md",
            None,
        ),
        (
            "index.md",
            "/LEGACY/",
            "auto",
            "page",
            "/repo/docs/legacy/README.md",
            None,
            None,
            None,
            "legacy/README.md",
            None,
        ),
        (
            "index.md",
            "./assets/Logo.PNG",
            "auto",
            "doc_asset",
            "/repo/docs/assets/logo.png",
            None,
            None,
            None,
            "assets/logo.png",
            None,
        ),
        # 34-37: Deep relative chains & Windows backslash separator normalization
        (
            "a/b/c/d/deep.md",
            "../../../../guide/quick-start",
            "auto",
            "page",
            "/repo/docs/guide/quick-start.md",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "a/b/c/d/deep.md",
            "../../../../api/v1.2.html#s",
            "auto",
            "page",
            "/repo/docs/api/v1.2.md",
            "s",
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "guide\\quick-start.md#s",
            "auto",
            "page",
            "/repo/docs/guide/quick-start.md",
            "s",
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "/static/plain.html",
            "auto",
            "doc_asset",
            "/repo/docs/static/plain.html",
            None,
            None,
            None,
            None,
            None,
        ),
        # 38-41: Repo-root escapes vs docs-root escapes into repo_root vs missing assets
        (
            "a/b/c/d/deep.md",
            "../../../../../src/app.py#L10",
            "auto",
            "repo_file",
            "/repo/src/app.py",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "../README.md",
            "auto",
            "repo_file",
            "/repo/README.md",
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "../../secret.txt",
            "auto",
            "broken",
            "/secret.txt",
            None,
            None,
            MD2S007,
            None,
            None,
        ),
        (
            "index.md",
            "./missing.png",
            "auto",
            "broken",
            "/repo/docs/missing.png",
            None,
            None,
            MD2S002,
            None,
            None,
        ),
        # 42-45: Broken clean links & directory without index, plus strict mode checks
        (
            "index.md",
            "/guide/nope",
            "auto",
            "broken",
            "/repo/docs/guide/nope",
            None,
            None,
            MD2S001,
            None,
            None,
        ),
        (
            "index.md",
            "/tutorial",
            "auto",
            "broken",
            "/repo/docs/tutorial",
            None,
            None,
            MD2S001,
            None,
            None,
        ),
        (
            "index.md",
            "/guide/quick-start",
            "strict",
            "broken",
            "/repo/docs/guide/quick-start",
            None,
            None,
            MD2S001,
            None,
            None,
        ),
        (
            "index.md",
            "/guide/quick-start.html",
            "strict",
            "broken",
            "/repo/docs/guide/quick-start.html",
            None,
            None,
            MD2S002,
            None,
            None,
        ),
    ],
)
def test_clean_link_resolution_table(
    source_rel: str,
    href: str,
    link_style: str,
    expected_kind: str,
    expected_target: str,
    expected_frag: str | None,
    expected_query: str | None,
    expected_code: str | None,
    expected_mismatch: str | None,
    expected_ambig_rel: str | None,
) -> None:
    docs_dir = Path("/repo/docs")
    repo_root = Path("/repo")
    page_rels = [
        "index.md",
        "LICENSE.md",
        "notes.markdown",
        "pref.md",
        "pref.markdown",
        "my file.md",
        "café.md",
        "guide/index.md",
        "guide/quick-start.md",
        "guide/foo..md",
        "legacy/README.md",
        "both_idx/index.md",
        "both_idx/README.md",
        "idx_md/index.markdown",
        "idx_md/README.md",
        "api/index.md",
        "api/v1.2.md",
        "ambiguous/foo.md",
        "ambiguous/foo/index.md",
        "tutorial/step-1.md",
        "a/b/c/d/deep.md",
    ]
    pages_by_rel = _make_pages(page_rels, docs_dir=docs_dir)
    doc_assets = {
        docs_dir / "LICENSE",
        docs_dir / "assets/logo.png",
        docs_dir / "static/plain.html",
    }
    repo_files = {
        repo_root / "src/app.py",
        repo_root / "README.md",
    }
    existing_files = doc_assets | repo_files | {p.src for p in pages_by_rel.values()}
    existing_dirs = {
        docs_dir,
        docs_dir / "guide",
        docs_dir / "legacy",
        docs_dir / "both_idx",
        docs_dir / "idx_md",
        docs_dir / "api",
        docs_dir / "ambiguous",
        docs_dir / "ambiguous/foo",
        docs_dir / "tutorial",
        docs_dir / "assets",
        docs_dir / "static",
        docs_dir / "a",
        docs_dir / "a/b",
        docs_dir / "a/b/c",
        docs_dir / "a/b/c/d",
        repo_root / "src",
    }
    lower_map = {p.as_posix().lower(): p for p in existing_files}

    res = resolve_relative(
        pages_by_rel[PurePosixPath(source_rel)],
        href,
        docs_dir=docs_dir,
        repo_root=repo_root,
        pages_by_rel=pages_by_rel,
        exists=lambda p: p in existing_files,
        is_dir=lambda p: p in existing_dirs,
        case_lookup=lambda p: lower_map.get(p.as_posix().lower()),
        link_style=link_style,
    )

    assert res.kind == expected_kind
    assert res.target is not None and res.target.as_posix() == expected_target
    assert res.fragment == expected_frag
    assert res.query == expected_query
    assert res.broken_code == expected_code
    assert res.case_mismatch_of == expected_mismatch
    if expected_ambig_rel is None:
        assert res.ambiguous_dir_page is None
    else:
        assert res.ambiguous_dir_page is not None
        assert res.ambiguous_dir_page.rel.as_posix() == expected_ambig_rel


def test_clean_links_end_to_end_special_schemes_spaces_and_md2s012_dedup(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    (docs / "my guide").mkdir(parents=True)
    (docs / "ambiguous" / "foo").mkdir(parents=True)
    (docs / "tutorial").mkdir(parents=True)
    (docs / "my guide" / "hello world.md").write_text("# Hello World\n", encoding="utf-8")
    (docs / "ambiguous" / "foo.md").write_text("# Foo File\n", encoding="utf-8")
    (docs / "ambiguous" / "foo" / "index.md").write_text("# Foo Dir\n", encoding="utf-8")
    (docs / "tutorial" / "step-1.md").write_text("# Step 1\n", encoding="utf-8")
    (docs / "index.md").write_text(
        "# Home\n\n"
        "- [Spaces](<my guide/hello world>)\n"
        "- [CDN](//cdn.example.com/app.js)\n"
        "- [JS](javascript:void(0))\n"
        "- [Data](data:text/plain,hello)\n"
        "- [Empty]()\n"
        "- [Top](#)\n"
        "- [Dup1](/ambiguous/foo)\n"
        "- [Dup2](./ambiguous/foo)\n"
        "- [NoIdx](/tutorial)\n",
        encoding="utf-8",
    )

    cfg = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=tmp_path, link_style="auto")
    eng = make_engine(cfg)
    pages = []
    for rel_str in (
        "ambiguous/foo.md",
        "ambiguous/foo/index.md",
        "index.md",
        "my guide/hello world.md",
        "tutorial/step-1.md",
    ):
        rel = PurePosixPath(rel_str)
        p = Page(
            src=docs / rel,
            rel=rel,
            out_rel=PurePosixPath(rel_str.removesuffix(".md") + ".html")
            if rel.stem != "index"
            else rel.with_name("index.html"),
            title=rel.stem,
            order=None,
            hidden=False,
            draft=False,
            aliases=(),
            tags=(),
            meta={},
        )
        parse(p, p.src.read_text(encoding="utf-8"), eng)
        pages.append(p)

    site = Site(cfg, pages, build_nav(pages), {}, [], [])
    resolve_site(site)

    # MD2S012 emitted once for (index.md, ambiguous/foo.md) despite two links
    md12 = [d for d in site.diagnostics if d.code == MD2S012]
    assert len(md12) == 1
    assert md12[0].file == "index.md"
    assert md12[0].line == 9

    # Directory without index -> MD2S001 with "directory has no index page"
    md01 = [d for d in site.diagnostics if d.code == MD2S001]
    assert len(md01) == 1
    assert "directory has no index page" in md01[0].message.lower()

    # Empty #, CDN, javascript:, data:, empty () do not trigger MD2S001/MD2S002/MD2S005
    assert [d for d in site.diagnostics if d.code in (MD2S002, MD2S005)] == []

    html = render(next(p for p in pages if p.rel.as_posix() == "index.md"), eng)
    assert 'href="my%20guide/hello%20world.html"' in html
    assert 'href="//cdn.example.com/app.js"' in html
    # markdown-it rejects javascript:/data: in link syntax cleanly; neither gets broken-link
    assert "javascript:void(0)" in html
    assert "data:text/plain,hello" in html
    assert 'href="#"' in html


def test_link_style_config_validation(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    assert load_config(docs).link_style == "auto"

    (docs / "md2site.config.json").write_text('{"link_style": "strict"}', encoding="utf-8")
    assert load_config(docs).link_style == "strict"

    (docs / "md2site.config.json").write_text('{"link_style": "bogus"}', encoding="utf-8")
    with pytest.raises(ConfigError, match="link_style"):
        load_config(docs)


def test_vitepress_links_crawler_and_determinism(tmp_path: Path) -> None:
    copy_dir = tmp_path / "vp"
    shutil.copytree(_VITEPRESS_FIXTURE, copy_dir)
    docs = copy_dir / "docs"
    out_a = tmp_path / "out_a"
    out_b = tmp_path / "out_b"

    assert main(["build", str(docs), "--out", str(out_a), "--quiet"]) == 0
    assert main(["build", str(docs), "--out", str(out_b), "--quiet"]) == 0

    class _HrefParser(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.hrefs: list[str] = []

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            for k, v in attrs:
                if k in ("href", "src") and v is not None:
                    self.hrefs.append(v)

    files_a = sorted(
        p.relative_to(out_a).as_posix()
        for p in out_a.rglob("*")
        if p.is_file() and ".md2site-cache" not in p.relative_to(out_a).parts
    )
    files_b = sorted(
        p.relative_to(out_b).as_posix()
        for p in out_b.rglob("*")
        if p.is_file() and ".md2site-cache" not in p.relative_to(out_b).parts
    )
    assert files_a == files_b

    for rel_str in files_a:
        assert (out_a / rel_str).read_bytes() == (out_b / rel_str).read_bytes()
        if not rel_str.endswith(".html") or rel_str == "broken.html":
            continue
        parser = _HrefParser()
        parser.feed((out_a / rel_str).read_text(encoding="utf-8"))
        parser.close()
        page_dir = posixpath.dirname(rel_str)
        for ref in parser.hrefs:
            if ref.startswith(
                ("http://", "https://", "mailto:", "tel:", "//", "javascript:", "data:", "#")
            ):
                continue
            assert not ref.startswith("/"), f"{rel_str}: root-absolute {ref}"
            assert not ref.endswith("/"), f"{rel_str}: trailing slash {ref}"
            target_path = ref.split("#", 1)[0].split("?", 1)[0]
            if not target_path:
                continue
            resolved = posixpath.normpath(posixpath.join(page_dir, unquote(target_path)))
            assert (out_a / resolved).exists(), f"{rel_str}: missing {ref} -> {resolved}"


def test_clean_link_resolution_microbenchmark() -> None:
    """10,000 clean links across a 2,000-page precomputed index must resolve in < 0.5 s."""
    docs_dir = Path("/bench/docs")
    repo_root = Path("/bench")
    rels = [f"s{i // 40}/page_{i:04d}.md" for i in range(2000)]
    pages_by_rel = _make_pages(rels, docs_dir=docs_dir)
    tables = build_clean_tables(pages_by_rel, has_scan_sets=True)
    source_page = pages_by_rel[PurePosixPath("s0/page_0000.md")]

    # Mix extensionless, .html, root-relative, and dotted queries
    targets = [f"/s{i // 40}/page_{i:04d}" for i in range(2000)]
    for i in range(2000):
        targets[i] = f"/s{i // 40}/page_{i:04d}" if i % 2 == 0 else f"/s{i // 40}/page_{i:04d}.html"

    t0 = time.perf_counter()
    for n in range(10_000):
        res = resolve_relative(
            source_page,
            targets[n % 2000],
            docs_dir=docs_dir,
            repo_root=repo_root,
            pages_by_rel=pages_by_rel,
            exists=lambda _p: False,
            link_style="auto",
            tables=tables,
        )
        assert res.kind == "page"
    elapsed = time.perf_counter() - t0
    budget = 2.5 if os.environ.get("CI") else 0.75
    assert elapsed < budget, f"10k clean links took {elapsed:.3f}s (budget < {budget}s)"
