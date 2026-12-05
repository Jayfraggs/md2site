"""Cross-platform path handling and case-sensitivity tests."""

from __future__ import annotations

from pathlib import Path, PurePosixPath, PureWindowsPath

import pytest

from md2site.config import Config
from md2site.diagnostics import MD2S006
from md2site.links import format_editor_url, resolve_relative, resolve_site
from md2site.markdown import make_engine, parse
from md2site.model import Page, Site
from md2site.paths import out_rel_for
from md2site.scanner import scan


def _fs_is_case_sensitive(probe_dir: Path) -> bool:
    probe_dir.mkdir(parents=True, exist_ok=True)
    lower = probe_dir / "case_probe.txt"
    upper = probe_dir / "CASE_PROBE.txt"
    lower.write_text("a", encoding="utf-8")
    return not upper.exists()


def test_pure_windows_path_editor_mode_uris() -> None:
    win_path = PureWindowsPath(r"C:\Users\Dev User\repo\src\server.py")
    assert (
        format_editor_url("vscode", str(win_path), "L42-L50")
        == "vscode://file/C:/Users/Dev%20User/repo/src/server.py:42"
    )
    assert (
        format_editor_url("vscode-insiders", str(PureWindowsPath(r"D:\docs\a.md")))
        == "vscode-insiders://file/D:/docs/a.md"
    )


def test_windows_backslash_relative_links_in_pure_resolver() -> None:
    docs_dir = Path("/repo/docs")
    repo_root = Path("/repo")
    setup_rel = PurePosixPath("guide/setup.md")
    index_rel = PurePosixPath("index.md")
    pages = {
        index_rel: Page(
            src=docs_dir / index_rel,
            rel=index_rel,
            out_rel=out_rel_for(index_rel),
            title="Index",
            order=None,
            hidden=False,
            draft=False,
            aliases=(),
            tags=(),
            meta={},
        ),
        setup_rel: Page(
            src=docs_dir / setup_rel,
            rel=setup_rel,
            out_rel=out_rel_for(setup_rel),
            title="Setup",
            order=None,
            hidden=False,
            draft=False,
            aliases=(),
            tags=(),
            meta={},
        ),
    }
    res = resolve_relative(
        pages[index_rel],
        str(PureWindowsPath(r"guide\setup.md#install")),
        docs_dir=docs_dir,
        repo_root=repo_root,
        pages_by_rel=pages,
        exists=lambda p: p in {docs_dir / index_rel, docs_dir / setup_rel},
    )
    assert res.kind == "page"
    assert res.page == pages[setup_rel]
    assert res.fragment == "install"


def test_case_mismatch_respects_host_filesystem(tmp_path: Path) -> None:
    is_cs = _fs_is_case_sensitive(tmp_path / "probe")
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "setup.md").write_text("# Setup\n", encoding="utf-8")
    (docs / "index.md").write_text("# Home\n\n[Setup](./Setup.md)\n", encoding="utf-8")

    cfg = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=tmp_path)
    pages, diags = scan(cfg)
    eng = make_engine(cfg)
    for p in pages:
        parse(p, p.src.read_text(encoding="utf-8"), eng)
    site = Site(cfg, pages, [], {}, [], diags)
    resolve_site(site)

    # On both case-sensitive (Linux) and case-insensitive (macOS/Windows) filesystems,
    # md2site detects the casing difference and emits MD2S006 while still resolving.
    assert any(d.code == MD2S006 and d.suggestion == "setup.md" for d in site.diagnostics)
    if is_cs:
        assert not (docs / "Setup.md").exists()
    else:
        pytest.skip("Host FS is case-insensitive; MD2S006 still verified above")


