"""Sandboxed ``widget`` fenced code block parser, policy, srcdoc builder, and renderer."""

from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from md2site.config import Config
from md2site.diagnostics import MD2S023, MD2S029, MD2S030, Diagnostic

WIDGET_CSP = (
    "default-src 'none'; "
    "script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; "
    "img-src data: blob:; "
    "font-src data:; "
    "media-src data: blob:; "
    "connect-src 'none'; "
    "frame-src 'none'; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "form-action 'none'"
)

WIDGET_ALLOW = (
    "camera 'none'; "
    "microphone 'none'; "
    "geolocation 'none'; "
    "clipboard-read 'none'; "
    "clipboard-write 'none'; "
    "fullscreen 'none'; "
    "payment 'none'; "
    "usb 'none'"
)

WIDGET_MAX_INFO_BYTES = 2048
VALID_EXPORT_MODES = frozenset({"none", "text", "markdown", "json", "csv"})
VALID_PERMISSIONS = frozenset({"forms"})
ALLOWED_KEYS = frozenset({"title", "height", "state", "export", "permissions", "src", "id"})

_WIDGET_ID_RE = re.compile(r"^[a-z0-9-]{1,40}$")
_WHOLE_DOC_RE = re.compile(r"^\s*<!doctype\b|^\s*<(?:html|head|body)\b", re.IGNORECASE)
_REMOTE_ATTR_RE = re.compile(
    r"""<(?:script|img|link|iframe|embed|object|audio|video|source)\b[^>]*?\b(?:src|href)\s*=\s*["']((?:https?:)?//[^"']+)["']""",
    re.IGNORECASE,
)

_BASE_WIDGET_CSS = (
    "*,*::before,*::after{box-sizing:border-box}"
    "html,body{margin:0;padding:8px;background:transparent;"
    "font-family:var(--font-sans,system-ui,-apple-system,sans-serif);"
    "font-size:14px;line-height:1.5;color:var(--text-primary,#1f2328)}"
    ":root{color-scheme:light;--bg-primary:#fff;--bg-surface:#f6f8fa;"
    "--text-primary:#1f2328;--text-muted:#656d76;--border-color:#d0d7de;"
    "--accent:#0e7490;--radius-sm:6px}"
    ':root[data-theme="dark"]{color-scheme:dark;--bg-primary:#0d1117;'
    "--bg-surface:#161b22;--text-primary:#e6edf3;--text-muted:#8b949e;"
    "--border-color:#30363d;--accent:#67e8f9}"
    "button,input,select,textarea{font:inherit;color:inherit;"
    "border:1px solid var(--border-color);border-radius:var(--radius-sm);"
    "background:var(--bg-surface);padding:4px 8px}"
    "button{cursor:pointer}"
    "table{border-collapse:collapse;width:100%}"
    "th,td{border:1px solid var(--border-color);padding:4px 8px;text-align:left}"
)


@dataclass(frozen=True)
class WidgetSpec:
    """Validated specification for a single ``widget`` fenced code block."""

    title: str = "Widget"
    height: int = 240
    state: bool = False
    export: str = "none"
    permissions: tuple[str, ...] = ()
    src: str | None = None
    id: str | None = None


@lru_cache(maxsize=1)
def load_widget_sdk() -> str:
    """Return the bundled ``widget-sdk.js`` source text."""
    sdk_path = Path(__file__).resolve().parent / "static" / "js" / "widget-sdk.js"
    return sdk_path.read_text(encoding="utf-8")


def widgets_policy_status(config: Config) -> tuple[bool, str | None]:
    """Return ``(enabled, reason_if_disabled)`` for the current site config."""
    if config.csp:
        return False, "widgets are disabled by policy (site csp: true)"
    mode = config.widgets.enabled
    if mode is False:
        return False, "widgets are disabled by policy (widgets.enabled: false)"
    if mode == "auto" and config.html_policy in ("sanitize", "escape"):
        return False, f"widgets are disabled by policy (html_policy: {config.html_policy})"
    return True, None


