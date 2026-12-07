"""Comprehensive tests for link classification, resolution, wikilinks, and diagnostics."""

from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath

import pytest

from md2site.config import Config, load_config
from md2site.diagnostics import (
    MD2S001,
    MD2S002,
    MD2S003,
    MD2S004,
    MD2S005,
    MD2S006,
    MD2S007,
    MD2S008,
    MD2S010,
    MD2S016,
    Collector,
    format_diagnostic,
    to_json,
)
from md2site.links import classify, format_editor_url, resolve_relative, resolve_site
from md2site.markdown import make_engine, parse, render
from md2site.model import Diagnostic, Page, Site
from md2site.nav import build_nav
from md2site.paths import out_rel_for
from md2site.scanner import scan


def _make_page(
    rel: str,
    *,
    docs_dir: Path = Path("/repo/docs"),
    title: str = "",
    aliases: tuple[str, ...] = (),
) -> Page:
    rel_p = PurePosixPath(rel)
    return Page(
        src=docs_dir / rel_p,
        rel=rel_p,
        out_rel=out_rel_for(rel_p),
        title=title or rel_p.stem.title(),
        order=None,
        hidden=False,
        draft=False,
        aliases=aliases,
        tags=(),
        meta={},
    )


@pytest.mark.parametrize(
    ("href", "expected"),
    [
        ("https://example.com/a", "external"),
        ("HTTP://example.com", "external"),
        ("mailto:docs@example.com", "mailto_tel"),
        ("tel:+1-555-0100", "mailto_tel"),
        ("#section-1", "anchor"),
        ("/guide/setup.md", "absolute"),
        ("./a.md", "relative"),
        ("../src/server.py#L42", "relative"),
        ("   ", "empty"),
    ],
)
def test_classify(href: str, expected: str) -> None:
    assert classify(href) == expected


