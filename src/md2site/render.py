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
from md2site.paths import quote_posix_path, rel_url, root_prefix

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


@dataclass
class RenderSession:
    """Per-build precomputed render helpers shared across all pages."""

    site: Site
    flat_nav: list[Page]
    flat_index: dict[PurePosixPath, int]
    theme_css: Markup
    theme_init_js: Markup
    has_custom_css: bool
    quoted_out_rels: dict[PurePosixPath, str]
    nav_hrefs_by_dir: dict[PurePosixPath, dict[PurePosixPath, str]]

    @classmethod
    def create(cls, site: Site) -> RenderSession:
        flat_nav = flatten(site.nav)
        flat_index = {p.rel: i for i, p in enumerate(flat_nav)}
        quoted_out_rels = {p.out_rel: quote_posix_path(p.out_rel) for p in site.pages}
        return cls(
            site=site,
            flat_nav=flat_nav,
            flat_index=flat_index,
            theme_css=build_theme_style_css(site.config.theme),
            theme_init_js=Markup(_load_theme_init_js()),
            has_custom_css=_has_custom_css(site),
            quoted_out_rels=quoted_out_rels,
            nav_hrefs_by_dir={},
        )

    def hrefs_for(self, from_out: PurePosixPath) -> dict[PurePosixPath, str]:
        from_dir = from_out.parent
        cached = self.nav_hrefs_by_dir.get(from_dir)
        if cached is not None:
            return cached
        mapping: dict[PurePosixPath, str] = {}
        if from_dir == PurePosixPath("."):
            for p in self.site.pages:
                out_rel = p.out_rel
                quoted = self.quoted_out_rels.get(out_rel)
                if quoted is not None and len(out_rel.parts) == 1:
                    mapping[out_rel] = f"./{quoted}"
                elif quoted is not None:
                    mapping[out_rel] = quoted
                else:
                    mapping[out_rel] = rel_url(from_out, out_rel)
        else:
            for p in self.site.pages:
                mapping[p.out_rel] = rel_url(from_out, p.out_rel)
        self.nav_hrefs_by_dir[from_dir] = mapping
        return mapping


def _build_nav_view(
    nodes: list[NavNode],
    from_out: PurePosixPath,
    current_rel: PurePosixPath | None,
    href_map: dict[PurePosixPath, str] | None = None,
) -> list[NavViewNode]:
    view_nodes: list[NavViewNode] = []
    for node in nodes:
        children = _build_nav_view(node.children, from_out, current_rel, href_map)
        is_current = (
            current_rel is not None and node.page is not None and node.page.rel == current_rel
        )
        is_open = is_current or any(child.is_open for child in children)
        if node.page is not None:
            href = (
                href_map[node.page.out_rel]
                if href_map is not None and node.page.out_rel in href_map
                else rel_url(from_out, node.page.out_rel)
            )
        else:
            href = None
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
    session: RenderSession | None = None,
) -> dict[str, Any]:
    href_map = session.hrefs_for(from_out) if session is not None else None
    return {
        "site_title": site.config.site_title,
        "root": root_prefix(from_out),
        "nav": _build_nav_view(site.nav, from_out, current_rel, href_map),
        "has_mermaid": has_mermaid,
        "theme": site.config.theme,
        "theme_css": session.theme_css
        if session is not None
        else build_theme_style_css(site.config.theme),
        "theme_init_js": (
            session.theme_init_js if session is not None else Markup(_load_theme_init_js())
        ),
        "has_custom_css": session.has_custom_css if session is not None else _has_custom_css(site),
        "search_enabled": site.config.search.enabled,
    }


def render_page(
    site: Site,
    page: Page,
    body_html: str,
    *,
    strict: bool = False,
    session: RenderSession | None = None,
) -> str:
    """Render a documentation page into a full standalone HTML document."""
    env = get_jinja_env(strict=strict)
    template = env.get_template("page.html")

    flat = session.flat_nav if session is not None else flatten(site.nav)
    prev_ctx: dict[str, str] | None = None
    next_ctx: dict[str, str] | None = None
    idx = (
        session.flat_index.get(page.rel)
        if session is not None
        else next((i for i, item in enumerate(flat) if item.rel == page.rel), None)
    )
    if idx is not None:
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
        session=session,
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
