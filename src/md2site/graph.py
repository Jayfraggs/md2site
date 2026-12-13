"""Pure deterministic internal link graph and reporting for md2site."""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from md2site.model import Page, Site

_HOME_OUT_REL = PurePosixPath("index.html")


@dataclass(frozen=True)
class LinkGraph:
    """Directed graph of resolved internal Markdown page links."""

    pages: tuple[PurePosixPath, ...]
    outbound: dict[PurePosixPath, tuple[PurePosixPath, ...]]
    inbound: dict[PurePosixPath, tuple[PurePosixPath, ...]]
    home_pages: frozenset[PurePosixPath] = frozenset()
    embed_edges: frozenset[tuple[PurePosixPath, PurePosixPath]] = frozenset()

    def inbound_for(self, rel: PurePosixPath) -> tuple[PurePosixPath, ...]:
        """Return sorted source page paths linking into ``rel``."""
        return self.inbound.get(rel, ())

    def outbound_for(self, rel: PurePosixPath) -> tuple[PurePosixPath, ...]:
        """Return sorted destination page paths linked from ``rel``."""
        return self.outbound.get(rel, ())

    def orphans(self, *, include_home: bool = False) -> list[PurePosixPath]:
        """Return sorted pages with zero inbound links (excluding root index unless requested)."""
        return [
            rel
            for rel in self.pages
            if not self.inbound.get(rel) and (include_home or rel not in self.home_pages)
        ]

    def dead_ends(self) -> list[PurePosixPath]:
        """Return sorted pages with zero outbound links."""
        return [rel for rel in self.pages if not self.outbound.get(rel)]

    def top_linked(self, limit: int = 10) -> list[tuple[PurePosixPath, int]]:
        """Return up to ``limit`` pages ordered by descending inbound link count then path."""
        if limit <= 0:
            return []
        ranked = sorted(
            ((rel, len(self.inbound.get(rel, ()))) for rel in self.pages),
            key=lambda item: (-item[1], item[0].as_posix()),
        )
        return ranked[:limit]


def build_link_graph(
    pages: Sequence[Page],
    edges: Iterable[tuple[PurePosixPath, PurePosixPath]],
    *,
    embed_edges: Iterable[tuple[PurePosixPath, PurePosixPath]] = (),
) -> LinkGraph:
    """Construct a deterministic :class:`LinkGraph` from pages and resolved ``(src, dst)`` pairs.

    Self-links and edges referencing unknown pages are ignored. Duplicate edges
    between the same source and destination page are collapsed.
    """
    sorted_pages = sorted(pages, key=lambda p: p.rel.as_posix())
    page_rels = tuple(p.rel for p in sorted_pages)
    valid_rels = set(page_rels)
    home_pages = frozenset(p.rel for p in sorted_pages if p.out_rel == _HOME_OUT_REL)

    out_sets: dict[PurePosixPath, set[PurePosixPath]] = {rel: set() for rel in page_rels}
    in_sets: dict[PurePosixPath, set[PurePosixPath]] = {rel: set() for rel in page_rels}
    valid_embeds: set[tuple[PurePosixPath, PurePosixPath]] = set()

    for src, dst in edges:
        if src == dst:
            continue
        if src not in valid_rels or dst not in valid_rels:
            continue
        out_sets[src].add(dst)
        in_sets[dst].add(src)

    for src, dst in embed_edges:
        if src == dst or src not in valid_rels or dst not in valid_rels:
            continue
        out_sets[src].add(dst)
        in_sets[dst].add(src)
        valid_embeds.add((src, dst))

    outbound = {rel: tuple(sorted(out_sets[rel], key=lambda p: p.as_posix())) for rel in page_rels}
    inbound = {rel: tuple(sorted(in_sets[rel], key=lambda p: p.as_posix())) for rel in page_rels}
    return LinkGraph(
        pages=page_rels,
        outbound=outbound,
        inbound=inbound,
        home_pages=home_pages,
        embed_edges=frozenset(valid_embeds),
    )