def parse_widget_info(raw: str) -> tuple[dict[str, str], list[str]]:
    """Hand-written bounded parser for ``widget`` fence info strings."""
    errors: list[str] = []
    params: dict[str, str] = {}
    if len(raw.encode("utf-8")) > WIDGET_MAX_INFO_BYTES:
        return params, [f"info string exceeds {WIDGET_MAX_INFO_BYTES} bytes"]
    n = len(raw)
    i = 0
    while i < n:
        while i < n and raw[i].isspace():
            i += 1
        if i >= n:
            break
        key_start = i
        while i < n and (raw[i].isalnum() or raw[i] in "_-"):
            i += 1
        key = raw[key_start:i]
        if not key:
            errors.append(f"unexpected character {raw[i]!r} in info string")
            break
        if i >= n or raw[i] != "=":
            errors.append(f"parameter {key!r} is missing '=value'")
            # Skip to next whitespace to report further errors
            while i < n and not raw[i].isspace():
                i += 1
            continue
        i += 1  # consume '='
        if i >= n:
            errors.append(f"parameter {key!r} has empty value")
            break
        if raw[i] in ('"', "'"):
            quote = raw[i]
            i += 1
            buf: list[str] = []
            closed = False
            while i < n:
                ch = raw[i]
                if ch == "\\" and i + 1 < n and raw[i + 1] in (quote, "\\"):
                    buf.append(raw[i + 1])
                    i += 2
                    continue
                if ch == quote:
                    i += 1
                    closed = True
                    break
                buf.append(ch)
                i += 1
            if not closed:
                errors.append(f"unterminated quote for parameter {key!r}")
                break
            value = "".join(buf)
        else:
            val_start = i
            while i < n and not raw[i].isspace():
                i += 1
            value = raw[val_start:i]
        if key in params:
            errors.append(f"duplicate parameter {key!r}")
        else:
            params[key] = value
    return params, errors


def validate_widget(
    info_rest: str,
    body: str,
    *,
    config: Config,
    page_src: Path | None = None,
    seen_ids: set[str] | None = None,
) -> tuple[WidgetSpec | None, str, list[str]]:
    """Validate a widget fence and return ``(spec, source_body, errors)``."""
    params, errors = parse_widget_info(info_rest)
    for k in sorted(params):
        if k not in ALLOWED_KEYS:
            errors.append(f"unknown parameter {k!r}")

    title = params.get("title", "Widget")
    if len(title) > 200:
        errors.append("parameter 'title' exceeds 200 characters")

    height = 240
    if "height" in params:
        raw_h = params["height"]
        try:
            height = int(raw_h)
        except ValueError:
            errors.append(f"invalid height {raw_h!r} (expected integer)")
        else:
            if height < config.widgets.height_min or height > config.widgets.height_max:
                errors.append(
                    f"height {height} out of range "
                    f"[{config.widgets.height_min}, {config.widgets.height_max}]"
                )

    state = False
    if "state" in params:
        raw_state = params["state"].lower()
        if raw_state == "true":
            state = True
        elif raw_state == "false":
            state = False
        else:
            errors.append(f"invalid state {params['state']!r} (expected 'true' or 'false')")

    export = params.get("export", "none")
    if export not in VALID_EXPORT_MODES:
        errors.append(
            f"invalid export {export!r} (expected one of: {', '.join(sorted(VALID_EXPORT_MODES))})"
        )

    perms: tuple[str, ...] = ()
    if "permissions" in params:
        raw_perms = [p.strip() for p in params["permissions"].split(",") if p.strip()]
        bad = [p for p in raw_perms if p not in VALID_PERMISSIONS]
        if bad:
            errors.append(f"invalid permissions {', '.join(repr(b) for b in bad)}")
        else:
            perms = tuple(dict.fromkeys(raw_perms))

    widget_id = params.get("id")
    if widget_id is not None:
        if not _WIDGET_ID_RE.match(widget_id):
            errors.append(f"invalid id {widget_id!r} (expected [a-z0-9-]{{1,40}})")
        elif seen_ids is not None and widget_id in seen_ids:
            errors.append(f"duplicate widget id {widget_id!r} on page")
        elif seen_ids is not None:
            seen_ids.add(widget_id)

    effective_body = body
    src_rel = params.get("src")
    if src_rel is not None:
        base_dir = page_src.parent if page_src is not None else config.docs_dir
        repo_root = config.repo_root.resolve()
        candidate = base_dir / src_rel
        try:
            resolved = candidate.resolve(strict=False)
            resolved.relative_to(repo_root)
        except (OSError, ValueError):
            errors.append(f"src {src_rel!r} escapes repository root")
        else:
            if candidate.is_symlink() or not resolved.is_file():
                errors.append(f"src {src_rel!r} not found or is a symlink")
            else:
                try:
                    raw_bytes = resolved.read_bytes()
                except OSError as exc:
                    errors.append(f"could not read src {src_rel!r}: {exc}")
                else:
                    max_bytes = config.widgets.max_source_kb * 1024
                    if len(raw_bytes) > max_bytes:
                        errors.append(
                            f"src {src_rel!r} exceeds limit ({len(raw_bytes)} > {max_bytes} bytes)"
                        )
                    else:
                        effective_body = raw_bytes.decode("utf-8", errors="replace")

    max_source_bytes = config.widgets.max_source_kb * 1024
    body_bytes = len(effective_body.encode("utf-8"))
    if body_bytes > max_source_bytes:
        errors.append(f"widget source exceeds {config.widgets.max_source_kb} KB ({body_bytes} B)")

    if _WHOLE_DOC_RE.match(effective_body):
        errors.append(
            "whole-document body (<!doctype>/<html>/<head>/<body>) is not allowed; "
            "use an HTML artifact page instead"
        )

    if errors:
        return None, effective_body, errors

    spec = WidgetSpec(
        title=title,
        height=height,
        state=state,
        export=export,
        permissions=perms,
        src=src_rel,
        id=widget_id,
    )
    return spec, effective_body, []


