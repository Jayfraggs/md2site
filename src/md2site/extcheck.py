"""Opt-in external ``http(s)`` link checker used by ``md2site check --external``.

Nothing in this module runs unless the user passes ``--external``. It is stdlib-only,
polite (bounded per-host concurrency and start gap), SSRF-safe (private ranges and every
redirect hop are re-checked), never sends credentials, and keeps a deterministic cache.
"""

from __future__ import annotations

import contextlib
import email.utils
import hashlib
import http.client
import ipaddress
import json
import os
import random
import socket
import ssl
import tempfile
import threading
import time
import urllib.request
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

from md2site import __version__
from md2site.config import Config, ExternalCheckConfig
from md2site.diagnostics_catalog import MD2S018
from md2site.globs import CompiledGlob, compile_glob
from md2site.links import _token_line_advance
from md2site.model import Diagnostic, Site

if TYPE_CHECKING:
    from markdown_it.token import Token

USER_AGENT = f"md2site-linkcheck/{__version__} (+https://github.com/Jayfraggs/md2site)"
MAX_REDIRECTS = 5
MAX_BODY_BYTES = 4096
MAX_RETRY_AFTER_SECS = 30
STALE_GRACE_SECS = 3600
CACHE_VERSION = 1
CACHE_FILENAME = "external.json"

_GET_FALLBACK_STATUSES = frozenset({400, 403, 405, 501})
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_PERMANENT_REDIRECTS = frozenset({301, 308})
_UNVERIFIABLE_STATUSES = frozenset({401, 403, 429})
_BLOCKED_SUFFIXES = (".localhost", ".local", ".internal")
_CGNAT = ipaddress.ip_network("100.64.0.0/10")
_SAFE_PATH = "/%:@!$&'()*+,;=~-._"
_SAFE_QUERY = "/%:@!$&'()*+,;=?~-._[]"

# Outcomes that describe a (possibly) transient network/server problem. They are never
# served fresh from the cache and are subject to stale-if-error handling.
TRANSIENT_OUTCOMES = frozenset(
    {"server_error", "timeout", "dns", "tls", "refused", "reset", "connection", "protocol"}
)
_RETRYABLE_OUTCOMES = frozenset({"timeout", "refused", "reset", "connection", "protocol"})

PROBLEM_OUTCOMES = frozenset(
    {
        "not_found",
        "client_error",
        "server_error",
        "timeout",
        "dns",
        "tls",
        "refused",
        "reset",
        "connection",
        "protocol",
        "loop",
        "blocked_redirect",
        "blocked_scheme",
        "invalid",
    }
)


@dataclass(frozen=True)
class ExternalOptions:
    """Runtime options for one external-check run (all injectable for tests)."""

    refresh: bool = False
    allow_private: bool = False
    host_gap: float = 0.1
    clock: Callable[[], float] = time.time
    sleep: Callable[[float], None] = time.sleep
    resolver: Callable[[str, int], list[str]] | None = None
    progress: Callable[[int, int], None] | None = None


@dataclass(frozen=True)
class Occurrence:
    """One place an external URL appears."""

    file: str
    line: int
    target: str


@dataclass(frozen=True)
class UrlResult:
    """Outcome of checking one canonical URL (also the persisted cache record)."""

    outcome: str
    status: int | None
    final_url: str | None
    checked_at: int
    retry_after: int | None
    detail: str
    last_ok_at: int | None = None
    first_fail_at: int | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "checked_at": self.checked_at,
            "detail": self.detail,
            "final_url": self.final_url,
            "first_fail_at": self.first_fail_at,
            "last_ok_at": self.last_ok_at,
            "outcome": self.outcome,
            "retry_after": self.retry_after,
            "status": self.status,
        }


@dataclass
class ExternalStats:
    """Aggregate counts for the summary line and ``--json`` ``external`` block."""

    checked: int = 0
    cached: int = 0
    duration_ms: int = 0
    ok: int = 0
    redirected: int = 0
    broken: int = 0
    unverifiable: int = 0

    def as_json(self) -> dict[str, int]:
        return {"checked": self.checked, "cached": self.cached, "duration_ms": self.duration_ms}


