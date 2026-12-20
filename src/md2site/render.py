"""Jinja2 HTML rendering, windowed navigation, and theme CSS generation for md2site."""

from __future__ import annotations

import functools
import html
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote, urlsplit

from jinja2 import Environment, PackageLoader, StrictUndefined, Undefined
from jinja2.utils import htmlsafe_json_dumps
from markupsafe import Markup

from md2site import __version__
from md2site.config import ThemeConfig
from md2site.extensions import (
    ExtraAssetEntry,
    ResolvedExtensions,
    build_template_env,
    resolve_extensions,
)
from md2site.links import scan_uri_scheme
from md2site.model import NavNode, Page, Site
from md2site.nav import breadcrumbs as compute_breadcrumbs
from md2site.nav import (
    build_nav_breadcrumbs_map,
    build_nav_labels_map,
    build_nav_out_trails_map,
    flatten,
)
from md2site.paths import quote_posix_path, rel_url, root_prefix
from md2site.sanitize import build_csp_content, csp_sha256_token
from md2site.site_files import (
    FaviconSpec,
    extract_meta_description,
    extract_page_updated,
    page_lang_and_dir,
    resolve_favicon,
    resolve_page_social_asset,
    resolve_social_image_url,
)
from md2site.slug import _base_slug
from md2site.tags import (
    TagIndex,
    TagInfo,
    build_tag_index,
    page_tag_links,
    render_tag_detail_body,
    render_tags_index_body,
)

_STATIC_DIR = Path(__file__).resolve().parent / "static"
_UNSAFE_STYLE_RE = re.compile(r"</style", re.IGNORECASE)
_UNSAFE_SCRIPT_RE = re.compile(r"</script", re.IGNORECASE)
_ROOT_PLACEHOLDER = "\x00ROOT\x00"


@dataclass(frozen=True)
class NavViewNode:
    """Page-relative navigation view model for Jinja rendering."""

    label: str
    href: str | None
    is_dir: bool
    is_current: bool
    is_open: bool
    children: list[NavViewNode]
    is_separator: bool = False
    is_header: bool = False
    is_external: bool = False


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


def _theme_init_script_hash(default_mode: str, theme_init_js: Markup | str) -> str:
    script_body = (
        f"window.__MD2SITE_DEFAULT_THEME__={htmlsafe_json_dumps(default_mode)};{theme_init_js}"
    )
    return csp_sha256_token(script_body)


def _math_macros_script_hash(macros: dict[str, str]) -> str:
    script_body = f"window.__MD2SITE_MATH_MACROS__={htmlsafe_json_dumps(macros)};"
    return csp_sha256_token(script_body)


def _remote_asset_origins(entries: tuple[ExtraAssetEntry, ...]) -> tuple[str, ...]:
    origins: set[str] = set()
    for entry in entries:
        if entry.remote_url:
            parts = urlsplit(entry.remote_url)
            if parts.scheme and parts.netloc:
                origins.add(f"{parts.scheme.lower()}://{parts.netloc}")
    return tuple(sorted(origins))


def _page_csp_content(
    *,
    theme_script_hash: str,
    theme_style_hash: str,
    math_macros_hash: str,
    has_mermaid: bool,
    has_math: bool,
    has_macros: bool,
    extra_css_origins: tuple[str, ...],
    extra_js_origins: tuple[str, ...],
) -> str:
    script_hashes = [theme_script_hash]
    if has_math and has_macros and math_macros_hash:
        script_hashes.append(math_macros_hash)
    return build_csp_content(
        script_hashes=tuple(script_hashes),
        style_hashes=(theme_style_hash,),
        style_unsafe_inline=has_mermaid,
        extra_script_origins=extra_js_origins,
        extra_style_origins=extra_css_origins,
    )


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


def is_windowed_nav(site: Site) -> bool:
    """Return True if windowed lazy sidebar navigation is active for ``site``."""
    mode = site.config.nav_mode
    if mode == "windowed":
        return True
    if mode == "full":
        return False
    return len(site.pages) > site.config.nav_window_threshold


def _infer_dir_rel(node: NavNode) -> PurePosixPath | None:
    if node.dir_rel is not None:
        return node.dir_rel
    if node.page is not None:
        return node.page.out_rel.parent
    for child in node.children:
        if child.page is not None:
            return child.page.out_rel.parent
        nested = _infer_dir_rel(child)
        if nested is not None and nested != PurePosixPath("."):
            return nested.parent
    return None