def make_widget_id(page_rel: str, index: int, title: str, explicit_id: str | None = None) -> str:
    """Return a deterministic ``w-<8hex>`` id (or the validated explicit id)."""
    if explicit_id:
        return explicit_id
    digest = hashlib.sha1(f"{page_rel}:{index}:{title}".encode(), usedforsecurity=False).hexdigest()
    return f"w-{digest[:8]}"


def build_widget_srcdoc(body: str, widget_id: str) -> str:
    """Build the raw (unescaped) ``srcdoc`` HTML document for a widget."""
    sdk_js = load_widget_sdk().replace("__MD2SITE_WIDGET_ID__", widget_id)
    # Escape closing </script> inside SDK isn't needed (it contains none),
    # and author body is embedded verbatim inside the sandboxed srcdoc.
    return (
        "<!doctype html>"
        '<html><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{WIDGET_CSP}">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<style>{_BASE_WIDGET_CSS}</style>"
        f'<script id="md2site-widget-sdk">{sdk_js}</script>'
        "</head>"
        f"<body>{body}</body></html>"
    )


def find_remote_resource_urls(body: str) -> list[str]:
    """Return any remote ``http(s)://`` or ``//`` URLs referenced by HTML tags in ``body``."""
    return [m.group(1) for m in _REMOTE_ATTR_RE.finditer(body)]


def render_widget_html(
    spec: WidgetSpec,
    body: str,
    *,
    widget_id: str,
    highlighted_source_html: str,
    config: Config,
    page_rel: str,
) -> str:
    """Render the complete host ``<figure class="widget">`` markup."""
    srcdoc_raw = build_widget_srcdoc(body, widget_id)
    srcdoc_attr = html.escape(srcdoc_raw, quote=True)
    title_attr = html.escape(spec.title, quote=True)
    title_html = html.escape(spec.title, quote=False)
    sandbox = "allow-scripts"
    if "forms" in spec.permissions:
        sandbox += " allow-forms"
    site_id = html.escape(config.site_id or "site", quote=True)
    page_attr = html.escape(page_rel, quote=True)
    id_attr = html.escape(widget_id, quote=True)

    return (
        f'<figure class="widget" data-widget-id="{id_attr}" data-height="{spec.height}"'
        f' data-height-min="{config.widgets.height_min}"'
        f' data-height-max="{config.widgets.height_max}"'
        f' data-state="{"true" if spec.state else "false"}"'
        f' data-export="{spec.export}"'
        f' data-state-max-kb="{config.widgets.state_max_kb}"'
        f' data-export-max-kb="{config.widgets.export_max_kb}"'
        f' data-site-id="{site_id}" data-page="{page_attr}">'
        f'<figcaption class="widget-title">{title_html}</figcaption>'
        f'<iframe class="widget-frame" sandbox="{sandbox}"'
        f' srcdoc="{srcdoc_attr}" title="{title_attr}" height="{spec.height}"'
        f' loading="lazy" referrerpolicy="no-referrer" allow="{WIDGET_ALLOW}"></iframe>'
        '<div class="widget-toolbar" hidden>'
        '<button class="widget-copy" type="button" disabled>Copy result</button>'
        '<button class="widget-download" type="button" disabled>Download</button>'
        '<button class="widget-reset" type="button">Reset</button>'
        '<button class="widget-reload" type="button">Reload widget</button>'
        "</div>"
        f'<details class="widget-source"><summary>Source</summary>'
        f"{highlighted_source_html}</details>"
        '<noscript><p class="widget-noscript">Interactive widgets require JavaScript.</p>'
        "</noscript>"
        "</figure>"
    )