def graph_to_dict(
    site: Site,
    *,
    top_n: int = 10,
    include_home_orphans: bool = False,
) -> dict[str, Any]:
    """Serialize ``site.graph`` (building an empty-edge graph if missing) to a JSON-ready dict."""
    graph = site.graph
    if graph is None:
        graph = build_link_graph(site.pages, ())
    by_rel = {p.rel: p for p in site.pages}
    orphans = graph.orphans(include_home=include_home_orphans)
    dead_ends = graph.dead_ends()
    edge_count = sum(len(targets) for targets in graph.outbound.values())

    nodes = [
        {
            "id": rel.as_posix(),
            "title": by_rel[rel].title if rel in by_rel else rel.as_posix(),
            "out_rel": by_rel[rel].out_rel.as_posix() if rel in by_rel else rel.as_posix(),
            "in_degree": len(graph.inbound_for(rel)),
            "out_degree": len(graph.outbound_for(rel)),
            "tags": list(by_rel[rel].tags) if rel in by_rel else [],
        }
        for rel in graph.pages
    ]

    edges = [
        (
            {"source": src.as_posix(), "target": dst.as_posix(), "type": "embed"}
            if (src, dst) in graph.embed_edges
            else {"source": src.as_posix(), "target": dst.as_posix()}
        )
        for src in graph.pages
        for dst in graph.outbound_for(src)
    ]

    top_linked = [
        {
            "id": rel.as_posix(),
            "title": by_rel[rel].title if rel in by_rel else rel.as_posix(),
            "in_degree": count,
            "out_degree": len(graph.outbound_for(rel)),
        }
        for rel, count in graph.top_linked(limit=top_n)
    ]

    return {
        "schema_version": "1",
        "stats": {
            "nodes": len(graph.pages),
            "edges": edge_count,
            "orphans": len(orphans),
            "dead_ends": len(dead_ends),
        },
        "orphans": [rel.as_posix() for rel in orphans],
        "dead_ends": [rel.as_posix() for rel in dead_ends],
        "top_linked": top_linked,
        "nodes": nodes,
        "edges": edges,
    }


def graph_to_json(
    site: Site,
    *,
    top_n: int = 10,
    include_home_orphans: bool = False,
) -> str:
    """Return deterministic formatted JSON for ``site``'s internal link graph."""
    payload = graph_to_dict(
        site,
        top_n=top_n,
        include_home_orphans=include_home_orphans,
    )
    return json.dumps(payload, indent=2)


def _dot_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def graph_to_dot(site: Site, *, graph_name: str = "md2site") -> str:
    """Render ``site.graph`` in deterministic Graphviz DOT syntax."""
    graph = site.graph if site.graph is not None else build_link_graph(site.pages, ())
    by_rel = {p.rel: p for p in site.pages}
    lines = [f"digraph {graph_name} {{", "  rankdir=LR;"]
    for rel in graph.pages:
        node_id = _dot_escape(rel.as_posix())
        title = by_rel[rel].title if rel in by_rel else rel.as_posix()
        label = _dot_escape(title)
        lines.append(f'  "{node_id}" [label="{label}"];')
    for src in graph.pages:
        src_id = _dot_escape(src.as_posix())
        for dst in graph.outbound_for(src):
            dst_id = _dot_escape(dst.as_posix())
            lines.append(f'  "{src_id}" -> "{dst_id}";')
    lines.append("}")
    return "\n".join(lines) + "\n"


def format_graph_report(
    site: Site,
    *,
    show_orphans: bool = False,
    show_dead_ends: bool = False,
    top_n: int | None = None,
) -> str:
    """Format a human-readable CLI summary of the site's internal link graph."""
    graph = site.graph if site.graph is not None else build_link_graph(site.pages, ())
    by_rel = {p.rel: p for p in site.pages}
    orphans = graph.orphans()
    dead_ends = graph.dead_ends()
    edge_count = sum(len(targets) for targets in graph.outbound.values())

    lines = [
        (
            f"Link Graph: {len(graph.pages)} pages, {edge_count} edges, "
            f"{len(orphans)} orphans, {len(dead_ends)} dead ends"
        )
    ]

    if show_orphans:
        lines.append("")
        lines.append(f"Orphans ({len(orphans)}):")
        if orphans:
            for rel in orphans:
                lines.append(f"  - {rel.as_posix()}")
        else:
            lines.append("  (none)")

    if show_dead_ends:
        lines.append("")
        lines.append(f"Dead ends ({len(dead_ends)}):")
        if dead_ends:
            for rel in dead_ends:
                lines.append(f"  - {rel.as_posix()}")
        else:
            lines.append("  (none)")

    effective_top = 10 if (top_n is None and not show_orphans and not show_dead_ends) else top_n
    if effective_top is not None and effective_top > 0:
        top_items = graph.top_linked(limit=effective_top)
        if top_items:
            lines.append("")
            lines.append(f"Top linked (up to {effective_top}):")
            for rel, count in top_items:
                title = by_rel[rel].title if rel in by_rel else rel.as_posix()
                lines.append(f"  - {rel.as_posix()} ({count} inbound) — {title}")

    return "\n".join(lines)


__all__ = [
    "LinkGraph",
    "build_link_graph",
    "format_graph_report",
    "graph_to_dict",
    "graph_to_dot",
    "graph_to_json",
]