@dataclass
class RenderSession:
    """Per-build precomputed render helpers shared across all pages."""

    site: Site
    flat_nav: list[Page]
    flat_index: dict[PurePosixPath, int]
    trails_map: dict[PurePosixPath, list[tuple[str, Page | None]]]
    theme_css: Markup
    theme_init_js: Markup
    has_custom_css: bool
    quoted_out_rels: dict[PurePosixPath, str]
    nav_hrefs_by_dir: dict[PurePosixPath, dict[PurePosixPath, str]]
    nav_windowed: bool = False
    search_sharded: bool = False
    page_template: Any = None
    nav_ids: dict[int, str] = field(default_factory=dict)
    dir_quoted_hrefs: dict[int, str] = field(default_factory=dict)
    closed_li_tpls: dict[int, str] = field(default_factory=dict)
    ancestor_chains: dict[PurePosixPath, tuple[int, ...]] = field(default_factory=dict)
    dir_to_chain: dict[PurePosixPath, tuple[int, ...]] = field(default_factory=dict)
    dir_trails: dict[PurePosixPath, list[tuple[str, str | None]]] = field(default_factory=dict)
    synthetic_dirs: list[tuple[PurePosixPath, NavNode]] = field(default_factory=list)
    large_index_children: dict[PurePosixPath, list[NavNode]] = field(default_factory=dict)
    favicon_spec: FaviconSpec | None = None
    site_social_dest: PurePosixPath | None = None
    tag_index: TagIndex | None = None
    pages_by_rel: dict[PurePosixPath, Page] = field(default_factory=dict)
    repo_root_resolved: Path | None = None
    default_lang: str = "en"
    default_dir: str | None = None
    has_edit_config: bool = False
    base_ctx_template: dict[str, Any] = field(default_factory=dict)
    nav_labels: dict[PurePosixPath, str] = field(default_factory=dict)
    out_trails_map: dict[PurePosixPath, list[tuple[str, PurePosixPath | None]]] = field(
        default_factory=dict
    )
    extensions: ResolvedExtensions | None = None
    jinja_env: Environment | None = None
    theme_script_hash: str = ""
    theme_style_hash: str = ""
    math_macros_script_hash: str = ""
    extra_css_origins: tuple[str, ...] = ()
    extra_js_origins: tuple[str, ...] = ()

    @classmethod
    def create(
        cls,
        site: Site,
        *,
        strict: bool = False,
        search_sharded: bool = False,
        tag_index: TagIndex | None = None,
        extensions: ResolvedExtensions | None = None,
    ) -> RenderSession:
        flat_nav = flatten(site.nav)
        flat_index = {p.rel: i for i, p in enumerate(flat_nav)}
        trails_map = build_nav_breadcrumbs_map(site.nav)
        nav_labels = build_nav_labels_map(site.nav)
        quoted_out_rels = {p.out_rel: quote_posix_path(p.out_rel) for p in site.pages}
        pages_by_rel = {p.rel: p for p in site.pages}
        repo_root_resolved = site.config.repo_root.resolve()
        resolved_tags = (
            tag_index
            if tag_index is not None
            else build_tag_index(site.pages, site.config, site.diagnostics)
        )
        windowed = is_windowed_nav(site)
        resolved_ext = extensions if extensions is not None else resolve_extensions(site.config)
        env = build_template_env(site.config, strict=strict)
        fav_spec, _ = resolve_favicon(site.config)
        site_social = (
            resolve_page_social_asset(site.config.social_image, None, site.config.docs_dir)
            if site.config.social_image
            else None
        )
        default_lang, default_dir = page_lang_and_dir(None, site.config.lang)
        theme_css = build_theme_style_css(site.config.theme)
        theme_init_js = Markup(_load_theme_init_js())
        theme_script_hash = _theme_init_script_hash(site.config.theme.default_mode, theme_init_js)
        theme_style_hash = csp_sha256_token(str(theme_css))
        math_macros_script_hash = (
            _math_macros_script_hash(dict(site.config.math.macros))
            if site.config.math.macros
            else ""
        )
        extra_css_origins = _remote_asset_origins(resolved_ext.extra_css)
        extra_js_origins = _remote_asset_origins(resolved_ext.extra_js)
        has_custom_css = _has_custom_css(site)
        raw_edit = site.config.edit_url.strip()
        has_edit_config = bool(
            (raw_edit and raw_edit.lower() != "false") or site.config.remote_repo_url.strip()
        )
        base_ctx_template: dict[str, Any] = {
            "site_title": site.config.site_title,
            "generator_version": __version__,
            "nav_windowed": windowed,
            "theme": site.config.theme,
            "theme_css": theme_css,
            "theme_init_js": theme_init_js,
            "has_custom_css": has_custom_css,
            "head_html": resolved_ext.head_html,
            "body_end_html": resolved_ext.body_end_html,
            "csp_content": None,
            "search_enabled": site.config.search.enabled,
            "search_sharded": search_sharded,
            "search_fuzzy": site.config.search.fuzzy,
            "search_stemming": site.config.search.stemming,
            "lightbox_enabled": site.config.lightbox,
            "edit_href": None,
            "last_updated": None,
            "tag_chips": [],
            "backlinks": None,
        }

        session = cls(
            site=site,
            flat_nav=flat_nav,
            flat_index=flat_index,
            trails_map=trails_map,
            theme_css=theme_css,
            theme_init_js=theme_init_js,
            has_custom_css=has_custom_css,
            quoted_out_rels=quoted_out_rels,
            nav_hrefs_by_dir={},
            nav_windowed=windowed,
            search_sharded=search_sharded,
            page_template=env.get_template("page.html"),
            favicon_spec=fav_spec,
            site_social_dest=site_social[1] if site_social is not None else None,
            tag_index=resolved_tags,
            pages_by_rel=pages_by_rel,
            repo_root_resolved=repo_root_resolved,
            default_lang=default_lang,
            default_dir=default_dir,
            has_edit_config=has_edit_config,
            base_ctx_template=base_ctx_template,
            nav_labels=nav_labels,
            extensions=resolved_ext,
            jinja_env=env,
            theme_script_hash=theme_script_hash,
            theme_style_hash=theme_style_hash,
            math_macros_script_hash=math_macros_script_hash,
            extra_css_origins=extra_css_origins,
            extra_js_origins=extra_js_origins,
        )
        if windowed or site.nav_source_kind in ("config", "mkdocs", "summary", "sidebar"):
            session._init_section_and_windowed_tables(windowed=windowed)
        session.out_trails_map = build_nav_out_trails_map(site.nav)
        return session

    def _init_section_and_windowed_tables(self, *, windowed: bool) -> None:
        existing_out = {p.out_rel for p in self.site.pages}
        claimed_syn: set[PurePosixPath] = set()
        counter = 0
        limit = self.site.config.nav_sibling_limit
        has_root_index = PurePosixPath("index.html") in existing_out
        is_imported_or_explicit = self.site.nav_source_kind in (
            "config",
            "mkdocs",
            "summary",
            "sidebar",
        )

        def _alloc_section_out(node: NavNode) -> PurePosixPath | None:
            inferred_dir = _infer_dir_rel(node)
            if inferred_dir is not None and inferred_dir != PurePosixPath("."):
                cand = inferred_dir / "index.html"
                if cand not in existing_out and cand not in claimed_syn:
                    claimed_syn.add(cand)
                    return cand
            if not is_imported_or_explicit:
                return None
            base_slug = _base_slug(node.label) or f"section-{counter}"
            idx_num = 1
            while True:
                name = f"{base_slug}.html" if idx_num == 1 else f"{base_slug}-{idx_num}.html"
                cand = PurePosixPath("_sections") / name
                if cand not in existing_out and cand not in claimed_syn:
                    claimed_syn.add(cand)
                    return cand
                idx_num += 1

        def _walk(
            nodes: Sequence[NavNode],
            chain: tuple[int, ...],
            trail_so_far: list[tuple[str, str | None]],
        ) -> None:
            nonlocal counter
            for idx, node in enumerate(nodes):
                node_chain = (*chain, idx)
                nid = id(node)
                if node.page is not None:
                    self.ancestor_chains[node.page.rel] = node_chain

                if node.is_separator:
                    if windowed:
                        self.closed_li_tpls[nid] = (
                            '<li class="nav-item nav-sep" role="separator">'
                            '<hr class="nav-divider"></li>\n'
                        )
                    continue

                if node.is_header:
                    if windowed:
                        lbl = html.escape(node.label)
                        self.closed_li_tpls[nid] = (
                            '<li class="nav-item nav-header">'
                            f'<span class="nav-part-title">{lbl}</span></li>\n'
                        )
                    continue

                if node.is_dir:
                    nav_id = f"n{counter}"
                    counter += 1
                    self.nav_ids[nid] = nav_id

                    dir_quoted: str | None = None
                    if node.page is not None:
                        dir_out = node.page.out_rel
                        dir_quoted = self.quoted_out_rels[dir_out]
                        if windowed and len(node.children) > limit:
                            self.large_index_children[dir_out] = node.children
                    elif node.children:
                        syn_out = _alloc_section_out(node)
                        if syn_out is not None:
                            node.section_out_rel = syn_out
                            dir_quoted = quote_posix_path(syn_out)
                            self.quoted_out_rels[syn_out] = dir_quoted
                            self.synthetic_dirs.append((syn_out, node))
                            self.dir_to_chain[syn_out] = node_chain
                            self.dir_trails[syn_out] = [*trail_so_far, (node.label, dir_quoted)]
                    if dir_quoted is not None:
                        self.dir_quoted_hrefs[nid] = dir_quoted

                    if windowed:
                        label_esc = html.escape(node.label)
                        if dir_quoted is not None:
                            summary_inner = (
                                f'<a href="{_ROOT_PLACEHOLDER}{dir_quoted}" '
                                f'class="nav-link">{label_esc}</a>'
                            )
                        else:
                            summary_inner = f'<span class="nav-folder-label">{label_esc}</span>'
                        self.closed_li_tpls[nid] = (
                            '<li class="nav-item">\n'
                            f'  <details class="nav-group" data-nav-id="{nav_id}">\n'
                            f'    <summary class="nav-summary">{summary_inner}</summary>\n'
                            "  </details>\n"
                            "</li>\n"
                        )
                    next_trail = [*trail_so_far, (node.label, dir_quoted)]
                    if node.children:
                        _walk(node.children, node_chain, next_trail)
                elif windowed:
                    label_esc = html.escape(node.label)
                    if node.page is not None:
                        p_quoted = self.quoted_out_rels[node.page.out_rel]
                        inner = (
                            f'<a href="{_ROOT_PLACEHOLDER}{p_quoted}" '
                            f'class="nav-link">{label_esc}</a>'
                        )
                    elif node.external_href is not None:
                        ext = node.external_href
                        is_uri = scan_uri_scheme(ext) is not None or ext.startswith("//")
                        href_val = (
                            html.escape(ext, quote=True)
                            if is_uri
                            else f"{_ROOT_PLACEHOLDER}{quote_posix_path(PurePosixPath(ext))}"
                        )
                        rel_attr = ' rel="noopener"' if is_uri else ""
                        inner = f'<a href="{href_val}" class="nav-link"{rel_attr}>{label_esc}</a>'
                    else:
                        inner = f'<span class="nav-label">{label_esc}</span>'
                    self.closed_li_tpls[nid] = f'<li class="nav-item">\n  {inner}\n</li>\n'

        _walk(self.site.nav, (), [])
        self.site.synthetic_out_rels = set(claimed_syn)

        # If root index.md exists and top-level nav exceeds sibling limit, expose fallback list.
        if windowed and has_root_index and len(self.site.nav) > limit:
            self.large_index_children[PurePosixPath("index.html")] = list(self.site.nav)

    def render_windowed_nav(
        self,
        *,
        from_out: PurePosixPath,
        current_rel: PurePosixPath | None,
        root_override: str | None = None,
    ) -> Markup:
        root_str = root_override if root_override is not None else root_prefix(from_out)
        chain: tuple[int, ...] = ()
        if current_rel is not None:
            chain = self.ancestor_chains.get(current_rel, ())
        if not chain:
            chain = self.dir_to_chain.get(from_out, ())
        limit = self.site.config.nav_sibling_limit
        half = limit // 2
        root_index_href = f"{_ROOT_PLACEHOLDER}index.html"

        parts: list[str] = []

        def _render_level(
            nodes: Sequence[NavNode],
            depth: int,
            parent_nav_id: str,
            parent_index_href: str,
        ) -> None:
            n = len(nodes)
            target_idx = chain[depth] if depth < len(chain) else -1
            if n <= limit:
                start, end = 0, n
            else:
                pos = target_idx if 0 <= target_idx < n else 0
                start = max(0, pos - half)
                end = start + limit
                if end > n:
                    end = n
                    start = max(0, end - limit)

            parts.append('<ul class="nav-list">\n')
            if start > 0:
                parts.append(
                    '<li class="nav-item nav-more-item">\n'
                    f'  <a href="{parent_index_href}" class="nav-more-link" '
                    f'data-nav-more="{parent_nav_id}">\u2026 {start} more</a>\n'
                    "</li>\n"
                )

            for i in range(start, end):
                node = nodes[i]
                nid = id(node)
                if node.is_separator or node.is_header or i != target_idx:
                    parts.append(self.closed_li_tpls[nid])
                    continue

                if node.is_dir:
                    nav_id = self.nav_ids[nid]
                    dir_quoted = self.dir_quoted_hrefs.get(nid)
                    dir_href = (
                        f"{_ROOT_PLACEHOLDER}{dir_quoted}" if dir_quoted is not None else None
                    )
                    from_q = quote_posix_path(from_out)
                    is_cur = (
                        current_rel is not None
                        and node.page is not None
                        and node.page.rel == current_rel
                    ) or (dir_quoted is not None and dir_href == f"{_ROOT_PLACEHOLDER}{from_q}")
                    label_esc = html.escape(node.label)
                    if dir_href is not None:
                        cur_cls = " is-current" if is_cur else ""
                        cur_aria = ' aria-current="page"' if is_cur else ""
                        summary_inner = (
                            f'<a href="{dir_href}" class="nav-link{cur_cls}"'
                            f"{cur_aria}>{label_esc}</a>"
                        )
                    else:
                        summary_inner = f'<span class="nav-folder-label">{label_esc}</span>'

                    parts.append(
                        '<li class="nav-item">\n'
                        f'  <details class="nav-group" open data-nav-id="{nav_id}">\n'
                        f'    <summary class="nav-summary">{summary_inner}</summary>\n'
                    )
                    if node.children:
                        child_idx_href = dir_href if dir_href is not None else parent_index_href
                        _render_level(node.children, depth + 1, nav_id, child_idx_href)
                    parts.append("  </details>\n</li>\n")
                else:
                    label_esc = html.escape(node.label)
                    if node.page is not None:
                        p_quoted = self.quoted_out_rels[node.page.out_rel]
                        is_cur = current_rel is not None and node.page.rel == current_rel
                        cur_cls = " is-current" if is_cur else ""
                        cur_aria = ' aria-current="page"' if is_cur else ""
                        parts.append(
                            '<li class="nav-item">\n'
                            f'  <a href="{_ROOT_PLACEHOLDER}{p_quoted}" '
                            f'class="nav-link{cur_cls}"{cur_aria}>{label_esc}</a>\n'
                            "</li>\n"
                        )
                    else:
                        parts.append(self.closed_li_tpls[nid])

            if end < n:
                more_count = n - end
                parts.append(
                    '<li class="nav-item nav-more-item">\n'
                    f'  <a href="{parent_index_href}" class="nav-more-link" '
                    f'data-nav-more="{parent_nav_id}">\u2026 {more_count} more</a>\n'
                    "</li>\n"
                )
            parts.append("</ul>\n")

        _render_level(self.site.nav, 0, "__root__", root_index_href)
        return Markup("".join(parts).replace(_ROOT_PLACEHOLDER, root_str))

    def render_dir_children_fallback(
        self, from_out: PurePosixPath, children: Sequence[NavNode]
    ) -> str:
        """Render a static direct-children index list for no-JS reachability."""
        root_str = root_prefix(from_out)
        items: list[str] = [
            '<nav class="dir-index-list" aria-label="Section index">\n',
            "<h2>Pages in this section</h2>\n",
            "<ul>\n",
        ]
        for child in children:
            if child.is_separator:
                items.append('<li class="nav-sep" role="separator"><hr></li>\n')
                continue
            label_esc = html.escape(child.label)
            href: str | None = None
            if child.page is not None:
                q = self.quoted_out_rels.get(child.page.out_rel) or quote_posix_path(
                    child.page.out_rel
                )
                href = f"{root_str}{q}"
            elif child.external_href is not None:
                ext = child.external_href
                is_uri = scan_uri_scheme(ext) is not None or ext.startswith("//")
                href = ext if is_uri else f"{root_str}{quote_posix_path(PurePosixPath(ext))}"
            elif child.is_dir:
                if child.section_out_rel is not None:
                    href = f"{root_str}{quote_posix_path(child.section_out_rel)}"
                else:
                    q = self.dir_quoted_hrefs.get(id(child))
                    if q is not None:
                        href = f"{root_str}{q}"
            if href is not None:
                items.append(
                    f'<li><a href="{html.escape(href, quote=True)}">{label_esc}</a></li>\n'
                )
            else:
                items.append(f"<li><span>{label_esc}</span></li>\n")
        items.append("</ul>\n</nav>\n")
        return "".join(items)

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


