"""Static JavaScript search index generator for offline file:// support."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from md2site.model import Site


def build_index(site: Site) -> list[dict[str, Any]]:
    """Build deterministic search index entries for all searchable non-draft pages."""
    body_chars = site.config.search.body_chars
    entries: list[dict[str, Any]] = []

    for page in sorted(site.pages, key=lambda p: p.out_rel.as_posix()):
        if page.draft:
            continue
        if page.meta.get("search") is False:
            continue

        entries.append(
            {
                "t": page.title,
                "u": page.out_rel.as_posix(),
                "h": [[h.text, h.id] for h in page.headings],
                "b": page.text[:body_chars],
            }
        )

    return entries


def render_search_index_js(entries: Sequence[dict[str, Any]]) -> str:
    """Serialize search entries into a classic-script ``window.__MD2SITE_INDEX__`` assignment."""
    raw_json = json.dumps(list(entries), ensure_ascii=False, separators=(",", ":"))
    safe_json = (
        raw_json.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    )
    return f"window.__MD2SITE_INDEX__={safe_json};"


def build_search_index_js(site: Site) -> str:
    """Build and serialize the search index JS payload for ``site``."""
    return render_search_index_js(build_index(site))
