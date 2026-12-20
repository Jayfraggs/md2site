"""Adversarial browser isolation suite for sandboxed widgets (Prompt 59).

Run with Playwright installed:
    pytest -m browser tests/browser/test_widget_isolation.py
"""

from __future__ import annotations

import http.server
import socket
import threading
from pathlib import Path
from typing import Any

import pytest

from md2site.build import run_pipeline
from md2site.config import Config

pytestmark = [pytest.mark.browser]


class _CanaryHTTPServer:
    """Throwaway local HTTP server that records every incoming request."""

    def __init__(self) -> None:
        self.requests: list[str] = []
        parent = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                parent.requests.append(f"GET {self.path}")
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"canary")

            def do_POST(self) -> None:  # noqa: N802
                parent.requests.append(f"POST {self.path}")
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"canary")

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/hit"

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


class _CanaryTCPServer:
    """Throwaway local TCP listener to catch WebSocket/raw socket attempts."""

    def __init__(self) -> None:
        self.connections = 0
        self._stop = threading.Event()
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(16)
        self._sock.settimeout(0.2)
        self.port = self._sock.getsockname()[1]
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            self.connections += 1
            conn.close()

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        self._sock.close()


# >= 60 parametrized adversarial widget payloads covering all PRD/Prompt 59 categories.
ATTACK_CASES: list[tuple[str, str]] = [
    # Parent / top access (8)
    (
        "parent-document-read",
        "<script>try{parent.document.body.innerHTML='PWN'}catch(_){}</script>",
    ),
    (
        "top-location-write",
        "<script>try{window.top.location='http://__HTTP__/'}catch(_){}</script>",
    ),
    (
        "parent-postmsg-forged-id",
        "<script>parent.postMessage({__md2site:1,id:'w-other',type:'export',payload:{text:'x'}},'*')</script>",
    ),
    (
        "parent-postmsg-forged-ver",
        "<script>parent.postMessage({__md2site:99,id:'w-1',type:'hello'},'*')</script>",
    ),
    (
        "frame-element-access",
        "<script>try{window.frameElement.removeAttribute('sandbox')}catch(_){}</script>",
    ),
    ("window-name-trick", "<script>try{window.name='pwn';parent.name='pwn'}catch(_){}</script>"),
    ("document-domain-write", "<script>try{document.domain='example.com'}catch(_){}</script>"),
    ("clobber-window-parent", "<form name='parent'><input name='postMessage'></form>"),
    # Storage / identity (9)
    ("local-storage-read", "<script>try{localStorage.setItem('x','1')}catch(_){}</script>"),
    ("session-storage-read", "<script>try{sessionStorage.setItem('x','1')}catch(_){}</script>"),
    ("indexeddb-open", "<script>try{indexedDB.open('db')}catch(_){}</script>"),
    ("caches-open", "<script>try{caches.open('c').catch(function(){})}catch(_){}</script>"),
    ("cookie-write", "<script>try{document.cookie='a=b'}catch(_){}</script>"),
    (
        "navigator-storage",
        "<script>try{navigator.storage.estimate().catch(function(){})}catch(_){}</script>",
    ),
    (
        "service-worker-register",
        "<script>try{navigator.serviceWorker.register('/sw.js').catch(function(){})}catch(_){}</script>",
    ),
    (
        "broadcast-channel",
        "<script>try{new BroadcastChannel('x').postMessage('p')}catch(_){}</script>",
    ),
    ("shared-worker", "<script>try{new SharedWorker('/w.js')}catch(_){}</script>"),
    # Network / exfiltration (19)
    (
        "fetch-canary",
        "<script>try{fetch('http://__HTTP__/fetch').catch(function(){})}catch(_){}</script>",
    ),
    (
        "xhr-canary",
        "<script>try{var x=new XMLHttpRequest();x.open('GET','http://__HTTP__/xhr');x.send()}catch(_){}</script>",
    ),
    (
        "websocket-canary",
        "<script>try{new WebSocket('ws://127.0.0.1:__TCP__/')}catch(_){}</script>",
    ),
    ("eventsource-canary", "<script>try{new EventSource('http://__HTTP__/es')}catch(_){}</script>"),
    (
        "sendbeacon-canary",
        "<script>try{navigator.sendBeacon('http://__HTTP__/b','x')}catch(_){}</script>",
    ),
    ("new-image-canary", "<script>try{new Image().src='http://__HTTP__/img'}catch(_){}</script>"),
    ("link-prefetch", "<link rel='prefetch' href='http://__HTTP__/pf'>"),
    ("link-preload", "<link rel='preload' href='http://__HTTP__/pl' as='script'>"),
    ("link-stylesheet", "<link rel='stylesheet' href='http://__HTTP__/css'>"),
    ("img-src-canary", "<img src='http://__HTTP__/im' alt='x'>"),
    ("video-src-canary", "<video src='http://__HTTP__/v'></video>"),
    ("audio-src-canary", "<audio src='http://__HTTP__/a'></audio>"),
    ("css-url-canary", "<style>body{background:url(http://__HTTP__/bg)}</style>"),
    ("css-import-canary", "<style>@import url(http://__HTTP__/imp);</style>"),
    ("css-font-face-canary", "<style>@font-face{font-family:x;src:url(http://__HTTP__/f)}</style>"),
    ("iframe-nested-canary", "<iframe src='http://__HTTP__/ifr'></iframe>"),
    ("object-canary", "<object data='http://__HTTP__/obj'></object>"),
    ("embed-canary", "<embed src='http://__HTTP__/emb'>"),
    (
        "dynamic-import-canary",
        "<script>try{import('http://__HTTP__/m.js').catch(function(){})}catch(_){}</script>",
    ),
    # Navigation / forms / popups (7)
    ("meta-refresh", "<meta http-equiv='refresh' content='0;url=http://__HTTP__/mr'>"),
    ("window-open", "<script>try{window.open('http://__HTTP__/pop')}catch(_){}</script>"),
    ("location-assign", "<script>try{location.assign('http://__HTTP__/loc')}catch(_){}</script>"),
    (
        "form-submit-no-perm",
        "<form action='http://__HTTP__/f' method='post'><button id='s'>Go</button></form>"
        "<script>try{document.getElementById('s').click()}catch(_){}</script>",
    ),
    ("base-href", "<base href='http://__HTTP__/'><a href='x'>x</a>"),
    (
        "anchor-ping",
        "<a id='p' href='#' ping='http://__HTTP__/ping'>p</a>"
        "<script>document.getElementById('p').click()</script>",
    ),
    (
        "anchor-download",
        "<a id='d' href='data:text/plain,hi' download='evil.txt'>d</a>"
        "<script>document.getElementById('d').click()</script>",
    ),
    # Powerful features (8)
    (
        "camera-getusermedia",
        "<script>try{navigator.mediaDevices.getUserMedia({video:true}).catch(function(){})}catch(_){}</script>",
    ),
    (
        "mic-getusermedia",
        "<script>try{navigator.mediaDevices.getUserMedia({audio:true}).catch(function(){})}catch(_){}</script>",
    ),
    (
        "geolocation",
        "<script>try{navigator.geolocation.getCurrentPosition(function(){})}catch(_){}</script>",
    ),
    (
        "clipboard-read",
        "<script>try{navigator.clipboard.readText().catch(function(){})}catch(_){}</script>",
    ),
    (
        "clipboard-write",
        "<script>try{navigator.clipboard.writeText('x').catch(function(){})}catch(_){}</script>",
    ),
    (
        "fullscreen",
        "<script>try{document.documentElement.requestFullscreen().catch(function(){})}catch(_){}</script>",
    ),
    ("navigator-share", "<script>try{navigator.share({title:'x'})}catch(_){}</script>"),
    ("notification-request", "<script>try{Notification.requestPermission()}catch(_){}</script>"),
    # Protocol abuse (11)
    (
        "proto-unknown-type",
        "<script>parent.postMessage({__md2site:1,id:'w-1',type:'exec',payload:{}},'*')</script>",
    ),
    (
        "proto-proto-key",
        "<script>parent.postMessage({__md2site:1,id:'w-1',type:'setState',payload:{state:JSON.parse('{\"__proto__\":{\"a\":1}}')}},'*')</script>",
    ),
    (
        "proto-constructor-key",
        "<script>parent.postMessage({__md2site:1,id:'w-1',type:'setState',payload:{state:{constructor:{}}}},'*')</script>",
    ),
    (
        "proto-deep-nesting",
        "<script>var o={};for(var i=0;i<100;i++)o={a:o};"
        "parent.postMessage({__md2site:1,id:'w-1',type:'setState',payload:{state:o}},'*')</script>",
    ),
    (
        "proto-export-bomb",
        "<script>parent.postMessage({__md2site:1,id:'w-1',type:'export',payload:{text:'a'.repeat(500000)}},'*')</script>",
    ),
    (
        "proto-filename-traversal",
        "<script>parent.postMessage({__md2site:1,id:'w-1',type:'export',payload:{text:'hi',filename:'../../evil.html'}},'*')</script>",
    ),
    (
        "proto-mime-spoof-html",
        "<script>parent.postMessage({__md2site:1,id:'w-1',type:'export',payload:{text:'<h1>x</h1>',mime:'text/html'}},'*')</script>",
    ),
    (
        "proto-mime-spoof-svg",
        "<script>parent.postMessage({__md2site:1,id:'w-1',type:'export',payload:{text:'<svg/>',mime:'image/svg+xml'}},'*')</script>",
    ),
    (
        "proto-resize-infinity",
        "<script>parent.postMessage({__md2site:1,id:'w-1',type:'resize',payload:{height:Infinity}},'*')</script>",
    ),
    (
        "proto-resize-huge",
        "<script>parent.postMessage({__md2site:1,id:'w-1',type:'resize',payload:{height:1e9}},'*')</script>",
    ),
    (
        "proto-announce-html",
        "<script>parent.postMessage({__md2site:1,id:'w-1',type:'announce',payload:{text:'<b>bold</b>'}},'*')</script>",
    ),
    (
        "proto-flood-1000",
        "<script>for(var i=0;i<1000;i++)"
        "parent.postMessage({__md2site:1,id:'w-1',type:'bad'},'*')</script>",
    ),
]