def build_nav_data_js(session: RenderSession) -> str:
    """Serialize compact navigation tree for lazy client-side expansion in windowed mode."""

    def _encode(nodes: Sequence[NavNode]) -> list[Any]:
        encoded: list[Any] = []
        for node in nodes:
            if node.is_separator:
                encoded.append([None, "", None, "sep"])
            elif node.is_header:
                encoded.append([None, node.label, None, "hdr"])
            elif node.is_dir:
                nav_id = session.nav_ids.get(id(node), "")
                dir_href = session.dir_quoted_hrefs.get(id(node))
                encoded.append([nav_id, node.label, dir_href, _encode(node.children)])
            else:
                if node.page is not None:
                    leaf_href: str | None = session.quoted_out_rels.get(node.page.out_rel)
                elif node.external_href is not None:
                    leaf_href = node.external_href
                else:
                    leaf_href = None
                encoded.append([None, node.label, leaf_href])
        return encoded

    payload = _encode(session.site.nav)
    raw_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    safe_json = (
        raw_json.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    )
    return f"window.__MD2SITE_NAV__={safe_json};"


def _build_nav_view(
    nodes: list[NavNode],
    from_out: PurePosixPath,
    current_rel: PurePosixPath | None,
    href_map: dict[PurePosixPath, str] | None = None,
    root_override: str | None = None,
) -> list[NavViewNode]:
    view_nodes: list[NavViewNode] = []
    for node in nodes:
        if node.is_separator:
            view_nodes.append(
                NavViewNode(
                    label="",
                    href=None,
                    is_dir=False,
                    is_current=False,
                    is_open=False,
                    children=[],
                    is_separator=True,
                )
            )
            continue
        if node.is_header:
            view_nodes.append(
                NavViewNode(
                    label=node.label,
                    href=None,
                    is_dir=False,
                    is_current=False,
                    is_open=False,
                    children=[],
                    is_header=True,
                )
            )
            continue

        children = _build_nav_view(
            node.children, from_out, current_rel, href_map, root_override=root_override
        )
        is_current = (
            current_rel is not None and node.page is not None and node.page.rel == current_rel
        ) or (
            current_rel is None
            and node.section_out_rel is not None
            and node.section_out_rel == from_out
        )
        is_open = is_current or any(child.is_open for child in children)
        is_external = False
        if node.page is not None:
            if root_override is not None:
                href: str | None = f"{root_override}{quote_posix_path(node.page.out_rel)}"
            elif href_map is not None and node.page.out_rel in href_map:
                href = href_map[node.page.out_rel]
            else:
                href = rel_url(from_out, node.page.out_rel)
        elif node.external_href is not None:
            ext = node.external_href
            is_uri = scan_uri_scheme(ext) is not None or ext.startswith("//")
            if is_uri:
                href = ext
                is_external = True
            elif root_override is not None:
                href = f"{root_override}{quote_posix_path(PurePosixPath(ext))}"
            else:
                href = rel_url(from_out, PurePosixPath(ext))
        elif node.section_out_rel is not None:
            if root_override is not None:
                href = f"{root_override}{quote_posix_path(node.section_out_rel)}"
            else:
                href = rel_url(from_out, node.section_out_rel)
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
                is_external=is_external,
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
    has_math: bool = False,
    has_components_js: bool = False,
    has_widgets: bool = False,
    page_meta: dict[str, Any] | None = None,
    meta_description: str = "",
    og_title: str = "",
    og_type: str = "article",
    session: RenderSession | None = None,
    root_override: str | None = None,
    include_canonical: bool = True,
    meta_noindex_override: bool | None = None,
) -> dict[str, Any]:
    windowed = session.nav_windowed if session is not None else is_windowed_nav(site)
    if windowed and session is not None:
        nav_view: list[NavViewNode] = []
        nav_html: Markup | None = session.render_windowed_nav(
            from_out=from_out, current_rel=current_rel, root_override=root_override
        )
    else:
        href_map = (
            session.hrefs_for(from_out) if (session is not None and root_override is None) else None
        )
        nav_view = _build_nav_view(
            site.nav, from_out, current_rel, href_map, root_override=root_override
        )
        nav_html = None

    root_str = root_override if root_override is not None else root_prefix(from_out)
    if session is not None and (page_meta is None or "lang" not in page_meta):
        page_lang = session.default_lang
        page_dir = session.default_dir
    else:
        page_lang, page_dir = page_lang_and_dir(page_meta, site.config.lang)
    fav_spec = session.favicon_spec if session is not None else resolve_favicon(site.config)[0]
    favicon_href: str | None = None
    favicon_type: str | None = None
    if fav_spec is not None:
        if fav_spec.data_or_url:
            favicon_href = fav_spec.data_or_url
        elif fav_spec.asset_dest is not None:
            favicon_href = f"{root_str}{quote_posix_path(fav_spec.asset_dest)}"
            favicon_type = fav_spec.mime_type

    site_url = site.config.site_url
    page_abs_url: str | None = (
        f"{site_url}{quote_posix_path(from_out)}" if (site_url and include_canonical) else None
    )
    canonical_url: str | None = None
    if site_url and include_canonical:
        fm_canon = page_meta.get("canonical") if page_meta is not None else None
        if isinstance(fm_canon, str) and fm_canon.strip():
            raw_canon = fm_canon.strip()
            if raw_canon.lower().startswith(("http://", "https://")):
                canonical_url = raw_canon
            else:
                canonical_url = f"{site_url}{raw_canon.lstrip('/')}"
        else:
            canonical_url = page_abs_url

    og_image: str | None = None
    if site_url:
        fm_img = page_meta.get("image") if page_meta is not None else None
        if isinstance(fm_img, str) and fm_img.strip():
            resolved_dest = (
                page_meta.get("_resolved_social_image") if page_meta is not None else None
            )
            dest_posix = resolved_dest if isinstance(resolved_dest, PurePosixPath) else None
            og_image = resolve_social_image_url(fm_img, site.config, dest_posix)
        elif site.config.social_image:
            site_dest = session.site_social_dest if session is not None else None
            if site_dest is None and session is None:
                found = resolve_page_social_asset(
                    site.config.social_image, None, site.config.docs_dir
                )
                site_dest = found[1] if found is not None else None
            og_image = resolve_social_image_url(site.config.social_image, site.config, site_dest)

    meta_noindex = (
        meta_noindex_override
        if meta_noindex_override is not None
        else (bool(page_meta.get("noindex", False)) if page_meta is not None else False)
    )

    resolved_ext = (
        session.extensions
        if (session is not None and session.extensions is not None)
        else resolve_extensions(site.config)
    )

    def _ext_urls(entries: tuple[ExtraAssetEntry, ...]) -> tuple[str, ...]:
        urls: list[str] = []
        for entry in entries:
            if entry.remote_url is not None:
                urls.append(entry.remote_url)
            elif entry.dest_rel is not None:
                urls.append(f"{root_str}{quote_posix_path(entry.dest_rel)}")
        return tuple(urls)

    extra_css_hrefs = _ext_urls(resolved_ext.extra_css)
    extra_js_srcs = _ext_urls(resolved_ext.extra_js)

    if session is not None:
        ctx = dict(session.base_ctx_template)
        ctx["root"] = root_str
        ctx["page_lang"] = page_lang
        ctx["page_dir"] = page_dir
        ctx["meta_description"] = meta_description or None
        ctx["meta_noindex"] = meta_noindex
        ctx["canonical_url"] = canonical_url
        ctx["favicon_href"] = favicon_href
        ctx["favicon_type"] = favicon_type
        ctx["og_title"] = og_title or site.config.site_title
        ctx["og_type"] = og_type
        ctx["og_url"] = page_abs_url
        ctx["og_image"] = og_image
        ctx["nav"] = nav_view
        ctx["nav_html"] = nav_html
        ctx["has_mermaid"] = has_mermaid
        ctx["has_math"] = has_math
        ctx["has_components_js"] = has_components_js
        ctx["has_widgets"] = has_widgets
        ctx["math_macros"] = (
            dict(site.config.math.macros) if (has_math and site.config.math.macros) else None
        )
        ctx["extra_css_hrefs"] = extra_css_hrefs
        ctx["extra_js_srcs"] = extra_js_srcs
        if site.config.csp:
            ctx["csp_content"] = _page_csp_content(
                theme_script_hash=session.theme_script_hash,
                theme_style_hash=session.theme_style_hash,
                math_macros_hash=session.math_macros_script_hash,
                has_mermaid=has_mermaid,
                has_math=has_math,
                has_macros=bool(site.config.math.macros),
                extra_css_origins=session.extra_css_origins,
                extra_js_origins=session.extra_js_origins,
            )
        return ctx

    theme_css = build_theme_style_css(site.config.theme)
    theme_init_js = Markup(_load_theme_init_js())
    math_macros_dict = (
        dict(site.config.math.macros) if (has_math and site.config.math.macros) else None
    )
    csp_content: str | None = None
    if site.config.csp:
        csp_content = _page_csp_content(
            theme_script_hash=_theme_init_script_hash(
                site.config.theme.default_mode, theme_init_js
            ),
            theme_style_hash=csp_sha256_token(str(theme_css)),
            math_macros_hash=(
                _math_macros_script_hash(math_macros_dict) if math_macros_dict else ""
            ),
            has_mermaid=has_mermaid,
            has_math=has_math,
            has_macros=bool(math_macros_dict),
            extra_css_origins=_remote_asset_origins(resolved_ext.extra_css),
            extra_js_origins=_remote_asset_origins(resolved_ext.extra_js),
        )

    return {
        "site_title": site.config.site_title,
        "root": root_str,
        "page_lang": page_lang,
        "page_dir": page_dir,
        "generator_version": __version__,
        "meta_description": meta_description or None,
        "meta_noindex": meta_noindex,
        "canonical_url": canonical_url,
        "favicon_href": favicon_href,
        "favicon_type": favicon_type,
        "og_title": og_title or site.config.site_title,
        "og_type": og_type,
        "og_url": page_abs_url,
        "og_image": og_image,
        "nav": nav_view,
        "nav_html": nav_html,
        "nav_windowed": windowed,
        "has_mermaid": has_mermaid,
        "has_math": has_math,
        "has_components_js": has_components_js,
        "has_widgets": has_widgets,
        "math_macros": math_macros_dict,
        "theme": site.config.theme,
        "theme_css": theme_css,
        "theme_init_js": theme_init_js,
        "has_custom_css": _has_custom_css(site),
        "extra_css_hrefs": extra_css_hrefs,
        "extra_js_srcs": extra_js_srcs,
        "head_html": resolved_ext.head_html,
        "body_end_html": resolved_ext.body_end_html,
        "csp_content": csp_content,
        "search_enabled": site.config.search.enabled,
        "search_sharded": False,
        "search_fuzzy": site.config.search.fuzzy,
        "search_stemming": site.config.search.stemming,
        "lightbox_enabled": site.config.lightbox,
        "edit_href": None,
        "last_updated": None,
        "tag_chips": [],
        "backlinks": None,
    }


