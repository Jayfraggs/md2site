"""Local HTTP preview server with Server-Sent Events live reload."""

from __future__ import annotations

import mimetypes
import queue
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

SSE_ENDPOINT = "/__md2site/events"

_SSE_RELOAD_SNIPPET = (
    "<script>\n"
    "(function () {\n"
    f'  var es = new EventSource("{SSE_ENDPOINT}");\n'
    '  es.addEventListener("reload", function () { window.location.reload(); });\n'
    "})();\n"
    "</script>\n"
)


class SSEBroadcaster:
    """Thread-safe hub managing active SSE client queues."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._clients: set[queue.Queue[str | None]] = set()

    def subscribe(self) -> queue.Queue[str | None]:
        q: queue.Queue[str | None] = queue.Queue()
        with self._lock:
            self._clients.add(q)
        return q

    def unsubscribe(self, q: queue.Queue[str | None]) -> None:
        with self._lock:
            self._clients.discard(q)

    def broadcast(self, event: str = "reload") -> None:
        with self._lock:
            clients = list(self._clients)
        for q in clients:
            q.put(event)

    def close_all(self) -> None:
        with self._lock:
            clients = list(self._clients)
        for q in clients:
            q.put(None)


def inject_live_reload(html_text: str) -> str:
    """Inject the SSE live-reload script into an HTML response string."""
    lower = html_text.lower()
    idx = lower.rfind("</body>")
    if idx != -1:
        return f"{html_text[:idx]}{_SSE_RELOAD_SNIPPET}{html_text[idx:]}"
    return f"{html_text}{_SSE_RELOAD_SNIPPET}"


def _guess_content_type(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in (".html", ".htm"):
        return "text/html; charset=utf-8"
    if ext == ".css":
        return "text/css; charset=utf-8"
    if ext in (".js", ".mjs"):
        return "application/javascript; charset=utf-8"
    if ext == ".svg":
        return "image/svg+xml"
    if ext == ".json":
        return "application/json; charset=utf-8"
    ctype, _ = mimetypes.guess_type(str(path))
    return ctype or "application/octet-stream"


def _resolve_request_path(output_dir: Path, url_path: str) -> tuple[Path | None, HTTPStatus]:
    """Safely resolve a URL path strictly inside ``output_dir``."""
    raw = unquote(url_path)
    if "\x00" in raw or "\\" in raw:
        return None, HTTPStatus.FORBIDDEN

    parts = [part for part in raw.split("/") if part]
    if any(part in (".", "..") for part in parts):
        return None, HTTPStatus.FORBIDDEN

    root_resolved = output_dir.resolve()
    target = root_resolved
    for part in parts:
        target = target / part

    try:
        resolved = target.resolve()
        resolved.relative_to(root_resolved)
    except (OSError, ValueError):
        return None, HTTPStatus.FORBIDDEN

    if resolved.is_dir():
        resolved = resolved / "index.html"
        try:
            resolved = resolved.resolve()
            resolved.relative_to(root_resolved)
        except (OSError, ValueError):
            return None, HTTPStatus.FORBIDDEN

    if not resolved.is_file():
        return None, HTTPStatus.NOT_FOUND

    return resolved, HTTPStatus.OK


class LiveReloadHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer bound to an output directory with SSE live reload."""

    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 128

    def __init__(
        self,
        server_address: tuple[str, int],
        output_dir: Path,
        broadcaster: SSEBroadcaster | None = None,
    ) -> None:
        self.output_dir = output_dir.resolve()
        self.broadcaster = broadcaster or SSEBroadcaster()
        self.keepalive_interval_s = 5.0
        super().__init__(server_address, _PreviewRequestHandler)

    @property
    def url(self) -> str:
        host, port = self.server_address[:2]
        return f"http://{host}:{port}/index.html"

    def shutdown(self) -> None:
        self.broadcaster.close_all()
        super().shutdown()


class _PreviewRequestHandler(BaseHTTPRequestHandler):
    """HTTP handler serving static files and ``/__md2site/events`` SSE stream."""

    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def do_HEAD(self) -> None:
        self._serve(head_only=True)

    def do_GET(self) -> None:
        self._serve(head_only=False)

    def _serve(self, *, head_only: bool) -> None:
        srv = self.server
        assert isinstance(srv, LiveReloadHTTPServer)
        url_path = urlsplit(self.path).path

        if url_path == SSE_ENDPOINT:
            self._serve_sse(srv, head_only=head_only)
            return

        resolved, status = _resolve_request_path(srv.output_dir, url_path)
        if resolved is None:
            body = f"{status.value} {status.phrase}\n".encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if not head_only:
                self.wfile.write(body)
            return

        ctype = _guess_content_type(resolved)
        data = resolved.read_bytes()
        if resolved.suffix.lower() in (".html", ".htm"):
            html_str = inject_live_reload(data.decode("utf-8", errors="replace"))
            data = html_str.encode("utf-8")

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if not head_only:
            self.wfile.write(data)

    def _serve_sse(self, srv: LiveReloadHTTPServer, *, head_only: bool) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        if head_only:
            return

        q = srv.broadcaster.subscribe()
        try:
            self.wfile.write(b": connected\n\n")
            self.wfile.flush()
            while True:
                try:
                    msg = q.get(timeout=srv.keepalive_interval_s)
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    continue
                if msg is None:
                    break
                payload = f"event: {msg}\ndata: {msg}\n\n".encode()
                self.wfile.write(payload)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            srv.broadcaster.unsubscribe(q)


def start_server(
    output_dir: Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
) -> tuple[LiveReloadHTTPServer, threading.Thread]:
    """Bind and start ``LiveReloadHTTPServer`` on a daemon thread.

    If ``port`` is non-zero and busy, retries up to 20 subsequent ports.
    """
    attempts = [0] if port == 0 else [port + offset for offset in range(21)]
    last_exc: OSError | None = None
    server: LiveReloadHTTPServer | None = None

    for candidate in attempts:
        try:
            server = LiveReloadHTTPServer((host, candidate), output_dir)
            break
        except OSError as exc:
            last_exc = exc

    if server is None:
        assert last_exc is not None
        raise last_exc

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def stop_server(server: LiveReloadHTTPServer, thread: threading.Thread | None = None) -> None:
    """Gracefully shut down a running ``LiveReloadHTTPServer``."""
    server.shutdown()
    server.server_close()
    if thread is not None:
        thread.join(timeout=2.0)


def first_page_url(server: LiveReloadHTTPServer, first_out_rel: Any = None) -> str:
    """Return the local HTTP URL for the first page (defaulting to ``index.html``)."""
    host, port = server.server_address[:2]
    if first_out_rel is not None:
        rel_str = str(first_out_rel).lstrip("/")
        return f"http://{host}:{port}/{rel_str}"
    return f"http://{host}:{port}/index.html"
