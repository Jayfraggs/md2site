"""External link checker tests (no real internet: local servers only)."""

from __future__ import annotations

import contextlib
import http.client
import http.server
import json
import shutil
import socket
import ssl
import struct
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest

import md2site.extcheck as extcheck
from md2site.build import BuildResult, run_pipeline
from md2site.cli import main
from md2site.config import ConfigError, load_config
from md2site.diagnostics import MD2S018
from md2site.extcheck import ExternalOptions, load_cache, normalize_url
from tests.test_patches_and_fix import _validate_against_schema


def write_docs(
    tmp_path: Path, files: dict[str, str], config: dict[str, object] | None = None
) -> Path:
    docs = tmp_path / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    for rel, content in files.items():
        target = docs / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    if config is not None:
        (docs / "md2site.config.json").write_text(json.dumps(config), encoding="utf-8")
    return docs


def test_check_without_external_never_touches_the_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """MANDATORY: plain `check` must not open a socket or create external.json."""
    docs = write_docs(
        tmp_path,
        {"index.md": "# Home\n\n[x](https://example.com/a) ![i](http://example.org/i.png)\n"},
    )

    def boom(*args: object, **kwargs: object) -> None:
        raise AssertionError("network access attempted without --external")

    monkeypatch.setattr(socket, "socket", boom)
    monkeypatch.setattr(socket, "create_connection", boom)
    monkeypatch.setattr(socket, "getaddrinfo", boom)
    assert main(["check", str(docs)]) == 0
    assert main(["check", str(docs), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert "external" not in out
    assert not list(tmp_path.rglob("external.json"))


def test_refresh_and_allow_private_require_external(tmp_path: Path) -> None:
    docs = write_docs(tmp_path, {"index.md": "# Home\n"})
    assert main(["check", str(docs), "--refresh"]) == 2
    assert main(["fix", str(docs), "--allow-private"]) == 2


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("timeout", 0),
        ("timeout", 121),
        ("concurrency", 33),
        ("concurrency", 0),
        ("retries", 6),
        ("ttl_hours", -1),
        ("per_host", 9),
        ("per_host", 0),
    ],
)
def test_external_check_config_validation(tmp_path: Path, key: str, value: int) -> None:
    docs = write_docs(tmp_path, {"index.md": "# Home\n"}, {"external_check": {key: value}})
    with pytest.raises(ConfigError, match=f"external_check.{key}"):
        load_config(docs)


def test_external_check_config_defaults(tmp_path: Path) -> None:
    docs = write_docs(tmp_path, {"index.md": "# Home\n"})
    cfg = load_config(docs).external_check
    assert (cfg.timeout, cfg.concurrency, cfg.retries, cfg.ttl_hours, cfg.per_host) == (
        10,
        8,
        1,
        168,
        2,
    )
    assert cfg.ignore == ()


# ----------------------------------------------------------------------------- local servers


@dataclass
class Recorder:
    """Server-side observations shared with the tests."""

    lock: threading.Lock = field(default_factory=threading.Lock)
    requests: list[tuple[str, str]] = field(default_factory=list)
    headers: list[dict[str, str]] = field(default_factory=list)
    starts: list[float] = field(default_factory=list)
    inflight: int = 0
    max_inflight: int = 0
    counters: dict[str, int] = field(default_factory=dict)
    state: dict[str, Any] = field(default_factory=dict)
    sent_huge: int = 0

    def enter(self, method: str, path: str, headers: dict[str, str]) -> int:
        with self.lock:
            self.requests.append((method, path))
            self.headers.append(headers)
            self.starts.append(time.monotonic())
            self.inflight += 1
            self.max_inflight = max(self.max_inflight, self.inflight)
            self.counters[path] = self.counters.get(path, 0) + 1
            return self.counters[path]

    def leave(self) -> None:
        with self.lock:
            self.inflight -= 1

    def paths(self, method: str | None = None) -> list[str]:
        return [p for m, p in self.requests if method is None or m == method]


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def do_HEAD(self) -> None:  # noqa: N802
        self._serve("HEAD")

    def do_GET(self) -> None:  # noqa: N802
        self._serve("GET")

    def _send(
        self,
        method: str,
        code: int,
        headers: dict[str, str] | None = None,
        body: bytes = b"",
    ) -> None:
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        if "Content-Length" not in (headers or {}):
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if method != "HEAD":
            self.wfile.write(body)

    def _serve(self, method: str) -> None:
        rec: Recorder = self.server.rec  # type: ignore[attr-defined]
        path = urlsplit(self.path).path
        n = rec.enter(method, path, {k.lower(): v for k, v in self.headers.items()})
        self._left_early = False
        try:
            self._route(method, path, n, rec)
        except (BrokenPipeError, ConnectionResetError, ssl.SSLError):
            pass
        finally:
            if not self._left_early:
                rec.leave()

    def _route(self, method: str, path: str, n: int, rec: Recorder) -> None:  # noqa: C901
        send = self._send
        if path in ("/200", "/dup", "/guide") or path.startswith("/ok/"):
            if path.startswith("/ok/slow"):
                time.sleep(0.15)
                rec.leave()
                self._left_early = True
            send(method, 200, body=b"ok")
        elif path == "/204":
            send(method, 204)
        elif path == "/301":
            send(method, 301, {"Location": "/200"})
        elif path == "/308":
            send(method, 308, {"Location": "/200"})
        elif path == "/c1":
            send(method, 302, {"Location": "/c2"})
        elif path == "/c2":
            send(method, 307, {"Location": "/c3"})
        elif path == "/c3":
            send(method, 303, {"Location": "/200"})
        elif path == "/loop":
            send(method, 302, {"Location": "/loop"})
        elif path == "/to-private":
            send(method, 302, {"Location": "http://10.255.255.1/secret"})
        elif path == "/to-loopback":
            send(method, 302, {"Location": "http://127.0.0.1:1/x"})
        elif path == "/to-file":
            send(method, 302, {"Location": "file:///etc/passwd"})
        elif path == "/to-ftp":
            send(method, 302, {"Location": "ftp://example.com/x"})
        elif path in ("/404", "/410", "/401", "/418"):
            send(method, int(path[1:]))
        elif path == "/403":
            send(method, 403)
        elif path == "/head403-get200":
            send(method, 403 if method == "HEAD" else 200, body=b"ok")
        elif path == "/429":
            send(method, 429, {"Retry-After": "2"})
        elif path == "/429-long":
            send(method, 429, {"Retry-After": "999"})
        elif path == "/500":
            send(method, 500)
        elif path == "/503-once":
            send(method, 503 if n == 1 else 200)
        elif path == "/toggle":
            send(method, 200 if rec.state.get("up", True) else 500)
        elif path == "/slow-header":
            time.sleep(2.5)
            send(method, 200)
        elif path == "/head405":
            send(method, 405 if method == "HEAD" else 200, body=b"ok")
        elif path == "/slow-body":
            if method == "HEAD":
                send(method, 405)
            else:
                self.send_response(200)
                self.send_header("Content-Length", "100000")
                self.end_headers()
                self.wfile.flush()
                time.sleep(2.5)
        elif path == "/huge":
            if method == "HEAD":
                send(method, 405)
            else:
                self.send_response(200)
                self.send_header("Content-Length", str(60_000_000))
                self.end_headers()
                chunk = b"x" * 65536
                for _ in range(900):
                    self.wfile.write(chunk)
                    with rec.lock:
                        rec.sent_huge += len(chunk)
        elif path == "/badlen":
            if method == "HEAD":
                send(method, 405)
            else:
                self.send_response(200)
                self.send_header("Content-Length", "100")
                self.end_headers()
                self.wfile.write(b"short")
        elif path == "/reset":
            self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            self.connection.close()
            self.close_connection = True
        else:
            send(method, 404)


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128

    def __init__(self, rec: Recorder, tls: ssl.SSLContext | None = None) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.rec = rec
        self.tls = tls

    def get_request(self) -> tuple[Any, Any]:
        sock, addr = super().get_request()
        if self.tls is not None:
            try:
                sock = self.tls.wrap_socket(sock, server_side=True)
            except (ssl.SSLError, OSError):
                sock.close()
                raise OSError("tls handshake failed") from None
        return sock, addr

    def handle_error(self, request: Any, client_address: Any) -> None:
        return

    @property
    def port(self) -> int:
        return int(self.server_address[1])