_BACKLINKS_INLINE_LIMIT = 20
_BACKLINKS_DETAILS_LIMIT = 100


def _resolve_edit_href(
    site: Site,
    page: Page,
    *,
    repo_root_resolved: Path | None = None,
) -> str | None:
    if page.meta.get("edit") is False:
        return None
    raw_edit = site.config.edit_url.strip()
    if raw_edit:
        if raw_edit.lower() == "false":
            return None
        tmpl = raw_edit
    elif site.config.remote_repo_url.strip():
        base = site.config.remote_repo_url.strip().rstrip("/")
        branch = site.config.remote_branch.strip() or "main"
        tmpl = f"{base}/edit/{branch}/{{path}}"
    else:
        return None

    low = tmpl.lower()
    if not low.startswith(("http://", "https://")):
        return None

    root_res = (
        repo_root_resolved if repo_root_resolved is not None else site.config.repo_root.resolve()
    )
    rel_posix: str
    try:
        rel_posix = page.src.relative_to(root_res).as_posix()
    except ValueError:
        try:
            rel_posix = page.src.resolve().relative_to(root_res).as_posix()
        except ValueError:
            rel_posix = page.rel.as_posix()

    quoted_rel = quote(rel_posix, safe="/")
    if "{path}" in tmpl:
        return tmpl.replace("{path}", quoted_rel)
    return f"{tmpl.rstrip('/')}/{quoted_rel}"