@pytest.mark.parametrize(
    (
        "source_rel",
        "href",
        "expected_kind",
        "expected_target",
        "expected_frag",
        "expected_line",
        "expected_code",
        "expected_mismatch",
    ),
    [
        # 1-4: Sibling / parent / child / root-relative .md
        (
            "guide/intro.md",
            "./setup.md",
            "page",
            "/repo/docs/guide/setup.md",
            None,
            None,
            None,
            None,
        ),
        ("guide/intro.md", "../index.md", "page", "/repo/docs/index.md", None, None, None, None),
        ("index.md", "guide/setup.md", "page", "/repo/docs/guide/setup.md", None, None, None, None),
        (
            "guide/intro.md",
            "/api/tools.md",
            "page",
            "/repo/docs/api/tools.md",
            None,
            None,
            None,
            None,
        ),
        # 5-7: With fragment, .markdown extension, root ./
        (
            "index.md",
            "./guide/setup.md#install",
            "page",
            "/repo/docs/guide/setup.md",
            "install",
            None,
            None,
            None,
        ),
        (
            "index.md",
            "./notes.markdown",
            "page",
            "/repo/docs/notes.markdown",
            None,
            None,
            None,
            None,
        ),
        ("guide/intro.md", "/", "page", "/repo/docs/index.md", None, None, None, None),
        # 8-11: Directories (index.md, README.md, empty dir, bare dir without slash)
        ("index.md", "guide/", "page", "/repo/docs/guide/index.md", None, None, None, None),
        ("index.md", "legacy/", "page", "/repo/docs/legacy/README.md", None, None, None, None),
        ("index.md", "empty_dir/", "broken", "/repo/docs/empty_dir", None, None, MD2S001, None),
        ("index.md", "guide", "page", "/repo/docs/guide/index.md", None, None, None, None),
        # 12-14: Doc assets (images, json, with fragment)
        (
            "guide/intro.md",
            "../assets/diagram.png",
            "doc_asset",
            "/repo/docs/assets/diagram.png",
            None,
            None,
            None,
            None,
        ),
        (
            "index.md",
            "./data/schema.json#def",
            "doc_asset",
            "/repo/docs/data/schema.json",
            "def",
            None,
            None,
            None,
        ),
        (
            "index.md",
            "/assets/diagram.png",
            "doc_asset",
            "/repo/docs/assets/diagram.png",
            None,
            None,
            None,
            None,
        ),
        # 15-20: Repo files outside docs + line specs
        (
            "guide/intro.md",
            "../../src/server.py",
            "repo_file",
            "/repo/src/server.py",
            None,
            None,
            None,
            None,
        ),
        (
            "guide/intro.md",
            "../../src/server.py#L42",
            "repo_file",
            "/repo/src/server.py",
            None,
            "L42",
            None,
            None,
        ),
        (
            "guide/intro.md",
            "../../src/server.py#L42-L50",
            "repo_file",
            "/repo/src/server.py",
            None,
            "L42-L50",
            None,
            None,
        ),
        (
            "guide/intro.md",
            "../../src/server.py:42",
            "repo_file",
            "/repo/src/server.py",
            None,
            "L42",
            None,
            None,
        ),
        (
            "guide/intro.md",
            "../../src/server.py:42-50",
            "repo_file",
            "/repo/src/server.py",
            None,
            "L42-L50",
            None,
            None,
        ),
        (
            "index.md",
            "../assets/logo.png",
            "repo_file",
            "/repo/assets/logo.png",
            None,
            None,
            None,
            None,
        ),
        # 21-22: Escaping repo_root (MD2S007)
        ("index.md", "../../etc/passwd", "broken", "/etc/passwd", None, None, MD2S007, None),
        (
            "guide/intro.md",
            "../../../outside/secret.txt",
            "broken",
            "/outside/secret.txt",
            None,
            None,
            MD2S007,
            None,
        ),
        # 23-26: Percent encoding, spaces, unicode, Windows backslashes
        ("index.md", "./my%20file.md", "page", "/repo/docs/my file.md", None, None, None, None),
        ("index.md", "./caf%C3%A9.md", "page", "/repo/docs/café.md", None, None, None, None),
        ("index.md", "./my file.md", "page", "/repo/docs/my file.md", None, None, None, None),
        (
            "index.md",
            "guide\\setup.md",
            "page",
            "/repo/docs/guide/setup.md",
            None,
            None,
            None,
            None,
        ),
        # 27-30: Case mismatches (MD2S006)
        (
            "index.md",
            "./Guide/Setup.md",
            "page",
            "/repo/docs/guide/setup.md",
            None,
            None,
            None,
            "guide/setup.md",
        ),
        (
            "index.md",
            "./assets/Diagram.PNG",
            "doc_asset",
            "/repo/docs/assets/diagram.png",
            None,
            None,
            None,
            "assets/diagram.png",
        ),
        (
            "index.md",
            "../SRC/server.py",
            "repo_file",
            "/repo/src/server.py",
            None,
            None,
            None,
            "src/server.py",
        ),
        (
            "index.md",
            "LEGACY/",
            "page",
            "/repo/docs/legacy/README.md",
            None,
            None,
            None,
            "legacy/README.md",
        ),
        # 31-33: Broken targets (MD2S001 vs MD2S002)
        ("index.md", "./missing.md", "broken", "/repo/docs/missing.md", None, None, MD2S001, None),
        (
            "index.md",
            "./missing.png",
            "broken",
            "/repo/docs/missing.png",
            None,
            None,
            MD2S002,
            None,
        ),
        (
            "index.md",
            "../src/missing.py",
            "broken",
            "/repo/src/missing.py",
            None,
            None,
            MD2S002,
            None,
        ),
    ],
)
def test_resolve_relative_table(
    source_rel: str,
    href: str,
    expected_kind: str,
    expected_target: str,
    expected_frag: str | None,
    expected_line: str | None,
    expected_code: str | None,
    expected_mismatch: str | None,
) -> None:
    docs_dir = Path("/repo/docs")
    repo_root = Path("/repo")
    page_rels = [
        "index.md",
        "notes.markdown",
        "my file.md",
        "café.md",
        "guide/index.md",
        "guide/intro.md",
        "guide/setup.md",
        "legacy/README.md",
        "api/tools.md",
    ]
    pages_by_rel = {PurePosixPath(r): _make_page(r, docs_dir=docs_dir) for r in page_rels}

    existing_files = {
        Path("/repo/docs/assets/diagram.png"),
        Path("/repo/docs/data/schema.json"),
        Path("/repo/src/server.py"),
        Path("/repo/assets/logo.png"),
    } | {p.src for p in pages_by_rel.values()}
    existing_dirs = {
        Path("/repo"),
        Path("/repo/docs"),
        Path("/repo/docs/guide"),
        Path("/repo/docs/legacy"),
        Path("/repo/docs/empty_dir"),
        Path("/repo/docs/api"),
        Path("/repo/docs/assets"),
        Path("/repo/docs/data"),
        Path("/repo/src"),
        Path("/repo/assets"),
    }
    lower_files = {str(p).lower(): p for p in existing_files}
    lower_dirs = {str(p).lower(): p for p in existing_dirs}

    def fake_exists(p: Path) -> bool:
        return p in existing_files

    def fake_is_dir(p: Path) -> bool:
        return p in existing_dirs

    def fake_case_lookup(p: Path) -> Path | None:
        key = str(p).lower()
        return lower_files.get(key) or lower_dirs.get(key)

    source_page = pages_by_rel[PurePosixPath(source_rel)]
    res = resolve_relative(
        source_page,
        href,
        docs_dir=docs_dir,
        repo_root=repo_root,
        pages_by_rel=pages_by_rel,
        exists=fake_exists,
        is_dir=fake_is_dir,
        case_lookup=fake_case_lookup,
    )
    assert res.kind == expected_kind
    assert res.target == Path(expected_target)
    assert res.fragment == expected_frag
    assert res.line_spec == expected_line
    assert res.broken_code == expected_code
    assert res.case_mismatch_of == expected_mismatch