@contextlib.contextmanager
def serve(tls: ssl.SSLContext | None = None) -> Iterator[tuple[_Server, Recorder]]:
    rec = Recorder()
    server = _Server(rec, tls)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
    thread.daemon = True
    thread.start()
    try:
        yield server, rec
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.fixture
def server() -> Iterator[tuple[_Server, Recorder]]:
    with serve() as pair:
        yield pair


def base_of(srv: _Server) -> str:
    return f"http://127.0.0.1:{srv.port}"


# ----------------------------------------------------------------------------- helpers


class FakeSleep:
    def __init__(self) -> None:
        self.calls: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)


def check_urls(
    tmp_path: Path,
    urls: list[str],
    *,
    external_check: dict[str, object] | None = None,
    extra_config: dict[str, object] | None = None,
    extra_md: str = "",
    **opt_kw: Any,
) -> BuildResult:
    """Write a one-page site linking to ``urls`` (one per line from line 3) and check it."""
    md = "# Home\n\n" + "\n\n".join(f"[l{i}]({u})" for i, u in enumerate(urls)) + "\n" + extra_md
    config: dict[str, object] = {
        "external_check": {"retries": 1, "timeout": 3, **(external_check or {})},
        **(extra_config or {}),
    }
    docs = write_docs(tmp_path, {"index.md": md}, config)
    opt_kw.setdefault("allow_private", True)
    opt_kw.setdefault("host_gap", 0.0)
    opt_kw.setdefault("sleep", FakeSleep())
    return run_pipeline(
        load_config(docs), drafts=False, write=False, external=ExternalOptions(**opt_kw)
    )


def ext_diags(result: BuildResult) -> list[Any]:
    return [d for d in result.diagnostics if d.code == MD2S018]


def one(result: BuildResult) -> Any:
    found = ext_diags(result)
    assert len(found) == 1, found
    return found[0]


def cache_file(tmp_path: Path) -> Path:
    return tmp_path / "docs" / "_site" / ".md2site-cache" / "external.json"


# ----------------------------------------------------------------------------- outcome matrix


@pytest.mark.parametrize("path", ["/200", "/204", "/c1", "/head405", "/badlen", "/head403-get200"])
def test_ok_outcomes_have_no_warning(
    tmp_path: Path, server: tuple[_Server, Recorder], path: str
) -> None:
    srv, _ = server
    result = check_urls(tmp_path, [base_of(srv) + path])
    assert [d for d in ext_diags(result) if d.level == "warning"] == []
    assert result.external is not None
    assert result.external.stats.checked == 1


@pytest.mark.parametrize("path", ["/301", "/308"])
def test_permanent_redirect_is_info_with_suggestion(
    tmp_path: Path, server: tuple[_Server, Recorder], path: str
) -> None:
    srv, _ = server
    diag = one(check_urls(tmp_path, [base_of(srv) + path]))
    assert diag.level == "info"
    assert diag.suggestion == base_of(srv) + "/200"
    assert "moved permanently" in diag.message
    assert path[1:] in diag.message
    assert diag.line == 3