def _build_backlinks_context(
    site: Site,
    page: Page,
    *,
    by_rel: dict[PurePosixPath, Page] | None = None,
) -> dict[str, Any] | None:
    if not site.config.backlinks or site.graph is None:
        return None
    inbound_rels = site.graph.inbound_for(page.rel)
    if not inbound_rels:
        return None

    lookup = by_rel if by_rel is not None else (site.by_rel or {p.rel: p for p in site.pages})
    resolved_pages = [
        lookup[r]
        for r in inbound_rels
        if r in lookup
        and not lookup[r].draft
        and (
            site.config.gallery.backlinks_from_galleries
            or page.rel not in lookup[r].meta.get("_gallery_only_targets", ())
        )
    ]
    if not resolved_pages:
        return None

    total = len(resolved_pages)
    embed_edges = site.graph.embed_edges
    inline_items = [
        {
            "title": src_p.title or src_p.rel.as_posix(),
            "href": rel_url(page.out_rel, src_p.out_rel),
            "is_embed": (src_p.rel, page.rel) in embed_edges,
        }
        for src_p in resolved_pages[:_BACKLINKS_INLINE_LIMIT]
    ]
    rest = resolved_pages[
        _BACKLINKS_INLINE_LIMIT : _BACKLINKS_INLINE_LIMIT + _BACKLINKS_DETAILS_LIMIT
    ]
    more_items = [
        {
            "title": src_p.title or src_p.rel.as_posix(),
            "href": rel_url(page.out_rel, src_p.out_rel),
            "is_embed": (src_p.rel, page.rel) in embed_edges,
        }
        for src_p in rest
    ]
    truncated = max(0, total - (_BACKLINKS_INLINE_LIMIT + _BACKLINKS_DETAILS_LIMIT))
    return {
        "total": total,
        "inline": inline_items,
        "more": more_items,
        "more_count": max(0, total - _BACKLINKS_INLINE_LIMIT),
        "truncated": truncated,
    }


