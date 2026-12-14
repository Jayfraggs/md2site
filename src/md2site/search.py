"""Static JavaScript search index generator for offline file:// support."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from md2site.model import Page, Site
from md2site.tags import build_tag_index

SHARD_TARGET_BYTES = 200_000


@dataclass(frozen=True, slots=True)
class SearchPayloads:
    """Serialized static JS payload(s) for either monolithic or sharded search."""

    sharded: bool
    index_js: str | None
    meta_js: str | None
    body_shards: tuple[str, ...]


def quantise_in_degree(count: int) -> int:
    """Quantise raw inbound page count into 0..7 for compact ranking boost."""
    if count <= 0:
        return 0
    return min(7, count.bit_length())


def _extract_keywords(page: Page) -> list[str]:
    raw = page.meta.get("keywords")
    if not raw:
        return []
    items: list[str] = []
    if isinstance(raw, (list, tuple)):
        for x in raw:
            if isinstance(x, str):
                s = x.strip()
                if s:
                    items.append(s)
    elif isinstance(raw, str):
        parts = raw.split(",") if "," in raw else [raw]
        for x in parts:
            s = x.strip()
            if s:
                items.append(s)
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def build_index(
    site: Site,
    *,
    in_degrees: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Build deterministic search index entries for all searchable non-draft pages."""
    body_chars = site.config.search.body_chars
    entries: list[dict[str, Any]] = []

    for page in sorted(site.pages, key=lambda p: p.out_rel.as_posix()):
        if page.draft or (page.kind == "artifact" and page.hidden):
            continue
        if page.meta.get("search") is False:
            continue

        entry: dict[str, Any] = {
            "t": page.title,
            "u": page.out_rel.as_posix(),
            "h": [
                [h.text, h.id] if h.level == 2 else [h.text, h.id, h.level] for h in page.headings
            ],
            "b": page.text[:body_chars],
        }
        if site.config.tags and page.tags:
            tags = [t.strip() for t in page.tags if t.strip()]
            if tags:
                entry["k"] = tags
        if page.aliases:
            aliases = [a.strip() for a in page.aliases if a.strip()]
            if aliases:
                entry["a"] = aliases
        keywords = _extract_keywords(page)
        if keywords:
            entry["w"] = keywords
        status_val = page.meta.get("status")
        if isinstance(status_val, str) and status_val.strip():
            entry["s"] = status_val.strip()
        owner_val = (
            page.meta.get("owner")
            if page.meta.get("owner") is not None
            else page.meta.get("author")
        )
        if isinstance(owner_val, str) and owner_val.strip():
            entry["o"] = owner_val.strip()
        raw_in = 0
        if in_degrees is not None:
            raw_in = in_degrees.get(page.rel.as_posix(), 0)
        elif site.graph is not None:
            raw_in = len(site.graph.inbound_for(page.rel))
        q_in = quantise_in_degree(raw_in)
        if q_in > 0:
            entry["d"] = q_in
        entries.append(entry)

    if site.config.tags and any(p.tags for p in site.pages):
        tag_index = build_tag_index(site.pages, site.config, [])
        if tag_index.tags:
            if tag_index.index_out_rel is not None:
                entries.append(
                    {
                        "t": "Tags",
                        "u": tag_index.index_out_rel.as_posix(),
                        "h": [],
                        "b": " ".join(info.name for info in tag_index.tags)[:body_chars],
                    }
                )
            for info in tag_index.tags:
                entries.append(
                    {
                        "t": f"Tag: {info.name}",
                        "u": info.out_rel.as_posix(),
                        "h": [],
                        "b": " ".join(p.title for p in info.pages)[:body_chars],
                        "k": [info.name],
                    }
                )

    return entries


def _safe_js_json(obj: Any) -> str:
    raw_json = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return raw_json.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def render_search_index_js(entries: Sequence[dict[str, Any]]) -> str:
    """Serialize search entries into a classic-script ``window.__MD2SITE_INDEX__`` assignment."""
    return f"window.__MD2SITE_INDEX__={_safe_js_json(list(entries))};"


def _payload_bytes(entries: Sequence[dict[str, Any]]) -> tuple[str, int]:
    js = render_search_index_js(entries)
    return js, len(js.encode("utf-8"))


