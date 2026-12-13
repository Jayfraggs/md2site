"""v0.4.0 adversarial robustness audit tests (Prompt 44 Task 4)."""

from __future__ import annotations

import http.server
import json
import os
import threading
from pathlib import Path

import pytest

from md2site.baseline import BaselineError, load_baseline_file
from md2site.build import run_pipeline
from md2site.config import Config, IncludesConfig
from md2site.extcheck import ExternalOptions, run_external_check


def test_path_traversal_and_symlink_escapes_never_read_outside_repo(tmp_path: Path) -> None:
    secret_dir = tmp_path / "outside"
    secret_dir.mkdir()
    secret_file = secret_dir / "secret.txt"
    secret_file.write_text("TOP_SECRET_LEAK_TOKEN\n", encoding="utf-8")

    repo = tmp_path / "repo"
    docs = repo / "docs"
    out = repo / "_site"
    docs.mkdir(parents=True)
    # Symlink inside docs pointing outside repo_root
    symlink_md = docs / "escape.md"
    os.symlink(secret_file, symlink_md)

    (docs / "index.md").write_text(
        "# Traversal Checks\n\n"
        "{{#include ../../outside/secret.txt}}\n\n"
        '--8<-- "../../outside/secret.txt"\n\n'
        "![[../../outside/secret.txt]]\n",
        encoding="utf-8",
    )

    cfg = Config(
        docs_dir=docs,
        output_dir=out,
        repo_root=repo,
        obsidian=True,
        includes=IncludesConfig(enabled=True),
    )
    site = run_pipeline(cfg, write=True)
    html = (out / "index.html").read_text(encoding="utf-8")
    assert "TOP_SECRET_LEAK_TOKEN" not in html
    # Escapes produce explicit diagnostics rather than silently succeeding or reading outside.
    codes = {d.code for d in site.diagnostics}
    assert "MD2S017" in codes or "MD2S002" in codes


