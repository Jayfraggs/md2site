"""Navigation tree builder, sorting, breadcrumbs, and prev/next ordering."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Sequence
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from md2site.diagnostics import MD2S001, suggest_match
from md2site.model import Diagnostic, NavNode, Page
from md2site.titles import humanize

if TYPE_CHECKING:
    from md2site.config import NavConfigEntry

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


def _index_visible_dirs(
    visible: Sequence[Page],
) -> tuple[dict[PurePosixPath, list[Page]], dict[PurePosixPath, set[PurePosixPath]]]:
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
    return pages_by_dir, subdirs_by_dir


def _build_auto_children(
    dir_rel: PurePosixPath,
    pages_by_dir: dict[PurePosixPath, list[Page]],
    subdirs_by_dir: dict[PurePosixPath, set[PurePosixPath]],
) -> list[NavNode]:
    items: list[tuple[tuple[float, float, str, int, str], NavNode]] = []

    for page in sorted(pages_by_dir.get(dir_rel, []), key=lambda p: p.rel.as_posix()):
        if page.out_rel.name == "index.html":
            # Index page serves as its folder's landing link, not a child.
            continue
        node = NavNode(label=page.title, page=page, children=[], is_dir=False)
        items.append((_sort_key(node, page.rel.stem), node))

    for sub_rel in sorted(subdirs_by_dir.get(dir_rel, set()), key=lambda p: p.as_posix()):
        sub_node = _build_auto_dir_node(sub_rel, pages_by_dir, subdirs_by_dir)
        if sub_node is not None:
            items.append((_sort_key(sub_node, sub_rel.name), sub_node))

    items.sort(key=lambda pair: pair[0])
    return [pair[1] for pair in items]


def _build_auto_dir_node(
    sub_rel: PurePosixPath,
    pages_by_dir: dict[PurePosixPath, list[Page]],
    subdirs_by_dir: dict[PurePosixPath, set[PurePosixPath]],
) -> NavNode | None:
    sub_index: Page | None = None
    for candidate in pages_by_dir.get(sub_rel, []):
        if candidate.out_rel == sub_rel / "index.html":
            sub_index = candidate
            break
    children = _build_auto_children(sub_rel, pages_by_dir, subdirs_by_dir)
    if sub_index is None and not children:
        return None
    label = sub_index.title if sub_index is not None else humanize(sub_rel.name)
    return NavNode(
        label=label,
        page=sub_index,
        children=children,
        is_dir=True,
        dir_rel=sub_rel,
    )


def build_nav(pages: list[Page]) -> list[NavNode]:
    """Build the sorted, hierarchical navigation tree from scanned pages."""
    visible = [p for p in pages if not p.hidden]
    pages_by_dir, subdirs_by_dir = _index_visible_dirs(visible)

    root_dir = PurePosixPath(".")
    top_nodes = _build_auto_children(root_dir, pages_by_dir, subdirs_by_dir)

    root_index: Page | None = None
    for candidate in pages_by_dir.get(root_dir, []):
        if candidate.out_rel == PurePosixPath("index.html"):
            root_index = candidate
            break

    if root_index is not None:
        root_node = NavNode(label=root_index.title, page=root_index, children=[], is_dir=False)
        return [root_node, *top_nodes]
    return top_nodes


def resolve_nav(
    pages: Sequence[Page],
    nav_config: Sequence[NavConfigEntry] | None = None,
    *,
    config_file: str = "md2site.config.json",
) -> tuple[list[NavNode], list[Diagnostic]]:
    """Build navigation using explicit ``nav_config`` when provided, else auto-discovery."""
    if nav_config is None:
        return build_nav(list(pages)), []

    pages_by_rel: dict[str, Page] = {p.rel.as_posix(): p for p in pages}
    visible = [p for p in pages if not p.hidden]
    pages_by_dir, subdirs_by_dir = _index_visible_dirs(visible)

    all_dirs: set[PurePosixPath] = set()
    for p in pages:
        curr = p.rel.parent
        while curr != PurePosixPath("."):
            all_dirs.add(curr)
            curr = curr.parent

    dir_candidates = sorted(f"{d.as_posix()}/" for d in all_dirs)
    page_candidates = sorted(pages_by_rel)
    diags: list[Diagnostic] = []

    def _build_entries(entries: Sequence[NavConfigEntry]) -> list[NavNode]:
        nodes: list[NavNode] = []
        for entry in entries:
            if entry.is_dir_auto:
                assert entry.path is not None
                sub_rel = PurePosixPath(entry.path)
                dir_node = _build_auto_dir_node(sub_rel, pages_by_dir, subdirs_by_dir)
                if dir_node is not None:
                    nodes.append(dir_node)
                elif sub_rel not in all_dirs:
                    raw_target = f"{entry.path}/"
                    diags.append(
                        Diagnostic(
                            level="warning",
                            code=MD2S001,
                            file=config_file,
                            line=None,
                            message=f"Nav directory not found: {raw_target}",
                            target=raw_target,
                            suggestion=suggest_match(raw_target, dir_candidates),
                        )
                    )
                continue

            is_section = entry.has_children or entry.path is None
            if is_section:
                sec_page: Page | None = None
                if entry.path is not None:
                    matched = pages_by_rel.get(entry.path)
                    if matched is None:
                        diags.append(
                            Diagnostic(
                                level="warning",
                                code=MD2S001,
                                file=config_file,
                                line=None,
                                message=f"Nav page target not found: {entry.path}",
                                target=entry.path,
                                suggestion=suggest_match(entry.path, page_candidates),
                            )
                        )
                    elif not matched.hidden:
                        sec_page = matched

                child_nodes = _build_entries(entry.children)
                if entry.label is not None:
                    label = entry.label
                elif sec_page is not None:
                    label = sec_page.title
                elif entry.path is not None:
                    p_rel = PurePosixPath(entry.path)
                    raw_part = (
                        p_rel.parent.name
                        if p_rel.name.lower()
                        in (
                            "index.md",
                            "index.mdx",
                            "index.markdown",
                            "readme.md",
                            "readme.mdx",
                            "readme.markdown",
                        )
                        and p_rel.parent != PurePosixPath(".")
                        else p_rel.stem
                    )
                    label = humanize(raw_part)
                else:
                    label = ""
                sec_dir_rel: PurePosixPath | None = None
                if sec_page is not None and sec_page.out_rel.name == "index.html":
                    sec_dir_rel = sec_page.out_rel.parent
                elif entry.path is not None:
                    sec_dir_rel = PurePosixPath(entry.path).parent
                nodes.append(
                    NavNode(
                        label=label,
                        page=sec_page,
                        children=child_nodes,
                        is_dir=True,
                        dir_rel=sec_dir_rel,
                    )
                )
                continue

            assert entry.path is not None
            leaf = pages_by_rel.get(entry.path)
            if leaf is None:
                diags.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S001,
                        file=config_file,
                        line=None,
                        message=f"Nav page target not found: {entry.path}",
                        target=entry.path,
                        suggestion=suggest_match(entry.path, page_candidates),
                    )
                )
                continue
            if leaf.hidden:
                continue
            leaf_label = entry.label if entry.label is not None else leaf.title
            nodes.append(NavNode(label=leaf_label, page=leaf, children=[], is_dir=False))
        return nodes

    return _build_entries(nav_config), diags


def flatten(nav: Sequence[NavNode]) -> list[Page]:
    """Flatten the navigation tree in depth-first document order."""
    ordered: list[Page] = []
    for node in nav:
        if node.page is not None:
            ordered.append(node.page)
        if node.children:
            ordered.extend(flatten(node.children))
    return ordered


def build_nav_breadcrumbs_map(
    nav: Sequence[NavNode],
) -> dict[PurePosixPath, list[tuple[str, Page | None]]]:
    """Precompute ``page.rel -> [(label, page), ...]`` breadcrumbs in a single O(N) pass."""
    result: dict[PurePosixPath, list[tuple[str, Page | None]]] = {}

    def _walk(nodes: Sequence[NavNode], prefix: list[tuple[str, Page | None]]) -> None:
        for node in nodes:
            step = (node.label, node.page)
            trail = [*prefix, step]
            if node.page is not None and node.page.rel not in result:
                result[node.page.rel] = trail
            if node.children:
                _walk(node.children, trail)

    _walk(nav, [])
    return result


def build_nav_labels_map(nav: Sequence[NavNode]) -> dict[PurePosixPath, str]:
    """Map each navigable page path to its primary navigation label."""
    labels: dict[PurePosixPath, str] = {}

    def _walk(nodes: Sequence[NavNode]) -> None:
        for node in nodes:
            if node.page is not None and node.page.rel not in labels and node.label:
                labels[node.page.rel] = node.label
            if node.children:
                _walk(node.children)

    _walk(nav)
    return labels


def build_nav_out_trails_map(
    nav: Sequence[NavNode],
) -> dict[PurePosixPath, list[tuple[str, PurePosixPath | None]]]:
    """Precompute ``page.rel -> [(label, out_rel_or_none), ...]`` including synthetic sections."""
    result: dict[PurePosixPath, list[tuple[str, PurePosixPath | None]]] = {}

    def _walk(nodes: Sequence[NavNode], prefix: list[tuple[str, PurePosixPath | None]]) -> None:
        for node in nodes:
            target_out = node.page.out_rel if node.page is not None else node.section_out_rel
            step = (node.label, target_out)
            trail = [*prefix, step]
            if node.page is not None and node.page.rel not in result:
                result[node.page.rel] = trail
            if node.children:
                _walk(node.children, trail)

    _walk(nav, [])
    return result


def _find_nav_trail(
    nav: Sequence[NavNode], target_rel: PurePosixPath
) -> list[tuple[str, Page | None]]:
    for node in nav:
        if node.page is not None and node.page.rel == target_rel:
            return [(node.label, node.page)]
        if node.children:
            sub_trail = _find_nav_trail(node.children, target_rel)
            if sub_trail:
                return [(node.label, node.page), *sub_trail]
    return []


def breadcrumbs(
    nav: Sequence[NavNode],
    page: Page,
    *,
    trails_map: dict[PurePosixPath, list[tuple[str, Page | None]]] | None = None,
) -> list[tuple[str, Page | None]]:
    """Return breadcrumb ``(label, page)`` trail from root to ``page``."""
    if trails_map is not None:
        cached = trails_map.get(page.rel)
        if cached is not None:
            return cached
    else:
        trail = _find_nav_trail(nav, page.rel)
        if trail:
            return trail

    # Fallback for hidden pages not present in nav: walk matching directory nodes.
    parts = page.rel.parent.parts
    acc: list[tuple[str, Page | None]] = []
    nodes: Sequence[NavNode] = nav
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