def test_editor_url_windows_and_posix() -> None:
    assert (
        format_editor_url("vscode", "C:\\Users\\me\\my file.py", "L42-L50")
        == "vscode://file/C:/Users/me/my%20file.py:42"
    )
    assert (
        format_editor_url("cursor", Path("/home/dev/app/server.py"), "L10")
        == "cursor://file/home/dev/app/server.py:10"
    )


def test_source_link_modes_and_md2s010_emitted_once(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    docs = repo / "docs"
    src = repo / "src"
    docs.mkdir(parents=True)
    src.mkdir(parents=True)
    (src / "server.py").write_text("print('ok')\n", encoding="utf-8")
    (src / "other.py").write_text("print('2')\n", encoding="utf-8")
    (docs / "index.md").write_text(
        "# Home\n\n[Server](../src/server.py#L42-L50) and [Other](../src/other.py:7).\n",
        encoding="utf-8",
    )

    def _run_mode(mode: str, remote_url: str = "") -> tuple[str, list[Diagnostic]]:
        cfg = Config(
            docs_dir=docs,
            output_dir=docs / "_site",
            repo_root=repo,
            source_link_mode=mode,
            remote_repo_url=remote_url,
            remote_branch="main",
            editor_scheme="vscode",
        )
        pages, diags = scan(cfg)
        eng = make_engine(cfg)
        for p in pages:
            parse(p, p.src.read_text(encoding="utf-8"), eng)
        site = Site(
            config=cfg, pages=pages, nav=build_nav(pages), by_rel={}, assets=[], diagnostics=diags
        )
        resolve_site(site)
        return render(pages[0], eng), site.diagnostics

    html_rel, diags_rel = _run_mode("relative")
    assert 'href="../../src/server.py#L42-L50"' in html_rel
    assert 'href="../../src/other.py#L7"' in html_rel
    assert diags_rel == []

    html_ed, diags_ed = _run_mode("editor")
    expected_server = format_editor_url("vscode", (src / "server.py").resolve(), "L42-L50")
    assert f'href="{expected_server}"' in html_ed
    assert diags_ed == []

    html_rem, diags_rem = _run_mode("remote", "https://github.com/Jayfraggs/md2site")
    assert 'href="https://github.com/Jayfraggs/md2site/blob/main/src/server.py#L42-L50"' in html_rem
    assert 'href="https://github.com/Jayfraggs/md2site/blob/main/src/other.py#L7"' in html_rem
    assert diags_rem == []

    html_auto, diags_auto = _run_mode("auto", "https://github.com/Jayfraggs/md2site")
    assert 'href="../../src/server.py#L42-L50"' in html_auto
    assert (
        'data-remote="https://github.com/Jayfraggs/md2site/blob/main/src/server.py#L42-L50"'
        in html_auto
    )
    assert diags_auto == []

    # Empty remote_repo_url falls back to relative and emits MD2S010 once for both links
    html_fallback, diags_fallback = _run_mode("remote", "")
    assert 'href="../../src/server.py#L42-L50"' in html_fallback
    assert sum(1 for d in diags_fallback if d.code == MD2S010) == 1

    html_auto_fb, diags_auto_fb = _run_mode("auto", "")
    assert 'href="../../src/server.py#L42-L50"' in html_auto_fb
    assert "data-remote=" not in html_auto_fb
    assert sum(1 for d in diags_auto_fb if d.code == MD2S010) == 1


def test_wikilinks_all_variants_ambiguity_and_embeds(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    (docs / "guide").mkdir(parents=True)
    (docs / "deep" / "sub").mkdir(parents=True)
    (docs / "assets").mkdir(parents=True)

    (docs / "assets" / "pic.png").write_bytes(b"PNG")
    (docs / "guide" / "pic.png").write_bytes(b"PNG2")
    (docs / "Shared.md").write_text("# Shared Root\n", encoding="utf-8")
    (docs / "guide" / "Shared.md").write_text("# Shared Guide\n", encoding="utf-8")
    (docs / "guide" / "Setup.md").write_text(
        "---\n"
        "title: Installation Guide\n"
        "aliases: [Install Alias]\n"
        "---\n"
        "# Installation Guide\n\n"
        "## Section Two\n",
        encoding="utf-8",
    )
    (docs / "guide" / "index.md").write_text(
        "# Guide Home\n\n"
        "## Local Heading\n\n"
        "- Path: [[guide/Setup]]\n"
        "- Stem: [[setup]]\n"
        "- Title: [[Installation Guide]]\n"
        "- Alias: [[Install Alias]]\n"
        "- Heading: [[Setup#Section Two]]\n"
        "- Label: [[Setup#Section Two|Jump Here]]\n"
        "- Same page: [[#Local Heading]]\n"
        "- Ambiguous nearest: [[Shared]]\n"
        "- Missing: [[DoesNotExist]]\n"
        "- Embed nearest: ![[pic.png]]\n"
        "- Embed missing: ![[ghost.png]]\n"
        "- Code span untouched: `[[DoesNotExist]]`\n\n"
        "```\n[[DoesNotExist]]\n```\n",
        encoding="utf-8",
    )

    cfg = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=tmp_path, allow_html=False)
    pages, diags = scan(cfg)
    eng = make_engine(cfg)
    for p in pages:
        parse(p, p.src.read_text(encoding="utf-8"), eng)
    site = Site(
        config=cfg, pages=pages, nav=build_nav(pages), by_rel={}, assets=[], diagnostics=diags
    )
    resolve_site(site)

    guide_index = next(p for p in pages if p.rel == PurePosixPath("guide/index.md"))
    html_out = render(guide_index, eng)

    assert '<a href="./Setup.html">guide/Setup</a>' in html_out
    assert '<a href="./Setup.html">setup</a>' in html_out
    assert '<a href="./Setup.html">Installation Guide</a>' in html_out
    assert '<a href="./Setup.html">Install Alias</a>' in html_out
    assert '<a href="./Setup.html#section-two">Setup#Section Two</a>' in html_out
    assert '<a href="./Setup.html#section-two">Jump Here</a>' in html_out
    assert '<a href="#local-heading">#Local Heading</a>' in html_out
    # Ambiguous [[Shared]] resolves to nearest guide/Shared.md (shared prefix 1 > 0)
    assert '<a href="./Shared.html">Shared</a>' in html_out
    # Unresolved wikilink and embed render as spans even with allow_html=False
    assert '<span class="broken-link" title="Unresolved wikilink">DoesNotExist</span>' in html_out
    assert '<span class="broken-link" title="Unresolved wikilink">ghost.png</span>' in html_out
    # Embed ![[pic.png]] resolves to nearest guide/pic.png
    assert '<img src="./pic.png"' in html_out
    # Code span and fence untouched
    assert "<code>[[DoesNotExist]]</code>" in html_out

    codes = [d.code for d in site.diagnostics]
    assert codes.count(MD2S003) == 2  # Shared + pic.png
    assert codes.count(MD2S004) == 2  # DoesNotExist + ghost.png
    assert MD2S005 not in codes


def test_external_mailto_anchors_code_untouched_angle_dest_and_idempotency(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "my file.md").write_text("# My File\n\n## Valid Section\n", encoding="utf-8")
    (docs / "index.md").write_text(
        "# Index\n\n"
        "## Intro\n\n"
        "- [Ext](https://example.org)\n"
        "- [Mail](mailto:hi@example.org)\n"
        "- [Tel](tel:+12345)\n"
        "- [Angle](<./my file.md#valid-section>)\n"
        "- [Good anchor](#intro)\n"
        "- [Bad anchor](#nope)\n"
        "- [Bad cross anchor](./my%20file.md#missing-sec)\n"
        "- Code untouched: `[broken](nope.md)`\n\n"
        "```markdown\n[broken](nope.md)\n```\n",
        encoding="utf-8",
    )

    cfg = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=tmp_path)
    pages, diags = scan(cfg)
    eng = make_engine(cfg)
    for p in pages:
        parse(p, p.src.read_text(encoding="utf-8"), eng)
    site = Site(
        config=cfg, pages=pages, nav=build_nav(pages), by_rel={}, assets=[], diagnostics=diags
    )
    resolve_site(site)

    index_page = next(p for p in pages if p.rel == PurePosixPath("index.md"))
    html1 = render(index_page, eng)
    diags1 = list(site.diagnostics)
    assets1 = list(site.assets)

    # Idempotency check: second resolve_site adds nothing and changes nothing
    resolve_site(site)
    html2 = render(index_page, eng)
    assert html1 == html2
    assert site.diagnostics == diags1
    assert site.assets == assets1

    assert '<a href="https://example.org" class="external" rel="noopener">Ext</a>' in html1
    assert '<a href="mailto:hi@example.org">Mail</a>' in html1
    assert '<a href="tel:+12345">Tel</a>' in html1
    assert '<a href="./my%20file.html#valid-section">Angle</a>' in html1
    assert '<a href="#intro">Good anchor</a>' in html1
    assert 'href="#nope" class="broken-link" data-broken="true"' in html1
    assert "<code>[broken](nope.md)</code>" in html1
    assert sum(1 for d in site.diagnostics if d.code == MD2S005) == 2