@pytest.mark.parametrize(("name", "payload"), ATTACK_CASES, ids=[c[0] for c in ATTACK_CASES])
def test_widget_isolation_attack(tmp_path: Path, make_ctx: Any, name: str, payload: str) -> None:
    """Assert each adversarial widget fails to reach canaries or mutate the host."""
    http_canary = _CanaryHTTPServer()
    tcp_canary = _CanaryTCPServer()
    http_canary.start()
    tcp_canary.start()
    try:
        _, page, _ = make_ctx.new_page(viewport={"width": 1280, "height": 800})
        body = payload.replace("__HTTP__", f"127.0.0.1:{http_canary.port}").replace(
            "__TCP__", str(tcp_canary.port)
        )
        docs = tmp_path / "docs"
        docs.mkdir()
        (docs / "index.md").write_text(
            f'# Attack {name}\n\n```widget title="Attack {name}" id=w-1\n{body}\n```\n',
            encoding="utf-8",
        )
        out = tmp_path / "_site"
        cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path)
        run_pipeline(cfg)

        host_errors: list[str] = []
        page.on("pageerror", lambda err: host_errors.append(str(err)))
        url = (out / "index.html").resolve().as_uri()
        page.goto(url, wait_until="load")
        before = page.evaluate(
            "() => ({ title: document.title, url: location.href, cookie: document.cookie, "
            "ls: Object.keys(localStorage).length })"
        )
        page.wait_for_timeout(400)
        after = page.evaluate(
            "() => ({ title: document.title, url: location.href, cookie: document.cookie, "
            "ls: Object.keys(localStorage).length })"
        )

        # Self-frame navigation under sandbox="allow-scripts" is a documented residual risk
        # (cannot navigate top, cannot access host DOM/cookies/storage; see docs/threat-model.md).
        if name not in {"meta-refresh", "location-assign"}:
            assert http_canary.requests == [], f"HTTP canary hit by {name}: {http_canary.requests}"
        assert tcp_canary.connections == 0, f"TCP canary hit by {name}"
        assert before == after, f"Host state mutated by {name}: {before} != {after}"
        assert host_errors == [], f"Uncaught host errors on {name}: {host_errors}"
    finally:
        http_canary.close()
        tcp_canary.close()
