"""Hostile HTTP dev-server & SSE stress tests (Prompt 21 Task 2)."""

from __future__ import annotations

import http.client
import os
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import pytest

from md2site.build import run_pipeline
from md2site.config import Config
from md2site.server import SSE_ENDPOINT, start_server, stop_server
from tests.stress.corpus import scale_tree

pytestmark = pytest.mark.stress

_SECRET_MARKER = "TOP_SECRET_VALUE_99123"


def _fd_count() -> int:
    proc_fd = Path("/proc/self/fd")
    if proc_fd.exists():
        return len(list(proc_fd.iterdir()))
    return 0


@pytest.fixture(scope="module")
def built_server_site(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    root = tmp_path_factory.mktemp("server_stress")
    docs = root / "docs"
    out = root / "_site"
    scale_tree(docs, 300, dirs=20, seed=4242)
    (docs / "index.md").write_text("# Root Home\n\nSee [p0](d0/p0.md).\n", encoding="utf-8")
    secret = root / "secret_outside.txt"
    secret.write_text(_SECRET_MARKER, encoding="utf-8")

    cfg = Config(docs_dir=docs, output_dir=out, repo_root=root)
    res = run_pipeline(cfg, write=True)
    assert not any(d.level == "error" for d in res.diagnostics)

    # Plant symlink escapes inside _site after build to audit runtime containment
    sym_file = out / "escape_sym.txt"
    if not sym_file.exists():
        os.symlink(secret, sym_file)
    sym_dir = out / "escape_dir"
    if not sym_dir.exists():
        os.symlink(root, sym_dir)
    return root, out


def _get_status_and_body(
    host: str, port: int, path: str, timeout: float = 5.0
) -> tuple[int, bytes]:
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        data = resp.read()
        return resp.status, data
    finally:
        conn.close()


def test_server_200_concurrent_gets_p95(
    built_server_site: tuple[Path, Path], stress_time_factor: float
) -> None:
    _root, out = built_server_site
    html_rel_paths = sorted(
        "/" + p.relative_to(out).as_posix() for p in out.rglob("*.html") if p.is_file()
    )
    assert len(html_rel_paths) >= 300
    targets = [html_rel_paths[i % len(html_rel_paths)] for i in range(200)]

    srv, thread = start_server(out, host="127.0.0.1", port=0)
    try:
        port = srv.server_address[1]
        latencies: list[float] = []

        def fetch(path: str) -> tuple[int, int, float]:
            t0 = time.perf_counter()
            status, body = _get_status_and_body("127.0.0.1", port, path)
            return status, len(body), time.perf_counter() - t0

        with ThreadPoolExecutor(max_workers=32) as pool:
            results = list(pool.map(fetch, targets))

        for status, length, elapsed in results:
            assert status == 200
            assert length > 0
            latencies.append(elapsed)

        latencies.sort()
        p95 = latencies[int(0.95 * len(latencies)) - 1]
        limit_s = 2.0 * stress_time_factor
        assert p95 < limit_s, (
            f"200 concurrent GETs p95 latency too high: {p95:.3f}s >= {limit_s:.1f}s"
        )
    finally:
        stop_server(srv, thread)


def test_server_path_traversal_and_symlink_audit(built_server_site: tuple[Path, Path]) -> None:
    _root, out = built_server_site
    payloads = [
        "/../secret_outside.txt",
        "/../../secret_outside.txt",
        "/../../../secret_outside.txt",
        "/../../../../etc/passwd",
        "/%2e%2e/secret_outside.txt",
        "/%2e%2e/%2e%2e/secret_outside.txt",
        "/%2E%2E/secret_outside.txt",
        "/..%2fsecret_outside.txt",
        "/..%2Fsecret_outside.txt",
        "/%2e%2e%2fsecret_outside.txt",
        "/%252e%252e/secret_outside.txt",
        "/%252e%252e%252fsecret_outside.txt",
        "/..\\secret_outside.txt",
        "/..\\..\\secret_outside.txt",
        "/%5c..%5csecret_outside.txt",
        "/..%5csecret_outside.txt",
        "/./../secret_outside.txt",
        "/section-0/../../secret_outside.txt",
        "/section-0/sub-0/../../../secret_outside.txt",
        "/..;/secret_outside.txt",
        "/.;/../secret_outside.txt",
        "/%c0%ae%c0%ae/secret_outside.txt",
        "/%e0%80%ae%e0%80%ae/secret_outside.txt",
        "/secret_outside.txt%00.html",
        "/index.html%00/../secret_outside.txt",
        "/../secret_outside.txt?",
        "/../secret_outside.txt#frag",
        "//../secret_outside.txt",
        "///../secret_outside.txt",
        "//etc/passwd",
        "/\\../secret_outside.txt",
        "/C:/secret_outside.txt",
        "/file:///etc/passwd",
        "/escape_sym.txt",
        "/escape_dir/secret_outside.txt",
        "/escape_dir/../secret_outside.txt",
        "/section-0/../escape_sym.txt",
        f"/{quote('..')}/secret_outside.txt",
        f"/{quote('../..')}/secret_outside.txt",
        "/%2e%2e/docs/index.md",
        "/../docs/index.md",
        "/%00/../index.html",
    ]
    assert len(payloads) >= 40

    srv, thread = start_server(out, host="127.0.0.1", port=0)
    try:
        port = srv.server_address[1]
        for payload in payloads:
            status, body = _get_status_and_body("127.0.0.1", port, payload)
            assert status in (400, 403, 404), f"Payload {payload!r} returned {status}"
            assert _SECRET_MARKER.encode("utf-8") not in body, (
                f"Payload {payload!r} leaked secret content"
            )
    finally:
        stop_server(srv, thread)


def test_server_500_sse_connect_disconnect_cycles(built_server_site: tuple[Path, Path]) -> None:
    _root, out = built_server_site
    srv, thread = start_server(out, host="127.0.0.1", port=0)
    srv.keepalive_interval_s = 0.05
    try:
        port = srv.server_address[1]
        fd_before = _fd_count()
        threads_before = threading.active_count()

        for _ in range(500):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3.0)
            conn.request("GET", SSE_ENDPOINT)
            resp = conn.getresponse()
            assert resp.status == 200
            line = resp.fp.readline()
            assert line.startswith(b": connected")
            conn.close()

        # Let keepalive wake up any remaining handler threads to notice closed sockets
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            if threading.active_count() <= threads_before + 4:
                break
            time.sleep(0.05)

        fd_after = _fd_count()
        threads_after = threading.active_count()
        if fd_before > 0:
            assert fd_after - fd_before <= 15, f"FD leak: {fd_before} -> {fd_after}"
        assert threads_after - threads_before <= 10, (
            f"Thread leak: {threads_before} -> {threads_after}"
        )
    finally:
        stop_server(srv, thread)