def test_case_insensitive_exists_still_resolves_md_as_page() -> None:
    docs_dir = Path("/repo/docs")
    repo_root = Path("/repo")
    setup_rel = PurePosixPath("guide/setup.md")
    index_rel = PurePosixPath("index.md")
    pages = {
        index_rel: Page(
            src=docs_dir / index_rel,
            rel=index_rel,
            out_rel=out_rel_for(index_rel),
            title="Index",
            order=None,
            hidden=False,
            draft=False,
            aliases=(),
            tags=(),
            meta={},
        ),
        setup_rel: Page(
            src=docs_dir / setup_rel,
            rel=setup_rel,
            out_rel=out_rel_for(setup_rel),
            title="Setup",
            order=None,
            hidden=False,
            draft=False,
            aliases=(),
            tags=(),
            meta={},
        ),
    }
    res = resolve_relative(
        pages[index_rel],
        "./Guide/Setup.md",
        docs_dir=docs_dir,
        repo_root=repo_root,
        pages_by_rel=pages,
        # Simulate case-insensitive macOS/Windows where wrong-case path reports exists() == True
        exists=lambda _p: True,
    )
    assert res.kind == "page"
    assert res.page == pages[setup_rel]
    assert res.case_mismatch_of == "guide/setup.md"


def test_cross_drive_relative_fs_url_fallback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from md2site.links import _format_relative_fs_url

    target = tmp_path / "src" / "app.py"
    target.parent.mkdir(parents=True)
    target.write_text("x = 1\n", encoding="utf-8")

    def _raise_cross_drive(*_args: object, **_kwargs: object) -> str:
        raise ValueError("path is on mount 'D:', start on mount 'C:'")

    monkeypatch.setattr("md2site.links.os.path.relpath", _raise_cross_drive)
    url = _format_relative_fs_url(tmp_path / "out", target, line_spec="L12")
    assert url.startswith("file:///")
    assert url.endswith("/src/app.py#L12")


def test_cross_drive_resolve_site_prefers_remote_else_md2s011_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from md2site.diagnostics import MD2S011
    from md2site.markdown import render
    from md2site.nav import build_nav

    repo = tmp_path / "repo"
    docs = repo / "docs"
    src = repo / "src"
    out_dir = tmp_path / "external_out"
    docs.mkdir(parents=True)
    src.mkdir(parents=True)
    (src / "a.py").write_text("a = 1\n", encoding="utf-8")
    (src / "b.py").write_text("b = 2\n", encoding="utf-8")
    (docs / "index.md").write_text(
        "# Home\n\n- [A](../src/a.py#L1)\n- [B](../src/b.py#L2)\n",
        encoding="utf-8",
    )

    def _raise_cross_drive(*_args: object, **_kwargs: object) -> str:
        raise ValueError("path is on mount 'D:', start on mount 'C:'")

    monkeypatch.setattr("md2site.links.os.path.relpath", _raise_cross_drive)

    # Without remote_repo_url -> file:// fallback + MD2S011 emitted once for multiple links
    cfg_no_remote = Config(docs_dir=docs, output_dir=out_dir, repo_root=repo)
    pages1, diags1 = scan(cfg_no_remote)
    eng1 = make_engine(cfg_no_remote)
    parse(pages1[0], pages1[0].src.read_text(encoding="utf-8"), eng1)
    site1 = Site(cfg_no_remote, pages1, build_nav(pages1), {}, [], diags1)
    resolve_site(site1)

    md11 = [d for d in site1.diagnostics if d.code == MD2S011]
    assert len(md11) == 1
    html1 = render(pages1[0], eng1)
    assert 'href="file:///' in html1
    assert '/src/a.py#L1"' in html1

    # With remote_repo_url -> clean remote blob URL fallback without MD2S011 or file:// leak
    cfg_remote = Config(
        docs_dir=docs,
        output_dir=out_dir,
        repo_root=repo,
        remote_repo_url="https://github.com/Jayfraggs/md2site",
    )
    pages2, diags2 = scan(cfg_remote)
    eng2 = make_engine(cfg_remote)
    parse(pages2[0], pages2[0].src.read_text(encoding="utf-8"), eng2)
    site2 = Site(cfg_remote, pages2, build_nav(pages2), {}, [], diags2)
    resolve_site(site2)

    assert site2.diagnostics == []
    html2 = render(pages2[0], eng2)
    assert "file:///" not in html2
    assert 'href="https://github.com/Jayfraggs/md2site/blob/main/src/a.py#L1"' in html2
