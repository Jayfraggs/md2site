"""Unit tests for search index, search JS scorer, Mermaid bundling, and asset emission."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path, PurePosixPath

import pytest

from md2site.assets import (
    MANIFEST_FILENAME,
    clean_stale_files,
    emit_copies,
    emit_static,
    plan_static_rel_paths,
)
from md2site.config import Config, ConfigError, SearchConfig
from md2site.links import resolve_site
from md2site.markdown import make_engine, parse, render
from md2site.model import Site
from md2site.nav import build_nav
from md2site.render import render_page
from md2site.scanner import scan
from md2site.search import build_index, build_search_index_js, render_search_index_js


def test_search_index_excludes_drafts_optout_truncates_and_escapes(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text(
        "# Alpha\n\n## Sub\n\nHello </script> world\u2028line\u2029end.\n",
        encoding="utf-8",
    )
    (docs / "b.md").write_text(
        "---\nsearch: false\n---\n# Hidden Search\n\nSecret body.\n",
        encoding="utf-8",
    )
    (docs / "draft.md").write_text(
        "---\ndraft: true\n---\n# Draft Page\n\nDraft text.\n",
        encoding="utf-8",
    )
    (docs / "long.md").write_text("# Long\n\n" + ("word " * 50) + "\n", encoding="utf-8")

    cfg = Config(
        docs_dir=docs,
        output_dir=docs / "_site",
        repo_root=tmp_path,
        search=SearchConfig(enabled=True, body_chars=30),
    )
    pages, diags = scan(cfg)
    eng = make_engine(cfg)
    for p in pages:
        parse(p, p.src.read_text(encoding="utf-8"), eng)
    site = Site(cfg, pages, build_nav(pages), {}, [], diags)

    entries = build_index(site)
    assert [e["u"] for e in entries] == ["a.html", "long.html"]
    assert entries[0]["t"] == "Alpha"
    assert entries[0]["h"] == [["Alpha", "alpha", 1], ["Sub", "sub"]]
    assert len(entries[1]["b"]) <= 30

    js_payload = build_search_index_js(site)
    assert js_payload.startswith("window.__MD2SITE_INDEX__=[")
    assert js_payload.endswith("];")
    assert "</script>" not in js_payload
    assert "\u2028" not in js_payload
    assert "\u2029" not in js_payload

    json_str = js_payload.removeprefix("window.__MD2SITE_INDEX__=").removesuffix(";")
    decoded = json.loads(json_str)
    assert decoded == entries


def test_search_js_escaping_roundtrip() -> None:
    entries = [{"t": "X", "u": "x.html", "h": [], "b": "</script><script>alert(1)</script>"}]
    js = render_search_index_js(entries)
    assert "</script>" not in js
    parsed = json.loads(js.removeprefix("window.__MD2SITE_INDEX__=").removesuffix(";"))
    assert parsed == entries


def test_search_js_scorer_via_node() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    search_js = (
        Path(__file__).resolve().parent.parent / "src" / "md2site" / "static" / "js" / "search.js"
    )
    script = f"""
