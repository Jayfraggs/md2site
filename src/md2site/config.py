"""Configuration schema, loading, and validation for md2site."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit

SOURCE_LINK_MODES = frozenset({"relative", "editor", "remote", "auto"})
LINK_STYLES = frozenset({"auto", "strict"})
NAV_MODES = frozenset({"auto", "full", "windowed"})
NAV_FROM_MODES = frozenset({"auto", "none", "summary", "mkdocs", "sidebar"})
NAV_UNLISTED_MODES = frozenset({"append", "hide"})
THEME_MODES = frozenset({"system", "light", "dark"})
FRONTMATTER_PARSERS = frozenset({"builtin", "auto"})
REDIRECT_FORMATS = frozenset({"html", "netlify"})
INCLUDE_ROOTS = frozenset({"file", "docs", "repo"})
HTML_POLICIES = frozenset({"allow", "escape", "sanitize"})
DEFAULT_ATTR_ALLOWLIST: tuple[str, ...] = (
    "id",
    "class",
    "title",
    "lang",
    "dir",
    "width",
    "height",
    "loading",
    "decoding",
    "align",
    "target",
    "rel",
    "data-*",
    "aria-*",
)


def is_valid_lang_tag(tag: str) -> bool:
    """Validate a BCP-47-like language tag (e.g. ``en``, ``fr``, ``pt-BR``)."""
    stripped = tag.strip()
    if not stripped or len(stripped) > 35:
        return False
    parts = stripped.split("-")
    primary = parts[0]
    if not (2 <= len(primary) <= 3 and primary.isascii() and primary.isalpha()):
        return False
    return all(1 <= len(sub) <= 8 and sub.isascii() and sub.isalnum() for sub in parts[1:])


class ConfigError(ValueError):
    """Raised when configuration loading or validation fails."""


DEFAULT_MAX_HIGHLIGHT_BYTES = 262144
DEFAULT_MAX_FRONT_MATTER_BYTES = 262144
DEFAULT_SEARCH_SHARD_THRESHOLD_BYTES = 400000
DEFAULT_MATH_MAX_LENGTH = 4000
DEFAULT_LLMS_MAX_FULL_BYTES = 2_000_000


@dataclass(frozen=True)
class LlmsConfig:
    """Machine-readable ``llms.txt`` and ``llms-full.txt`` generation settings."""

    enabled: bool = True
    full: str = "auto"
    max_full_bytes: int = DEFAULT_LLMS_MAX_FULL_BYTES


@dataclass(frozen=True)
class MathConfig:
    """Client-side KaTeX MathML configuration."""

    enabled: bool = True
    max_length: int = DEFAULT_MATH_MAX_LENGTH
    macros: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class SearchConfig:
    """Search index configuration."""

    enabled: bool = True
    body_chars: int = 6000
    max_index_bytes: int = 0
    shard_threshold_bytes: int = DEFAULT_SEARCH_SHARD_THRESHOLD_BYTES
    fuzzy: bool = True
    stemming: bool = True


@dataclass(frozen=True)
class FrontMatterConfig:
    """Front matter parser configuration."""

    parser: str = "builtin"


@dataclass(frozen=True)
class RedirectsConfig:
    """Redirect stub and _redirects emission configuration."""

    enabled: bool = True
    formats: tuple[str, ...] = ("html",)


@dataclass(frozen=True)
class IncludesConfig:
    """Build-time Markdown/snippet include expansion settings."""

    enabled: bool = True
    max_depth: int = 8
    max_bytes: int = 1_000_000
    roots: tuple[str, ...] = ("file", "docs", "repo")


@dataclass(frozen=True)
class ExternalCheckConfig:
    """Settings for ``md2site check --external`` (opt-in external link checker)."""

    timeout: int = 10
    concurrency: int = 8
    retries: int = 1
    ttl_hours: int = 168
    ignore: tuple[str, ...] = ()
    per_host: int = 2


@dataclass(frozen=True)
class CacheConfig:
    """Warm incremental build cache settings."""

    enabled: bool = True
    dir: str = ".md2site-cache"


def parse_jobs_value(raw: Any, *, field_name: str = "jobs") -> int:
    """Parse ``jobs`` config or ``--jobs`` flag (positive int or ``'auto'``)."""
    if isinstance(raw, bool):
        raise ConfigError(f"Invalid type for '{field_name}': expected integer or 'auto'")
    if isinstance(raw, int):
        if raw < 1:
            raise ConfigError(f"Invalid value for '{field_name}': must be >= 1")
        return raw
    if isinstance(raw, str):
        cleaned = raw.strip().lower()
        if cleaned == "auto":
            return max(1, os.cpu_count() or 1)
        if cleaned.isdigit() and int(cleaned) >= 1:
            return int(cleaned)
        raise ConfigError(
            f"Invalid value for '{field_name}': expected positive integer or 'auto', got {raw!r}"
        )
    raise ConfigError(
        f"Invalid type for '{field_name}': expected integer or 'auto', got {type(raw).__name__}"
    )


@dataclass(frozen=True)
class IgnoreRuleConfig:
    """Diagnostic suppression rule under ``ignore`` in ``md2site.config.json``."""

    code: str
    file: str | None = None
    target: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class ThemePaletteConfig:
    """Color palette tokens for a single theme mode."""

    bg_primary: str
    bg_sidebar: str
    text_primary: str


@dataclass(frozen=True)
class ThemeConfig:
    """Theme and typography configuration."""

    default_mode: str = "system"
    accent_color: str = "#7c3aed"
    accent_color_dark: str = "#a78bfa"
    code_theme_light: str = "default"
    code_theme_dark: str = "github-dark"
    light: ThemePaletteConfig = field(
        default_factory=lambda: ThemePaletteConfig(
            bg_primary="#ffffff",
            bg_sidebar="#f8fafc",
            text_primary="#0f172a",
        )
    )
    dark: ThemePaletteConfig = field(
        default_factory=lambda: ThemePaletteConfig(
            bg_primary="#0b0f19",
            bg_sidebar="#111827",
            text_primary="#f1f5f9",
        )
    )
    font_sans: str = "system-ui, -apple-system, sans-serif"
    font_mono: str = "'JetBrains Mono', 'Fira Code', monospace"


@dataclass(frozen=True)
class NavConfigEntry:
    """Explicit navigation entry configured under ``nav`` in ``md2site.config.json``."""

    path: str | None = None
    label: str | None = None
    children: tuple[NavConfigEntry, ...] = ()
    is_dir_auto: bool = False
    has_children: bool = False


@dataclass(frozen=True)
class TablesConfig:
    """Configuration for sortable and filterable Markdown tables."""

    sortable_max_rows: int = 5000


CONTRAST_POLICIES = frozenset({"off", "info", "warn"})


@dataclass(frozen=True)
class DesignSystemConfig:
    """Configuration for design-system page, token export, and contrast linting."""

    contrast_policy: str = "info"
    export: bool = False
    pairs: tuple[tuple[str, str, float], ...] = ()


@dataclass(frozen=True)
class WidgetsConfig:
    """Configuration for experimental sandboxed ``widget`` fenced blocks."""

    enabled: str | bool = "auto"
    max_per_page: int = 20
    max_source_kb: int = 128
    state_max_kb: int = 32
    export_max_kb: int = 256
    height_min: int = 120
    height_max: int = 1200


@dataclass(frozen=True)
class CodeNotationConfig:
    """Configuration for per-line code annotation markers and numbered notes."""

    markers: bool = True
    notes: bool = True


@dataclass(frozen=True)
class ChartsConfig:
    """Configuration for build-time SVG charts."""

    max_points: int = 5000
    max_per_page: int = 200


@dataclass(frozen=True)
class InlineSvgConfig:
    """Configuration for inline SVG figure embedding."""

    enabled: bool = True
    max_kb: int = 256
    trust: bool = False


DEFAULT_ARTIFACT_SANDBOX: tuple[str, ...] = (
    "allow-scripts",
    "allow-popups",
    "allow-popups-to-escape-sandbox",
    "allow-forms",
    "allow-downloads",
    "allow-modals",
    "allow-top-navigation-by-user-activation",
)
KNOWN_ARTIFACT_SANDBOX_TOKENS: frozenset[str] = frozenset(
    {
        *DEFAULT_ARTIFACT_SANDBOX,
        "allow-same-origin",
        "allow-orientation-lock",
        "allow-pointer-lock",
        "allow-presentation",
        "allow-top-navigation",
    }
)


@dataclass(frozen=True)
class ArtifactsConfig:
    """Configuration for first-class HTML artifact pages."""

    enabled: str | bool = "auto"
    paths: tuple[str, ...] = ()
    mode: str = "embed"
    trust: bool = False
    sandbox: tuple[str, ...] = DEFAULT_ARTIFACT_SANDBOX
    inject: tuple[str, ...] = ()
    max_bytes: int = 5_000_000
    height: str = "80vh"


@dataclass(frozen=True)
class GalleryConfig:
    """Configuration for generated ``::: gallery`` containers."""

    default_group: str = "tag"
    backlinks_from_galleries: bool = False


@dataclass(frozen=True)
class Config:
    """Resolved md2site configuration."""

    site_title: str = "Project Documentation"
    site_url: str = ""
    lang: str = "en"
    favicon: str = ""
    description: str = ""
    social_image: str = ""
    nojekyll: bool = True
    docs_dir: Path = field(default_factory=lambda: Path("."))
    output_dir: Path = field(default_factory=lambda: Path("_site"))
    repo_root: Path = field(default_factory=lambda: Path("."))
    exclude: tuple[str, ...] = ()
    link_style: str = "auto"
    nav_mode: str = "auto"
    nav_from: str = "auto"
    nav_unlisted: str = "append"
    nav_window_threshold: int = 150
    nav_sibling_limit: int = 50
    source_link_mode: str = "relative"
    remote_repo_url: str = ""
    remote_branch: str = "main"
    editor_scheme: str = "vscode"
    autolink_code_paths: bool = False
    wikilinks: bool = True
    obsidian: bool = False
    allow_html: bool = True
    html_policy: str = "allow"
    mermaid: bool = True
    mermaid_interactive: bool = True
    linkify: bool = True
    inline_extras: bool = True
    emoji: bool = True
    toc_marker: bool = True
    toc_depth: tuple[int, ...] = (2, 3)
    math: MathConfig = field(default_factory=MathConfig)
    llms: LlmsConfig = field(default_factory=LlmsConfig)
    backlinks: bool = True
    edit_url: str = ""
    git_dates: bool = False
    tags: bool = True
    lightbox: bool = True
    max_highlight_bytes: int = DEFAULT_MAX_HIGHLIGHT_BYTES
    max_front_matter_bytes: int = DEFAULT_MAX_FRONT_MATTER_BYTES
    max_diagnostics_shown: int = 200
    frontmatter: FrontMatterConfig = field(default_factory=FrontMatterConfig)
    attr_lists: bool = True
    attr_allowlist: tuple[str, ...] = DEFAULT_ATTR_ALLOWLIST
    url_prefix: str = ""
    link_map: tuple[tuple[str, str], ...] = ()
    link_ignore: tuple[str, ...] = ()
    ignore: tuple[IgnoreRuleConfig, ...] = ()
    baseline: str = ""
    mdx: bool = True
    foreign_syntax_warnings: bool = True
    includes: IncludesConfig = field(default_factory=IncludesConfig)
    redirects: RedirectsConfig = field(default_factory=RedirectsConfig)
    cache: CacheConfig = field(default_factory=CacheConfig)
    external_check: ExternalCheckConfig = field(default_factory=ExternalCheckConfig)
    jobs: int = 1
    search: SearchConfig = field(default_factory=SearchConfig)
    theme: ThemeConfig = field(default_factory=ThemeConfig)
    nav: tuple[NavConfigEntry, ...] | None = None
    head_html: str = ""
    body_end_html: str = ""
    templates_dir: str = ""
    extra_css: tuple[str, ...] = ()
    extra_js: tuple[str, ...] = ()
    extension_allow_remote: bool = False
    csp: bool = False
    copy_markdown: bool = False
    copy_markdown_max_pages: int = 2000
    copy_prompt_in_markdown: bool = False
    prompt_max_bytes: int = 65536
    build_date: str = ""
    site_id: str = ""
    interactive_tasks: str = "opt-in"
    glossary: str = ""
    tables: TablesConfig = field(default_factory=TablesConfig)
    code_notation: CodeNotationConfig = field(default_factory=CodeNotationConfig)
    design_system: DesignSystemConfig = field(default_factory=DesignSystemConfig)
    widgets: WidgetsConfig = field(default_factory=WidgetsConfig)
    charts: ChartsConfig = field(default_factory=ChartsConfig)
    inline_svg: InlineSvgConfig = field(default_factory=InlineSvgConfig)
    artifacts: ArtifactsConfig = field(default_factory=ArtifactsConfig)
    gallery: GalleryConfig = field(default_factory=GalleryConfig)
    config_path: Path | None = None
    warnings: tuple[str, ...] = ()


def default_config_dict() -> dict[str, Any]:
    """Return a fresh dictionary matching the PRD §7 default config schema."""
    return {
        "site_title": "Project Documentation",
        "site_url": "",
        "lang": "en",
        "favicon": "",
        "description": "",
        "social_image": "",
        "nojekyll": True,
        "docs_dir": ".",
        "output_dir": "_site",
        "repo_root": "auto",
        "exclude": [],
        "link_style": "auto",
        "url_prefix": "",
        "link_map": {},
        "link_ignore": [],
        "ignore": [],
        "baseline": "",
        "mdx": True,
        "foreign_syntax_warnings": True,
        "includes": {
            "enabled": True,
            "max_depth": 8,
            "max_bytes": 1_000_000,
            "roots": ["file", "docs", "repo"],
        },
        "redirects": {"enabled": True, "formats": ["html"]},
        "cache": {"enabled": True, "dir": ".md2site-cache"},
        "external_check": {
            "timeout": 10,
            "concurrency": 8,
            "retries": 1,
            "ttl_hours": 168,
            "ignore": [],
            "per_host": 2,
        },
        "jobs": 1,
        "nav_mode": "auto",
        "nav_from": "auto",
        "nav_unlisted": "append",
        "nav_window_threshold": 150,
        "nav_sibling_limit": 50,
        "source_link_mode": "relative",
        "remote_repo_url": "",
        "remote_branch": "main",
        "editor_scheme": "vscode",
        "autolink_code_paths": False,
        "wikilinks": True,
        "obsidian": False,
        "allow_html": True,
        "html_policy": "allow",
        "mermaid": True,
        "mermaid_interactive": True,
        "linkify": True,
        "inline_extras": True,
        "emoji": True,
        "toc_marker": True,
        "toc_depth": [2, 3],
        "math": {
            "enabled": True,
            "max_length": DEFAULT_MATH_MAX_LENGTH,
            "macros": {},
        },
        "llms": {
            "enabled": True,
            "full": "auto",
            "max_full_bytes": DEFAULT_LLMS_MAX_FULL_BYTES,
        },
        "backlinks": True,
        "edit_url": "",
        "git_dates": False,
        "tags": True,
        "lightbox": True,
        "max_highlight_bytes": DEFAULT_MAX_HIGHLIGHT_BYTES,
        "max_front_matter_bytes": DEFAULT_MAX_FRONT_MATTER_BYTES,
        "max_diagnostics_shown": 200,
        "frontmatter": {"parser": "builtin"},
        "attr_lists": True,
        "attr_allowlist": list(DEFAULT_ATTR_ALLOWLIST),
        "nav": None,
        "head_html": "",
        "body_end_html": "",
        "templates_dir": "",
        "extra_css": [],
        "extra_js": [],
        "extension_allow_remote": False,
        "csp": False,
        "copy_markdown": False,
        "copy_markdown_max_pages": 2000,
        "copy_prompt_in_markdown": False,
        "prompt_max_bytes": 65536,
        "build_date": "",
        "site_id": "",
        "interactive_tasks": "opt-in",
        "glossary": "",
        "tables": {"sortable_max_rows": 5000},
        "code_notation": {"markers": True, "notes": True},
        "design_system": {"contrast_policy": "info", "export": False, "pairs": []},
        "widgets": {
            "enabled": "auto",
            "max_per_page": 20,
            "max_source_kb": 128,
            "state_max_kb": 32,
            "export_max_kb": 256,
            "height_min": 120,
            "height_max": 1200,
        },
        "charts": {"max_points": 5000, "max_per_page": 200},
        "inline_svg": {"enabled": True, "max_kb": 256, "trust": False},
        "artifacts": {
            "enabled": "auto",
            "paths": [],
            "mode": "embed",
            "trust": False,
            "sandbox": list(DEFAULT_ARTIFACT_SANDBOX),
            "inject": [],
            "max_bytes": 5_000_000,
            "height": "80vh",
        },
        "gallery": {"default_group": "tag", "backlinks_from_galleries": False},
        "search": {
            "enabled": True,
            "body_chars": 6000,
            "max_index_bytes": 0,
            "shard_threshold_bytes": DEFAULT_SEARCH_SHARD_THRESHOLD_BYTES,
            "fuzzy": True,
            "stemming": True,
        },
        "theme": {
            "default_mode": "system",
            "accent_color": "#7c3aed",
            "accent_color_dark": "#a78bfa",
            "code_theme_light": "default",
            "code_theme_dark": "github-dark",
            "light": {
                "bg_primary": "#ffffff",
                "bg_sidebar": "#f8fafc",
                "text_primary": "#0f172a",
            },
            "dark": {
                "bg_primary": "#0b0f19",
                "bg_sidebar": "#111827",
                "text_primary": "#f1f5f9",
            },
            "font_sans": "system-ui, -apple-system, sans-serif",
            "font_mono": "'JetBrains Mono', 'Fira Code', monospace",
        },
    }


def _find_git_root(start: Path) -> Path | None:
    """Return nearest ancestor (including start) containing ``.git``, else None."""
    resolved = start.resolve()
    for candidate in (resolved, *resolved.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def _deep_merge_and_collect_unknown(
    defaults: dict[str, Any],
    overrides: dict[str, Any],
    prefix: str,
    warnings: list[str],
) -> dict[str, Any]:
    """Deep-merge overrides onto defaults while recording unknown keys."""
    merged: dict[str, Any] = dict(defaults)
    for key in sorted(overrides):
        dotted = f"{prefix}.{key}" if prefix else key
        if key not in defaults:
            warnings.append(f"Unknown config key '{dotted}' will be ignored")
            continue
        default_val = defaults[key]
        override_val = overrides[key]
        if isinstance(default_val, dict):
            if not isinstance(override_val, dict):
                raise ConfigError(
                    f"Invalid type for '{dotted}': expected object, "
                    f"got {type(override_val).__name__}"
                )
            if not default_val:
                merged[key] = dict(override_val)
            else:
                merged[key] = _deep_merge_and_collect_unknown(
                    default_val, override_val, dotted, warnings
                )
        else:
            merged[key] = override_val
    return merged


def _require_str(data: dict[str, Any], key: str, prefix: str = "") -> str:
    dotted = f"{prefix}.{key}" if prefix else key
    val = data[key]
    if not isinstance(val, str):
        raise ConfigError(f"Invalid type for '{dotted}': expected string, got {type(val).__name__}")
    return val


def _require_bool(data: dict[str, Any], key: str, prefix: str = "") -> bool:
    dotted = f"{prefix}.{key}" if prefix else key
    val = data[key]
    if not isinstance(val, bool):
        raise ConfigError(
            f"Invalid type for '{dotted}': expected boolean, got {type(val).__name__}"
        )
    return val


def _require_int(data: dict[str, Any], key: str, prefix: str = "") -> int:
    dotted = f"{prefix}.{key}" if prefix else key
    val = data[key]
    if not isinstance(val, int) or isinstance(val, bool):
        raise ConfigError(
            f"Invalid type for '{dotted}': expected integer, got {type(val).__name__}"
        )
    return val


def _normalize_nav_rel(raw: str, dotted: str, *, allow_trailing_slash: bool) -> tuple[str, bool]:
    """Validate and normalize a nav relative POSIX path entry."""
    val = raw.strip().replace("\\", "/")
    if not val:
        raise ConfigError(f"Invalid value for '{dotted}': must be a non-empty string")
    if val.startswith("/"):
        raise ConfigError(f"Invalid value for '{dotted}': path cannot be absolute ({raw!r})")
    is_dir_auto = val.endswith("/")
    if is_dir_auto and not allow_trailing_slash:
        raise ConfigError(
            f"Invalid value for '{dotted}': 'page' cannot be a directory path ({raw!r})"
        )
    trimmed = val.rstrip("/")
    if not trimmed:
        raise ConfigError(f"Invalid value for '{dotted}': invalid directory path ({raw!r})")
    norm_path = PurePosixPath(trimmed)
    if ".." in norm_path.parts:
        raise ConfigError(f"Invalid value for '{dotted}': path cannot contain '..' ({raw!r})")
    norm = norm_path.as_posix()
    if norm == ".":
        raise ConfigError(f"Invalid value for '{dotted}': invalid path ({raw!r})")
    return norm, is_dir_auto


def _parse_nav_entry(raw: Any, dotted: str) -> NavConfigEntry:
    if isinstance(raw, str):
        norm, is_dir_auto = _normalize_nav_rel(raw, dotted, allow_trailing_slash=True)
        return NavConfigEntry(path=norm, is_dir_auto=is_dir_auto)

    if isinstance(raw, dict):
        allowed_keys = {"label", "page", "children"}
        for key in sorted(raw):
            if key not in allowed_keys:
                raise ConfigError(f"Unknown key '{dotted}.{key}' in nav entry")

        label: str | None = None
        if "label" in raw and raw["label"] is not None:
            if not isinstance(raw["label"], str) or not raw["label"].strip():
                raise ConfigError(f"Invalid value for '{dotted}.label': expected non-empty string")
            label = raw["label"].strip()

        page_path: str | None = None
        if "page" in raw and raw["page"] is not None:
            if not isinstance(raw["page"], str):
                raise ConfigError(f"Invalid type for '{dotted}.page': expected string")
            page_path, _ = _normalize_nav_rel(
                raw["page"], f"{dotted}.page", allow_trailing_slash=False
            )

        children: tuple[NavConfigEntry, ...] = ()
        has_children = "children" in raw and raw["children"] is not None
        if has_children:
            children = _parse_nav_list(raw["children"], f"{dotted}.children")

        if page_path is None and not has_children:
            raise ConfigError(f"Invalid nav object at '{dotted}': expected 'page' or 'children'")
        if page_path is None and label is None:
            raise ConfigError(
                f"Invalid nav object at '{dotted}': section without 'page' requires 'label'"
            )
        return NavConfigEntry(
            path=page_path,
            label=label,
            children=children,
            is_dir_auto=False,
            has_children=has_children,
        )

    raise ConfigError(
        f"Invalid type for '{dotted}': expected string or object, got {type(raw).__name__}"
    )


def _parse_nav_list(raw: Any, dotted: str) -> tuple[NavConfigEntry, ...]:
    if not isinstance(raw, list):
        raise ConfigError(f"Invalid type for '{dotted}': expected list, got {type(raw).__name__}")
    return tuple(_parse_nav_entry(item, f"{dotted}[{idx}]") for idx, item in enumerate(raw))


def load_config(
    path_or_dir: Path | str = ".",
    *,
    config_file: Path | str | None = None,
) -> Config:
    """Load md2site configuration from a directory or config file.

    When ``config_file`` is provided, it is loaded directly. Otherwise, if
    ``path_or_dir`` is a file it is loaded as the config file; if it is a
    directory, ``md2site.config.json`` inside that directory is loaded if
    present (without walking upward). When no config file is found, defaults
    are used with ``docs_dir`` set to ``path_or_dir``.
    """
    target = Path(path_or_dir)
    if config_file is not None:
        cfg_path = Path(config_file)
        if not cfg_path.is_file():
            raise ConfigError(f"Config file not found: {cfg_path}")
        resolved_cfg_path: Path | None = cfg_path.resolve()
        base_dir = resolved_cfg_path.parent
    elif target.is_file():
        resolved_cfg_path = target.resolve()
        base_dir = resolved_cfg_path.parent
    elif target.is_dir():
        base_dir = target.resolve()
        candidate = base_dir / "md2site.config.json"
        resolved_cfg_path = candidate if candidate.is_file() else None
    else:
        raise ConfigError(f"Path does not exist or is not a file/directory: {path_or_dir}")

    warnings: list[str] = []
    defaults = default_config_dict()

    if resolved_cfg_path is not None:
        try:
            raw_text = resolved_cfg_path.read_text(encoding="utf-8-sig")
            raw_data = json.loads(raw_text)
        except OSError as exc:
            raise ConfigError(f"Unable to read config file {resolved_cfg_path}: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise ConfigError(f"Invalid JSON in config file {resolved_cfg_path}: {exc}") from exc

        if not isinstance(raw_data, dict):
            raise ConfigError(f"Invalid config root in {resolved_cfg_path}: expected JSON object")
        merged = _deep_merge_and_collect_unknown(defaults, raw_data, "", warnings)
    else:
        raw_data = {}
        merged = defaults

    site_title = _require_str(merged, "site_title")
    raw_site_url = _require_str(merged, "site_url").strip()
    if raw_site_url:
        parsed_site = urlsplit(raw_site_url)
        if parsed_site.scheme.lower() not in ("http", "https") or not parsed_site.netloc:
            raise ConfigError(
                f"Invalid value for 'site_url': {raw_site_url!r} "
                "(expected absolute http:// or https:// URL)"
            )
        if parsed_site.query or parsed_site.fragment:
            raise ConfigError(
                f"Invalid value for 'site_url': {raw_site_url!r} "
                "(must not contain '?' query or '#' fragment)"
            )
        if parsed_site.username or parsed_site.password:
            raise ConfigError(
                f"Invalid value for 'site_url': {raw_site_url!r} "
                "(credentials/userinfo are not allowed)"
            )
        site_url = raw_site_url.rstrip("/") + "/"
    else:
        site_url = ""

    lang = _require_str(merged, "lang").strip()
    if not is_valid_lang_tag(lang):
        raise ConfigError(
            f"Invalid value for 'lang': {lang!r} (expected BCP-47 language tag like 'en' or 'fr')"
        )
    favicon = _require_str(merged, "favicon").strip()
    description = _require_str(merged, "description").strip()
    social_image = _require_str(merged, "social_image").strip()
    nojekyll = _require_bool(merged, "nojekyll")
    docs_dir_raw = _require_str(merged, "docs_dir")
    output_dir_raw = _require_str(merged, "output_dir")
    repo_root_raw = _require_str(merged, "repo_root")

    exclude_raw = merged["exclude"]
    if not isinstance(exclude_raw, list) or not all(isinstance(item, str) for item in exclude_raw):
        raise ConfigError("Invalid type for 'exclude': expected list of strings")
    exclude = tuple(exclude_raw)

    link_style = _require_str(merged, "link_style")
    if link_style not in LINK_STYLES:
        allowed = ", ".join(sorted(LINK_STYLES))
        raise ConfigError(
            f"Invalid value for 'link_style': {link_style!r} (expected one of: {allowed})"
        )

    nav_mode = _require_str(merged, "nav_mode")
    if nav_mode not in NAV_MODES:
        allowed = ", ".join(sorted(NAV_MODES))
        raise ConfigError(
            f"Invalid value for 'nav_mode': {nav_mode!r} (expected one of: {allowed})"
        )

    nav_from = _require_str(merged, "nav_from").strip()
    if not nav_from or "\x00" in nav_from:
        raise ConfigError(
            "Invalid value for 'nav_from': expected 'auto', 'none', 'summary', 'mkdocs', "
            "'sidebar', or a non-empty file path"
        )

    nav_unlisted = _require_str(merged, "nav_unlisted")
    if nav_unlisted not in NAV_UNLISTED_MODES:
        allowed_unlisted = ", ".join(sorted(NAV_UNLISTED_MODES))
        raise ConfigError(
            f"Invalid value for 'nav_unlisted': {nav_unlisted!r} "
            f"(expected one of: {allowed_unlisted})"
        )

    nav_window_threshold = _require_int(merged, "nav_window_threshold")
    if nav_window_threshold < 0:
        raise ConfigError("Invalid value for 'nav_window_threshold': must be >= 0")

    nav_sibling_limit = _require_int(merged, "nav_sibling_limit")
    if nav_sibling_limit < 2:
        raise ConfigError("Invalid value for 'nav_sibling_limit': must be >= 2")

    source_link_mode = _require_str(merged, "source_link_mode")
    if source_link_mode not in SOURCE_LINK_MODES:
        allowed = ", ".join(sorted(SOURCE_LINK_MODES))
        raise ConfigError(
            f"Invalid value for 'source_link_mode': {source_link_mode!r} "
            f"(expected one of: {allowed})"
        )

    remote_repo_url = _require_str(merged, "remote_repo_url")
    remote_branch = _require_str(merged, "remote_branch")
    editor_scheme = _require_str(merged, "editor_scheme")
    if not editor_scheme.strip():
        raise ConfigError("Invalid value for 'editor_scheme': must be a non-empty string")

    autolink_code_paths = _require_bool(merged, "autolink_code_paths")
    wikilinks = _require_bool(merged, "wikilinks")
    allow_html_raw = _require_bool(merged, "allow_html")
    html_policy_raw = _require_str(merged, "html_policy").strip()
    if html_policy_raw not in HTML_POLICIES:
        allowed_policies = ", ".join(sorted(HTML_POLICIES))
        raise ConfigError(
            f"Invalid value for 'html_policy': {html_policy_raw!r} "
            f"(expected one of: {allowed_policies})"
        )
    if "html_policy" in raw_data:
        html_policy = html_policy_raw
        allow_html = html_policy != "escape"
    elif "allow_html" in raw_data and not allow_html_raw:
        html_policy = "escape"
        allow_html = False
    else:
        html_policy = html_policy_raw
        allow_html = allow_html_raw
    mermaid = _require_bool(merged, "mermaid")
    mermaid_interactive = _require_bool(merged, "mermaid_interactive")
    linkify = _require_bool(merged, "linkify")
    inline_extras = _require_bool(merged, "inline_extras")
    emoji = _require_bool(merged, "emoji")
    toc_marker = _require_bool(merged, "toc_marker")
    raw_toc_depth = merged["toc_depth"]
    if not isinstance(raw_toc_depth, list) or not all(
        isinstance(x, int) and not isinstance(x, bool) and 1 <= x <= 6 for x in raw_toc_depth
    ):
        raise ConfigError(
            "Invalid value for 'toc_depth': expected list of heading levels in range 1..6"
        )
    toc_depth = tuple(raw_toc_depth)
    backlinks = _require_bool(merged, "backlinks")
    edit_url = _require_str(merged, "edit_url").strip()
    git_dates = _require_bool(merged, "git_dates")
    tags = _require_bool(merged, "tags")
    lightbox = _require_bool(merged, "lightbox")
    max_highlight_bytes = _require_int(merged, "max_highlight_bytes")
    if max_highlight_bytes < 0:
        raise ConfigError("Invalid value for 'max_highlight_bytes': must be >= 0")

    max_front_matter_bytes = _require_int(merged, "max_front_matter_bytes")
    if max_front_matter_bytes < 0:
        raise ConfigError("Invalid value for 'max_front_matter_bytes': must be >= 0")

    max_diagnostics_shown = _require_int(merged, "max_diagnostics_shown")
    if max_diagnostics_shown < 0:
        raise ConfigError("Invalid value for 'max_diagnostics_shown': must be >= 0")

    copy_markdown = _require_bool(merged, "copy_markdown")
    copy_markdown_max_pages = _require_int(merged, "copy_markdown_max_pages")
    if copy_markdown_max_pages < 0:
        raise ConfigError("Invalid value for 'copy_markdown_max_pages': must be >= 0")
    copy_prompt_in_markdown = _require_bool(merged, "copy_prompt_in_markdown")
    prompt_max_bytes = _require_int(merged, "prompt_max_bytes")
    if prompt_max_bytes < 0:
        raise ConfigError("Invalid value for 'prompt_max_bytes': must be >= 0")
    build_date = _require_str(merged, "build_date").strip()

    site_id_raw = _require_str(merged, "site_id").strip()
    if site_id_raw:
        if len(site_id_raw) > 64 or not all(
            ch.isascii() and (ch.isalnum() or ch in ("-", "_")) for ch in site_id_raw
        ):
            raise ConfigError("Invalid value for 'site_id': must be <= 64 ASCII [A-Za-z0-9_-]")
        site_id = site_id_raw
    else:
        import hashlib

        site_id = hashlib.sha1(f"{site_title}\0{site_url}".encode()).hexdigest()[:8]

    interactive_tasks = _require_str(merged, "interactive_tasks").strip()
    if interactive_tasks not in ("opt-in", "all", "off"):
        raise ConfigError(
            "Invalid value for 'interactive_tasks': expected 'opt-in', 'all', or 'off'"
        )
    glossary_path = _require_str(merged, "glossary").strip()
    tables_dict = merged["tables"]
    if not isinstance(tables_dict, dict):
        raise ConfigError("Invalid value for 'tables': expected object")
    sortable_max_rows = _require_int(tables_dict, "sortable_max_rows", "tables")
    if sortable_max_rows < 0:
        raise ConfigError("Invalid value for 'tables.sortable_max_rows': must be >= 0")
    tables_cfg = TablesConfig(sortable_max_rows=sortable_max_rows)
    code_notation_dict = merged["code_notation"]
    if not isinstance(code_notation_dict, dict):
        raise ConfigError("Invalid value for 'code_notation': expected object")
    code_notation_cfg = CodeNotationConfig(
        markers=_require_bool(code_notation_dict, "markers", "code_notation"),
        notes=_require_bool(code_notation_dict, "notes", "code_notation"),
    )
    ds_dict = merged["design_system"]
    if not isinstance(ds_dict, dict):
        raise ConfigError("Invalid value for 'design_system': expected object")
    ds_policy = _require_str(ds_dict, "contrast_policy", "design_system")
    if ds_policy not in CONTRAST_POLICIES:
        allowed_p = ", ".join(sorted(CONTRAST_POLICIES))
        raise ConfigError(
            f"Invalid value for 'design_system.contrast_policy': {ds_policy!r} "
            f"(expected one of: {allowed_p})"
        )
    ds_export = _require_bool(ds_dict, "export", "design_system")
    raw_pairs = ds_dict.get("pairs", [])
    if not isinstance(raw_pairs, list):
        raise ConfigError("Invalid value for 'design_system.pairs': expected list")
    parsed_pairs: list[tuple[str, str, float]] = []
    for p_idx, item in enumerate(raw_pairs):
        if not isinstance(item, dict):
            raise ConfigError(f"Invalid entry in 'design_system.pairs[{p_idx}]': expected object")
        fg = item.get("fg")
        bg = item.get("bg")
        min_r = item.get("min", 4.5)
        if not isinstance(fg, str) or not fg.strip() or not isinstance(bg, str) or not bg.strip():
            raise ConfigError(
                f"Invalid entry in 'design_system.pairs[{p_idx}]': 'fg' and 'bg' must be strings"
            )
        if isinstance(min_r, bool) or not isinstance(min_r, (int, float)) or min_r <= 0:
            raise ConfigError(
                f"Invalid entry in 'design_system.pairs[{p_idx}]': 'min' must be a positive number"
            )
        parsed_pairs.append((fg.strip(), bg.strip(), float(min_r)))
    design_system_cfg = DesignSystemConfig(
        contrast_policy=ds_policy,
        export=ds_export,
        pairs=tuple(parsed_pairs),
    )
    widgets_dict = merged["widgets"]
    if not isinstance(widgets_dict, dict):
        raise ConfigError("Invalid value for 'widgets': expected object")
    w_enabled = widgets_dict.get("enabled", "auto")
    if isinstance(w_enabled, bool):
        widgets_enabled: str | bool = w_enabled
    elif isinstance(w_enabled, str) and w_enabled == "auto":
        widgets_enabled = "auto"
    else:
        raise ConfigError(
            f"Invalid value for 'widgets.enabled': {w_enabled!r} (expected 'auto', true, or false)"
        )
    w_max_per_page = _require_int(widgets_dict, "max_per_page", "widgets")
    w_max_source_kb = _require_int(widgets_dict, "max_source_kb", "widgets")
    w_state_max_kb = _require_int(widgets_dict, "state_max_kb", "widgets")
    w_export_max_kb = _require_int(widgets_dict, "export_max_kb", "widgets")
    w_height_min = _require_int(widgets_dict, "height_min", "widgets")
    w_height_max = _require_int(widgets_dict, "height_max", "widgets")
    if w_height_min < 1 or w_height_max < w_height_min:
        raise ConfigError(
            "Invalid values for 'widgets.height_min'/'height_max': expected 1 <= min <= max"
        )
    widgets_cfg = WidgetsConfig(
        enabled=widgets_enabled,
        max_per_page=max(0, w_max_per_page),
        max_source_kb=max(1, w_max_source_kb),
        state_max_kb=max(1, w_state_max_kb),
        export_max_kb=max(1, w_export_max_kb),
        height_min=w_height_min,
        height_max=w_height_max,
    )
    charts_dict = merged["charts"]
    if not isinstance(charts_dict, dict):
        raise ConfigError("Invalid value for 'charts': expected object")
    charts_max_points = _require_int(charts_dict, "max_points", "charts")
    if charts_max_points < 1:
        raise ConfigError("Invalid value for 'charts.max_points': must be >= 1")
    charts_max_per_page = _require_int(charts_dict, "max_per_page", "charts")
    if charts_max_per_page < 1:
        raise ConfigError("Invalid value for 'charts.max_per_page': must be >= 1")
    charts_cfg = ChartsConfig(
        max_points=charts_max_points,
        max_per_page=charts_max_per_page,
    )
    inline_svg_dict = merged["inline_svg"]
    if not isinstance(inline_svg_dict, dict):
        raise ConfigError("Invalid value for 'inline_svg': expected object")
    inline_svg_enabled = _require_bool(inline_svg_dict, "enabled", "inline_svg")
    inline_svg_max_kb = _require_int(inline_svg_dict, "max_kb", "inline_svg")
    if inline_svg_max_kb < 1:
        raise ConfigError("Invalid value for 'inline_svg.max_kb': must be >= 1")
    inline_svg_trust = _require_bool(inline_svg_dict, "trust", "inline_svg")
    inline_svg_cfg = InlineSvgConfig(
        enabled=inline_svg_enabled,
        max_kb=inline_svg_max_kb,
        trust=inline_svg_trust,
    )
    art_dict = merged["artifacts"]
    if not isinstance(art_dict, dict):
        raise ConfigError("Invalid value for 'artifacts': expected object")
    art_enabled_raw = art_dict.get("enabled", "auto")
    if isinstance(art_enabled_raw, bool):
        art_enabled: str | bool = art_enabled_raw
    elif isinstance(art_enabled_raw, str) and art_enabled_raw.strip().lower() == "auto":
        art_enabled = "auto"
    else:
        raise ConfigError("Invalid value for 'artifacts.enabled': expected 'auto', true, or false")
    art_paths_raw = art_dict.get("paths", [])
    if not isinstance(art_paths_raw, list) or not all(isinstance(p, str) for p in art_paths_raw):
        raise ConfigError("Invalid value for 'artifacts.paths': expected list of strings")
    art_mode = _require_str(art_dict, "mode", "artifacts").strip().lower()
    if art_mode not in ("embed", "standalone"):
        raise ConfigError("Invalid value for 'artifacts.mode': expected 'embed' or 'standalone'")
    art_trust = _require_bool(art_dict, "trust", "artifacts")
    art_sandbox_raw = art_dict.get("sandbox", list(DEFAULT_ARTIFACT_SANDBOX))
    if not isinstance(art_sandbox_raw, list) or not all(
        isinstance(t, str) for t in art_sandbox_raw
    ):
        raise ConfigError("Invalid value for 'artifacts.sandbox': expected list of strings")
    art_sandbox: list[str] = []
    for tok in art_sandbox_raw:
        tok_s = tok.strip()
        if tok_s not in KNOWN_ARTIFACT_SANDBOX_TOKENS:
            raise ConfigError(f"Unknown sandbox token in 'artifacts.sandbox': {tok_s!r}")
        if tok_s not in art_sandbox:
            art_sandbox.append(tok_s)
    art_inject_raw = art_dict.get("inject", [])
    if not isinstance(art_inject_raw, list) or not all(isinstance(x, str) for x in art_inject_raw):
        raise ConfigError("Invalid value for 'artifacts.inject': expected list of strings")
    art_max_bytes = _require_int(art_dict, "max_bytes", "artifacts")
    if art_max_bytes < 1:
        raise ConfigError("Invalid value for 'artifacts.max_bytes': must be >= 1")
    art_height = _require_str(art_dict, "height", "artifacts").strip()
    if not art_height:
        raise ConfigError("Invalid value for 'artifacts.height': must be non-empty")
    artifacts_cfg = ArtifactsConfig(
        enabled=art_enabled,
        paths=tuple(art_paths_raw),
        mode=art_mode,
        trust=art_trust,
        sandbox=tuple(art_sandbox),
        inject=tuple(art_inject_raw),
        max_bytes=art_max_bytes,
        height=art_height,
    )
    gal_dict = merged["gallery"]
    if not isinstance(gal_dict, dict):
        raise ConfigError("Invalid value for 'gallery': expected object")
    gal_group = _require_str(gal_dict, "default_group", "gallery").strip().lower()
    if gal_group not in ("tag", "folder", "status", "none"):
        raise ConfigError(
            "Invalid value for 'gallery.default_group': "
            "expected 'tag', 'folder', 'status', or 'none'"
        )
    gal_backlinks = _require_bool(gal_dict, "backlinks_from_galleries", "gallery")
    gallery_cfg = GalleryConfig(
        default_group=gal_group,
        backlinks_from_galleries=gal_backlinks,
    )

    search_dict = merged["search"]
    search_enabled = _require_bool(search_dict, "enabled", "search")
    search_body_chars = _require_int(search_dict, "body_chars", "search")
    if search_body_chars < 0:
        raise ConfigError("Invalid value for 'search.body_chars': must be >= 0")
    search_max_index_bytes = _require_int(search_dict, "max_index_bytes", "search")
    if search_max_index_bytes < 0:
        raise ConfigError("Invalid value for 'search.max_index_bytes': must be >= 0")
    search_shard_threshold = _require_int(search_dict, "shard_threshold_bytes", "search")
    if search_shard_threshold < 0:
        raise ConfigError("Invalid value for 'search.shard_threshold_bytes': must be >= 0")
    search_fuzzy = _require_bool(search_dict, "fuzzy", "search")
    search_stemming = _require_bool(search_dict, "stemming", "search")
    search_cfg = SearchConfig(
        enabled=search_enabled,
        body_chars=search_body_chars,
        max_index_bytes=search_max_index_bytes,
        shard_threshold_bytes=search_shard_threshold,
        fuzzy=search_fuzzy,
        stemming=search_stemming,
    )

    math_dict = merged["math"]
    math_enabled = _require_bool(math_dict, "enabled", "math")
    math_max_length = _require_int(math_dict, "max_length", "math")
    if math_max_length < 0:
        raise ConfigError("Invalid value for 'math.max_length': must be >= 0")
    raw_macros = math_dict["macros"]
    if not isinstance(raw_macros, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in raw_macros.items()
    ):
        raise ConfigError("Invalid value for 'math.macros': expected object mapping string->string")
    math_macros = tuple(sorted(raw_macros.items()))
    math_cfg = MathConfig(
        enabled=math_enabled,
        max_length=math_max_length,
        macros=math_macros,
    )

    llms_dict = merged["llms"]
    llms_enabled = _require_bool(llms_dict, "enabled", "llms")
    raw_llms_full = llms_dict["full"]
    if isinstance(raw_llms_full, bool):
        llms_full = "true" if raw_llms_full else "false"
    elif isinstance(raw_llms_full, str) and raw_llms_full in ("auto", "true", "false"):
        llms_full = raw_llms_full
    else:
        raise ConfigError(
            "Invalid value for 'llms.full': expected 'auto', 'true', 'false', or boolean"
        )
    llms_max_full_bytes = _require_int(llms_dict, "max_full_bytes", "llms")
    if llms_max_full_bytes < 0:
        raise ConfigError("Invalid value for 'llms.max_full_bytes': must be >= 0")
    llms_cfg = LlmsConfig(
        enabled=llms_enabled,
        full=llms_full,
        max_full_bytes=llms_max_full_bytes,
    )

    theme_dict = merged["theme"]
    default_mode = _require_str(theme_dict, "default_mode", "theme")
    if default_mode not in THEME_MODES:
        allowed = ", ".join(sorted(THEME_MODES))
        raise ConfigError(
            f"Invalid value for 'theme.default_mode': {default_mode!r} (expected one of: {allowed})"
        )

    light_dict = theme_dict["light"]
    light_cfg = ThemePaletteConfig(
        bg_primary=_require_str(light_dict, "bg_primary", "theme.light"),
        bg_sidebar=_require_str(light_dict, "bg_sidebar", "theme.light"),
        text_primary=_require_str(light_dict, "text_primary", "theme.light"),
    )
    dark_dict = theme_dict["dark"]
    dark_cfg = ThemePaletteConfig(
        bg_primary=_require_str(dark_dict, "bg_primary", "theme.dark"),
        bg_sidebar=_require_str(dark_dict, "bg_sidebar", "theme.dark"),
        text_primary=_require_str(dark_dict, "text_primary", "theme.dark"),
    )
    theme_cfg = ThemeConfig(
        default_mode=default_mode,
        accent_color=_require_str(theme_dict, "accent_color", "theme"),
        accent_color_dark=_require_str(theme_dict, "accent_color_dark", "theme"),
        code_theme_light=_require_str(theme_dict, "code_theme_light", "theme"),
        code_theme_dark=_require_str(theme_dict, "code_theme_dark", "theme"),
        light=light_cfg,
        dark=dark_cfg,
        font_sans=_require_str(theme_dict, "font_sans", "theme"),
        font_mono=_require_str(theme_dict, "font_mono", "theme"),
    )

    raw_nav = merged["nav"]
    nav_cfg = _parse_nav_list(raw_nav, "nav") if raw_nav is not None else None

    fm_dict = merged["frontmatter"]
    fm_parser = _require_str(fm_dict, "parser", "frontmatter")
    if fm_parser not in FRONTMATTER_PARSERS:
        allowed = ", ".join(sorted(FRONTMATTER_PARSERS))
        raise ConfigError(
            f"Invalid value for 'frontmatter.parser': {fm_parser!r} (expected one of: {allowed})"
        )
    frontmatter_cfg = FrontMatterConfig(parser=fm_parser)

    attr_lists = _require_bool(merged, "attr_lists")
    raw_attr_allowlist = merged["attr_allowlist"]
    if not isinstance(raw_attr_allowlist, list) or not all(
        isinstance(item, str) for item in raw_attr_allowlist
    ):
        raise ConfigError("Invalid value for 'attr_allowlist': expected list of strings")
    attr_allowlist = tuple(raw_attr_allowlist)

    url_prefix = _require_str(merged, "url_prefix").strip()
    if url_prefix:
        if not url_prefix.startswith("/") or url_prefix.endswith("/"):
            raise ConfigError(
                "Invalid value for 'url_prefix': must start with '/' and not end with '/'"
            )
        if "?" in url_prefix or "#" in url_prefix:
            raise ConfigError("Invalid value for 'url_prefix': must not contain '?' or '#'")

    raw_link_map = merged["link_map"]
    if not isinstance(raw_link_map, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in raw_link_map.items()
    ):
        raise ConfigError("Invalid value for 'link_map': expected object mapping string->string")
    link_map_items: list[tuple[str, str]] = []
    for map_prefix, map_target in raw_link_map.items():
        if not map_prefix:
            raise ConfigError("Invalid value for 'link_map': prefix keys must be non-empty")
        tgt_stripped = map_target.strip()
        tgt_lower = tgt_stripped.lower()
        is_abs_url = tgt_lower.startswith(("http://", "https://")) or (
            ":" in tgt_stripped.split("/", 1)[0]
            and not tgt_lower.startswith(("javascript:", "data:", "vbscript:"))
        )
        if not (is_abs_url or tgt_stripped.startswith("/")):
            raise ConfigError(
                f"Invalid link_map target {map_target!r} for {map_prefix!r}: "
                "must be an absolute URL or site-absolute '/' path"
            )
        link_map_items.append((map_prefix, tgt_stripped))
    link_map_items.sort(key=lambda kv: (-len(kv[0]), kv[0]))
    link_map = tuple(link_map_items)

    raw_link_ignore = merged["link_ignore"]
    if not isinstance(raw_link_ignore, list) or not all(
        isinstance(item, str) for item in raw_link_ignore
    ):
        raise ConfigError("Invalid value for 'link_ignore': expected list of strings")
    link_ignore = tuple(item for item in raw_link_ignore if item.strip())

    raw_ignore = merged["ignore"]
    if not isinstance(raw_ignore, list):
        raise ConfigError("Invalid value for 'ignore': expected list of objects")
    ignore_rules: list[IgnoreRuleConfig] = []
    for idx, entry in enumerate(raw_ignore):
        if not isinstance(entry, dict):
            raise ConfigError(f"Invalid value in 'ignore[{idx}]': expected object")
        code_val = entry.get("code")
        if not isinstance(code_val, str) or not code_val.strip():
            raise ConfigError(f"Invalid value in 'ignore[{idx}].code': expected non-empty string")
        file_val = entry.get("file")
        if file_val is not None and not isinstance(file_val, str):
            raise ConfigError(f"Invalid value in 'ignore[{idx}].file': expected string or null")
        target_val = entry.get("target")
        if target_val is not None and not isinstance(target_val, str):
            raise ConfigError(f"Invalid value in 'ignore[{idx}].target': expected string or null")
        reason_val = entry.get("reason")
        if reason_val is not None and not isinstance(reason_val, str):
            raise ConfigError(f"Invalid value in 'ignore[{idx}].reason': expected string or null")
        unknown_rule_keys = sorted(set(entry) - {"code", "file", "target", "reason"})
        for uk in unknown_rule_keys:
            warnings.append(f"Unknown key 'ignore[{idx}].{uk}' will be ignored")
        ignore_rules.append(
            IgnoreRuleConfig(
                code=code_val.strip(),
                file=file_val,
                target=target_val,
                reason=reason_val,
            )
        )
    ignore = tuple(ignore_rules)

    baseline = _require_str(merged, "baseline").strip()
    mdx = _require_bool(merged, "mdx")
    foreign_syntax_warnings = _require_bool(merged, "foreign_syntax_warnings")

    includes_dict = merged["includes"]
    includes_enabled = _require_bool(includes_dict, "enabled", "includes")
    includes_max_depth = _require_int(includes_dict, "max_depth", "includes")
    if includes_max_depth < 0:
        raise ConfigError("Invalid value for 'includes.max_depth': must be >= 0")
    includes_max_bytes = _require_int(includes_dict, "max_bytes", "includes")
    if includes_max_bytes < 0:
        raise ConfigError("Invalid value for 'includes.max_bytes': must be >= 0")
    raw_roots = includes_dict["roots"]
    if not isinstance(raw_roots, list) or not all(isinstance(r, str) for r in raw_roots):
        raise ConfigError("Invalid value for 'includes.roots': expected list of strings")
    seen_roots: list[str] = []
    for root_name in raw_roots:
        if root_name not in INCLUDE_ROOTS:
            allowed_roots = ", ".join(sorted(INCLUDE_ROOTS))
            raise ConfigError(
                f"Invalid value in 'includes.roots': {root_name!r} "
                f"(expected one of: {allowed_roots})"
            )
        if root_name not in seen_roots:
            seen_roots.append(root_name)
    includes_cfg = IncludesConfig(
        enabled=includes_enabled,
        max_depth=includes_max_depth,
        max_bytes=includes_max_bytes,
        roots=tuple(seen_roots),
    )

    ext_dict = merged["external_check"]

    def _ext_int(key: str, lo: int, hi: int | None) -> int:
        val = _require_int(ext_dict, key, "external_check")
        if val < lo or (hi is not None and val > hi):
            bound = f"between {lo} and {hi}" if hi is not None else f">= {lo}"
            raise ConfigError(f"Invalid value for 'external_check.{key}': must be {bound}")
        return val

    raw_ext_ignore = ext_dict["ignore"]
    if not isinstance(raw_ext_ignore, list) or not all(
        isinstance(r, str) and r.strip() for r in raw_ext_ignore
    ):
        raise ConfigError(
            "Invalid value for 'external_check.ignore': expected list of non-empty strings"
        )
    external_check_cfg = ExternalCheckConfig(
        timeout=_ext_int("timeout", 1, 120),
        concurrency=_ext_int("concurrency", 1, 32),
        retries=_ext_int("retries", 0, 5),
        ttl_hours=_ext_int("ttl_hours", 0, None),
        ignore=tuple(raw_ext_ignore),
        per_host=_ext_int("per_host", 1, 8),
    )

    redirects_dict = merged["redirects"]
    redirects_enabled = _require_bool(redirects_dict, "enabled", "redirects")
    raw_formats = redirects_dict["formats"]
    if not isinstance(raw_formats, list) or not all(isinstance(f, str) for f in raw_formats):
        raise ConfigError("Invalid value for 'redirects.formats': expected list of strings")
    seen_fmts: list[str] = []
    for fmt in raw_formats:
        if fmt not in REDIRECT_FORMATS:
            allowed_fmts = ", ".join(sorted(REDIRECT_FORMATS))
            raise ConfigError(
                f"Invalid value in 'redirects.formats': {fmt!r} (expected one of: {allowed_fmts})"
            )
        if fmt not in seen_fmts:
            seen_fmts.append(fmt)
    redirects_cfg = RedirectsConfig(enabled=redirects_enabled, formats=tuple(seen_fmts))

    cache_dict = merged["cache"]
    cache_enabled = _require_bool(cache_dict, "enabled", "cache")
    cache_dir_raw = _require_str(cache_dict, "dir", "cache").strip().replace("\\", "/")
    if (
        not cache_dir_raw
        or cache_dir_raw.startswith("/")
        or (len(cache_dir_raw) >= 2 and cache_dir_raw[1] == ":")
    ):
        raise ConfigError(
            f"Invalid value for 'cache.dir': must be relative inside output_dir ({cache_dir_raw!r})"
        )
    cache_rel = PurePosixPath(cache_dir_raw.strip("/"))
    if not cache_rel.parts or ".." in cache_rel.parts or cache_rel == PurePosixPath("."):
        raise ConfigError(f"Invalid value for 'cache.dir': unsafe path {cache_dir_raw!r}")
    cache_cfg = CacheConfig(enabled=cache_enabled, dir=cache_rel.as_posix())
    jobs_val = parse_jobs_value(merged["jobs"], field_name="jobs")

    docs_dir = (base_dir / docs_dir_raw).resolve()
    head_html = _require_str(merged, "head_html")
    body_end_html = _require_str(merged, "body_end_html")
    templates_dir = _require_str(merged, "templates_dir")
    extension_allow_remote = _require_bool(merged, "extension_allow_remote")
    csp = _require_bool(merged, "csp")

    def _require_str_list(key_name: str) -> tuple[str, ...]:
        raw_list = merged[key_name]
        if not isinstance(raw_list, list) or not all(isinstance(item, str) for item in raw_list):
            raise ConfigError(f"Invalid type for '{key_name}': expected list of strings")
        out_items: list[str] = []
        for item in raw_list:
            cleaned = item.strip()
            if not cleaned or "\x00" in cleaned:
                raise ConfigError(f"Invalid empty or malformed entry in '{key_name}': {item!r}")
            if cleaned.lower().startswith(("http://", "https://")) and not extension_allow_remote:
                raise ConfigError(
                    f"Remote URL {cleaned!r} in '{key_name}' rejected; set "
                    "'extension_allow_remote': true to allow external URLs"
                )
            out_items.append(cleaned)
        return tuple(out_items)

    extra_css = _require_str_list("extra_css")
    extra_js = _require_str_list("extra_js")

    output_dir = (base_dir / output_dir_raw).resolve()
    if repo_root_raw == "auto":
        repo_root = _find_git_root(base_dir) or base_dir
    else:
        repo_root = (base_dir / repo_root_raw).resolve()

    return Config(
        site_title=site_title,
        site_url=site_url,
        lang=lang,
        favicon=favicon,
        description=description,
        social_image=social_image,
        nojekyll=nojekyll,
        docs_dir=docs_dir,
        output_dir=output_dir,
        repo_root=repo_root,
        exclude=exclude,
        link_style=link_style,
        url_prefix=url_prefix,
        link_map=link_map,
        link_ignore=link_ignore,
        ignore=ignore,
        baseline=baseline,
        mdx=mdx,
        foreign_syntax_warnings=foreign_syntax_warnings,
        includes=includes_cfg,
        redirects=redirects_cfg,
        cache=cache_cfg,
        external_check=external_check_cfg,
        jobs=jobs_val,
        nav_mode=nav_mode,
        nav_from=nav_from,
        nav_unlisted=nav_unlisted,
        nav_window_threshold=nav_window_threshold,
        nav_sibling_limit=nav_sibling_limit,
        source_link_mode=source_link_mode,
        remote_repo_url=remote_repo_url,
        remote_branch=remote_branch,
        editor_scheme=editor_scheme,
        autolink_code_paths=autolink_code_paths,
        wikilinks=wikilinks,
        obsidian=_require_bool(merged, "obsidian"),
        allow_html=allow_html,
        html_policy=html_policy,
        mermaid=mermaid,
        mermaid_interactive=mermaid_interactive,
        linkify=linkify,
        inline_extras=inline_extras,
        emoji=emoji,
        toc_marker=toc_marker,
        toc_depth=toc_depth,
        math=math_cfg,
        llms=llms_cfg,
        backlinks=backlinks,
        edit_url=edit_url,
        git_dates=git_dates,
        tags=tags,
        lightbox=lightbox,
        max_highlight_bytes=max_highlight_bytes,
        max_front_matter_bytes=max_front_matter_bytes,
        max_diagnostics_shown=max_diagnostics_shown,
        frontmatter=frontmatter_cfg,
        attr_lists=attr_lists,
        attr_allowlist=attr_allowlist,
        search=search_cfg,
        theme=theme_cfg,
        nav=nav_cfg,
        head_html=head_html,
        body_end_html=body_end_html,
        templates_dir=templates_dir,
        extra_css=extra_css,
        extra_js=extra_js,
        extension_allow_remote=extension_allow_remote,
        csp=csp,
        copy_markdown=copy_markdown,
        copy_markdown_max_pages=copy_markdown_max_pages,
        copy_prompt_in_markdown=copy_prompt_in_markdown,
        prompt_max_bytes=prompt_max_bytes,
        build_date=build_date,
        site_id=site_id,
        interactive_tasks=interactive_tasks,
        glossary=glossary_path,
        tables=tables_cfg,
        code_notation=code_notation_cfg,
        design_system=design_system_cfg,
        widgets=widgets_cfg,
        charts=charts_cfg,
        inline_svg=inline_svg_cfg,
        artifacts=artifacts_cfg,
        gallery=gallery_cfg,
        config_path=resolved_cfg_path,
        warnings=tuple(warnings),
    )