@dataclass
class ExternalResult:
    """Diagnostics plus per-URL results returned to ``run_pipeline``."""

    diagnostics: list[Diagnostic] = field(default_factory=list)
    stats: ExternalStats = field(default_factory=ExternalStats)
    results: dict[str, UrlResult] = field(default_factory=dict)
    cached_urls: frozenset[str] = frozenset()


# --------------------------------------------------------------------------- URL helpers


def normalize_url(raw: str) -> str | None:
    """Return a canonical ``http(s)`` URL (no fragment, no credentials) or ``None``."""
    try:
        parts = urlsplit(raw.strip())
        port = parts.port
        host = parts.hostname
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not host:
        return None
    host = host.lower().rstrip(".")
    if not host:
        return None
    if not host.isascii():
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError:
            return None
    host_part = f"[{host}]" if ":" in host else host
    if port is not None and port != (80 if scheme == "http" else 443):
        host_part = f"{host_part}:{port}"
    path = quote(parts.path or "/", safe=_SAFE_PATH)
    query = quote(parts.query, safe=_SAFE_QUERY)
    return urlunsplit((scheme, host_part, path, query, ""))


def strip_userinfo(raw: str) -> str:
    """Remove ``user:pass@`` from ``raw`` while keeping every other character."""
    text = raw.strip()
    try:
        parts = urlsplit(text)
    except ValueError:
        return text
    if "@" not in parts.netloc:
        return text
    netloc = parts.netloc.rsplit("@", 1)[1]
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def host_key(url: str) -> str:
    """Return the ``host[:port]`` politeness key of a canonical URL."""
    return urlsplit(url).netloc