def _inject_page_header_html(body_html: str, header_html: str) -> str:
    h1_close = body_html.find("</h1>")
    if h1_close == -1:
        return header_html + "\n" + body_html
    insert_at = h1_close + 5
    rest = body_html[insert_at:]
    ws_len = len(rest) - len(rest.lstrip())
    if rest[ws_len:].startswith('<aside class="tldr"'):
        aside_close = rest.find("</aside>", ws_len)
        if aside_close != -1:
            insert_at += aside_close + 8
    return body_html[:insert_at] + "\n" + header_html + body_html[insert_at:]


def render_page(
    site: Site,
    page: Page,
    body_html: str,
    *,
    strict: bool = False,
    session: RenderSession | None = None,
) -> str:
    """Render a documentation page into a full standalone HTML document."""
    if page.kind == "artifact":
        env_obj = (
            session.jinja_env
            if (session is not None and session.jinja_env is not None and not strict)
            else build_template_env(site.config, strict=strict)
        )
        template = env_obj.get_template("artifact.html")
    elif session is not None and session.page_template is not None and not strict:
        template = session.page_template
    else:
        template = (
            session.jinja_env
            if (session is not None and session.jinja_env is not None and not strict)
            else build_template_env(site.config, strict=strict)
        ).get_template("page.html")

    flat = session.flat_nav if session is not None else flatten(site.nav)
    prev_ctx: dict[str, str] | None = None
    next_ctx: dict[str, str] | None = None
    idx = (
        session.flat_index.get(page.rel)
        if session is not None
        else next((i for i, item in enumerate(flat) if item.rel == page.rel), None)
    )
    if idx is not None:
        nav_labels = session.nav_labels if session is not None else build_nav_labels_map(site.nav)
        if idx > 0:
            prev_page = flat[idx - 1]
            prev_ctx = {
                "title": nav_labels.get(prev_page.rel, prev_page.title),
                "href": rel_url(page.out_rel, prev_page.out_rel),
            }
        if idx + 1 < len(flat):
            next_page = flat[idx + 1]
            next_ctx = {
                "title": nav_labels.get(next_page.rel, next_page.title),
                "href": rel_url(page.out_rel, next_page.out_rel),
            }

    if session is not None and page.rel in session.out_trails_map:
        crumb_items = [
            (label, rel_url(page.out_rel, c_out) if c_out is not None else None)
            for label, c_out in session.out_trails_map[page.rel]
        ]
    else:
        trails_map = session.trails_map if session is not None else None
        raw_crumbs = compute_breadcrumbs(site.nav, page, trails_map=trails_map)
        crumb_items = [
            (label, rel_url(page.out_rel, crumb_page.out_rel) if crumb_page is not None else None)
            for label, crumb_page in raw_crumbs
        ]
    toc = [h for h in page.headings if h.level in (2, 3)]
    has_mermaid = bool(site.config.mermaid and page.meta.get("_has_mermaid", False))
    has_math = bool(site.config.math.enabled and page.meta.get("_has_math", False))
    has_components_js = "components-js" in page.needs or "components-js" in (
        page.meta.get("_needs") or ()
    )
    has_widgets = "widgets-js" in page.needs or "widgets-js" in (page.meta.get("_needs") or ())

    rendered_body = body_html
    if session is not None and session.nav_windowed:
        extra_children = session.large_index_children.get(page.out_rel)
        if extra_children:
            rendered_body = body_html + session.render_dir_children_fallback(
                page.out_rel, extra_children
            )
    page_header_html = page.meta.get("_page_header_html")
    if isinstance(page_header_html, str) and page_header_html:
        rendered_body = _inject_page_header_html(rendered_body, page_header_html)

    meta_desc = extract_meta_description(page, site.config.description)
    is_root_index = page.out_rel == PurePosixPath("index.html")
    ctx = _base_context(
        site,
        from_out=page.out_rel,
        current_rel=page.rel,
        has_mermaid=has_mermaid,
        has_math=has_math,
        has_components_js=has_components_js,
        has_widgets=has_widgets,
        page_meta=page.meta,
        meta_description=meta_desc,
        og_title=page.title or site.config.site_title,
        og_type="website" if is_root_index else "article",
        session=session,
    )
    edit_href = (
        _resolve_edit_href(
            site,
            page,
            repo_root_resolved=session.repo_root_resolved if session is not None else None,
        )
        if (session is None or session.has_edit_config)
        else None
    )
    meta = page.meta
    upd = (
        extract_page_updated(meta)
        if ("updated" in meta or "date" in meta or "_git_updated" in meta)
        else None
    )
    last_updated = {"iso": upd[0], "display": upd[1]} if upd is not None else None
    if site.config.tags and page.tags:
        tag_index = (
            session.tag_index
            if session is not None and session.tag_index is not None
            else build_tag_index(site.pages, site.config, site.diagnostics)
        )
        tag_chips = page_tag_links(page, tag_index)
    else:
        tag_chips = []
    backlinks = _build_backlinks_context(
        site,
        page,
        by_rel=session.pages_by_rel if session is not None else None,
    )

    ctx.update(
        {
            "page": page,
            "body_html": Markup(rendered_body),
            "breadcrumbs": crumb_items,
            "prev": prev_ctx,
            "next": next_ctx,
            "toc": toc,
            "is_landing": False,
            "edit_href": edit_href,
            "last_updated": last_updated,
            "tag_chips": tag_chips,
            "backlinks": backlinks,
        }
    )
    if page.kind == "artifact":
        from md2site.artifacts import artifact_raw_out_rel, build_artifact_iframe_attrs

        raw_out = page.meta.get("_artifact_raw_out_rel") or artifact_raw_out_rel(page.out_rel)
        raw_href = rel_url(page.out_rel, raw_out)
        sandbox_attr, style_attr = build_artifact_iframe_attrs(
            raw_href=raw_href,
            title=page.title,
            config=site.config,
            page_trust=bool(page.meta.get("_artifact_trust")),
        )
        ctx["artifact_raw_href"] = raw_href
        ctx["artifact_sandbox"] = sandbox_attr
        ctx["artifact_style"] = style_attr
        ctx["artifact_date"] = str(page.meta.get("date") or "")

    return str(template.render(**ctx))


