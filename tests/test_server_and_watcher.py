"""Unit and integration tests for preview HTTP server, SSE, and watcher."""

from __future__ import annotations

import http.client
import os
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest

from md2site.config import Config
from md2site.server import SSE_ENDPOINT, start_server, stop_server
from md2site.watcher import EventDebouncer, WatchSession, should_ignore_path


def test_server_serves_html_with_sse_rejects_traversal_and_streams_events(tmp_path: Path) -> None:
    out_dir = tmp_path / "site"
    out_dir.mkdir()
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP SECRET", encoding="utf-8")

    html_file = out_dir / "index.html"
    html_file.write_text("<html><body><h1>Hello</h1></body></html>", encoding="utf-8")
    css_file = out_dir / "style.css"
    css_file.write_text("body { color: black; }\n", encoding="utf-8")
    os.symlink(secret, out_dir / "escape.txt")

    srv, thread = start_server(out_dir, host="127.0.0.1", port=0)
    try:
        port = srv.server_address[1]
        base = f"http://127.0.0.1:{port}"

        with urlopen(f"{base}/index.html", timeout=2.0) as resp:
            assert resp.status == 200
            assert resp.headers.get("Cache-Control") == "no-store"
            body = resp.read().decode("utf-8")
            assert "EventSource" in body
            assert SSE_ENDPOINT in body
        # On-disk HTML remains untouched
        assert "EventSource" not in html_file.read_text(encoding="utf-8")

        # CSS is served cleanly without script injection
        with urlopen(f"{base}/style.css", timeout=2.0) as resp:
            assert resp.status == 200
            assert "EventSource" not in resp.read().decode("utf-8")

        # Path traversal and symlink escape rejected
        for bad_path in ("/../secret.txt", "/%2e%2e/secret.txt", "/escape.txt"):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2.0)
            conn.request("GET", bad_path)
            r = conn.getresponse()
            r.read()
            conn.close()
            assert r.status in (403, 404)

        # Missing file returns 404
        with pytest.raises(HTTPError) as exc_info:
            urlopen(f"{base}/missing.html", timeout=2.0)
        assert exc_info.value.code == 404

        # SSE endpoint streams reload event
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3.0)
        conn.request("GET", SSE_ENDPOINT)
        sse_resp = conn.getresponse()
        assert sse_resp.status == 200
        assert "text/event-stream" in (sse_resp.getheader("Content-Type") or "")
        connected_line = sse_resp.fp.readline().decode("utf-8")
        assert connected_line.startswith(": connected")
        sse_resp.fp.readline()  # blank line

        srv.broadcaster.broadcast("reload")
        ev_line = sse_resp.fp.readline().decode("utf-8")
        data_line = sse_resp.fp.readline().decode("utf-8")
        assert ev_line.strip() == "event: reload"
        assert data_line.strip() == "data: reload"
        conn.close()
    finally:
        stop_server(srv, thread)


def test_should_ignore_path_filters_temp_and_output_files(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = docs / "_site"
    docs.mkdir()
    out.mkdir()
    cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path)

    assert should_ignore_path(out / "index.html", cfg)
    assert should_ignore_path(docs / ".git" / "HEAD", cfg)
    assert should_ignore_path(docs / "a.md~", cfg)
    assert should_ignore_path(docs / ".#a.md", cfg)
    assert should_ignore_path(docs / "#a.md#", cfg)
    assert should_ignore_path(docs / "a.swp", cfg)
    assert should_ignore_path(docs / "4913", cfg)
    assert not should_ignore_path(docs / "guide.md", cfg)


def test_debouncer_coalesces_events() -> None:
    batches: list[set[Path]] = []
    debouncer = EventDebouncer(batches.append, delay_s=0.5)
    try:
        debouncer.push(Path("a.md"))
        debouncer.push(Path("b.md"))
        debouncer.push(Path("a.md"))
        flushed = debouncer.flush_now()
        assert flushed == {Path("a.md"), Path("b.md")}
        assert batches == [{Path("a.md"), Path("b.md")}]
    finally:
        debouncer.stop()


def test_watch_session_incremental_vs_full_and_error_resilience(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Home\n\n## Intro\n\nOriginal body.\n", encoding="utf-8")
    (docs / "other.md").write_text("# Other\n\nSee [Home](./index.md).\n", encoding="utf-8")
    cfg_file = docs / "md2site.config.json"
    cfg_file.write_text('{"site_title": "Watch Test"}', encoding="utf-8")

    cfg = Config(
        site_title="Watch Test",
        docs_dir=docs,
        output_dir=docs / "_site",
        repo_root=tmp_path,
        config_path=cfg_file,
    )
    session = WatchSession(cfg, path_arg=docs, config_file=cfg_file)
    initial = session.initial_build()
    assert len(initial.site.pages) == 2

    other_mtime_before = os.stat(docs / "_site" / "other.html").st_mtime_ns

    # 1. Body-only edit -> incremental fast path
    (docs / "index.md").write_text(
        "# Home\n\n## Intro\n\nUpdated body content.\n", encoding="utf-8"
    )
    res_inc, was_inc, err_inc = session.handle_changes({docs / "index.md"})
    assert err_inc is None
    assert was_inc is True
    assert res_inc is not None
    assert "Updated body content." in (docs / "_site" / "index.html").read_text(encoding="utf-8")
    assert os.stat(docs / "_site" / "other.html").st_mtime_ns == other_mtime_before

    # 2. Heading change -> full rebuild
    (docs / "index.md").write_text(
        "# Home\n\n## New Section\n\nUpdated body content.\n", encoding="utf-8"
    )
    res_full, was_full_inc, err_full = session.handle_changes({docs / "index.md"})
    assert err_full is None
    assert was_full_inc is False
    assert res_full is not None
    assert "New Section" in (docs / "_site" / "index.html").read_text(encoding="utf-8")

    # 3. Mid-edit broken JSON config -> keeps serving previous build without crashing
    cfg_file.write_text("{broken", encoding="utf-8")
    res_bad, _, err_bad = session.handle_changes({cfg_file})
    assert res_bad is None
    assert err_bad is not None
    assert (docs / "_site" / "index.html").is_file()
    time.sleep(0.01)