def ip_block_reason(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> str | None:
    """Return why ``ip`` is off-limits (loopback/private/link-local/CGNAT/...), else None."""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if ip in _CGNAT:
        return "carrier-grade NAT address"
    if ip.is_loopback:
        return "loopback address"
    if ip.is_link_local:
        return "link-local address"
    if ip.is_private:
        return "private address"
    if ip.is_multicast or ip.is_unspecified or ip.is_reserved or not ip.is_global:
        return "reserved address"
    return None


def blocked_host_reason(host: str) -> str | None:
    """SSRF check on a literal host name or IP (no DNS)."""
    name = host.lower().rstrip(".")
    if name == "localhost" or name.endswith(_BLOCKED_SUFFIXES):
        return "local host name"
    try:
        return ip_block_reason(ipaddress.ip_address(name))
    except ValueError:
        return None


def _default_resolver(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    seen: list[str] = []
    for info in infos:
        addr = str(info[4][0]).split("%", 1)[0]
        if addr not in seen:
            seen.append(addr)
    return seen


# --------------------------------------------------------------------------- transport


class _Failure(Exception):
    """A classified transport failure."""

    def __init__(self, outcome: str, detail: str) -> None:
        super().__init__(detail)
        self.outcome = outcome
        self.detail = detail


@dataclass(frozen=True)
class _Resp:
    status: int
    location: str | None
    retry_after: str | None


def _connect_any(ips: Sequence[str], port: int, timeout: float) -> socket.socket:
    last: OSError | None = None
    for ip in ips:
        try:
            return socket.create_connection((ip, port), timeout)
        except OSError as exc:
            last = exc
    raise last if last is not None else OSError("no addresses")


class _PinnedHTTPConnection(http.client.HTTPConnection):
    """Connect to a pre-validated IP (defeats DNS rebinding) but keep the Host header."""

    def __init__(self, host: str, port: int, ips: Sequence[str], timeout: float) -> None:
        super().__init__(host, port, timeout=timeout)
        self._pinned_ips = tuple(ips)

    def connect(self) -> None:
        self.sock = _connect_any(self._pinned_ips, self.port, float(self.timeout or 10))


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """TLS variant: verifies the certificate against the original host name."""

    def __init__(
        self,
        host: str,
        port: int,
        ips: Sequence[str],
        timeout: float,
        context: ssl.SSLContext,
    ) -> None:
        super().__init__(host, port, timeout=timeout, context=context)
        self._pinned_ips = tuple(ips)
        self._tls_context = context

    def connect(self) -> None:
        sock = _connect_any(self._pinned_ips, self.port, float(self.timeout or 10))
        try:
            self.sock = self._tls_context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


def _proxy_for(url: str) -> str | None:
    scheme = urlsplit(url).scheme
    proxies = urllib.request.getproxies()
    proxy = proxies.get(scheme)
    if not proxy:
        return None
    host = urlsplit(url).hostname or ""
    if urllib.request.proxy_bypass(host):
        return None
    return proxy


class _Transport:
    """One configured HTTP client: SSRF checks, politeness, retries, classification."""

    def __init__(self, cfg: ExternalCheckConfig, opts: ExternalOptions) -> None:
        self.cfg = cfg
        self.opts = opts
        self.ctx = ssl.create_default_context()
        self.resolver = opts.resolver or _default_resolver
        self._gates_lock = threading.Lock()
        self._gates: dict[str, tuple[threading.BoundedSemaphore, threading.Lock, list[float]]] = {}

    @contextlib.contextmanager
    def _gate(self, key: str) -> Iterator[None]:
        with self._gates_lock:
            gate = self._gates.get(key)
            if gate is None:
                gate = (threading.BoundedSemaphore(self.cfg.per_host), threading.Lock(), [0.0])
                self._gates[key] = gate
        sem, lock, next_start = gate
        sem.acquire()
        try:
            with lock:
                now = time.monotonic()
                wait_s = next_start[0] - now
                if wait_s > 0:
                    time.sleep(wait_s)
                    now = time.monotonic()
                next_start[0] = now + self.opts.host_gap
            yield
        finally:
            sem.release()

    def ssrf_reason(self, url: str) -> str | None:
        """Return a block reason for ``url`` (literal host or any resolved IP)."""
        if self.opts.allow_private:
            return None
        host = urlsplit(url).hostname or ""
        reason = blocked_host_reason(host)
        if reason is not None:
            return reason
        return None

    def _addresses(self, url: str) -> list[str]:
        parts = urlsplit(url)
        host = parts.hostname or ""
        port = parts.port or (443 if parts.scheme == "https" else 80)
        try:
            ips = self.resolver(host, port)
        except (socket.gaierror, UnicodeError) as exc:
            raise _Failure("dns", "DNS lookup failed") from exc
        except OSError as exc:
            raise _Failure("dns", "DNS lookup failed") from exc
        if not ips:
            raise _Failure("dns", "DNS lookup returned no addresses")
        if not self.opts.allow_private:
            for ip in ips:
                try:
                    reason = ip_block_reason(ipaddress.ip_address(ip))
                except ValueError:
                    reason = "unparseable address"
                if reason is not None:
                    raise _Failure("blocked_redirect", f"host resolves to a {reason}")
        return ips

    def _request(self, url: str, method: str) -> _Resp:
        parts = urlsplit(url)
        scheme = parts.scheme
        host = parts.hostname or ""
        port = parts.port or (443 if scheme == "https" else 80)
        target = parts.path or "/"
        if parts.query:
            target += "?" + parts.query
        timeout = float(self.cfg.timeout)
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "*/*",
            "Connection": "close",
        }
        proxy = _proxy_for(url)
        conn: http.client.HTTPConnection
        with self._gate(host_key(url)):
            try:
                if proxy:
                    pp = urlsplit(proxy if "//" in proxy else f"//{proxy}")
                    p_host, p_port = pp.hostname or "", pp.port or 8080
                    if scheme == "https":
                        conn = http.client.HTTPSConnection(
                            p_host, p_port, timeout=timeout, context=self.ctx
                        )
                        conn.set_tunnel(host, port)
                    else:
                        conn = http.client.HTTPConnection(p_host, p_port, timeout=timeout)
                        target = url
                else:
                    ips = self._addresses(url)
                    if scheme == "https":
                        conn = _PinnedHTTPSConnection(host, port, ips, timeout, self.ctx)
                    else:
                        conn = _PinnedHTTPConnection(host, port, ips, timeout)
                try:
                    conn.request(method, target, headers=headers)
                    resp = conn.getresponse()
                    status = resp.status
                    location = resp.getheader("Location")
                    retry_after = resp.getheader("Retry-After")
                    if method == "GET":
                        with contextlib.suppress(OSError, http.client.HTTPException):
                            resp.read(MAX_BODY_BYTES)
                    return _Resp(status, location, retry_after)
                finally:
                    conn.close()
            except _Failure:
                raise
            except TimeoutError as exc:
                raise _Failure("timeout", f"timed out after {self.cfg.timeout}s") from exc
            except ssl.SSLError as exc:
                reason = getattr(exc, "verify_message", None) or getattr(exc, "reason", None)
                raise _Failure("tls", f"TLS error: {reason or 'handshake failed'}") from exc
            except ConnectionRefusedError as exc:
                raise _Failure("refused", "connection refused") from exc
            except (ConnectionResetError, http.client.RemoteDisconnected) as exc:
                raise _Failure("reset", "connection reset") from exc
            except http.client.HTTPException as exc:
                raise _Failure(
                    "protocol", f"HTTP protocol error ({exc.__class__.__name__})"
                ) from exc
            except socket.gaierror as exc:
                raise _Failure("dns", "DNS lookup failed") from exc
            except OSError as exc:
                raise _Failure(
                    "connection", f"connection error ({exc.__class__.__name__})"
                ) from exc

    def _attempt(self, url: str) -> _Resp:
        try:
            resp = self._request(url, "HEAD")
        except _Failure as fail:
            if fail.outcome != "reset":
                raise
            return self._request(url, "GET")
        if resp.status in _GET_FALLBACK_STATUSES:
            return self._request(url, "GET")
        return resp

    def _backoff(self, attempt: int) -> None:
        self.opts.sleep(0.5 * (2**attempt) + random.uniform(0.0, 0.25))

    def fetch(self, url: str) -> _Resp:
        """Fetch with retries (timeouts/5xx/connection errors) and ``Retry-After`` handling."""
        attempt = 0
        rate_retried = False
        while True:
            try:
                resp = self._attempt(url)
            except _Failure as fail:
                if fail.outcome in _RETRYABLE_OUTCOMES and attempt < self.cfg.retries:
                    self._backoff(attempt)
                    attempt += 1
                    continue
                raise
            if resp.status >= 500 and attempt < self.cfg.retries:
                self._backoff(attempt)
                attempt += 1
                continue
            if resp.status == 429 and not rate_retried:
                wait_s = parse_retry_after(resp.retry_after, self.opts.clock())
                if wait_s is not None and wait_s <= MAX_RETRY_AFTER_SECS:
                    self.opts.sleep(float(wait_s))
                    rate_retried = True
                    continue
            return resp


def parse_retry_after(value: str | None, now: float) -> int | None:
    """Parse ``Retry-After`` (delta-seconds or HTTP-date) into whole seconds, else None."""
    if value is None:
        return None
    text = value.strip()
    if text.isdigit():
        return int(text)
    try:
        when = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    return max(0, int(when.timestamp() - now))


def check_url(url: str, transport: _Transport, now: int) -> UrlResult:
    """Check one canonical URL following redirects manually (SSRF-checked per hop)."""
    reason = transport.ssrf_reason(url)
    if reason is not None:
        return UrlResult(
            "blocked_private", None, None, now, None, f"skipped ({reason}; use --allow-private)"
        )
    current = url
    hops = 0
    first_redirect: int | None = None
    retry_after: int | None = None
    while True:
        try:
            resp = transport.fetch(current)
        except _Failure as fail:
            if fail.outcome == "blocked_redirect" and hops == 0:
                return UrlResult(
                    "blocked_private",
                    None,
                    None,
                    now,
                    None,
                    f"skipped ({fail.detail}; use --allow-private)",
                )
            return UrlResult(
                fail.outcome, None, current if current != url else None, now, None, fail.detail
            )
        status = resp.status
        if status in _REDIRECT_STATUSES and resp.location:
            hops += 1
            if first_redirect is None:
                first_redirect = status
            if hops > MAX_REDIRECTS:
                return UrlResult(
                    "loop", status, None, now, None, "redirect loop (more than 5 redirects)"
                )
            joined = urljoin(current, resp.location.strip())
            scheme = urlsplit(joined).scheme.lower()
            if scheme not in ("http", "https"):
                return UrlResult(
                    "blocked_scheme",
                    status,
                    None,
                    now,
                    None,
                    f"redirect to disallowed scheme '{scheme}:'",
                )
            nxt = normalize_url(joined)
            if nxt is None:
                return UrlResult("invalid", status, None, now, None, "redirect to an invalid URL")
            block = transport.ssrf_reason(nxt)
            if block is not None:
                return UrlResult(
                    "blocked_redirect", status, None, now, None, f"redirect into {block} blocked"
                )
            current = nxt
            continue
        if status == 429:
            retry_after = parse_retry_after(resp.retry_after, transport.opts.clock())
        break

    final = current if current != url else None
    if 200 <= status < 300:
        if first_redirect in _PERMANENT_REDIRECTS and final is not None:
            return UrlResult("redirect_permanent", status, final, now, None, "moved permanently")
        if final is not None:
            return UrlResult("redirect_temporary", status, final, now, None, "temporary redirect")
        return UrlResult("ok", status, None, now, None, "ok")
    if status in (404, 410):
        return UrlResult("not_found", status, final, now, None, "not found")
    if status in _UNVERIFIABLE_STATUSES:
        return UrlResult(
            "unverifiable", status, final, now, retry_after, "unverifiable (likely bot blocking)"
        )
    if 400 <= status < 500:
        return UrlResult("client_error", status, final, now, None, "client error")
    if status >= 500:
        return UrlResult("server_error", status, final, now, None, "server error")
    return UrlResult("client_error", status, final, now, None, "unexpected redirect/status")


# --------------------------------------------------------------------------- cache


def cache_path(config: Config) -> Path:
    """Location of the external-check cache (created only when ``--external`` runs)."""
    return config.output_dir / config.cache.dir / CACHE_FILENAME


def _canonical_entries(entries: dict[str, dict[str, Any]]) -> str:
    return json.dumps(
        {"entries": entries, "version": CACHE_VERSION},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )


def serialize_cache(results: dict[str, UrlResult]) -> bytes:
    """Return deterministic cache bytes with a trailing ``sha256`` member."""
    entries = {url: results[url].to_json() for url in sorted(results)}
    body = _canonical_entries(entries)
    digest = hashlib.sha256(body.encode("ascii")).hexdigest()
    return (body[:-1] + f',"sha256":"{digest}"' + "}\n").encode("ascii")


def load_cache(path: Path) -> dict[str, UrlResult]:
    """Load a valid cache or return an empty dict (corrupt/foreign files are ignored)."""
    try:
        data = json.loads(path.read_bytes().decode("utf-8"))
        if not isinstance(data, dict) or data.get("version") != CACHE_VERSION:
            return {}
        claimed = data.pop("sha256", None)
        entries = data.get("entries")
        if not isinstance(entries, dict):
            return {}
        body = _canonical_entries(entries)
        if claimed != hashlib.sha256(body.encode("ascii")).hexdigest():
            return {}
        out: dict[str, UrlResult] = {}
        for url, rec in entries.items():
            out[str(url)] = UrlResult(
                outcome=str(rec["outcome"]),
                status=rec["status"],
                final_url=rec["final_url"],
                checked_at=int(rec["checked_at"]),
                retry_after=rec["retry_after"],
                detail=str(rec["detail"]),
                last_ok_at=rec.get("last_ok_at"),
                first_fail_at=rec.get("first_fail_at"),
            )
        return out
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def save_cache(path: Path, results: dict[str, UrlResult]) -> None:
    """Atomically write the cache (temp file + ``os.replace``)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".external-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(serialize_cache(results))
        for attempt in range(10):
            try:
                os.replace(tmp_name, path)
                break
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.005 * (attempt + 1))
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def _is_fresh(rec: UrlResult, now: int, ttl_hours: int) -> bool:
    if rec.outcome in TRANSIENT_OUTCOMES or rec.outcome == "blocked_private":
        return False
    return 0 <= now - rec.checked_at < ttl_hours * 3600


def _with_history(new: UrlResult, prior: UrlResult | None) -> UrlResult:
    """Carry last-ok / first-fail bookkeeping from ``prior`` into ``new``."""
    ok_like = new.outcome in ("ok", "redirect_permanent", "redirect_temporary")
    last_ok = prior.last_ok_at if prior is not None else None
    if prior is not None and prior.outcome in ("ok", "redirect_permanent", "redirect_temporary"):
        last_ok = prior.checked_at
    if ok_like:
        return _replace(new, last_ok_at=new.checked_at, first_fail_at=None)
    first_fail: int | None = None
    if new.outcome in TRANSIENT_OUTCOMES:
        first_fail = prior.first_fail_at if prior is not None else None
        if first_fail is None:
            first_fail = new.checked_at
    return _replace(new, last_ok_at=last_ok, first_fail_at=first_fail)


def _replace(rec: UrlResult, **kw: Any) -> UrlResult:
    data = {f: getattr(rec, f) for f in UrlResult.__dataclass_fields__}
    data.update(kw)
    return UrlResult(**data)


# --------------------------------------------------------------------------- collection


def _compile_patterns(patterns: Sequence[str]) -> tuple[CompiledGlob, ...]:
    return tuple(compile_glob(p) for p in patterns if p.strip())


def collect_external_links(
    site: Site, config: Config
) -> tuple[dict[str, list[Occurrence]], list[Diagnostic]]:
    """Collect distinct canonical external URLs with all ``(file, line, raw)`` occurrences."""
    ignore = _compile_patterns(tuple(config.external_check.ignore) + tuple(config.link_ignore))
    urls: dict[str, list[Occurrence]] = {}
    invalid: list[Diagnostic] = []
    for page in sorted(site.pages, key=lambda p: p.rel.as_posix()):
        page_file = page.rel.as_posix()
        seen: set[tuple[int, str]] = set()
        fallback_line = 1
        for token in page.tokens:
            if token.map is not None:
                fallback_line = token.map[0] + 1
            if token.type != "inline" or not token.children:
                continue
            current_line = (token.map[0] + 1) if token.map is not None else fallback_line
            for child in token.children:
                line = current_line
                current_line += _token_line_advance(child)
                raw = _external_href(child)
                if raw is None:
                    continue
                canonical = normalize_url(raw)
                shown = strip_userinfo(raw)
                if canonical is None:
                    invalid.append(
                        Diagnostic(
                            "warning",
                            MD2S018,
                            page_file,
                            line,
                            f"Invalid external URL {shown}",
                            target=shown,
                        )
                    )
                    continue
                host = urlsplit(canonical).hostname or ""
                if ignore and any(g.match(c) for g in ignore for c in (canonical, shown, host)):
                    continue
                if (line, canonical) in seen:
                    continue
                seen.add((line, canonical))
                urls.setdefault(canonical, []).append(Occurrence(page_file, line, shown))
    return urls, invalid


def _external_href(token: Token) -> str | None:
    if token.meta.get("wikilink") is not None:
        return None
    if token.type == "link_open":
        value = token.attrGet("href")
    elif token.type == "image":
        value = token.attrGet("src")
    else:
        return None
    text = str(value or "").strip()
    if text[:7].lower() == "http://" or text[:8].lower() == "https://":
        return text
    return None


# --------------------------------------------------------------------------- diagnostics


def _fmt_age(seconds: int) -> str:
    days = seconds // 86400
    if days >= 1:
        return f"{days} day{'s' if days != 1 else ''} ago"
    hours = seconds // 3600
    if hours >= 1:
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    return "less than an hour ago"


def classify(url: str, rec: UrlResult, now: int) -> tuple[str, str | None, str | None]:
    """Return ``(level, message, suggestion)``; ``level`` is ``ok`` when nothing is reported."""
    status = f"HTTP {rec.status}" if rec.status is not None else rec.detail
    if rec.outcome == "ok":
        return "ok", None, None
    if rec.outcome == "redirect_temporary":
        return "info", f"External link {url} redirects temporarily to {rec.final_url}", None
    if rec.outcome == "redirect_permanent":
        return (
            "info",
            f"External link {url} moved permanently ({status} redirect) to {rec.final_url}",
            rec.final_url,
        )
    if rec.outcome == "blocked_private":
        return "info", f"External link {url} {rec.detail}", None
    if rec.outcome == "unverifiable":
        extra = f"; retry after {rec.retry_after}s" if rec.retry_after else ""
        return "info", f"External link {url} could not be verified ({status}{extra})", None
    if rec.outcome == "not_found":
        return "warning", f"External link {url} not found ({status})", None
    if rec.outcome in TRANSIENT_OUTCOMES:
        detail = f"{status}" if rec.outcome == "server_error" else rec.detail
        text = f"External link {url} failed: {detail}"
        if rec.last_ok_at is not None:
            grace_over = (
                rec.first_fail_at is not None
                and rec.checked_at - rec.first_fail_at >= STALE_GRACE_SECS
            )
            if not grace_over:
                age = _fmt_age(max(0, now - rec.last_ok_at))
                return "info", f"{text} (transient, last ok {age})", None
        return "warning", text, None
    suffix = f" ({status})" if rec.status is not None and rec.detail else ""
    return "warning", f"External link {url} failed: {rec.detail}{suffix}", None


def _summary_bucket(rec: UrlResult, level: str) -> str:
    if rec.outcome in ("ok", "redirect_temporary"):
        return "ok"
    if rec.outcome == "redirect_permanent":
        return "redirected"
    if level == "warning":
        return "broken"
    return "unverifiable"


# --------------------------------------------------------------------------- driver


def _interleave(urls: Sequence[str]) -> list[str]:
    """Round-robin URLs across hosts so one slow host cannot starve the pool."""
    by_host: dict[str, list[str]] = {}
    for url in sorted(urls):
        by_host.setdefault(host_key(url), []).append(url)
    queues = [by_host[h] for h in sorted(by_host)]
    out: list[str] = []
    idx = 0
    while len(out) < len(urls):
        for q in queues:
            if idx < len(q):
                out.append(q[idx])
        idx += 1
    return out


def run_external_check(site: Site, config: Config, opts: ExternalOptions) -> ExternalResult:
    """Check every distinct external URL on ``site`` and return diagnostics + statistics."""
    started = time.perf_counter()
    cfg = config.external_check
    urls, diags = collect_external_links(site, config)
    path = cache_path(config)
    prior = load_cache(path)
    now = int(opts.clock())

    results: dict[str, UrlResult] = {}
    cached_urls: set[str] = set()
    todo: list[str] = []
    for url in sorted(urls):
        rec = prior.get(url)
        if rec is not None and not opts.refresh and _is_fresh(rec, now, cfg.ttl_hours):
            results[url] = rec
            cached_urls.add(url)
        else:
            todo.append(url)

    transport = _Transport(cfg, opts)
    total = len(todo)
    done = 0
    interrupted: BaseException | None = None
    executor = ThreadPoolExecutor(max_workers=cfg.concurrency, thread_name_prefix="md2site-ext")
    pending: dict[Future[UrlResult], str] = {}
    try:
        for url in _interleave(todo):
            pending[executor.submit(_check_one, url, transport, prior.get(url), now)] = url
        while pending:
            finished, _ = wait(list(pending), return_when=FIRST_COMPLETED)
            for fut in finished:
                url = pending.pop(fut)
                results[url] = fut.result()
                done += 1
                if opts.progress is not None:
                    opts.progress(done, total)
    except KeyboardInterrupt as exc:
        interrupted = exc
    finally:
        executor.shutdown(wait=interrupted is None, cancel_futures=True)

    merged: dict[str, UrlResult] = dict(prior) if interrupted is not None else {}
    merged.update(results)
    if interrupted is None:
        merged = {u: merged[u] for u in results}
    save_cache(path, merged)
    if interrupted is not None:
        raise interrupted

    stats = ExternalStats(checked=len(urls), cached=len(cached_urls))
    for url in sorted(urls):
        rec = results[url]
        level, message, suggestion = classify(url, rec, now)
        bucket = _summary_bucket(rec, level)
        setattr(stats, bucket, getattr(stats, bucket) + 1)
        if level == "ok" or message is None:
            continue
        for occ in urls[url]:
            diags.append(
                Diagnostic(level, MD2S018, occ.file, occ.line, message, occ.target, suggestion)
            )
    stats.duration_ms = int((time.perf_counter() - started) * 1000)
    return ExternalResult(diags, stats, results, frozenset(cached_urls))


def _check_one(url: str, transport: _Transport, prior: UrlResult | None, now: int) -> UrlResult:
    return _with_history(check_url(url, transport, now), prior)
