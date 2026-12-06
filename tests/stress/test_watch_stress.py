"""Watch-mode storm and stability stress tests (Prompt 21 Task 3)."""

from __future__ import annotations

import contextlib
import hashlib
import http.client
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

try:
    import psutil
except ImportError:  # pragma: no cover - optional [stress] extra
    psutil = None  # type: ignore[assignment]

import pytest

from md2site.server import SSE_ENDPOINT
from tests.stress.corpus import scale_tree
from tests.stress.harness import tree_hash

pytestmark = [
    pytest.mark.stress,
    pytest.mark.skipif(psutil is None, reason="psutil not installed"),
]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _http_get(host: str, port: int, path: str, timeout: float = 3.0) -> tuple[int, str]:
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        body = resp.read().decode("utf-8", errors="replace")
        return resp.status, body
    finally:
        conn.close()


def _wait_until(pred: Callable[[], bool], *, timeout: float, interval: float = 0.15) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if pred():
                return True
        except OSError:
            pass
        time.sleep(interval)
    return False


def _strip_live_reload_script(html_text: str) -> str:
    exact_snippet = (
        "<script>\n"
        "(function () {\n"
        f'  var es = new EventSource("{SSE_ENDPOINT}");\n'
        '  es.addEventListener("reload", function () { window.location.reload(); });\n'
        "})();\n"
        "</script>\n"
    )
    if exact_snippet in html_text:
        return html_text.replace(exact_snippet, "")
    es_idx = html_text.find("EventSource")
    if es_idx != -1:
        sc_start = html_text.rfind("<script", 0, es_idx)
        sc_end = html_text.find("</script>", es_idx)
        if sc_start != -1 and sc_end != -1:
            end_pos = sc_end + len("</script>")
            if end_pos < len(html_text) and html_text[end_pos] == "\n":
                end_pos += 1
            return html_text[:sc_start] + html_text[end_pos:]
    return html_text


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_watch_500_pages_storms_consistency_and_leaks(
    tmp_path: Path, stress_time_factor: float
) -> None:
    if os.name == "nt":
        pytest.skip("POSIX watch stress test targets Unix signals and inotify/FSEvents")

    docs = tmp_path / "docs"
    out = docs / "_site"
    scale_tree(docs, 500, dirs=25, seed=99)
    (docs / "index.md").write_text("# Watch Stress Root\n\nSee [p0](d0/p0.md).\n", encoding="utf-8")
    (docs / "swap.md").write_text(
        "# Swap File\n\nTemporary file before dir swap.\n", encoding="utf-8"
    )
    cfg_file = docs / "md2site.config.json"
    cfg_file.write_text(json.dumps({"site_title": "Watch Storm Base"}), encoding="utf-8")

    port = _free_port()
    cmd = [
        sys.executable,
        "-m",
        "md2site",
        "watch",
        str(docs),
        "--config",
        str(cfg_file),
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
    ]
    out_log = tmp_path / "watch.out"
    err_log = tmp_path / "watch.err"
    out_fh = out_log.open("w+", encoding="utf-8")
    err_fh = err_log.open("w+", encoding="utf-8")
    proc = subprocess.Popen(
        cmd,
        cwd=str(tmp_path),
        stdout=out_fh,
        stderr=err_fh,
        text=True,
    )
    reload_events: list[str] = []
    stop_sse = threading.Event()
    sse_thread: threading.Thread | None = None

    try:
        ready = _wait_until(
            lambda: _http_get("127.0.0.1", port, "/index.html")[0] == 200,
            timeout=20.0 * stress_time_factor,
        )
        assert ready, f"md2site watch failed to serve /index.html (rc={proc.poll()})"

        def _sse_reader() -> None:
            while not stop_sse.is_set():
                conn: http.client.HTTPConnection | None = None
                try:
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2.0)
                    conn.request("GET", SSE_ENDPOINT)
                    resp = conn.getresponse()
                    while not stop_sse.is_set():
                        line = resp.fp.readline()
                        if not line:
                            break
                        text = line.decode("utf-8", errors="replace").strip()
                        if text.startswith("data: "):
                            reload_events.append(text.removeprefix("data: ").strip())
                except OSError:
                    time.sleep(0.1)
                finally:
                    if conn is not None:
                        with contextlib.suppress(Exception):
                            conn.close()

        sse_thread = threading.Thread(target=_sse_reader, daemon=True)
        sse_thread.start()

        ps_proc = psutil.Process(proc.pid)
        initial_rss_mb = ps_proc.memory_info().rss / (1024 * 1024)
        initial_fds = ps_proc.num_fds()

        # Helper to assert HTTP keeps responding during storms
        def check_alive() -> None:
            status, _ = _http_get("127.0.0.1", port, "/index.html")
            assert status == 200

        # Storm 1: Touch a batch of markdown files
        now_ns = time.time_ns() + 1_000_000_000
        for p in sorted(docs.rglob("*.md"))[:100]:
            os.utime(p, ns=(now_ns, now_ns))
        check_alive()

        # Storm 2: Rename a directory containing multiple .md files
        shutil.move(str(docs / "d0"), str(docs / "d0_renamed"))
        assert _wait_until(
            lambda: (
                _http_get("127.0.0.1", port, "/d0_renamed/p0.html")[0] == 200
                and _http_get("127.0.0.1", port, "/d0/p0.html")[0] == 404
            ),
            timeout=15.0 * stress_time_factor,
        ), "Directory rename did not trigger expected output update"

        # Storm 3: Delete & recreate a file
        target_p1 = docs / "d1" / "p1.md"
        target_p1.unlink()
        time.sleep(0.35)
        target_p1.write_text("# Recreated P1\n\nRecreated Storm Content 777.\n", encoding="utf-8")
        assert _wait_until(
            lambda: (
                "Recreated Storm Content 777." in _http_get("127.0.0.1", port, "/d1/p1.html")[1]
            ),
            timeout=15.0 * stress_time_factor,
        )

        # Storm 4: Burst-create 200 files inside 1 second
        burst_dir = docs / "burst"
        burst_dir.mkdir(exist_ok=True)
        for idx in range(200):
            (burst_dir / f"b{idx:03d}.md").write_text(
                f"# Burst {idx}\n\nLink [root](../index.md).\n",
                encoding="utf-8",
            )
        assert _wait_until(
            lambda: _http_get("127.0.0.1", port, "/burst/b199.html")[0] == 200,
            timeout=25.0 * stress_time_factor,
        ), (
            "Storm 4 burst/b199.html missing; "
            f"out_burst={len(list((out / 'burst').glob('*.html')))}; "
            f"stderr={err_log.read_text(encoding='utf-8')[-600:]}"
        )

        # Storm 5: Edit configuration mid-watch
        cfg_file.write_text(json.dumps({"site_title": "Storm Config Updated"}), encoding="utf-8")
        assert _wait_until(
            lambda: "Storm Config Updated" in _http_get("127.0.0.1", port, "/index.html")[1],
            timeout=20.0 * stress_time_factor,
        )

        # Storm 6: Replace a file with a directory containing a page
        swap_path = docs / "swap.md"
        if swap_path.exists():
            swap_path.unlink()
        swap_path.mkdir(exist_ok=True)
        (swap_path / "inner.md").write_text("# Inside Swapped Dir\n\nAlive.\n", encoding="utf-8")
        assert _wait_until(
            lambda: _http_get("127.0.0.1", port, "/swap.md/inner.html")[0] == 200,
            timeout=15.0 * stress_time_factor,
        )

        # Allow final debounced rebuild to finish completely
        time.sleep(0.6)
        assert reload_events, "Expected at least one SSE reload event across storms"

        # Compare watch output directory hash against a clean fresh build
        fresh_out = tmp_path / "fresh_site"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "md2site",
                "build",
                str(docs),
                "--config",
                str(cfg_file),
                "--out",
                str(fresh_out),
                "--quiet",
            ],
            cwd=str(tmp_path),
            check=True,
            timeout=30,
        )
        assert tree_hash(out) == tree_hash(fresh_out), (
            "Watch output directory drifted from fresh build after storms"
        )

        # Verify served HTTP bodies (stripped of SSE snippet) match fresh build bytes
        for rel in ("index.html", "d0_renamed/p0.html", "d1/p1.html", "burst/b199.html"):
            status, served_body = _http_get("127.0.0.1", port, f"/{rel}")
            assert status == 200
            clean_served = _strip_live_reload_script(served_body).encode("utf-8")
            fresh_bytes = (fresh_out / rel).read_bytes()
            assert _sha256_bytes(clean_served) == _sha256_bytes(fresh_bytes), (
                f"Served HTTP content diverged from fresh build for {rel}"
            )

        # RSS and FD leak check
        after_rss_mb = ps_proc.memory_info().rss / (1024 * 1024)
        after_fds = ps_proc.num_fds()
        assert after_rss_mb <= max(initial_rss_mb * 1.5, initial_rss_mb + 40.0), (
            f"Watch RSS grew unexpectedly: {initial_rss_mb:.1f} -> {after_rss_mb:.1f} MB"
        )
        assert after_fds - initial_fds <= 20, (
            f"Watch FDs grew unexpectedly: {initial_fds} -> {after_fds}"
        )

        # Clean shutdown on SIGINT <= 5s
        stop_sse.set()
        t_sig = time.perf_counter()
        proc.send_signal(signal.SIGINT)
        rc = proc.wait(timeout=5.0)
        assert time.perf_counter() - t_sig <= 5.0
        assert rc == 0 or rc == -signal.SIGINT
    finally:
        stop_sse.set()
        if sse_thread is not None:
            sse_thread.join(timeout=2.0)
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()
        out_fh.close()
        err_fh.close()