def render_synthetic_dir_index(
    site: Site,
    out_rel: PurePosixPath,
    dir_node: NavNode,
    *,
    strict: bool = False,
    session: RenderSession,
) -> str:
    """Render a synthesized ``index.html`` for a directory lacking an index page."""
    template = (
        session.page_template
        if session.page_template is not None and not strict
        else (
            session.jinja_env
            if (session is not None and session.jinja_env is not None and not strict)
            else build_template_env(site.config, strict=strict)
        ).get_template("page.html")
    )
    root_str = root_prefix(out_rel)
    raw_trail = session.dir_trails.get(out_rel, [(dir_node.label, None)])
    crumb_items = [(label, f"{root_str}{q}" if q is not None else None) for label, q in raw_trail]
    body_html = f"<h1>{html.escape(dir_node.label)}</h1>\n" + session.render_dir_children_fallback(
        out_rel, dir_node.children
    )
    ctx = _base_context(
        site,
        from_out=out_rel,
        current_rel=None,
        has_mermaid=False,
        has_math=False,
        page_meta=None,
        meta_description=site.config.description,
        og_title=dir_node.label,
        og_type="website",
        session=session,
    )
    ctx.update(
        {
            "page": {"title": dir_node.label, "headings": [], "synthetic": True},
            "body_html": Markup(body_html),
            "breadcrumbs": crumb_items,
            "prev": None,
            "next": None,
            "toc": [],
            "is_landing": False,
        }
    )
    return str(template.render(**ctx))