def test_autolink_code_paths_opt_in(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    docs = repo / "docs"
    src = repo / "src"
    docs.mkdir(parents=True)
    src.mkdir(parents=True)
    (src / "server.py").write_text("x = 1\n", encoding="utf-8")
    (docs / "index.md").write_text(
        "# Home\n\n"
        "Use `src/server.py` and `src/server.py:42` and `missing/file.py`.\n"
        "Already linked: [`src/server.py`](../src/server.py).\n\n"
        "```\n`src/server.py`\n```\n",
        encoding="utf-8",
    )

    # Default off
    cfg_off = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=repo)
    pages_off, _ = scan(cfg_off)
    eng_off = make_engine(cfg_off)
    parse(pages_off[0], pages_off[0].src.read_text(encoding="utf-8"), eng_off)
    site_off = Site(cfg_off, pages_off, [], {}, [], [])
    resolve_site(site_off)
    html_off = render(pages_off[0], eng_off)
    assert "Use <code>src/server.py</code>" in html_off
    assert (
        'Already linked: <a href="../../src/server.py"><code>src/server.py</code></a>' in html_off
    )

    # Opt-in on
    cfg_on = Config(
        docs_dir=docs, output_dir=docs / "_site", repo_root=repo, autolink_code_paths=True
    )
    pages_on, _ = scan(cfg_on)
    eng_on = make_engine(cfg_on)
    parse(pages_on[0], pages_on[0].src.read_text(encoding="utf-8"), eng_on)
    site_on = Site(cfg_on, pages_on, [], {}, [], [])
    resolve_site(site_on)
    html_on = render(pages_on[0], eng_on)
    assert html_on.count('<a href="../../src/server.py"><code>src/server.py</code></a>') == 2
    assert '<a href="../../src/server.py#L42"><code>src/server.py:42</code></a>' in html_on
    assert "<code>missing/file.py</code>" in html_on
    # Fence stays untouched
    assert "<pre><code>`src/server.py`\n</code></pre>" in html_on


