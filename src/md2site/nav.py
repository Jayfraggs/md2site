"""Navigation tree builder, sorting, breadcrumbs, and prev/next ordering."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import PurePosixPath

from md2site.model import NavNode, Page
from md2site.titles import humanize

_NUMERIC_PREFIX_RE = re.compile(r"^(\d+)[_\-. ]+")


def _numeric_prefix(name: str) -> float:
    match = _NUMERIC_PREFIX_RE.match(name)
    if match:
        return float(int(match.group(1)))
    return float("inf")


def _sort_key(node: NavNode, raw_name: str) -> tuple[float, float, str, int, str]:
    order = (
        node.page.order if node.page is not None and node.page.order is not None else float("inf")
    )
    prefix = _numeric_prefix(raw_name)
    kind_rank = 0 if node.is_dir else 1
    return (order, prefix, raw_name.lower(), kind_rank, raw_name)


def build_nav(pages: list[Page]) -> list[NavNode]:
    """Build the sorted, hierarchical navigation tree from scanned pages."""
    visible = [p for p in pages if not p.hidden]

    pages_by_dir: dict[PurePosixPath, list[Page]] = defaultdict(list)
    subdirs_by_dir: dict[PurePosixPath, set[PurePosixPath]] = defaultdict(set)

    for page in visible:
        parent = page.rel.parent
        pages_by_dir[parent].append(page)
        curr = parent
        while curr != PurePosixPath("."):
            anc = curr.parent
            subdirs_by_dir[anc].add(curr)
            curr = anc

    def _build_children(dir_rel: PurePosixPath) -> list[NavNode]:
        items: list[tuple[tuple[float, float, str, int, str], NavNode]] = []

        for page in sorted(pages_by_dir.get(dir_rel, []), key=lambda p: p.rel.as_posix()):
            if page.out_rel.name == "index.html":
                # Index page serves as its folder's landing link, not a child.
                continue
            node = NavNode(label=page.title, page=page, children=[], is_dir=False)
            items.append((_sort_key(node, page.rel.stem), node))

        for sub_rel in sorted(subdirs_by_dir.get(dir_rel, set()), key=lambda p: p.as_posix()):
            sub_index: Page | None = None
            for candidate in pages_by_dir.get(sub_rel, []):
                if candidate.out_rel == sub_rel / "index.html":
                    sub_index = candidate
                    break
            children = _build_children(sub_rel)
            if sub_index is None and not children:
                continue
            label = sub_index.title if sub_index is not None else humanize(sub_rel.name)
            sub_node = NavNode(
                label=label,
                page=sub_index,
                children=children,
                is_dir=True,
            )
            items.append((_sort_key(sub_node, sub_rel.name), sub_node))

        items.sort(key=lambda pair: pair[0])
        return [pair[1] for pair in items]

    root_dir = PurePosixPath(".")
    top_nodes = _build_children(root_dir)

    root_index: Page | None = None
    for candidate in pages_by_dir.get(root_dir, []):
        if candidate.out_rel == PurePosixPath("index.html"):
            root_index = candidate
            break

    if root_index is not None:
        root_node = NavNode(label=root_index.title, page=root_index, children=[], is_dir=False)
        return [root_node, *top_nodes]
    return top_nodes


def flatten(nav: list[NavNode]) -> list[Page]:
    """Flatten the navigation tree in depth-first document order."""
    ordered: list[Page] = []
    for node in nav:
        if node.page is not None:
            ordered.append(node.page)
        if node.children:
            ordered.extend(flatten(node.children))
    return ordered


def _find_nav_trail(nav: list[NavNode], target_rel: PurePosixPath) -> list[tuple[str, Page | None]]:
    for node in nav:
        if node.page is not None and node.page.rel == target_rel:
            return [(node.label, node.page)]
        if node.children:
            sub_trail = _find_nav_trail(node.children, target_rel)
            if sub_trail:
                return [(node.label, node.page), *sub_trail]
    return []


def breadcrumbs(nav: list[NavNode], page: Page) -> list[tuple[str, Page | None]]:
    """Return breadcrumb ``(label, page)`` trail from root to ``page``."""
    trail = _find_nav_trail(nav, page.rel)
    if trail:
        return trail

    # Fallback for hidden pages not present in nav: walk matching directory nodes.
    parts = page.rel.parent.parts
    acc: list[tuple[str, Page | None]] = []
    nodes = nav
    for depth in range(len(parts)):
        prefix = PurePosixPath(*parts[: depth + 1])
        matched_node: NavNode | None = None
        for node in nodes:
            if not node.is_dir:
                continue
            if node.page is not None and node.page.rel.parent == prefix:
                matched_node = node
                break
            if any(
                child.page is not None and child.page.rel.parent == prefix
                for child in node.children
            ):
                matched_node = node
                break
        if matched_node is None:
            acc.append((humanize(parts[depth]), None))
            nodes = []
        else:
            acc.append((matched_node.label, matched_node.page))
            nodes = matched_node.children
    acc.append((page.title, page))
    return acc