def find_widget_lint_hints(body: str, spec: WidgetSpec) -> list[str]:
    """Return bounded advisory lint hints (emitted as ``MD2S030`` info) for widget source."""
    hints: list[str] = []
    low = body.lower()
    if any(
        tok in low for tok in ("localstorage", "sessionstorage", "indexeddb", "document.cookie")
    ):
        hints.append("browser storage API detected in widget; use md2site.setState() instead")
    if any(tok in low for tok in ("fetch(", "xmlhttprequest", "websocket", "new image")):
        hints.append("network API detected in widget; blocked by widget CSP (connect-src 'none')")
    if "url(" in low and ("http://" in low or "https://" in low):
        hints.append("remote URL in CSS url() detected in widget; blocked by widget CSP")
    if "<form" in low and "forms" not in spec.permissions:
        hints.append("<form> used without permissions=forms; form actions are also blocked by CSP")
    if any(tok in low for tok in ("window.open", "alert(", "confirm(", "prompt(")):
        hints.append("popup/modal API detected in widget; not available in the sandbox")
    if "<link" in low:
        hints.append("<link> tag in widget; external stylesheets are blocked by widget CSP")
    if "<base" in low:
        hints.append("<base> tag in widget; blocked by widget CSP (base-uri 'none')")
    if "<script" in low and "src=" in low:
        hints.append("<script src=...> in widget; external scripts are blocked by widget CSP")
    if "http-equiv" in low and "refresh" in low:
        hints.append(
            "<meta http-equiv=refresh> in widget; can navigate the iframe itself away from srcdoc"
        )
    if any(tok in low for tok in ("location.assign", "location.replace", "location.href")):
        hints.append(
            "location navigation in widget; top is blocked by sandbox, "
            "but self-frame navigation is allowed by browsers"
        )
    return hints


def expand_widgets(site: Any, engine: Any) -> bool:
    """Expand ``widget`` fence tokens across ``site.pages``."""
    config: Config = site.config
    enabled, disabled_reason = widgets_policy_status(config)
    any_live = False

    for page in site.pages:
        if not page.tokens:
            continue
        has_widget_fence = any(
            t.type == "fence" and (t.info or "").strip().split(None, 1)[:1] == ["widget"]
            for t in page.tokens
        )
        if not has_widget_fence:
            continue

        page_rel = page.rel.as_posix()
        seen_ids: set[str] = set()
        widget_idx = 0
        emitted_disabled = False
        emitted_cap = False

        for tok in page.tokens:
            if tok.type != "fence":
                continue
            info = (tok.info or "").strip()
            parts = info.split(None, 1)
            if not parts or parts[0] != "widget":
                continue
            info_rest = parts[1] if len(parts) > 1 else ""
            line = (tok.map[0] + 1) if tok.map else None

            if not enabled:
                if not emitted_disabled:
                    emitted_disabled = True
                    site.diagnostics.append(
                        Diagnostic(
                            level="info",
                            code=MD2S030,
                            file=page_rel,
                            line=line,
                            message=disabled_reason or "widgets are disabled by policy",
                        )
                    )
                tok.info = "text"
                continue

            if widget_idx >= config.widgets.max_per_page:
                if not emitted_cap:
                    emitted_cap = True
                    site.diagnostics.append(
                        Diagnostic(
                            level="info",
                            code=MD2S030,
                            file=page_rel,
                            line=line,
                            message=(
                                f"page exceeds widgets.max_per_page ({config.widgets.max_per_page})"
                                "; extra widget fences rendered as code blocks"
                            ),
                        )
                    )
                tok.info = "text"
                continue

            spec, eff_body, errors = validate_widget(
                info_rest,
                tok.content,
                config=config,
                page_src=page.src,
                seen_ids=seen_ids,
            )
            if errors or spec is None:
                site.diagnostics.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S029,
                        file=page_rel,
                        line=line,
                        message="; ".join(errors),
                    )
                )
                tok.info = "text"
                continue

            for url in find_remote_resource_urls(eff_body):
                site.diagnostics.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S023,
                        file=page_rel,
                        line=line,
                        message=(f"Remote resource URL in widget will be blocked by CSP: {url}"),
                        target=url,
                    )
                )
            for hint in find_widget_lint_hints(eff_body, spec):
                site.diagnostics.append(
                    Diagnostic(
                        level="info",
                        code=MD2S030,
                        file=page_rel,
                        line=line,
                        message=hint,
                    )
                )

            wid = make_widget_id(page_rel, widget_idx, spec.title, spec.id)
            widget_idx += 1
            from markdown_it.token import Token as MdToken

            fence_tok = MdToken("fence", "code", 0)
            fence_tok.markup = "```"
            fence_tok.info = "html"
            fence_tok.content = eff_body
            highlighted = engine.renderer.render([fence_tok], engine.options, {})
            rendered_html = render_widget_html(
                spec,
                eff_body,
                widget_id=wid,
                highlighted_source_html=highlighted,
                config=config,
                page_rel=page_rel,
            )
            tok.type = "html_block"
            tok.tag = ""
            tok.info = ""
            tok.content = rendered_html + "\n"
            tok.meta = dict(tok.meta or {}, _widget_title=spec.title)
            if not hasattr(page, "needs") or page.needs is None:
                page.needs = set()
            page.needs.add("widgets-js")
            any_live = True

    return any_live
