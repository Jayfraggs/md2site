"""Jinja2 HTML rendering and theme CSS generation for md2site."""

from __future__ import annotations

import functools
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from jinja2 import Environment, PackageLoader, StrictUndefined, Undefined
from markupsafe import Markup

from md2site.config import ThemeConfig
from md2site.model import NavNode, Page, Site
from md2site.nav import breadcrumbs as compute_breadcrumbs
from md2site.nav import flatten
from md2site.paths import rel_url, root_prefix

_STATIC_DIR = Path(__file__).resolve().parent / "static"
_UNSAFE_STYLE_RE = re.compile(r"</style", re.IGNORECASE)
_UNSAFE_SCRIPT_RE = re.compile(r"</script", re.IGNORECASE)


@dataclass(frozen=True)
class NavViewNode:
    """Page-relative navigation view model for Jinja rendering."""

    label: str
    href: str | None
    is_dir: bool
    is_current: bool
    is_open: bool
    children: list[NavViewNode]


@dataclass(frozen=True)
class LandingCard:
    """Top-level section card shown on generated landing pages."""

    label: str
    href: str | None
    children: list[tuple[str, str]]


@functools.lru_cache(maxsize=2)
def get_jinja_env(*, strict: bool = False) -> Environment:
    """Return a cached Jinja2 Environment configured with ``PackageLoader``."""
    return Environment(
        loader=PackageLoader("md2site", "templates"),
        autoescape=True,
        undefined=StrictUndefined if strict else Undefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )


@functools.lru_cache(maxsize=1)
def _load_theme_init_js() -> str:
    raw = (_STATIC_DIR / "js" / "theme-init.js").read_text(encoding="utf-8").strip()
    return _UNSAFE_SCRIPT_RE.sub("<\\/script", raw)


def _sanitize_css_value(value: str) -> str:
    """Strip sequences that could break out of an inline ``<style>`` tag."""
    return _UNSAFE_STYLE_RE.sub("", value).replace("\n", " ").replace("\r", " ")


def build_theme_style_css(theme: ThemeConfig) -> Markup:
    """Build inline ``<style>`` CSS defining light/dark custom properties."""
    light = theme.light
    dark = theme.dark
    lines = [
        ":root {",
        "  color-scheme: light;",
        f"  --bg-primary: {_sanitize_css_value(light.bg_primary)};",
        f"  --bg-sidebar: {_sanitize_css_value(light.bg_sidebar)};",
        f"  --text-primary: {_sanitize_css_value(light.text_primary)};",
        f"  --accent: {_sanitize_css_value(theme.accent_color)};",
        f"  --font-sans: {_sanitize_css_value(theme.font_sans)};",
        f"  --font-mono: {_sanitize_css_value(theme.font_mono)};",
        "}",
        '[data-theme="dark"] {',
        "  color-scheme: dark;",
        f"  --bg-primary: {_sanitize_css_value(dark.bg_primary)};",
        f"  --bg-sidebar: {_sanitize_css_value(dark.bg_sidebar)};",
        f"  --text-primary: {_sanitize_css_value(dark.text_primary)};",
        f"  --accent: {_sanitize_css_value(theme.accent_color_dark)};",
        "}",
    ]
    return Markup("\n".join(lines))


def _build_nav_view(
    nodes: list[NavNode],
    from_out: PurePosixPath,
    current_rel: PurePosixPath | None,
) -> list[NavViewNode]:
    view_nodes: list[NavViewNode] = []
    for node in nodes:
        children = _build_nav_view(node.children, from_out, current_rel)
        is_current = (
            current_rel is not None and node.page is not None and node.page.rel == current_rel
        )
        is_open = is_current or any(child.is_open for child in children)
        href = rel_url(from_out, node.page.out_rel) if node.page is not None else None
        view_nodes.append(
            NavViewNode(
                label=node.label,
                href=href,
                is_dir=node.is_dir,
                is_current=is_current,
                is_open=is_open,
                children=children,
            )
        )
    return view_nodes


def _has_custom_css(site: Site) -> bool:
    return (site.config.docs_dir / "custom.css").is_file()


def _base_context(
    site: Site,
    *,
    from_out: PurePosixPath,
    current_rel: PurePosixPath | None,
    has_mermaid: bool,
) -> dict[str, Any]:
    return {
        "site_title": site.config.site_title,
        "root": root_prefix(from_out),
        "nav": _build_nav_view(site.nav, from_out, current_rel),
        "has_mermaid": has_mermaid,
        "theme": site.config.theme,
        "theme_css": build_theme_style_css(site.config.theme),
        "theme_init_js": Markup(_load_theme_init_js()),
        "has_custom_css": _has_custom_css(site),
        "search_enabled": site.config.search.enabled,
    }


def render_page(
    site: Site,
    page: Page,
    body_html: str,
    *,
    strict: bool = False,
) -> str:
    """Render a documentation page into a full standalone HTML document."""
    env = get_jinja_env(strict=strict)
    template = env.get_template("page.html")

    flat = flatten(site.nav)
    prev_ctx: dict[str, str] | None = None
    next_ctx: dict[str, str] | None = None
    for idx, item in enumerate(flat):
        if item.rel == page.rel:
            if idx > 0:
                prev_page = flat[idx - 1]
                prev_ctx = {
                    "title": prev_page.title,
                    "href": rel_url(page.out_rel, prev_page.out_rel),
                }
            if idx + 1 < len(flat):
                next_page = flat[idx + 1]
                next_ctx = {
                    "title": next_page.title,
                    "href": rel_url(page.out_rel, next_page.out_rel),
                }
            break

    raw_crumbs = compute_breadcrumbs(site.nav, page)
    crumb_items = [
        (label, rel_url(page.out_rel, crumb_page.out_rel) if crumb_page is not None else None)
        for label, crumb_page in raw_crumbs
    ]
    toc = [h for h in page.headings if h.level in (2, 3)]
    has_mermaid = bool(site.config.mermaid and page.meta.get("_has_mermaid", False))

    ctx = _base_context(
        site,
        from_out=page.out_rel,
        current_rel=page.rel,
        has_mermaid=has_mermaid,
    )
    ctx.update(
        {
            "page": page,
            "body_html": Markup(body_html),
            "breadcrumbs": crumb_items,
            "prev": prev_ctx,
            "next": next_ctx,
            "toc": toc,
            "is_landing": False,
        }
    )
    return str(template.render(**ctx))


def render_landing(site: Site, *, strict: bool = False) -> str:
    """Render the generated landing page when no root index page exists."""
    env = get_jinja_env(strict=strict)
    template = env.get_template("landing.html")
    root_out = PurePosixPath("index.html")

    cards: list[LandingCard] = []
    for node in site.nav:
        href = rel_url(root_out, node.page.out_rel) if node.page is not None else None
        child_links = [
            (child.label, rel_url(root_out, child.page.out_rel))
            for child in node.children
            if child.page is not None
        ]
        cards.append(LandingCard(label=node.label, href=href, children=child_links))

    ctx = _base_context(
        site,
        from_out=root_out,
        current_rel=None,
        has_mermaid=False,
    )
    ctx.update(
        {
            "page": {"title": site.config.site_title, "headings": []},
            "cards": cards,
            "breadcrumbs": [],
            "prev": None,
            "next": None,
            "toc": [],
            "is_landing": True,
        }
    )
    return str(template.render(**ctx))