def test_asset_collision_diagnostic_md2s008(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    docs = repo / "docs"
    docs.mkdir(parents=True)
    # Colliding destination: docs/_external/logo.png vs repo/logo.png (mapped to _external/logo.png)
    (docs / "_external").mkdir()
    (docs / "_external" / "logo.png").write_bytes(b"INSIDE")
    (repo / "logo.png").write_bytes(b"OUTSIDE")
    (docs / "index.md").write_text(
        "# Home\n\n![in](./_external/logo.png)\n![out](../logo.png)\n",
        encoding="utf-8",
    )

    cfg = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=repo)
    pages, diags = scan(cfg)
    eng = make_engine(cfg)
    parse(pages[0], pages[0].src.read_text(encoding="utf-8"), eng)
    site = Site(cfg, pages, [], {}, [], diags)
    resolve_site(site)
    assert any(d.code == MD2S008 for d in site.diagnostics)


def test_real_fs_case_mismatch_md2s006(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "setup.md").write_text("# Setup\n", encoding="utf-8")
    (docs / "index.md").write_text("# Home\n\nSee [Setup](./Setup.md).\n", encoding="utf-8")

    cfg = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=tmp_path)
    pages, diags = scan(cfg)
    eng = make_engine(cfg)
    for p in pages:
        parse(p, p.src.read_text(encoding="utf-8"), eng)
    site = Site(cfg, pages, [], {}, [], diags)
    resolve_site(site)

    index_page = next(p for p in pages if p.rel == PurePosixPath("index.md"))
    html_out = render(index_page, eng)
    assert '<a href="./setup.html">Setup</a>' in html_out
    assert any(d.code == MD2S006 and d.suggestion == "setup.md" for d in site.diagnostics)