def test_temporary_redirect_chain_is_ok_and_notes_final_url(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, rec = server
    diag = one(check_urls(tmp_path, [base_of(srv) + "/c1"]))
    assert diag.level == "info"
    assert diag.suggestion is None
    assert "temporarily" in diag.message
    assert diag.message.endswith("/200")
    assert rec.paths("HEAD") == ["/c1", "/c2", "/c3", "/200"]


def test_redirect_loop_warns_after_five_hops(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, rec = server
    diag = one(check_urls(tmp_path, [base_of(srv) + "/loop"]))
    assert diag.level == "warning"
    assert "redirect loop" in diag.message
    assert len(rec.requests) == 6


@pytest.mark.parametrize(
    ("path", "needle"),
    [("/404", "not found (HTTP 404)"), ("/410", "not found (HTTP 410)")],
)
def test_not_found_is_warning(
    tmp_path: Path, server: tuple[_Server, Recorder], path: str, needle: str
) -> None:
    srv, _ = server
    diag = one(check_urls(tmp_path, [base_of(srv) + path]))
    assert (diag.level, needle in diag.message) == ("warning", True)


def test_other_4xx_is_warning(tmp_path: Path, server: tuple[_Server, Recorder]) -> None:
    srv, _ = server
    diag = one(check_urls(tmp_path, [base_of(srv) + "/418"]))
    assert diag.level == "warning"
    assert "418" in diag.message


@pytest.mark.parametrize("path", ["/401", "/403"])
def test_bot_blocking_statuses_are_unverifiable_info(
    tmp_path: Path, server: tuple[_Server, Recorder], path: str
) -> None:
    srv, rec = server
    result = check_urls(tmp_path, [base_of(srv) + path])
    diag = one(result)
    assert diag.level == "info"
    assert "could not be verified" in diag.message
    assert result.external is not None and result.external.stats.unverifiable == 1
    if path == "/403":
        assert [m for m, _ in rec.requests] == ["HEAD", "GET"]


def test_429_honours_retry_after_then_gives_up_as_info(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, rec = server
    sleep = FakeSleep()
    diag = one(check_urls(tmp_path, [base_of(srv) + "/429"], sleep=sleep))
    assert diag.level == "info"
    assert "429" in diag.message
    assert sleep.calls == [2.0]
    assert rec.paths() == ["/429", "/429"]


def test_429_with_huge_retry_after_is_not_waited_for(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, rec = server
    sleep = FakeSleep()
    diag = one(check_urls(tmp_path, [base_of(srv) + "/429-long"], sleep=sleep))
    assert diag.level == "info"
    assert "retry after 999s" in diag.message
    assert sleep.calls == []
    assert len(rec.requests) == 1


def test_500_retries_once_then_warns(tmp_path: Path, server: tuple[_Server, Recorder]) -> None:
    srv, rec = server
    sleep = FakeSleep()
    diag = one(check_urls(tmp_path, [base_of(srv) + "/500"], sleep=sleep))
    assert diag.level == "warning"
    assert "HTTP 500" in diag.message
    assert len(rec.requests) == 2
    assert len(sleep.calls) == 1


def test_503_then_200_succeeds_on_retry(tmp_path: Path, server: tuple[_Server, Recorder]) -> None:
    srv, rec = server
    result = check_urls(tmp_path, [base_of(srv) + "/503-once"])
    assert ext_diags(result) == []
    assert len(rec.requests) == 2


def test_slow_header_times_out(tmp_path: Path, server: tuple[_Server, Recorder]) -> None:
    srv, _ = server
    started = time.monotonic()
    diag = one(
        check_urls(
            tmp_path,
            [base_of(srv) + "/slow-header"],
            external_check={"timeout": 1, "retries": 0},
        )
    )
    assert diag.level == "warning"
    assert "timed out" in diag.message
    assert time.monotonic() - started < 2.4


def test_slow_body_after_good_status_is_still_ok(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, rec = server
    result = check_urls(
        tmp_path, [base_of(srv) + "/slow-body"], external_check={"timeout": 1, "retries": 0}
    )
    assert ext_diags(result) == []
    assert [m for m, _ in rec.requests] == ["HEAD", "GET"]


def test_huge_body_reads_at_most_4kb(
    tmp_path: Path, server: tuple[_Server, Recorder], monkeypatch: pytest.MonkeyPatch
) -> None:
    srv, rec = server
    sizes: list[int | None] = []
    original = http.client.HTTPResponse.read

    def spy(self: http.client.HTTPResponse, amt: int | None = None) -> bytes:
        sizes.append(amt)
        return original(self, amt)

    monkeypatch.setattr(http.client.HTTPResponse, "read", spy)
    result = check_urls(tmp_path, [base_of(srv) + "/huge"])
    assert ext_diags(result) == []
    assert sizes == [extcheck.MAX_BODY_BYTES]
    assert rec.sent_huge < 60_000_000  # connection was closed early


def test_head_405_falls_back_to_get(tmp_path: Path, server: tuple[_Server, Recorder]) -> None:
    srv, rec = server
    assert ext_diags(check_urls(tmp_path, [base_of(srv) + "/head405"])) == []
    assert [m for m, _ in rec.requests] == ["HEAD", "GET"]


def test_connection_reset_warns_after_get_fallback(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, rec = server
    diag = one(check_urls(tmp_path, [base_of(srv) + "/reset"], external_check={"retries": 0}))
    assert diag.level == "warning"
    assert "reset" in diag.message
    assert [m for m, _ in rec.requests] == ["HEAD", "GET"]


def test_connection_refused_warns(tmp_path: Path) -> None:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    diag = one(check_urls(tmp_path, [f"http://127.0.0.1:{port}/x"], external_check={"retries": 0}))
    assert diag.level == "warning"
    assert "refused" in diag.message


def test_dns_failure_warns(tmp_path: Path) -> None:
    diag = one(check_urls(tmp_path, ["https://no-such-host.invalid/page"]))
    assert diag.level == "warning"
    assert "DNS lookup failed" in diag.message


# ----------------------------------------------------------------------------- TLS


@pytest.fixture(scope="module")
def certs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    if shutil.which("openssl") is None:
        pytest.skip("openssl CLI not available")
    root = tmp_path_factory.mktemp("certs")
    out: dict[str, Path] = {}
    for name, san in (("good", "IP:127.0.0.1,DNS:localhost"), ("wrong", "DNS:other.example")):
        crt, key = root / f"{name}.crt", root / f"{name}.key"
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-days",
                "2",
                "-subj",
                "/CN=md2site-test",
                "-addext",
                f"subjectAltName={san}",
                "-keyout",
                str(key),
                "-out",
                str(crt),
            ],  # fmt: skip
            check=True,
            capture_output=True,
        )
        out[name], out[f"{name}_key"] = crt, key
    return out


def tls_context(certs: dict[str, Path], name: str) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(str(certs[name]), str(certs[f"{name}_key"]))
    return ctx


def test_tls_trusted_certificate_is_ok(
    tmp_path: Path, certs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SSL_CERT_FILE", str(certs["good"]))
    with serve(tls_context(certs, "good")) as (srv, _):
        for host in ("127.0.0.1", "localhost"):
            result = check_urls(tmp_path, [f"https://{host}:{srv.port}/200"])
            assert ext_diags(result) == [], host


def test_tls_untrusted_certificate_warns(
    tmp_path: Path, certs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    with serve(tls_context(certs, "good")) as (srv, _):
        diag = one(check_urls(tmp_path, [f"https://127.0.0.1:{srv.port}/200"]))
    assert diag.level == "warning"
    assert "TLS error" in diag.message


def test_tls_hostname_mismatch_warns(
    tmp_path: Path, certs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SSL_CERT_FILE", str(certs["wrong"]))
    with serve(tls_context(certs, "wrong")) as (srv, _):
        diag = one(check_urls(tmp_path, [f"https://127.0.0.1:{srv.port}/200"]))
    assert diag.level == "warning"
    assert "TLS error" in diag.message


# ----------------------------------------------------------------------------- SSRF


def test_loopback_is_skipped_with_info_without_flag(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, rec = server
    result = check_urls(tmp_path, [base_of(srv) + "/200"], allow_private=False)
    diag = one(result)
    assert diag.level == "info"
    assert "use --allow-private" in diag.message
    assert rec.requests == []


@pytest.mark.parametrize(
    "host",
    [
        "localhost",
        "foo.localhost",
        "printer.local",
        "svc.internal",
        "10.1.2.3",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "[::1]",
        "[fe80::1]",
        "[fd00::1]",
        "[::ffff:10.0.0.1]",
        "224.0.0.1",
    ],
)
def test_private_hosts_are_never_requested(tmp_path: Path, host: str) -> None:
    calls: list[str] = []

    def resolver(h: str, p: int) -> list[str]:
        calls.append(h)
        return ["127.0.0.1"]

    result = check_urls(tmp_path, [f"http://{host}/x"], allow_private=False, resolver=resolver)
    assert one(result).level == "info"
    assert calls == []


@pytest.fixture
def public_host(monkeypatch: pytest.MonkeyPatch) -> Callable[[_Server], dict[str, list[str]]]:
    """Make ``public.test`` look public (93.184.216.34) while really reaching a local server."""

    def install(srv: _Server) -> dict[str, list[str]]:
        seen: dict[str, list[str]] = {"resolved": [], "connected": []}

        def connect(ips: Any, port: int, timeout: float) -> socket.socket:
            seen["connected"].extend(ips)
            return socket.create_connection(("127.0.0.1", srv.port), timeout)

        monkeypatch.setattr(extcheck, "_connect_any", connect)
        return seen

    return install


def test_redirect_into_private_space_is_blocked(
    tmp_path: Path,
    server: tuple[_Server, Recorder],
    public_host: Callable[[_Server], dict[str, list[str]]],
) -> None:
    srv, rec = server
    seen = public_host(srv)
    resolved: list[str] = []

    def resolver(host: str, port: int) -> list[str]:
        resolved.append(host)
        return ["93.184.216.34"]

    urls = [f"http://public.test:{srv.port}/{p}" for p in ("to-private", "to-loopback", "200")]
    result = check_urls(tmp_path, urls, allow_private=False, resolver=resolver)
    by_line = {d.line: d for d in ext_diags(result)}
    assert by_line[3].level == "warning"
    assert "redirect into private address blocked" in by_line[3].message
    assert by_line[5].level == "warning"
    assert "loopback" in by_line[5].message
    assert 7 not in by_line
    assert set(resolved) == {"public.test"}  # 10.255.255.1 / 127.0.0.1 never resolved/connected
    assert set(seen["connected"]) == {"93.184.216.34"}
    assert sorted(set(rec.paths())) == ["/200", "/to-loopback", "/to-private"]


@pytest.mark.parametrize("path", ["/to-file", "/to-ftp"])
def test_redirect_to_non_http_scheme_is_blocked(
    tmp_path: Path, server: tuple[_Server, Recorder], path: str
) -> None:
    srv, _ = server
    diag = one(check_urls(tmp_path, [base_of(srv) + path]))
    assert diag.level == "warning"
    assert "disallowed scheme" in diag.message


def test_dns_rebinding_to_private_address_is_blocked(tmp_path: Path) -> None:
    result = check_urls(
        tmp_path,
        ["http://rebind.example/x"],
        allow_private=False,
        resolver=lambda h, p: ["169.254.169.254"],
    )
    assert one(result).level == "info"
    assert "use --allow-private" in one(result).message


# ----------------------------------------------------------------------------- politeness


def test_at_most_two_requests_in_flight_per_host(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, rec = server
    urls = [f"{base_of(srv)}/ok/slow{i}" for i in range(12)]
    result = check_urls(tmp_path, urls, external_check={"concurrency": 8, "per_host": 2})
    assert ext_diags(result) == []
    assert rec.max_inflight <= 2
    assert len(rec.requests) == 12


def test_per_host_start_gap_is_respected(tmp_path: Path, server: tuple[_Server, Recorder]) -> None:
    srv, rec = server
    urls = [f"{base_of(srv)}/ok/{i}" for i in range(6)]
    check_urls(tmp_path, urls, host_gap=0.1)
    starts = sorted(rec.starts)
    gaps = [b - a for a, b in zip(starts, starts[1:], strict=False)]
    assert min(gaps) >= 0.07


def test_user_agent_and_no_cookies_or_credentials(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, rec = server
    check_urls(tmp_path, [f"http://user:s3cret@127.0.0.1:{srv.port}/200#frag"])
    hdr = rec.headers[0]
    assert hdr["user-agent"].startswith("md2site-linkcheck/")
    assert "github.com/Jayfraggs/md2site" in hdr["user-agent"]
    assert "authorization" not in hdr and "cookie" not in hdr
    assert hdr["host"] == f"127.0.0.1:{srv.port}"
    assert rec.paths() == ["/200"]  # fragment never sent


# ----------------------------------------------------------------------------- credentials


def test_credentials_never_reach_output_cache_or_json(
    tmp_path: Path, server: tuple[_Server, Recorder], capsys: pytest.CaptureFixture[str]
) -> None:
    srv, _ = server
    docs = write_docs(
        tmp_path,
        {"index.md": f"# H\n\n[x](http://bob:s3cret@127.0.0.1:{srv.port}/404)\n"},
    )
    rc = main(["check", str(docs), "--external", "--allow-private", "-v", "--json"])
    cap = capsys.readouterr()
    assert rc == 1
    assert "s3cret" not in cap.out + cap.err
    assert "s3cret" not in cache_file(tmp_path).read_text()
    rc = main(["check", str(docs), "--external", "--allow-private", "--refresh", "-v"])
    cap = capsys.readouterr()
    assert "s3cret" not in cap.out + cap.err
    assert f"127.0.0.1:{srv.port}" in cap.err


# ----------------------------------------------------------------------------- cache


def test_cache_is_created_only_with_external_and_reused(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, rec = server
    urls = [base_of(srv) + "/200", base_of(srv) + "/404"]
    clock = lambda: 1_700_000_000.0  # noqa: E731
    first = check_urls(tmp_path, urls, clock=clock)
    assert cache_file(tmp_path).is_file()
    assert first.external is not None and first.external.stats.cached == 0
    n_requests = len(rec.requests)
    second = check_urls(tmp_path, urls, clock=clock)
    assert second.external is not None
    assert second.external.stats.cached == 2
    assert len(rec.requests) == n_requests
    assert [d.message for d in ext_diags(second)] == [d.message for d in ext_diags(first)]


def test_cache_ttl_and_refresh(tmp_path: Path, server: tuple[_Server, Recorder]) -> None:
    srv, rec = server
    urls = [base_of(srv) + "/200"]
    t0 = 1_700_000_000.0
    check_urls(tmp_path, urls, clock=lambda: t0)
    assert len(rec.requests) == 1
    check_urls(tmp_path, urls, clock=lambda: t0 + 167 * 3600)
    assert len(rec.requests) == 1  # still fresh
    check_urls(tmp_path, urls, clock=lambda: t0 + 169 * 3600)
    assert len(rec.requests) == 2  # TTL expired
    check_urls(tmp_path, urls, clock=lambda: t0 + 169 * 3600, refresh=True)
    assert len(rec.requests) == 3  # --refresh ignores TTL
    check_urls(tmp_path, urls, clock=lambda: t0 + 169 * 3600, external_check={"ttl_hours": 0})
    assert len(rec.requests) == 4  # ttl_hours=0 disables reuse


def test_cache_bytes_are_deterministic_and_hash_trailed(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, _ = server
    urls = [base_of(srv) + p for p in ("/404", "/200", "/301", "/401")]
    clock = lambda: 1_700_000_000.0  # noqa: E731
    check_urls(tmp_path, urls, clock=clock, refresh=True)
    first = cache_file(tmp_path).read_bytes()
    check_urls(tmp_path, list(reversed(urls)), clock=clock, refresh=True)
    assert cache_file(tmp_path).read_bytes() == first
    doc = json.loads(first)
    assert list(doc)[-1] == "sha256"
    assert list(doc["entries"]) == sorted(doc["entries"])
    assert len(load_cache(cache_file(tmp_path))) == 4
    cache_file(tmp_path).write_bytes(first.replace(b"404", b"405", 1))
    assert load_cache(cache_file(tmp_path)) == {}
    cache_file(tmp_path).write_bytes(b"not json")
    assert load_cache(cache_file(tmp_path)) == {}


def test_corrupt_cache_is_ignored_and_rewritten(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, rec = server
    check_urls(tmp_path, [base_of(srv) + "/200"])
    cache_file(tmp_path).write_text("{broken")
    check_urls(tmp_path, [base_of(srv) + "/200"])
    assert len(rec.requests) == 2
    assert len(load_cache(cache_file(tmp_path))) == 1


def test_stale_if_error_then_warning_after_an_hour(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, rec = server
    urls = [base_of(srv) + "/toggle"]
    t0 = 1_700_000_000.0
    cfg = {"retries": 0}
    check_urls(tmp_path, urls, clock=lambda: t0, external_check=cfg)  # ok, cached
    rec.state["up"] = False
    t1 = t0 + 8 * 86400
    first_fail = check_urls(tmp_path, urls, clock=lambda: t1, external_check=cfg)
    diag = one(first_fail)
    assert diag.level == "info"
    assert "transient, last ok 8 days ago" in diag.message
    again = check_urls(tmp_path, urls, clock=lambda: t1 + 1800, external_check=cfg)
    assert one(again).level == "info"
    third = check_urls(tmp_path, urls, clock=lambda: t1 + 2 * 3600, external_check=cfg)
    assert one(third).level == "warning"
    rec.state["up"] = True
    healed = check_urls(tmp_path, urls, clock=lambda: t1 + 3 * 3600, external_check=cfg)
    assert ext_diags(healed) == []
    rec.state["up"] = False
    fresh_fail = check_urls(tmp_path, urls, clock=lambda: t1 + 20 * 86400, external_check=cfg)
    assert one(fresh_fail).level == "info"  # history was reset by the success


def test_failure_without_prior_success_is_a_warning(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, _ = server
    diag = one(check_urls(tmp_path, [base_of(srv) + "/500"], external_check={"retries": 0}))
    assert diag.level == "warning"


def test_transient_failures_are_not_served_from_cache(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, rec = server
    clock = lambda: 1_700_000_000.0  # noqa: E731
    cfg = {"retries": 0}
    check_urls(tmp_path, [base_of(srv) + "/500"], clock=clock, external_check=cfg)
    check_urls(tmp_path, [base_of(srv) + "/500"], clock=clock, external_check=cfg)
    assert rec.paths() == ["/500", "/500"]


def test_concurrent_runs_leave_a_valid_cache(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, _ = server
    urls = [f"{base_of(srv)}/ok/{i}" for i in range(20)]
    docs = write_docs(
        tmp_path,
        {"index.md": "# H\n\n" + "\n\n".join(f"[x]({u})" for u in urls) + "\n"},
        {"external_check": {"timeout": 3}},
    )
    errors: list[BaseException] = []

    def work() -> None:
        try:
            run_pipeline(
                load_config(docs),
                drafts=False,
                write=False,
                external=ExternalOptions(allow_private=True, host_gap=0.0, refresh=True),
            )
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=work) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert len(load_cache(cache_file(tmp_path))) == 20
    assert not list(cache_file(tmp_path).parent.glob(".external-*"))


def test_interrupt_saves_a_valid_partial_cache(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, _ = server
    urls = [f"{base_of(srv)}/ok/{i}" for i in range(10)]

    def progress(done: int, total: int) -> None:
        if done == 3:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        check_urls(tmp_path, urls, progress=progress)
    cache = load_cache(cache_file(tmp_path))
    assert 3 <= len(cache) <= 10
    assert all(rec.outcome == "ok" for rec in cache.values())
    # a later run completes the rest
    result = check_urls(tmp_path, urls)
    assert result.external is not None
    assert result.external.stats.checked == 10
    assert result.external.stats.cached >= 3


# ----------------------------------------------------------------------------- dedup & ignore


def test_fragments_and_duplicates_cause_one_request(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, rec = server
    b = base_of(srv)
    result = check_urls(tmp_path, [f"{b}/200#a", f"{b}/200#b", f"{b}/200", f"{b}/200?x=1"])
    assert ext_diags(result) == []
    assert sorted(rec.paths()) == ["/200", "/200"]  # /200 and /200?x=1 differ
    assert result.external is not None and result.external.stats.checked == 2


def test_ten_thousand_duplicate_urls_are_checked_once(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, rec = server
    url = base_of(srv) + "/dup"
    result = check_urls(tmp_path, [url] * 10_000)
    assert ext_diags(result) == []
    assert rec.paths() == ["/dup"]


def test_one_diagnostic_per_file_line_url_listing_all_occurrences(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, _ = server
    u = base_of(srv) + "/404"
    docs = write_docs(
        tmp_path,
        {
            "index.md": f"# A\n\n[x]({u}) and [y]({u}#frag)\n\n[z]({u})\n",
            "b.md": f"# B\n\n![i]({u})\n",
        },
    )
    result = run_pipeline(
        load_config(docs),
        drafts=False,
        write=False,
        external=ExternalOptions(allow_private=True, host_gap=0.0),
    )
    got = sorted((d.file, d.line) for d in ext_diags(result))
    assert got == [("b.md", 3), ("index.md", 3), ("index.md", 5)]


def test_ignore_patterns_skip_urls(tmp_path: Path, server: tuple[_Server, Recorder]) -> None:
    srv, rec = server
    b = base_of(srv)
    urls = [f"{b}/404", f"{b}/410", "https://flaky.example.org/a/b/c"]
    result = check_urls(
        tmp_path,
        urls,
        external_check={"ignore": [f"{b}/4*", "flaky.example.org"], "retries": 0},
    )
    assert ext_diags(result) == []
    assert rec.requests == []
    assert result.external is not None and result.external.stats.checked == 0


def test_link_ignore_applies_to_external_urls(
    tmp_path: Path, server: tuple[_Server, Recorder]
) -> None:
    srv, rec = server
    result = check_urls(
        tmp_path,
        [base_of(srv) + "/404"],
        extra_config={"link_ignore": [base_of(srv) + "/**"]},
    )
    assert ext_diags(result) == [] and rec.requests == []


def test_http_proxy_environment_is_respected(
    tmp_path: Path, server: tuple[_Server, Recorder], monkeypatch: pytest.MonkeyPatch
) -> None:
    srv, rec = server
    for var in ("no_proxy", "NO_PROXY", "http_proxy", "HTTP_PROXY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("http_proxy", base_of(srv))
    result = check_urls(tmp_path, ["http://via-proxy.test/200"], allow_private=False)
    assert ext_diags(result) == []
    assert rec.paths() == ["/200"]
    assert rec.headers[0]["host"] == "via-proxy.test"


# ---------------------------------------------- suppression and baseline


def test_suppression_ignore_and_baseline_apply_to_md2s018(
    tmp_path: Path, server: tuple[_Server, Recorder], capsys: pytest.CaptureFixture[str]
) -> None:
    srv, _ = server
    u = base_of(srv) + "/404"
    # 1) inline comment
    docs = write_docs(
        tmp_path / "inline",
        {"index.md": f"# H\n\n<!-- md2site-ignore {MD2S018} -->\n[x]({u})\n"},
    )
    assert main(["check", str(docs), "--external", "--allow-private"]) == 0
    capsys.readouterr()
    # 2) config ignore rule
    docs = write_docs(
        tmp_path / "cfg",
        {"index.md": f"# H\n\n[x]({u})\n"},
        {"ignore": [{"code": MD2S018, "file": "index.md", "reason": "flaky host"}]},
    )
    assert main(["check", str(docs), "--external", "--allow-private"]) == 0
    capsys.readouterr()
    # 3) baseline round-trip
    docs = write_docs(tmp_path / "bl", {"index.md": f"# H\n\n[x]({u})\n"})
    assert main(["check", str(docs), "--external", "--allow-private"]) == 1
    assert main(["check", str(docs), "--external", "--allow-private", "--update-baseline"]) == 0
    capsys.readouterr()
    assert main(["check", str(docs), "--external", "--allow-private", "--baseline"]) == 0


def test_only_info_results_exit_zero(
    tmp_path: Path, server: tuple[_Server, Recorder], capsys: pytest.CaptureFixture[str]
) -> None:
    srv, _ = server
    docs = write_docs(
        tmp_path,
        {"index.md": f"# H\n\n[a]({base_of(srv)}/301) [b]({base_of(srv)}/403)\n"},
    )
    assert main(["check", str(docs), "--external", "--allow-private", "--strict"]) == 0
    assert "External links:" in capsys.readouterr().err


# ----------------------------------------------------------------------------- CLI output


def test_cli_human_output_groups_by_host_and_summarises(
    tmp_path: Path, server: tuple[_Server, Recorder], capsys: pytest.CaptureFixture[str]
) -> None:
    srv, _ = server
    b = base_of(srv)
    docs = write_docs(
        tmp_path,
        {"index.md": f"# H\n\n[a]({b}/200) [b]({b}/301) [c]({b}/404) [d]({b}/401)\n"},
    )
    rc = main(["check", str(docs), "--external", "--allow-private", "-v"])
    err = capsys.readouterr().err
    assert rc == 1
    assert f"127.0.0.1:{srv.port}:" in err
    assert "External links: 1 ok, 1 redirected, 1 broken, 1 unverifiable (cached 0)" in err
    rc = main(["check", str(docs), "--external", "--allow-private"])
    err = capsys.readouterr().err
    assert "(cached 4)" in err


def test_cli_json_has_additive_external_block(
    tmp_path: Path, server: tuple[_Server, Recorder], capsys: pytest.CaptureFixture[str]
) -> None:
    srv, _ = server
    docs = write_docs(tmp_path, {"index.md": f"# H\n\n[a]({base_of(srv)}/404)\n"})
    main(["check", str(docs), "--external", "--allow-private", "--json"])
    doc = json.loads(capsys.readouterr().out)
    schema = json.loads(
        (
            Path(__file__).resolve().parent.parent / "docs/schema/check-output.schema.json"
        ).read_text()
    )
    _validate_against_schema(doc, schema)
    assert doc["external"]["checked"] == 1
    assert doc["external"]["cached"] == 0
    assert doc["external"]["duration_ms"] >= 0
    assert doc["diagnostics"][0]["code"] == MD2S018


# ----------------------------------------------------------------------------- properties


def test_normalize_url_properties() -> None:
    hypothesis = pytest.importorskip("hypothesis")
    st = pytest.importorskip("hypothesis.strategies")
    _host = st.from_regex(r"[a-z][a-z0-9]{0,8}(\.[a-z]{2,5}){1,2}", fullmatch=True)
    _seg = st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=8)

    @hypothesis.settings(max_examples=150, deadline=None)
    @hypothesis.given(
        host=_host,
        path=st.lists(_seg, max_size=3),
        query=_seg,
        frag_a=_seg,
        frag_b=_seg,
        user=st.text(alphabet="abcxyz0123", min_size=1, max_size=8),
        https=st.booleans(),
    )
    def _run(
        host: str, path: list[str], query: str, frag_a: str, frag_b: str, user: str, https: bool
    ) -> None:
        scheme = "https" if https else "http"
        base = f"{scheme}://{user}:pw{user}@{host}/" + "/".join(p.replace("#", "") for p in path)
        base += "?" + query.replace("#", "")
        a = normalize_url(base + "#" + frag_a.replace("#", ""))
        b = normalize_url(base + "#" + frag_b.replace("#", ""))
        assert a is not None and a == b  # fragments never matter
        assert normalize_url(a) == a  # idempotent
        assert "@" not in urlsplit(a).netloc  # credentials stripped
        assert "#" not in a and a.isascii()
        assert not any(ch in a for ch in ' \t\r\n"<>\\')  # safe to embed in messages

    _run()


def test_normalize_url_never_raises_and_only_returns_http() -> None:
    hypothesis = pytest.importorskip("hypothesis")
    st = pytest.importorskip("hypothesis.strategies")

    @hypothesis.settings(max_examples=50, deadline=None)
    @hypothesis.given(st.text(max_size=40))
    def _run(raw: str) -> None:
        out = normalize_url(raw)
        assert out is None or out.startswith(("http://", "https://"))

    _run()


# ---------------------------------------------- permanent redirect patches


@pytest.mark.parametrize(
    ("old_url", "new_url", "expected"),
    [
        # Same host / http->https upgrade of same host+path
        ("http://example.com/guide", "https://example.com/guide", True),
        ("http://example.com/guide?v=1", "https://example.com/guide?v=1", True),
        ("http://127.0.0.1:8080/guide", "https://127.0.0.1:8443/guide", True),
        ("http://127.0.0.1:8080/301", "http://127.0.0.1:8080/200", True),
        # Same registrable domain
        ("https://example.com/old", "https://docs.example.com/new", True),
        ("https://www.example.com/old", "https://example.com/new", True),
        ("http://docs.example.com/old", "https://example.com/new", True),
        ("https://www.bbc.co.uk/old", "https://docs.bbc.co.uk/new", True),
        ("https://docs.alice.github.io/old", "https://alice.github.io/new", True),
        # Unsafe / rejected redirects (must remain suggestion-only)
        ("https://example.com/old", "https://other.org/old", False),
        ("http://example.com/old", "https://other.org/old", False),
        ("https://a.co.uk/old", "https://b.co.uk/old", False),
        ("https://alice.github.io/old", "https://bob.github.io/old", False),
        ("https://example.com/old", "http://example.com/old", False),  # HTTPS downgrade
        ("http://127.0.0.1:8080/old", "http://localhost:8080/old", False),
        ("http://127.0.0.1:8080/old", "http://127.0.0.1:9090/old", False),
        ("https://example.com/old", "ftp://example.com/old", False),
    ],
)
def test_is_safe_redirect_patch_rules(old_url: str, new_url: str, expected: bool) -> None:
    from md2site.patches import _is_safe_redirect_patch

    assert _is_safe_redirect_patch(old_url, new_url) is expected


def test_cross_domain_and_suppressed_redirects_are_suggestions_only(
    tmp_path: Path,
) -> None:
    from md2site.diagnostics import Diagnostic
    from md2site.patches import generate_patches

    docs = write_docs(
        tmp_path,
        {
            "index.md": (
                "# Home\n\n"
                "[Cross](https://old.example/page)\n\n"
                "[Sub](https://a.co.uk/old)\n\n"
                "[Suppressed](https://docs.example.com/old)\n\n"
                "[SameDom](https://www.example.com/old#sec)\n"
            )
        },
    )
    site = run_pipeline(load_config(docs), drafts=False, write=False).site
    diags = [
        Diagnostic(
            "info",
            MD2S018,
            "index.md",
            3,
            "External link https://old.example/page moved permanently (HTTP 301 redirect) to https://new.other/page",
            target="https://old.example/page",
            suggestion="https://new.other/page",
        ),
        Diagnostic(
            "info",
            MD2S018,
            "index.md",
            5,
            "External link https://a.co.uk/old moved permanently (HTTP 308 redirect) to https://b.co.uk/new",
            target="https://a.co.uk/old",
            suggestion="https://b.co.uk/new",
        ),
        Diagnostic(
            "info",
            MD2S018,
            "index.md",
            7,
            "External link https://docs.example.com/old moved permanently (HTTP 301 redirect) to https://example.com/new",
            target="https://docs.example.com/old",
            suggestion="https://example.com/new",
            suppressed=True,
        ),
        Diagnostic(
            "info",
            MD2S018,
            "index.md",
            9,
            "External link https://www.example.com/old moved permanently (HTTP 301 redirect) to https://docs.example.com/new",
            target="https://www.example.com/old#sec",
            suggestion="https://docs.example.com/new",
        ),
    ]
    proposals = generate_patches(site, diags)
    assert len(proposals) == 1
    assert proposals[0].code == MD2S018
    assert proposals[0].old_dest == "https://www.example.com/old#sec"
    assert proposals[0].new_dest == "https://docs.example.com/new#sec"


def test_suggest_patch_and_fix_write_redirect_roundtrip(
    tmp_path: Path,
    server: tuple[_Server, Recorder],
    certs: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """End-to-end check --suggest-patch, fix --external, and fix --external --write."""
    srv, _ = server
    b = base_of(srv)
    # Also spin up a localhost cross-host target and an HTTPS server for http->https upgrade.
    monkeypatch.setenv("SSL_CERT_FILE", str(certs["good"]))

    class _UpgradeHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

        def do_HEAD(self) -> None:  # noqa: N802
            self._handle()

        def do_GET(self) -> None:  # noqa: N802
            self._handle()

        def _handle(self) -> None:
            tls_port = self.server.tls_port  # type: ignore[attr-defined]
            if self.path == "/guide":
                self.send_response(301)
                self.send_header("Location", f"https://127.0.0.1:{tls_port}/guide")
                self.end_headers()
            elif self.path == "/cross":
                self.send_response(301)
                self.send_header("Location", f"http://localhost:{srv.port}/200")
                self.end_headers()
            else:
                self.send_response(404)
                self.end_headers()

    with serve(tls_context(certs, "good")) as (tls_srv, _):
        up_srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _UpgradeHandler)
        up_srv.tls_port = tls_srv.port  # type: ignore[attr-defined]
        up_thread = threading.Thread(target=up_srv.serve_forever, kwargs={"poll_interval": 0.05})
        up_thread.daemon = True
        up_thread.start()
        try:
            up_base = f"http://127.0.0.1:{up_srv.server_address[1]}"
            docs = write_docs(
                tmp_path,
                {
                    "index.md": (
                        "# Home\n\n"
                        f"[Moved]({b}/301#install)\n\n"
                        f"[Perm]({b}/308)\n\n"
                        f"[Upgrade]({up_base}/guide#top)\n\n"
                        f"[CrossHost]({up_base}/cross)\n\n"
                        f"[Temp]({b}/c1)\n"
                    )
                },
            )

            # 1) check --external --suggest-patch --json proposes 3 safe patches
            rc = main(
                ["check", str(docs), "--external", "--allow-private", "--suggest-patch", "--json"]
            )
            assert rc == 0
            out_json = json.loads(capsys.readouterr().out)
            _validate_against_schema(
                out_json,
                json.loads(
                    (
                        Path(__file__).resolve().parent.parent
                        / "docs/schema/check-output.schema.json"
                    ).read_text()
                ),
            )
            assert [p["code"] for p in out_json["patches"]] == [MD2S018, MD2S018, MD2S018]
            assert [p["line"] for p in out_json["patches"]] == [3, 5, 7]
            assert out_json["external"]["checked"] == 5

            # 2) fix --external (dry-run) prints unified diff without modifying files
            assert main(["fix", str(docs), "--external", "--allow-private"]) == 0
            dry_cap = capsys.readouterr()
            assert f"+[Moved]({b}/200#install)" in dry_cap.out
            assert f"+[Perm]({b}/200)" in dry_cap.out
            assert f"+[Upgrade](https://127.0.0.1:{tls_srv.port}/guide#top)" in dry_cap.out
            assert "+[CrossHost]" not in dry_cap.out and "-[CrossHost]" not in dry_cap.out
            assert "Dry run: 3 patch(es) proposed" in dry_cap.err

            # 3) fix --external --write applies patches and re-checks cleanly
            assert main(["fix", str(docs), "--external", "--allow-private", "--write"]) == 0
            write_cap = capsys.readouterr()
            assert "Applied 3 patch(es) to 1 file(s): index.md" in write_cap.err
            text = (docs / "index.md").read_text(encoding="utf-8")
            assert f"[Moved]({b}/200#install)" in text
            assert f"[Perm]({b}/200)" in text
            assert f"[Upgrade](https://127.0.0.1:{tls_srv.port}/guide#top)" in text
            assert f"[CrossHost]({up_base}/cross)" in text  # untouched!
            assert f"[Temp]({b}/c1)" in text  # untouched!

            # 4) second fix --external is idempotent
            assert main(["fix", str(docs), "--external", "--allow-private"]) == 0
            assert "No high-confidence fixes proposed." in capsys.readouterr().err
        finally:
            up_srv.shutdown()
            up_srv.server_close()
            up_thread.join(timeout=5)