def render_landing(
    site: Site,
    *,
    strict: bool = False,
    session: RenderSession | None = None,
) -> str:
    """Render the generated landing page when no root index page exists."""
    env = (
        session.jinja_env
        if (session is not None and session.jinja_env is not None and not strict)
        else build_template_env(site.config, strict=strict)
    )
    template = env.get_template("landing.html")
    root_out = PurePosixPath("index.html")
    root_str = root_prefix(root_out)

    cards: list[LandingCard] = []
    for node in site.nav:
        if node.page is not None:
            href: str | None = rel_url(root_out, node.page.out_rel)
        elif session is not None and id(node) in session.dir_quoted_hrefs:
            href = f"{root_str}{session.dir_quoted_hrefs[id(node)]}"
        else:
            href = None
        child_links: list[tuple[str, str]] = []
        for child in node.children:
            if child.page is not None:
                child_links.append((child.label, rel_url(root_out, child.page.out_rel)))
            elif session is not None and id(child) in session.dir_quoted_hrefs:
                syn_href = f"{root_str}{session.dir_quoted_hrefs[id(child)]}"
                child_links.append((child.label, syn_href))
        cards.append(LandingCard(label=node.label, href=href, children=child_links))

    ctx = _base_context(
        site,
        from_out=root_out,
        current_rel=None,
        has_mermaid=False,
        has_math=False,
        page_meta=None,
        meta_description=site.config.description,
        og_title=site.config.site_title,
        og_type="website",
        session=session,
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


def render_404(
    site: Site,
    *,
    strict: bool = False,
    session: RenderSession | None = None,
) -> str:
    """Render ``404.html``: full-chrome with ``site_url`` asset prefix, or standalone offline."""
    env = (
        session.jinja_env
        if (session is not None and session.jinja_env is not None and not strict)
        else build_template_env(site.config, strict=strict)
    )
    site_url = site.config.site_url
    if not site_url:
        template = env.get_template("404_offline.html")
        page_lang, page_dir = page_lang_and_dir(None, site.config.lang)
        rendered_offline = str(
            template.render(
                site_title=site.config.site_title,
                page_lang=page_lang,
                page_dir=page_dir,
                generator_version=__version__,
                theme=site.config.theme,
                search_enabled=site.config.search.enabled,
                csp_content=None,
            )
        )
        if not site.config.csp:
            return rendered_offline
        st_open = rendered_offline.find("<style>")
        st_close = rendered_offline.find("</style>", st_open + 7) if st_open >= 0 else -1
        style_hashes = (
            (csp_sha256_token(rendered_offline[st_open + 7 : st_close]),)
            if (st_open >= 0 and st_close > st_open)
            else ()
        )
        offline_csp = build_csp_content(
            script_hashes=(),
            style_hashes=style_hashes,
            allow_self_scripts=False,
            allow_self_styles=False,
            allow_media_self=False,
        )
        return str(
            template.render(
                site_title=site.config.site_title,
                page_lang=page_lang,
                page_dir=page_dir,
                generator_version=__version__,
                theme=site.config.theme,
                search_enabled=site.config.search.enabled,
                csp_content=offline_csp,
            )
        )

    template = env.get_template("404.html")
    out_rel = PurePosixPath("404.html")
    ctx = _base_context(
        site,
        from_out=out_rel,
        current_rel=None,
        has_mermaid=False,
        has_math=False,
        page_meta=None,
        meta_description=f"Page not found on {site.config.site_title}.",
        og_title=f"Page not found — {site.config.site_title}",
        og_type="website",
        session=session,
        root_override=site_url,
        include_canonical=False,
        meta_noindex_override=True,
    )
    ctx.update(
        {
            "page": {"title": "Page not found", "headings": []},
            "breadcrumbs": [],
            "prev": None,
            "next": None,
            "toc": [],
            "is_landing": False,
        }
    )
    return str(template.render(**ctx))


def render_tags_index_page(
    site: Site,
    tag_index: TagIndex,
    *,
    strict: bool = False,
    session: RenderSession | None = None,
) -> str:
    """Render the synthetic ``tags/index.html`` listing all tags on ``site``."""
    out_rel = tag_index.index_out_rel or PurePosixPath("tags/index.html")
    template = (
        session.page_template
        if session is not None and session.page_template is not None and not strict
        else (
            session.jinja_env
            if (session is not None and session.jinja_env is not None and not strict)
            else build_template_env(site.config, strict=strict)
        ).get_template("page.html")
    )
    body_html = render_tags_index_body(tag_index, out_rel)
    crumb_items = [
        ("Home", rel_url(out_rel, PurePosixPath("index.html"))),
        ("Tags", None),
    ]
    ctx = _base_context(
        site,
        from_out=out_rel,
        current_rel=None,
        has_mermaid=False,
        has_math=False,
        page_meta=None,
        meta_description=f"All tags on {site.config.site_title}.",
        og_title="Tags",
        og_type="website",
        session=session,
    )
    ctx.update(
        {
            "page": {"title": "Tags", "headings": [], "synthetic": True},
            "body_html": Markup(body_html),
            "breadcrumbs": crumb_items,
            "prev": None,
            "next": None,
            "toc": [],
            "is_landing": False,
        }
    )
    return str(template.render(**ctx))


def render_tag_detail_page(
    site: Site,
    tag_info: TagInfo,
    tag_index: TagIndex,
    *,
    strict: bool = False,
    session: RenderSession | None = None,
) -> str:
    """Render a synthetic ``tags/<slug>.html`` page listing pages matching ``tag_info``."""
    out_rel = tag_info.out_rel
    template = (
        session.page_template
        if session is not None and session.page_template is not None and not strict
        else (
            session.jinja_env
            if (session is not None and session.jinja_env is not None and not strict)
            else build_template_env(site.config, strict=strict)
        ).get_template("page.html")
    )
    body_html = render_tag_detail_body(tag_info, out_rel, tag_index.index_out_rel)
    crumb_items: list[tuple[str, str | None]] = [
        ("Home", rel_url(out_rel, PurePosixPath("index.html"))),
    ]
    if tag_index.index_out_rel is not None:
        crumb_items.append(("Tags", rel_url(out_rel, tag_index.index_out_rel)))
    else:
        crumb_items.append(("Tags", None))
    crumb_items.append((tag_info.name, None))

    ctx = _base_context(
        site,
        from_out=out_rel,
        current_rel=None,
        has_mermaid=False,
        has_math=False,
        page_meta=None,
        meta_description=f"Pages tagged {tag_info.name}.",
        og_title=f"Tag: {tag_info.name}",
        og_type="website",
        session=session,
    )
    ctx.update(
        {
            "page": {"title": f"Tag: {tag_info.name}", "headings": [], "synthetic": True},
            "body_html": Markup(body_html),
            "breadcrumbs": crumb_items,
            "prev": None,
            "next": None,
            "toc": [],
            "is_landing": False,
        }
    )
    return str(template.render(**ctx))