def test_diagnostics_json_schema_sorting_and_suggestions(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    docs = repo / "docs"
    (docs / "api").mkdir(parents=True)
    (docs / "api" / "tools.md").write_text("# Tools\n", encoding="utf-8")
    (docs / "a.md").write_text(
        "# A\n\nSee [broken](./api/tool.md).\n",
        encoding="utf-8",
    )
    cfg = load_config(docs)
    pages, diags = scan(cfg)
    eng = make_engine(cfg)
    for p in pages:
        parse(p, p.src.read_text(encoding="utf-8"), eng)
    site = Site(cfg, pages, build_nav(pages), {}, [], diags)
    resolve_site(site)

    assert len(site.diagnostics) == 1
    d = site.diagnostics[0]
    assert d.code == MD2S001
    assert d.file == "a.md"
    assert d.line == 3
    assert d.target == "./api/tool.md"
    assert d.suggestion == "api/tools.md"

    formatted = format_diagnostic(d)
    assert "a.md:3  MD2S001" in formatted
    assert "→ did you mean api/tools.md" in formatted

    parsed_json = json.loads(to_json(site.diagnostics, pages=len(pages), duration_ms=12))
    assert parsed_json == {
        "version": 1,
        "summary": {"pages": 2, "errors": 0, "warnings": 1, "infos": 0, "duration_ms": 12},
        "diagnostics": [
            {
                "level": "warning",
                "code": "MD2S001",
                "file": "a.md",
                "line": 3,
                "message": "Link target not found: ./api/tool.md",
                "target": "./api/tool.md",
                "suggestion": "api/tools.md",
            }
        ],
    }


def test_collector_sorting_and_counts() -> None:
    c = Collector()
    c.add(level="warning", code=MD2S002, file="b.md", line=5, message="m2")
    c.add(level="error", code=MD2S001, file="a.md", line=2, message="m1")
    c.add(level="info", code=MD2S016, file=".", line=None, message="m3")
    assert c.error_count == 1
    assert c.warning_count == 1
    assert c.info_count == 1
    assert [d.file for d in c.sorted_items()] == [".", "a.md", "b.md"]


def test_wikilink_folder_case_and_invalid_syntax(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    (docs / "guide").mkdir(parents=True)
    (docs / "guide" / "index.md").write_text("# Guide Home\n", encoding="utf-8")
    (docs / "guide" / "Setup.md").write_text("# Setup\n", encoding="utf-8")
    (docs / "guide" / "pic.png").write_bytes(b"PNG")
    (docs / "index.md").write_text(
        "# Home\n\n"
        "- Folder index: [[guide/]]\n"
        "- Explicit md with ./: [[./guide/Setup.md]]\n"
        "- Case mismatch md: [[guide/setup.md]]\n"
        "- Case mismatch path: [[guide/setup]]\n"
        "- Case mismatch embed path: ![[guide/PIC.PNG]]\n"
        "- Missing embed path: ![[guide/missing.png]]\n"
        "- Ignored invalid forms: [[[triple]]] [[unclosed [[]] [[|lbl]] [[#]]\n"
        "[[line1\nline2]]\n",
        encoding="utf-8",
    )

    cfg = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=tmp_path)
    pages, diags = scan(cfg)
    eng = make_engine(cfg)
    for p in pages:
        parse(p, p.src.read_text(encoding="utf-8"), eng)
    site = Site(cfg, pages, build_nav(pages), {}, [], diags)
    resolve_site(site)

    index_page = next(p for p in pages if p.rel == PurePosixPath("index.md"))
    html_out = render(index_page, eng)
    assert '<a href="guide/index.html">guide/</a>' in html_out
    assert '<a href="guide/Setup.html">./guide/Setup.md</a>' in html_out
    assert '<img src="guide/pic.png"' in html_out
    assert (
        '<span class="broken-link" title="Unresolved wikilink">guide/missing.png</span>' in html_out
    )
    assert "[[unclosed" in html_out
    assert any(d.code == MD2S006 for d in site.diagnostics)
    assert any(d.code == MD2S004 for d in site.diagnostics)


def test_query_parameters_on_local_links_assets_and_repo_files(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    docs = repo / "docs"
    (docs / "guide").mkdir(parents=True)
    (repo / "src").mkdir(parents=True)
    (repo / "assets").mkdir(parents=True)

    (docs / "guide" / "index.md").write_text("# Guide Index\n", encoding="utf-8")
    (docs / "guide" / "setup.md").write_text("# Setup\n\n## Install\n", encoding="utf-8")
    (docs / "diagram.png").write_bytes(b"PNGDATA")
    (repo / "assets" / "ext.png").write_bytes(b"EXTPNG")
    (repo / "src" / "app.py").write_text("print('ok')\n", encoding="utf-8")

    (docs / "index.md").write_text(
        "# Home\n\n"
        "- [Setup query](./guide/setup.md?tab=unix)\n"
        "- [Setup query+anchor](./guide/setup.md?tab=unix#install)\n"
        "- [Dir query](./guide/?view=full)\n"
        "- [Empty trailing query](./guide/setup.md?)\n"
        "- [Asset query](./diagram.png?v=2)\n"
        "- ![Dia](./diagram.png?v=2)\n"
        "- ![Ext](../assets/ext.png?w=200)\n"
        "- [Code](../src/app.py?raw=1#L1)\n",
        encoding="utf-8",
    )

    cfg_rel = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=repo)
    pages_rel, diags_rel = scan(cfg_rel)
    eng = make_engine(cfg_rel)
    for p in pages_rel:
        parse(p, p.src.read_text(encoding="utf-8"), eng)
    site_rel = Site(cfg_rel, pages_rel, build_nav(pages_rel), {}, [], diags_rel)
    resolve_site(site_rel)
    # Rewriting twice must be idempotent without double-appending ?query.
    resolve_site(site_rel)
    assert site_rel.diagnostics == []

    idx_page = next(p for p in pages_rel if p.rel == PurePosixPath("index.md"))
    html_out = render(idx_page, eng)
    assert '<a href="guide/setup.html?tab=unix">Setup query</a>' in html_out
    assert '<a href="guide/setup.html?tab=unix#install">Setup query+anchor</a>' in html_out
    assert '<a href="guide/index.html?view=full">Dir query</a>' in html_out
    assert '<a href="guide/setup.html">Empty trailing query</a>' in html_out
    assert '<a href="./diagram.png?v=2">Asset query</a>' in html_out
    assert '<img src="./diagram.png?v=2"' in html_out
    assert '<img src="_external/assets/ext.png?w=200"' in html_out
    assert '<a href="../../src/app.py?raw=1#L1">Code</a>' in html_out

    # Pure resolver %3F check runs on every OS including Windows (where '?' is illegal on NTFS)
    qmark_rel = PurePosixPath("why?.md")
    qmark_page = Page(
        src=docs / "why_qmark_virtual.md",
        rel=qmark_rel,
        out_rel=out_rel_for(qmark_rel),
        title="Why?",
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta={},
    )
    pages_q = {p.rel: p for p in pages_rel}
    pages_q[qmark_rel] = qmark_page
    r1 = resolve_relative(
        idx_page,
        "./why%3F.md",
        docs_dir=docs,
        repo_root=repo,
        pages_by_rel=pages_q,
        exists=lambda _p: False,
    )
    assert r1.kind == "page" and r1.page == qmark_page and r1.query is None
    r2 = resolve_relative(
        idx_page,
        "./why%3F.md?a=1",
        docs_dir=docs,
        repo_root=repo,
        pages_by_rel=pages_q,
        exists=lambda _p: False,
    )
    assert r2.kind == "page" and r2.page == qmark_page and r2.query == "a=1"

    # Test remote, auto, and editor modes on repo_file with ?query
    for mode, expected_attr, expected_substr in (
        ("remote", 'href="https://github.com/o/r/blob/main/src/app.py?raw=1#L1"', None),
        (
            "auto",
            'href="../../src/app.py?raw=1#L1"',
            'data-remote="https://github.com/o/r/blob/main/src/app.py?raw=1#L1"',
        ),
        ("editor", "vscode://file/", ":1"),
    ):
        cfg_m = Config(
            docs_dir=docs,
            output_dir=docs / "_site",
            repo_root=repo,
            source_link_mode=mode,
            remote_repo_url="https://github.com/o/r",
        )
        p_m, d_m = scan(cfg_m)
        eng_m = make_engine(cfg_m)
        for p in p_m:
            parse(p, p.src.read_text(encoding="utf-8"), eng_m)
        s_m = Site(cfg_m, p_m, build_nav(p_m), {}, [], d_m)
        resolve_site(s_m)
        assert s_m.diagnostics == []
        out_m = render(next(p for p in p_m if p.rel == PurePosixPath("index.md")), eng_m)
        assert expected_attr in out_m
        if expected_substr:
            assert expected_substr in out_m
            if mode == "editor":
                assert "?raw=1" not in out_m

    if os.name != "nt":
        (docs / "why?.md").write_text("# Why Question\n", encoding="utf-8")
        (docs / "index.md").write_text(
            "# Home\n\n- [Q](./why%3F.md)\n- [Q2](./why%3F.md?a=1)\n", encoding="utf-8"
        )
        p_posix, d_posix = scan(cfg_rel)
        eng_p = make_engine(cfg_rel)
        for p in p_posix:
            parse(p, p.src.read_text(encoding="utf-8"), eng_p)
        s_posix = Site(cfg_rel, p_posix, build_nav(p_posix), {}, [], d_posix)
        resolve_site(s_posix)
        assert s_posix.diagnostics == []
        out_p = render(next(p for p in p_posix if p.rel == PurePosixPath("index.md")), eng_p)
        assert '<a href="./why%3F.html">Q</a>' in out_p
        assert '<a href="./why%3F.html?a=1">Q2</a>' in out_p


def test_query_parameters_broken_link_and_bad_anchor_diagnostics(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "setup.md").write_text("# Setup\n\n## Install\n", encoding="utf-8")
    (docs / "index.md").write_text(
        "# Home\n\n- [Bad anchor](./setup.md?tab=unix#missing)\n- [Typo md](./setp.md?foo=bar)\n",
        encoding="utf-8",
    )
    cfg = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=tmp_path)
    pages, diags = scan(cfg)
    eng = make_engine(cfg)
    for p in pages:
        parse(p, p.src.read_text(encoding="utf-8"), eng)
    site = Site(cfg, pages, build_nav(pages), {}, [], diags)
    resolve_site(site)

    by_code = {d.code: d for d in site.diagnostics}
    assert MD2S005 in by_code
    assert MD2S001 in by_code
    assert by_code[MD2S001].suggestion == "./setup.md"