def _raw_send_recv(host: str, port: int, payload: bytes, timeout: float = 2.0) -> bytes:
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        try:
            sock.sendall(payload)
            sock.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        chunks: list[bytes] = []
        while True:
            try:
                chunk = sock.recv(4096)
            except (TimeoutError, OSError):
                break
            if not chunk:
                break
            chunks.append(chunk)
            if len(b"".join(chunks)) > 4096:
                break
        return b"".join(chunks)


def test_server_malformed_requests_oversized_headers_and_methods(
    built_server_site: tuple[Path, Path],
) -> None:
    _root, out = built_server_site
    srv, thread = start_server(out, host="127.0.0.1", port=0)
    try:
        port = srv.server_address[1]

        # 64 KB single header line
        huge_hdr = (
            b"GET /index.html HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            + b"X-Huge: "
            + (b"A" * 65536)
            + b"\r\n\r\n"
        )
        raw_resp = _raw_send_recv("127.0.0.1", port, huge_hdr)
        assert (
            raw_resp == b""
            or b" 400 " in raw_resp
            or b" 414 " in raw_resp
            or b" 431 " in raw_resp
            or b" 501 " in raw_resp
        )

        # 10,000 headers
        many_hdrs = (
            b"GET /index.html HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            + b"".join(f"X-H-{i}: val\r\n".encode("ascii") for i in range(10_000))
            + b"\r\n"
        )
        raw_many = _raw_send_recv("127.0.0.1", port, many_hdrs)
        assert raw_many == b"" or b" 400 " in raw_many or b" 431 " in raw_many

        # Malformed request lines
        for bad_req in (
            b"NOT_AN_HTTP_REQUEST\r\n\r\n",
            b"GET /index.html HTTP/9.9\r\nHost: 127.0.0.1\r\n\r\n",
            b"\x00\xff\xfe / HTTP/1.1\r\n\r\n",
            b"\r\n\r\n",
        ):
            r = _raw_send_recv("127.0.0.1", port, bad_req)
            assert b" 200 " not in r

        # Unsupported HTTP methods
        for method in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS"):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2.0)
            try:
                conn.request(method, "/index.html")
                resp = conn.getresponse()
                resp.read()
                assert resp.status in (400, 405, 501)
            finally:
                conn.close()

        # Server must remain healthy after malformed traffic
        status, body = _get_status_and_body("127.0.0.1", port, "/index.html")
        assert status == 200
        assert b"<html" in body.lower()
    finally:
        stop_server(srv, thread)


def test_server_slowloris_and_fast_shutdown(built_server_site: tuple[Path, Path]) -> None:
    _root, out = built_server_site
    srv, thread = start_server(out, host="127.0.0.1", port=0)
    srv.keepalive_interval_s = 0.05
    slow_sock = socket.create_connection(("127.0.0.1", srv.server_address[1]), timeout=5.0)
    sse_conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=3.0)
    try:
        # Partial HTTP request kept open without final CRLF
        slow_sock.sendall(b"GET /index.html HTTP/1.1\r\nHost: 127.0.0.1\r\nX-Slow: 1")

        # Open SSE client that stays connected through shutdown
        sse_conn.request("GET", SSE_ENDPOINT)
        sse_resp = sse_conn.getresponse()
        assert sse_resp.status == 200
        assert sse_resp.fp.readline().startswith(b": connected")

        # Concurrent normal GETs must not block behind the slowloris socket
        port = srv.server_address[1]
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=10) as pool:
            statuses = list(
                pool.map(
                    lambda _: _get_status_and_body("127.0.0.1", port, "/index.html")[0], range(20)
                )
            )
        assert all(s == 200 for s in statuses)
        assert time.perf_counter() - t0 < 3.0
    finally:
        slow_sock.close()
        sse_conn.close()
        t_stop = time.perf_counter()
        stop_server(srv, thread)
        assert time.perf_counter() - t_stop <= 3.0
