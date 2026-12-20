"""JSON Schema (2020-12) generator and stability table metadata for ``md2site.config.json``."""

from __future__ import annotations

from typing import Any

from md2site.config import (
    CONTRAST_POLICIES,
    HTML_POLICIES,
    LINK_STYLES,
    NAV_FROM_MODES,
    NAV_UNLISTED_MODES,
    SOURCE_LINK_MODES,
    THEME_MODES,
    default_config_dict,
)

# Stability classification per top-level config key (Prompt 60).
CONFIG_STABILITY: dict[str, str] = {
    "allow_html": "deprecated",
    "artifacts": "stable",
    "attr_allowlist": "stable",
    "attr_lists": "stable",
    "autolink_code_paths": "stable",
    "backlinks": "stable",
    "baseline": "stable",
    "body_end_html": "stable",
    "build_date": "stable",
    "cache": "stable",
    "charts": "stable",
    "code_notation": "stable",
    "copy_markdown": "stable",
    "copy_markdown_max_pages": "stable",
    "copy_prompt_in_markdown": "stable",
    "csp": "experimental",
    "description": "stable",
    "design_system": "stable",
    "docs_dir": "stable",
    "edit_url": "stable",
    "editor_scheme": "stable",
    "emoji": "stable",
    "exclude": "stable",
    "extension_allow_remote": "stable",
    "external_check": "stable",
    "extra_css": "stable",
    "extra_js": "stable",
    "favicon": "stable",
    "foreign_syntax_warnings": "stable",
    "frontmatter": "stable",
    "gallery": "stable",
    "git_dates": "stable",
    "glossary": "stable",
    "head_html": "stable",
    "html_policy": "stable",
    "ignore": "stable",
    "includes": "stable",
    "inline_extras": "stable",
    "inline_svg": "stable",
    "interactive_tasks": "stable",
    "jobs": "experimental",
    "lang": "stable",
    "lightbox": "stable",
    "link_ignore": "stable",
    "link_map": "stable",
    "link_style": "stable",
    "linkify": "stable",
    "llms": "stable",
    "math": "stable",
    "max_diagnostics_shown": "stable",
    "max_front_matter_bytes": "stable",
    "max_highlight_bytes": "stable",
    "mdx": "experimental",
    "mermaid": "stable",
    "mermaid_interactive": "stable",
    "nav": "stable",
    "nav_from": "stable",
    "nav_mode": "stable",
    "nav_sibling_limit": "stable",
    "nav_unlisted": "stable",
    "nav_window_threshold": "stable",
    "nojekyll": "stable",
    "obsidian": "experimental",
    "output_dir": "stable",
    "prompt_max_bytes": "stable",
    "redirects": "stable",
    "remote_branch": "stable",
    "remote_repo_url": "stable",
    "repo_root": "stable",
    "search": "stable",
    "site_id": "stable",
    "site_title": "stable",
    "site_url": "stable",
    "social_image": "stable",
    "source_link_mode": "stable",
    "tables": "stable",
    "tags": "stable",
    "templates_dir": "stable",
    "theme": "stable",
    "toc_depth": "stable",
    "toc_marker": "stable",
    "url_prefix": "stable",
    "widgets": "experimental",
    "wikilinks": "stable",
}


def _infer_schema(val: Any) -> dict[str, Any]:
    if isinstance(val, bool):
        return {"type": "boolean", "default": val}
    if isinstance(val, int):
        return {"type": "integer", "default": val}
    if isinstance(val, float):
        return {"type": "number", "default": val}
    if isinstance(val, str):
        return {"type": "string", "default": val}
    if isinstance(val, list):
        return {"type": "array", "default": val}
    if isinstance(val, dict):
        return {
            "type": "object",
            "properties": {k: _infer_schema(v) for k, v in sorted(val.items())},
            "additionalProperties": True,
        }
    return {"default": val}


def build_config_json_schema() -> dict[str, Any]:
    """Return a deterministic JSON Schema (Draft 2020-12) for ``md2site.config.json``."""
    defaults = default_config_dict()
    properties: dict[str, Any] = {}
    for key in sorted(defaults):
        prop = _infer_schema(defaults[key])
        if key == "html_policy":
            prop["enum"] = sorted(HTML_POLICIES)
        elif key == "link_style":
            prop["enum"] = sorted(LINK_STYLES)
        elif key == "nav_from":
            prop["enum"] = sorted(NAV_FROM_MODES)
        elif key == "nav_unlisted":
            prop["enum"] = sorted(NAV_UNLISTED_MODES)
        elif key == "source_links":
            prop["enum"] = sorted(SOURCE_LINK_MODES)
        elif key == "default_theme":
            prop["enum"] = sorted(THEME_MODES)
        elif key == "design_system" and "properties" in prop:
            prop["properties"]["contrast_policy"]["enum"] = sorted(CONTRAST_POLICIES)
        elif key == "widgets" and "properties" in prop:
            prop["properties"]["enabled"] = {
                "oneOf": [{"type": "boolean"}, {"const": "auto"}],
                "default": "auto",
            }
        stability = CONFIG_STABILITY.get(key, "stable")
        prop["x-md2site-stability"] = stability
        properties[key] = prop

    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://github.com/Jayfraggs/md2site/docs/schema/config.schema.json",
        "title": "md2site configuration",
        "type": "object",
        "properties": properties,
        "additionalProperties": True,
    }