def test_exact_inline_diagnostic_line_numbers(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    docs = repo / "docs"
    (repo / "src").mkdir(parents=True)
    docs.mkdir(parents=True)
    (repo / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
    (docs / "ok.md").write_text("# Ok\n\n## Known\n", encoding="utf-8")

    # Multi-line paragraph, list, table, callout, plus 5-line YAML front matter
    (docs / "multi.md").write_text(
        "---\n"  # 1
        "title: Multi\n"  # 2
        "order: 1\n"  # 3
        "tags: [a]\n"  # 4
        "---\n"  # 5
        "\n"  # 6
        "Intro line\n"  # 7
        "with [bad md](./nope.md)\n"  # 8 -> MD2S001
        "and [bad asset](./missing.png)\n"  # 9 -> MD2S002
        "and [[MissingWiki]]\n"  # 10 -> MD2S004
        "and [bad anchor](./ok.md#nope).\n\n"  # 11 -> MD2S005
        "- list item one\n"  # 13
        "  [bad list](./nope2.md)\n"  # 14 -> MD2S001
        "- list item two\n"  # 15
        "  `src/app.py` and [esc](../../../secret.txt)\n\n"  # 16 -> MD2S007
        "> [!WARNING]\n"  # 18
        "> Callout line 19\n"  # 19
        "> [bad callout](./nope3.md)\n\n"  # 20 -> MD2S001
        "| Col |\n"  # 22
        "| --- |\n"  # 23
        "| [ok](./ok.md) |\n"  # 24
        "| [bad table](./nope4.md) |\n",  # 25 -> MD2S001
        encoding="utf-8",
    )

    cfg = Config(
        docs_dir=docs,
        output_dir=docs / "_site",
        repo_root=repo,
        autolink_code_paths=True,
    )
    pages, diags = scan(cfg)
    eng = make_engine(cfg)
    for p in pages:
        parse(p, p.src.read_text(encoding="utf-8"), eng)
    site = Site(cfg, pages, build_nav(pages), {}, [], diags)
    resolve_site(site)

    by_target = {d.target: d for d in site.diagnostics}
    assert by_target["./nope.md"].line == 8
    assert by_target["./missing.png"].line == 9
    assert by_target["MissingWiki"].line == 10
    assert by_target["ok.md#nope"].line == 11
    assert by_target["./nope2.md"].line == 14
    assert by_target["../../../secret.txt"].line == 16
    assert by_target["./nope3.md"].line == 20
    assert by_target["./nope4.md"].line == 25

    # CRLF front matter + multiline paragraph must produce identical line numbers
    (docs / "crlf.md").write_bytes(
        b"---\r\ntitle: CRLF\r\n---\r\nLine 4\r\n[bad crlf](./nope5.md)\r\n"
    )
    pages2, diags2 = scan(cfg)
    eng2 = make_engine(cfg)
    for p in pages2:
        parse(p, p.src.read_bytes().decode("utf-8-sig"), eng2)
    site2 = Site(cfg, pages2, build_nav(pages2), {}, [], diags2)
    resolve_site(site2)
    crlf_diag = next(
        d for d in site2.diagnostics if d.file == "crlf.md" and d.target == "./nope5.md"
    )
    assert crlf_diag.line == 5


def test_external_output_dir_same_mount_relative_and_auto(tmp_path: Path) -> None:
    from md2site.build import run_pipeline

    repo = tmp_path / "repo"
    docs = repo / "docs"
    src = repo / "src"
    ext_out = tmp_path / "outside_site"
    docs.mkdir(parents=True)
    src.mkdir(parents=True)
    target_src = src / "server.py"
    target_src.write_text("def run():\n    pass\n", encoding="utf-8")
    (docs / "index.md").write_text(
        "# Home\n\nSee [Server](../src/server.py#L2).\n", encoding="utf-8"
    )

    # Relative mode with --out outside repo_root resolves cleanly on disk with zero diagnostics
    cfg_rel = Config(docs_dir=docs, output_dir=ext_out, repo_root=repo, source_link_mode="relative")
    res_rel = run_pipeline(cfg_rel, write=True)
    assert res_rel.diagnostics == []
    html_rel = (ext_out / "index.html").read_text(encoding="utf-8")
    assert 'href="../repo/src/server.py#L2"' in html_rel
    assert (ext_out / "../repo/src/server.py").resolve() == target_src.resolve()

    # Auto mode sets both valid relative href and data-remote
    cfg_auto = Config(
        docs_dir=docs,
        output_dir=ext_out,
        repo_root=repo,
        source_link_mode="auto",
        remote_repo_url="https://github.com/Jayfraggs/md2site",
    )
    res_auto = run_pipeline(cfg_auto, write=True)
    assert res_auto.diagnostics == []
    html_auto = (ext_out / "index.html").read_text(encoding="utf-8")
    assert 'href="../repo/src/server.py#L2"' in html_auto
    assert (
        'data-remote="https://github.com/Jayfraggs/md2site/blob/main/src/server.py#L2"' in html_auto
    )