def _bound_entry_list(
    entries: list[dict[str, Any]], max_index_bytes: int
) -> tuple[list[dict[str, Any]], str]:
    js, size = _payload_bytes(entries)
    if max_index_bytes <= 0 or size <= max_index_bytes:
        return entries, js

    # Stage 1: preserve titles, URLs, and headings; binary-search uniform body char limit.
    no_body = [{**e, "b": ""} for e in entries]
    js_no_body, size_no_body = _payload_bytes(no_body)
    if size_no_body <= max_index_bytes:
        low = 0
        high = max((len(e["b"]) for e in entries), default=0)
        best_entries = no_body
        best_js = js_no_body
        while low <= high:
            mid = (low + high) // 2
            candidate = [{**e, "b": e["b"][:mid]} for e in entries]
            cand_js, cand_size = _payload_bytes(candidate)
            if cand_size <= max_index_bytes:
                best_entries = candidate
                best_js = cand_js
                low = mid + 1
            else:
                high = mid - 1
        return best_entries, best_js

    # Stage 2: strip headings if metadata alone exceeds budget.
    no_headings = [{"t": e["t"], "u": e["u"], "h": [], "b": ""} for e in entries]
    js_min, size_min = _payload_bytes(no_headings)
    if size_min <= max_index_bytes:
        return no_headings, js_min

    # Stage 3: binary-search maximum count of entries that fits within max_index_bytes.
    low = 0
    high = len(no_headings)
    best_entries = []
    best_js = "window.__MD2SITE_INDEX__=[];"
    while low <= high:
        mid = (low + high) // 2
        sliced = no_headings[:mid]
        cand_js, cand_size = _payload_bytes(sliced)
        if cand_size <= max_index_bytes:
            best_entries = sliced
            best_js = cand_js
            low = mid + 1
        else:
            high = mid - 1
    return best_entries, best_js


def _bound_entries(entries: list[dict[str, Any]], max_index_bytes: int) -> str:
    _, js = _bound_entry_list(entries, max_index_bytes)
    return js


def build_search_index_js(site: Site) -> str:
    """Build and serialize the search index JS payload for ``site``."""
    entries = build_index(site)
    return _bound_entries(entries, site.config.search.max_index_bytes)


def _pack_body_shards(
    entries: Sequence[dict[str, Any]],
    *,
    target_bytes: int = SHARD_TARGET_BYTES,
) -> tuple[str, ...]:
    shards: list[str] = []
    cur_json_items: list[str] = []
    cur_start = 0
    cur_bytes = 64
    shard_idx = 0

    def _flush(start: int, items: list[str], idx: int) -> str:
        joined = ",".join(items)
        return (
            f"(window.__MD2SITE_SHARDS__=window.__MD2SITE_SHARDS__||{{}})"
            f'[{idx}]={{"s":{start},"b":[{joined}]}};'
        )

    for pos, entry in enumerate(entries):
        item_js = _safe_js_json(entry["b"])
        item_len = (len(item_js) if item_js.isascii() else len(item_js.encode("utf-8"))) + 1
        if cur_json_items and cur_bytes + item_len > target_bytes:
            shards.append(_flush(cur_start, cur_json_items, shard_idx))
            shard_idx += 1
            cur_start = pos
            cur_json_items = [item_js]
            cur_bytes = 64 + item_len
        else:
            cur_json_items.append(item_js)
            cur_bytes += item_len

    if cur_json_items:
        shards.append(_flush(cur_start, cur_json_items, shard_idx))

    return tuple(shards)


def build_search_payloads(
    site: Site,
    *,
    in_degrees: dict[str, int] | None = None,
) -> SearchPayloads:
    """Build monolithic or sharded search payloads according to ``shard_threshold_bytes``."""
    raw_entries = build_index(site, in_degrees=in_degrees)
    bounded, full_js = _bound_entry_list(raw_entries, site.config.search.max_index_bytes)
    threshold = site.config.search.shard_threshold_bytes
    if threshold <= 0 or len(full_js.encode("utf-8")) <= threshold:
        return SearchPayloads(sharded=False, index_js=full_js, meta_js=None, body_shards=())

    shards = _pack_body_shards(bounded, target_bytes=SHARD_TARGET_BYTES)
    meta_entries = [
        {k: e[k] for k in ("t", "u", "h", "k", "a", "w", "d") if k in e} for e in bounded
    ]
    meta_obj = {"shards": len(shards), "entries": meta_entries}
    meta_js = f"window.__MD2SITE_META__={_safe_js_json(meta_obj)};"
    return SearchPayloads(
        sharded=True,
        index_js=None,
        meta_js=meta_js,
        body_shards=shards,
    )