def test_incremental_latency(tmp_path: Path, stress_time_factor: float) -> None:
    """Prompt 22 Task 8: single-page edit incremental rebuild at 1,000 pages <= 150 ms."""
    from md2site.config import load_config
    from md2site.watcher import WatchSession

    docs = tmp_path / "docs"
    scale_tree(docs, 1000, dirs=25, seed=77)
    cfg = load_config(docs)
    session = WatchSession(cfg, path_arg=docs, config_file=None)
    session.initial_build()

    target = docs / "d0" / "p0.md"
    orig_text = target.read_text(encoding="utf-8")
    # Preserve heading + existing links so structural signature matches incremental fast-path
    target.write_text(
        orig_text + "\nUpdated body paragraph for incremental latency check.\n",
        encoding="utf-8",
    )

    t0 = time.perf_counter()
    result, was_inc, err = session.handle_changes({target})
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert err is None
    assert was_inc is True
    assert result is not None
    limit_ms = 150.0 * stress_time_factor
    assert elapsed_ms <= limit_ms, (
        f"Incremental rebuild at 1,000 pages took {elapsed_ms:.1f} ms > {limit_ms:.1f} ms"
    )
    rendered = (cfg.output_dir / "d0" / "p0.html").read_text(encoding="utf-8")
    assert "Updated body paragraph for incremental latency check." in rendered
