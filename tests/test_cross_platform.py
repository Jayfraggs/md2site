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
