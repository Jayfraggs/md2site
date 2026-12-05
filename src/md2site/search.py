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


def _payload_bytes(entries: Sequence[dict[str, Any]]) -> tuple[str, int]:
    js = render_search_index_js(entries)
    return js, len(js.encode("utf-8"))


def _bound_entries(entries: list[dict[str, Any]], max_index_bytes: int) -> str:
    js, size = _payload_bytes(entries)
    if max_index_bytes <= 0 or size <= max_index_bytes:
        return js

    # Stage 1: preserve titles, URLs, and headings; binary-search uniform body char limit.
    no_body = [{**e, "b": ""} for e in entries]
    js_no_body, size_no_body = _payload_bytes(no_body)
    if size_no_body <= max_index_bytes:
        low = 0
        high = max((len(e["b"]) for e in entries), default=0)
        best_js = js_no_body
        while low <= high:
            mid = (low + high) // 2
            candidate = [{**e, "b": e["b"][:mid]} for e in entries]
            cand_js, cand_size = _payload_bytes(candidate)
            if cand_size <= max_index_bytes:
                best_js = cand_js
                low = mid + 1
            else:
                high = mid - 1
        return best_js

    # Stage 2: strip headings if metadata alone exceeds budget.
    no_headings = [{"t": e["t"], "u": e["u"], "h": [], "b": ""} for e in entries]
    js_min, size_min = _payload_bytes(no_headings)
    if size_min <= max_index_bytes:
        return js_min

    # Stage 3: binary-search maximum count of entries that fits within max_index_bytes.
    low = 0
    high = len(no_headings)
    best_js = "window.__MD2SITE_INDEX__=[];"
    while low <= high:
        mid = (low + high) // 2
        cand_js, cand_size = _payload_bytes(no_headings[:mid])
        if cand_size <= max_index_bytes:
            best_js = cand_js
            low = mid + 1
        else:
            high = mid - 1
    return best_js


def build_search_index_js(site: Site) -> str:
    """Build and serialize the search index JS payload for ``site``."""
    entries = build_index(site)
    return _bound_entries(entries, site.config.search.max_index_bytes)