const {{ searchEntries }} = require({json.dumps(str(search_js))});
const entries = [
  {{
    t: "Guide Overview",
    u: "guide/index.html",
    h: [["Install", "install"]],
    b: "Body mentions configuration."
  }},
  {{
    t: "CLI Reference",
    u: "cli.html",
    h: [["Build Command", "build-command"]],
    b: "Run md2site build in docs."
  }},
  {{
    t: "Café Notes",
    u: "cafe.html",
    h: [["Espresso Setup", "espresso-setup"]],
    b: "Coffee brewing guide."
  }}
];
const r1 = searchEntries(entries, "gui");
if (r1.length !== 2 || r1[0].entry.u !== "guide/index.html") {{
  throw new Error("title should outrank body");
}}
const r2 = searchEntries(entries, "buil");
if (r2.length !== 1 || r2[0].url !== "cli.html#build-command") {{
  throw new Error("heading hit should link to #id");
}}
const r3 = searchEntries(entries, "café espre");
if (r3.length !== 1 || r3[0].entry.u !== "cafe.html") {{
  throw new Error("unicode multi-token failed");
}}
console.log("OK");
"""
    proc = subprocess.run([node, "-e", script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "OK"


def test_mermaid_disabled_and_vendored_bundle_integrity(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Home\n", encoding="utf-8")
    (docs / "diag.md").write_text(
        "# Diagram\n\n```mermaid\ngraph TD; A-->B;\n```\n", encoding="utf-8"
    )

    # Enabled
    cfg_on = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=tmp_path, mermaid=True)
    pages_on, _ = scan(cfg_on)
    eng_on = make_engine(cfg_on)
    for p in pages_on:
        parse(p, p.src.read_text(encoding="utf-8"), eng_on)
    site_on = Site(cfg_on, pages_on, build_nav(pages_on), {p.rel: p for p in pages_on}, [], [])
    diag_html = render_page(
        site_on,
        site_on.by_rel[PurePosixPath("diag.md")],
        render(site_on.by_rel[PurePosixPath("diag.md")], eng_on),
        strict=True,
    )
    home_html = render_page(
        site_on,
        site_on.by_rel[PurePosixPath("index.md")],
        render(site_on.by_rel[PurePosixPath("index.md")], eng_on),
        strict=True,
    )
    assert "vendor/mermaid.min.js" in diag_html
    assert "mermaid-init.js" in diag_html
    assert diag_html.index("vendor/mermaid.min.js") < diag_html.index("mermaid-init.js")
    assert "vendor/mermaid.min.js" not in home_html

    # Disabled
    cfg_off = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=tmp_path, mermaid=False)
    pages_off, _ = scan(cfg_off)
    eng_off = make_engine(cfg_off)
    for p in pages_off:
        parse(p, p.src.read_text(encoding="utf-8"), eng_off)
    site_off = Site(cfg_off, pages_off, build_nav(pages_off), {p.rel: p for p in pages_off}, [], [])
    diag_off_body = render(site_off.by_rel[PurePosixPath("diag.md")], eng_off)
    diag_off_html = render_page(
        site_off, site_off.by_rel[PurePosixPath("diag.md")], diag_off_body, strict=True
    )
    assert '<div class="code-block" data-lang="mermaid"><pre><code>' in diag_off_body
    assert "vendor/mermaid.min.js" not in diag_off_html

    # Verify vendored mermaid.min.js hash matches THIRD_PARTY_LICENSES.md
    root = Path(__file__).resolve().parent.parent
    vendor_file = root / "src" / "md2site" / "static" / "vendor" / "mermaid.min.js"
    assert vendor_file.is_file()
    digest = hashlib.sha256(vendor_file.read_bytes()).hexdigest()
    licenses_md = (root / "THIRD_PARTY_LICENSES.md").read_text(encoding="utf-8")
    assert digest in licenses_md


def test_emit_static_copies_idempotency_and_stale_cleanup(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    docs = repo / "docs"
    ext = repo / "shared"
    docs.mkdir(parents=True)
    ext.mkdir(parents=True)
    (docs / "custom.css").write_text("body { margin: 0; }\n", encoding="utf-8")
    (docs / "pic.png").write_bytes(b"IMG1")
    (ext / "logo.png").write_bytes(b"EXT1")
    (docs / "index.md").write_text(
        "# Home\n\n![in](./pic.png)\n![out](../shared/logo.png)\n", encoding="utf-8"
    )

    out_dir = docs / "_site"
    cfg = Config(docs_dir=docs, output_dir=out_dir, repo_root=repo)
    pages, diags = scan(cfg)
    eng = make_engine(cfg)
    for p in pages:
        parse(p, p.src.read_text(encoding="utf-8"), eng)
    site = Site(cfg, pages, build_nav(pages), {}, [], diags)
    resolve_site(site)

    search_js = build_search_index_js(site)
    written_static_1 = emit_static(cfg, out_dir, has_mermaid=False, search_index_js=search_js)
    written_copies_1 = emit_copies(site, out_dir)
    assert (out_dir / "assets" / "md2site.css").is_file()
    assert (out_dir / "assets" / "pygments.css").is_file()
    assert (out_dir / "assets" / "app.js").is_file()
    assert (out_dir / "assets" / "search.js").is_file()
    assert (out_dir / "assets" / "search-index.js").is_file()
    assert (out_dir / "custom.css").is_file()
    assert (out_dir / "pic.png").is_file()
    assert (out_dir / "_external" / "shared" / "logo.png").is_file()
    assert not (out_dir / "assets" / "vendor" / "mermaid.min.js").exists()
    assert len(written_static_1) > 0
    assert len(written_copies_1) == 2

    # Second run writes nothing and keeps mtimes identical
    mtime_before = os.stat(out_dir / "assets" / "md2site.css").st_mtime_ns
    written_static_2 = emit_static(cfg, out_dir, has_mermaid=False, search_index_js=search_js)
    written_copies_2 = emit_copies(site, out_dir)
    assert written_static_2 == []
    assert written_copies_2 == []
    assert os.stat(out_dir / "assets" / "md2site.css").st_mtime_ns == mtime_before

    # Stale file cleanup
    stale = out_dir / "old_dir" / "stale.html"
    stale.parent.mkdir(parents=True)
    stale.write_text("stale", encoding="utf-8")

    expected = [
        *plan_static_rel_paths(cfg, has_mermaid=False, has_search_index=True),
        *(a.dest_rel for a in site.assets),
    ]
    removed = clean_stale_files(out_dir, expected, cfg)
    assert removed == [stale]
    assert not stale.exists()
    assert not stale.parent.exists()
    assert (out_dir / MANIFEST_FILENAME).is_file()

    # Mermaid emit adds vendor + init
    written_mermaid = emit_static(cfg, out_dir, has_mermaid=True, search_index_js=search_js)
    assert (out_dir / "assets" / "vendor" / "mermaid.min.js").is_file()
    assert (out_dir / "assets" / "mermaid-init.js").is_file()
    assert len(written_mermaid) == 2


def test_refuses_unsafe_output_dir(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    docs = repo / "docs"
    docs.mkdir(parents=True)
    cfg = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=repo)

    for bad_out in (docs, repo, tmp_path):
        with pytest.raises(ConfigError):
            emit_static(cfg, bad_out)
        with pytest.raises(ConfigError):
            clean_stale_files(bad_out, [], cfg)


def test_clean_stale_files_reaps_dead_tmp_and_preserves_live_tmp(tmp_path: Path) -> None:
    import os
    import subprocess
    import sys

    repo = tmp_path / "repo"
    docs = repo / "docs"
    out_dir = docs / "_site"
    docs.mkdir(parents=True)
    out_dir.mkdir(parents=True)
    cfg = Config(docs_dir=docs, output_dir=out_dir, repo_root=repo)

    # Spawn and wait on a tiny child process to guarantee a dead PID on POSIX.
    dead_proc = subprocess.Popen([sys.executable, "-c", "pass"])
    dead_pid = dead_proc.pid
    dead_proc.wait(timeout=10)

    dead_tmp = out_dir / f".tmp.{dead_pid}.12345"
    live_tmp = out_dir / f".tmp.{os.getpid()}.12345"
    other_tmp = out_dir / ".tmp.custom"
    dead_tmp.write_bytes(b"orphaned")
    live_tmp.write_bytes(b"inflight")
    other_tmp.write_bytes(b"unknown")

    removed = clean_stale_files(out_dir, [], cfg)
    if os.name == "posix":
        assert dead_tmp in removed
        assert not dead_tmp.exists()
    else:
        assert dead_tmp.exists()
    assert live_tmp.exists()
    assert other_tmp.exists()


def test_new_js_has_no_fetch_or_modules_or_cdns() -> None:
    js_dir = Path(__file__).resolve().parent.parent / "src" / "md2site" / "static" / "js"
    for name in ("search-core.js", "search.js", "mermaid-init.js"):
        content = (js_dir / name).read_text(encoding="utf-8")
        assert "fetch(" not in content
        assert "http://" not in content.replace("http://www.w3.org/2000/svg", "")
        assert "https://" not in content
        assert not re.search(r"^\s*(?:import|export)\s", content, re.MULTILINE)


def test_search_index_payload_growth_within_10_pct_and_deterministic(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    docs_dir = repo_root / "docs"
    cfg_docs = Config(
        docs_dir=docs_dir,
        output_dir=tmp_path / "_site_docs",
        repo_root=repo_root,
        search=SearchConfig(enabled=True),
    )
    pages, diags = scan(cfg_docs)
    eng = make_engine(cfg_docs)
    for p in pages:
        parse(p, p.src.read_text(encoding="utf-8"), eng)
    site_docs = Site(cfg_docs, pages, build_nav(pages), {}, [], diags)
    resolve_site(site_docs)
    js_docs_1 = build_search_index_js(site_docs)
    js_docs_2 = build_search_index_js(site_docs)
    assert js_docs_1 == js_docs_2
    # v0.3: 316,256 B; v0.5: <= 365,000 B; final pack (+10 docs pages): <= 450,000 B
    assert len(js_docs_1.encode("utf-8")) <= 450_000

    # scale_1000 baseline was 111,277 bytes -> <= 10% budget = 122,404 bytes
    s_docs = tmp_path / "scale1k"
    s_docs.mkdir()
    for i in range(1000):
        d = s_docs / f"dir_{i % 10}"
        d.mkdir(exist_ok=True)
        nxt = f"../dir_{(i + 1) % 10}/page_{i + 1:04d}.md" if i < 999 else "../dir_0/page_0000.md"
        (d / f"page_{i:04d}.md").write_text(
            f"# Page {i:04d}\n\nLink to [next]({nxt}).\n", encoding="utf-8"
        )
    (s_docs / "index.md").write_text("# Scale 1000\n", encoding="utf-8")
    cfg_1k = Config(
        docs_dir=s_docs,
        output_dir=tmp_path / "_site_1k",
        repo_root=tmp_path,
        search=SearchConfig(enabled=True),
    )
    p1k, d1k = scan(cfg_1k)
    e1k = make_engine(cfg_1k)
    for p in p1k:
        parse(p, p.src.read_text(encoding="utf-8"), e1k)
    site_1k = Site(cfg_1k, p1k, build_nav(p1k), {}, [], d1k)
    resolve_site(site_1k)
    js_1k = build_search_index_js(site_1k)
    assert len(js_1k.encode("utf-8")) <= 122_404


def test_write_if_changed_is_atomic_on_interrupt(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from md2site.assets import write_if_changed

    dest = tmp_path / "out" / "index.html"
    assert write_if_changed(dest, b"<html>good</html>") is True

    def _boom(*_args: object, **_kwargs: object) -> None:
        raise KeyboardInterrupt("simulated interrupt")

    monkeypatch.setattr("md2site.assets.os.replace", _boom)
    with pytest.raises(KeyboardInterrupt):
        write_if_changed(dest, b"<html>partial</html>")

    assert dest.read_bytes() == b"<html>good</html>"
    leftovers = [p for p in dest.parent.iterdir() if p.name != "index.html"]
    assert leftovers == []


def test_search_index_respects_max_index_bytes_deterministically(tmp_path: Path) -> None:
    from md2site.config import SearchConfig

    docs = tmp_path / "docs"
    docs.mkdir()
    for i in range(6):
        (docs / f"doc_{i}.md").write_text(
            f"# Doc {i}\n\n## Section {i}\n\n" + (f"keyword_{i} content " * 40),
            encoding="utf-8",
        )

    def _build_js(budget: int) -> str:
        cfg = Config(
            docs_dir=docs,
            output_dir=docs / "_site",
            repo_root=tmp_path,
            search=SearchConfig(enabled=True, body_chars=6000, max_index_bytes=budget),
        )
        pages, diags = scan(cfg)
        eng = make_engine(cfg)
        for p in pages:
            parse(p, p.src.read_text(encoding="utf-8"), eng)
        site = Site(cfg, pages, build_nav(pages), {}, [], diags)
        return build_search_index_js(site)

    full_js = _build_js(0)
    full_size = len(full_js.encode("utf-8"))
    assert full_size > 800

    # Stage 1 budget: tight enough to shrink bodies while keeping all 6 docs + headings
    tight_budget = 650
    bounded_1 = _build_js(tight_budget)
    bounded_2 = _build_js(tight_budget)
    assert bounded_1 == bounded_2
    assert len(bounded_1.encode("utf-8")) <= tight_budget
    decoded_1 = json.loads(bounded_1.removeprefix("window.__MD2SITE_INDEX__=").removesuffix(";"))
    assert len(decoded_1) == 6
    assert all(e["h"] for e in decoded_1)

    # Stage 2/3 ultra-tight budget: stays valid JS under byte limit
    tiny_budget = 220
    bounded_tiny = _build_js(tiny_budget)
    assert len(bounded_tiny.encode("utf-8")) <= tiny_budget
    decoded_tiny = json.loads(
        bounded_tiny.removeprefix("window.__MD2SITE_INDEX__=").removesuffix(";")
    )
    assert isinstance(decoded_tiny, list)
    assert len(decoded_tiny) >= 1