def test_1mb_single_line_mdx_and_unbalanced_tabs_stay_bounded(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir()
    payload = "<Badge label='x' /> " * 40_000  # ~800 KB single line JSX
    (docs / "giant.mdx").write_text(
        f"# Giant MDX\n\n<Tabs>\n<TabItem value='a'>\n{payload}\n",
        encoding="utf-8",
    )
    cfg = Config(
        docs_dir=docs, output_dir=out, repo_root=tmp_path, mdx=True, html_policy="sanitize"
    )
    site = run_pipeline(cfg, write=True)
    assert (out / "giant.html").is_file()
    assert any(d.code == "MD2S016" for d in site.diagnostics)


def test_hostile_attr_lists_strip_executable_attrs_and_warn(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir()
    (docs / "index.md").write_text(
        "# Attrs\n\n"
        "[link](other.md){.btn onclick=alert(1) style=color:red data-ok=yes}\n\n"
        "Paragraph {#p1 onmouseover=alert(2) href=javascript:alert(3)}\n\n"
        "Unclosed { .orphan\n",
        encoding="utf-8",
    )
    (docs / "other.md").write_text("# Other\n", encoding="utf-8")
    cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path, attr_lists=True)
    site = run_pipeline(cfg, write=True)
    html = (out / "index.html").read_text(encoding="utf-8")
    assert "onclick=" not in html
    assert "onmouseover=" not in html
    assert "javascript:alert" not in html
    assert 'data-ok="yes"' in html
    assert any(d.code == "MD2S021" for d in site.diagnostics)


def test_nav_import_cycles_and_malformed_redirect_from_and_alias_storm(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir()
    # Self/mutual nav cycle in _sidebar.md & redirect_from traversal
    (docs / "_sidebar.md").write_text(
        "* [A](a.md)\n  * [B](b.md)\n    * [A again](a.md)\n",
        encoding="utf-8",
    )
    (docs / "a.md").write_text(
        "---\nredirect_from:\n  - ../../etc/passwd\n---\n# A\n",
        encoding="utf-8",
    )
    (docs / "b.md").write_text("# B\n", encoding="utf-8")
    # Alias collision storm: 100 notes claiming same alias
    for i in range(100):
        (docs / f"note_{i:03d}.md").write_text(
            f"---\naliases: [shared-alias]\n---\n# Note {i}\n",
            encoding="utf-8",
        )
    (docs / "index.md").write_text("# Index\n\n[[shared-alias]]\n", encoding="utf-8")

    cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path, nav_from="sidebar")
    site = run_pipeline(cfg, write=True)
    assert (out / "index.html").is_file()
    assert not (tmp_path / "etc").exists()
    # Ambiguous wikilink emits MD2S003 rather than silently picking without warning.
    assert any(d.code == "MD2S003" for d in site.diagnostics)


def test_malformed_yaml_and_toml_frontmatter_emit_md2s009(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir()
    (docs / "bad_yaml.md").write_text(
        "---\ntitle: [unclosed\ntitle: dup\n---\n# Body\n",
        encoding="utf-8",
    )
    (docs / "bad_toml.md").write_text(
        "+++\ntitle = \n+++\n# Body 2\n",
        encoding="utf-8",
    )
    cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path)
    site = run_pipeline(cfg, write=True)
    md2s009_files = {d.file for d in site.diagnostics if d.code == "MD2S009"}
    assert "bad_yaml.md" in md2s009_files or "bad_toml.md" in md2s009_files


def test_corrupt_baseline_and_cache_dir_replaced_by_file_fail_cleanly(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "_site"
    docs.mkdir()
    out.mkdir()
    (docs / "index.md").write_text("# Home\n", encoding="utf-8")

    # 1. Corrupt baseline JSON raises BaselineError cleanly
    bad_base = tmp_path / "bad-baseline.json"
    bad_base.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(BaselineError):
        load_baseline_file(bad_base)

    # Wrong types inside baseline JSON raise BaselineError cleanly
    bad_base.write_text(json.dumps({"version": 1, "entries": "not-a-list"}), encoding="utf-8")
    with pytest.raises(BaselineError):
        load_baseline_file(bad_base)

    # 2. Cache path replaced by a regular file or symlink refuses write cleanly without crash
    cache_blocker = out / ".md2site-cache"
    cache_blocker.write_text("blocking file", encoding="utf-8")
    cfg_clean = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path)
    res_file = run_pipeline(cfg_clean, write=True)
    assert (out / "index.html").is_file()
    assert any(d.code == "MD2S016" for d in res_file.diagnostics)

    outside_dir = tmp_path / "outside_cache_target"
    outside_dir.mkdir()
    cache_blocker.unlink()
    os.symlink(outside_dir, cache_blocker)
    res_sym = run_pipeline(cfg_clean, write=True)
    assert (out / "index.html").is_file()
    assert not any(outside_dir.iterdir())
    assert any(d.code == "MD2S016" for d in res_sym.diagnostics)


def test_external_check_blocks_private_redirect_and_user_pass_credentials(tmp_path: Path) -> None:
    class _RedirectHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:9/private")
            self.end_headers()

        def do_HEAD(self) -> None:
            self.do_GET()

        def log_message(self, fmt: str, *args: object) -> None:
            _ = fmt, args

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _RedirectHandler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        port = srv.server_address[1]
        docs = tmp_path / "docs"
        docs.mkdir()
        (docs / "index.md").write_text(
            f"# Ext\n\n[priv](http://user:secret@127.0.0.1:{port}/r)\n",
            encoding="utf-8",
        )
        cfg = Config(docs_dir=docs, output_dir=tmp_path / "_site", repo_root=tmp_path)
        res = run_pipeline(cfg, write=False)
        # External check rejects private loopback when allow_private=False
        # and strips user:secret@ credentials cleanly from cached/diagnostic URLs.
        ext_res = run_external_check(res.site, cfg, ExternalOptions(allow_private=False))
        assert ext_res.diagnostics
        assert all("user:secret" not in (d.message + (d.target or "")) for d in ext_res.diagnostics)
        assert all(rec.outcome != "ok" for rec in ext_res.results.values())
    finally:
        srv.shutdown()
        srv.server_close()
