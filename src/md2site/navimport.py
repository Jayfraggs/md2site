"""Import external navigation files (``SUMMARY.md``, ``mkdocs.yml``, ``_sidebar.md``)."""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

from md2site.aliases import AliasTable, build_alias_table, normalize_alias_key
from md2site.config import Config
from md2site.diagnostics import MD2S020, suggest_match
from md2site.frontmatter import split_front_matter
from md2site.model import AssetCopy, Diagnostic, NavNode, Page
from md2site.nav import _build_auto_children, _index_visible_dirs

_EXCLUDE_DIRS = frozenset({".git", "node_modules", ".venv", "__pycache__"})


def _is_within(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


_INDEX_NAMES = (
    "index.md",
    "index.mdx",
    "index.markdown",
    "readme.md",
    "readme.mdx",
    "readme.markdown",
)


@dataclass
class _RawNavEntry:
    kind: str  # "item" | "sep" | "header"
    label: str
    target: str | None
    line: int
    children: list[_RawNavEntry] = field(default_factory=list)


@dataclass(frozen=True)
class ImportedNavResult:
    """Result of resolving configured/auto-discovered navigation."""

    nav: list[NavNode]
    diagnostics: tuple[Diagnostic, ...]
    nav_source: Path | None
    nav_source_kind: str  # "config" | "mkdocs" | "summary" | "sidebar" | "none" | "missing"
    unlisted_count: int
    extra_assets: tuple[AssetCopy, ...] = ()


def _norm_posix(s: str) -> str:
    return s.strip().replace("\\", "/")


def _mkdocs_extract_docs_dir_hint(yml_path: Path) -> str | None:
    """Scan column-0 ``docs_dir:`` scalar in ``mkdocs.yml`` without parsing full YAML."""
    try:
        raw = yml_path.read_bytes().decode("utf-8-sig", errors="replace")
    except OSError:
        return None
    for line in raw.replace("\r\n", "\n").splitlines():
        if not line or line[0].isspace() or line.lstrip().startswith("#"):
            continue
        if line.startswith("docs_dir:"):
            val = line[9:].strip()
            hash_pos = val.find(" #")
            if hash_pos != -1:
                val = val[:hash_pos].strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
                val = val[1:-1]
            return val.strip() or None
    return None


def _mkdocs_matches_docs_dir(yml_path: Path, docs_res: Path) -> bool:
    yml_dir = yml_path.parent.resolve()
    if yml_dir == docs_res:
        return True
    hint = _mkdocs_extract_docs_dir_hint(yml_path)
    rel_hint = hint if hint is not None else "docs"
    try:
        return (yml_dir / rel_hint).resolve() == docs_res
    except OSError:
        return False


def _display_nav_path(nav_path: Path, config: Config) -> str:
    res = nav_path.resolve()
    for base in (config.docs_dir.resolve(), config.repo_root.resolve()):
        try:
            return res.relative_to(base).as_posix()
        except ValueError:
            continue
    return res.name


def resolve_nav_source(config: Config) -> tuple[str, Path | None, tuple[Diagnostic, ...]]:
    """Select the active navigation source following PRD §3 precedence."""
    cfg_label = config.config_path.name if config.config_path is not None else "md2site.config.json"

    if config.nav is not None:
        return "config", None, ()

    mode = config.nav_from.strip()
    if mode == "none":
        return "none", None, ()

    docs_res = config.docs_dir.resolve()
    repo_res = config.repo_root.resolve()

    if mode == "auto":
        for cand in (docs_res / "mkdocs.yml", docs_res / "mkdocs.yaml"):
            if cand.is_file() and _mkdocs_matches_docs_dir(cand, docs_res):
                return "mkdocs", cand.resolve(), ()
        parent_dir = docs_res.parent
        for cand in (parent_dir / "mkdocs.yml", parent_dir / "mkdocs.yaml"):
            if cand.is_file() and _mkdocs_matches_docs_dir(cand, docs_res):
                return "mkdocs", cand.resolve(), ()
        if repo_res != docs_res and repo_res != parent_dir:
            for cand in (repo_res / "mkdocs.yml", repo_res / "mkdocs.yaml"):
                if cand.is_file() and _mkdocs_matches_docs_dir(cand, docs_res):
                    return "mkdocs", cand.resolve(), ()
        sum_p = docs_res / "SUMMARY.md"
        if sum_p.is_file():
            return "summary", sum_p.resolve(), ()
        sb_p = docs_res / "_sidebar.md"
        if sb_p.is_file():
            return "sidebar", sb_p.resolve(), ()
        return "none", None, ()

    if mode == "summary":
        sum_p = docs_res / "SUMMARY.md"
        if sum_p.is_file():
            return "summary", sum_p.resolve(), ()
        return (
            "missing",
            None,
            (
                Diagnostic(
                    level="warning",
                    code=MD2S020,
                    file=cfg_label,
                    line=None,
                    message="Configured nav_from='summary' but SUMMARY.md was not found",
                    target="SUMMARY.md",
                ),
            ),
        )

    if mode == "mkdocs":
        candidates = (
            docs_res / "mkdocs.yml",
            docs_res / "mkdocs.yaml",
            docs_res.parent / "mkdocs.yml",
            docs_res.parent / "mkdocs.yaml",
            repo_res / "mkdocs.yml",
            repo_res / "mkdocs.yaml",
        )
        for cand in candidates:
            if cand.is_file():
                return "mkdocs", cand.resolve(), ()
        return (
            "missing",
            None,
            (
                Diagnostic(
                    level="warning",
                    code=MD2S020,
                    file=cfg_label,
                    line=None,
                    message="Configured nav_from='mkdocs' but mkdocs.yml was not found",
                    target="mkdocs.yml",
                ),
            ),
        )

    if mode == "sidebar":
        sb_p = docs_res / "_sidebar.md"
        if sb_p.is_file():
            return "sidebar", sb_p.resolve(), ()
        return (
            "missing",
            None,
            (
                Diagnostic(
                    level="warning",
                    code=MD2S020,
                    file=cfg_label,
                    line=None,
                    message="Configured nav_from='sidebar' but _sidebar.md was not found",
                    target="_sidebar.md",
                ),
            ),
        )

    # Custom file path
    rel_norm = _norm_posix(mode)
    saw_escape = False
    for base in (docs_res, repo_res):
        try:
            cand = (base / rel_norm).resolve()
        except OSError:
            continue
        if not (_is_within(cand, repo_res) or _is_within(cand, docs_res)):
            saw_escape = True
            continue
        if cand.is_file():
            kind = "mkdocs" if cand.suffix.lower() in (".yml", ".yaml") else "summary"
            return kind, cand, ()

    msg = (
        f"Configured nav_from path '{mode}' escapes repo_root"
        if saw_escape
        else f"Configured nav_from file '{mode}' was not found"
    )
    return (
        "missing",
        None,
        (
            Diagnostic(
                level="warning",
                code=MD2S020,
                file=cfg_label,
                line=None,
                message=msg,
                target=mode,
            ),
        ),
    )


def active_nav_page_file(config: Config) -> Path | None:
    """Return resolved nav file path inside ``docs_dir`` that should not be built as a page."""
    kind, path, _ = resolve_nav_source(config)
    if path is None or kind not in ("summary", "sidebar"):
        return None
    if path.suffix.lower() not in (".md", ".mdx", ".markdown"):
        return None
    return path


def _is_hr_separator(stripped: str) -> bool:
    if len(stripped) < 3:
        return False
    chars = [c for c in stripped if not c.isspace()]
    return len(chars) >= 3 and len(set(chars)) == 1 and chars[0] in ("-", "*", "_")


def _parse_markdown_link(text: str) -> tuple[str, str] | None:
    """Parse ``[label](dest)`` or ``[label](<dest> ...)`` linearly without regex."""
    s = text.strip()
    if not s.startswith("["):
        return None
    n = len(s)
    i = 1
    depth = 1
    label_chars: list[str] = []
    while i < n and depth > 0:
        ch = s[i]
        if ch == "\\" and i + 1 < n:
            label_chars.append(s[i + 1])
            i += 2
            continue
        if ch == "[":
            depth += 1
            label_chars.append(ch)
        elif ch == "]":
            depth -= 1
            if depth > 0:
                label_chars.append(ch)
        else:
            label_chars.append(ch)
        i += 1
    if depth != 0:
        return None
    label = "".join(label_chars).strip()
    if not label:
        label = ""

    rest = s[i:].lstrip(" \t")
    if not rest.startswith("("):
        return None
    rest = rest[1:].lstrip(" \t")
    if rest.startswith("<"):
        close_angle = rest.find(">", 1)
        if close_angle == -1:
            return None
        dest = rest[1:close_angle].strip()
        after = rest[close_angle + 1 :].strip()
        if not after.endswith(")"):
            return None
        return label, dest

    # Track balanced parens for bare URLs like foo_(bar).md and optional "title"
    p_depth = 1
    j = 0
    rlen = len(rest)
    in_quote = ""
    while j < rlen and p_depth > 0:
        rc = rest[j]
        if in_quote:
            if rc == "\\" and j + 1 < rlen:
                j += 2
                continue
            if rc == in_quote:
                in_quote = ""
        else:
            if rc in ('"', "'"):
                in_quote = rc
            elif rc == "(":
                p_depth += 1
            elif rc == ")":
                p_depth -= 1
                if p_depth == 0:
                    break
        j += 1
    if p_depth != 0:
        return None
    inner = rest[:j].strip()
    if not inner:
        return label, ""
    # Strip optional trailing title: path "Title" or path 'Title'
    dest_parts = inner.split(None, 1)
    if len(dest_parts) == 2 and dest_parts[1].lstrip().startswith(('"', "'")):
        dest = dest_parts[0]
    else:
        dest = inner
    return label, dest


def _split_body_keeping_line_numbers(raw_text: str) -> tuple[list[str], int]:
    """Normalize line endings, strip optional front matter, and return ``(lines, offset)``."""
    norm = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    _, body, body_offset, _ = split_front_matter(norm)
    return body.splitlines(), body_offset


def parse_summary_or_sidebar(
    raw_text: str,
    *,
    nav_display_file: str,
    is_summary: bool = True,
) -> tuple[list[_RawNavEntry], list[Diagnostic]]:
    """Parse ``SUMMARY.md`` or ``_sidebar.md`` into ``_RawNavEntry`` trees linearly."""
    lines, body_offset = _split_body_keeping_line_numbers(raw_text)
    root_items: list[_RawNavEntry] = []
    list_stack: list[tuple[int, list[_RawNavEntry]]] = []
    diags: list[Diagnostic] = []

    in_fence = False
    fence_char = ""
    fence_len = 0
    in_comment = False
    saw_nav_items = False

    for idx, raw_line in enumerate(lines, start=1):
        lineno = idx + body_offset
        s_left = raw_line.lstrip(" \t")

        if in_comment:
            end_c = s_left.find("-->")
            if end_c != -1:
                in_comment = False
                s_left = s_left[end_c + 3 :].lstrip(" \t")
                if not s_left:
                    continue
            else:
                continue

        if s_left.startswith("<!--"):
            end_c = s_left.find("-->", 4)
            if end_c == -1:
                in_comment = True
                continue
            s_left = s_left[end_c + 3 :].lstrip(" \t")
            if not s_left:
                continue

        # Code fences inside SUMMARY.md
        if s_left.startswith(("```", "~~~")):
            ch = s_left[0]
            cnt = 0
            while cnt < len(s_left) and s_left[cnt] == ch:
                cnt += 1
            if not in_fence:
                in_fence = True
                fence_char = ch
                fence_len = cnt
                continue
            if ch == fence_char and cnt >= fence_len and not s_left[cnt:].strip():
                in_fence = False
                fence_char = ""
                fence_len = 0
                continue
        if in_fence:
            continue

        stripped = s_left.strip()
        if not stripped:
            continue

        # Horizontal rule separator ---
        if _is_hr_separator(stripped):
            root_items.append(_RawNavEntry(kind="sep", label="", target=None, line=lineno))
            list_stack.clear()
            saw_nav_items = True
            continue

        # Part heading `# Part Title` (only at column <= 3 without bullet)
        leading_len = len(raw_line) - len(s_left)
        if leading_len <= 3 and s_left.startswith("#"):
            hashes = 0
            while hashes < len(s_left) and s_left[hashes] == "#":
                hashes += 1
            if hashes <= 6 and hashes < len(s_left) and s_left[hashes] in (" ", "\t"):
                h_title = s_left[hashes:].strip().rstrip("#").strip()
                if h_title:
                    if is_summary and not saw_nav_items and h_title.lower() == "summary":
                        continue
                    root_items.append(
                        _RawNavEntry(kind="header", label=h_title, target=None, line=lineno)
                    )
                    list_stack.clear()
                    saw_nav_items = True
                continue

        # Bullet list item `- ...`, `* ...`, `+ ...`
        if len(s_left) >= 2 and s_left[0] in ("-", "*", "+") and s_left[1] in (" ", "\t"):
            leading_ws = raw_line[:leading_len]
            if " " in leading_ws and "\t" in leading_ws:
                diags.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S020,
                        file=nav_display_file,
                        line=lineno,
                        message="Mixed spaces and tabs in navigation list indentation",
                    )
                )
            indent = len(leading_ws.replace("\t", "    "))
            item_body = s_left[2:].strip()
            parsed_link = _parse_markdown_link(item_body)
            if parsed_link is not None:
                lbl, tgt = parsed_link
            else:
                lbl = item_body
                tgt = None
            node = _RawNavEntry(kind="item", label=lbl, target=tgt, line=lineno)

            if not list_stack:
                root_items.append(node)
                list_stack.append((indent, root_items))
            elif indent > list_stack[-1][0]:
                parent_list = list_stack[-1][1]
                if parent_list:
                    parent_entry = parent_list[-1]
                    parent_entry.children.append(node)
                    list_stack.append((indent, parent_entry.children))
                else:
                    root_items.append(node)
                    list_stack.append((indent, root_items))
            elif indent == list_stack[-1][0]:
                list_stack[-1][1].append(node)
            else:
                while len(list_stack) > 1 and indent < list_stack[-1][0]:
                    list_stack.pop()
                if indent != list_stack[-1][0]:
                    diags.append(
                        Diagnostic(
                            level="warning",
                            code=MD2S020,
                            file=nav_display_file,
                            line=lineno,
                            message=(
                                f"Inconsistent navigation list indentation (col {indent} "
                                f"vs {list_stack[-1][0]})"
                            ),
                        )
                    )
                list_stack[-1][1].append(node)

            saw_nav_items = True
            continue

        # Prefix / suffix standalone link `[Title](dest)`
        parsed_link = _parse_markdown_link(stripped)
        if parsed_link is not None:
            lbl, tgt = parsed_link
            root_items.append(_RawNavEntry(kind="item", label=lbl, target=tgt, line=lineno))
            list_stack.clear()
            saw_nav_items = True

    return root_items, diags


def parse_mkdocs_nav(
    raw_text: str,
    *,
    nav_display_file: str,
) -> tuple[list[_RawNavEntry], list[Diagnostic]]:
    """Placeholder hooked in Commit 2."""
    _ = raw_text, nav_display_file
    return [], []


def _norm_rel_join(base_dir_rel: PurePosixPath, raw_target: str) -> tuple[str | None, bool]:
    cleaned = unquote(raw_target.strip().replace("\\", "/"))
    if not cleaned:
        return None, False
    if cleaned.startswith("/"):
        cleaned = cleaned.lstrip("/")
    combined = (
        cleaned if base_dir_rel == PurePosixPath(".") else f"{base_dir_rel.as_posix()}/{cleaned}"
    )
    parts: list[str] = []
    for seg in combined.split("/"):
        if not seg or seg == ".":
            continue
        if seg == "..":
            if not parts:
                return None, True
            parts.pop()
        else:
            parts.append(seg)
    return "/".join(parts), False


def _resolve_nav_nodes(
    raw_items: Sequence[_RawNavEntry],
    *,
    config: Config,
    pages: Sequence[Page],
    nav_dir: Path,
    nav_display_file: str,
    is_mkdocs: bool,
) -> tuple[list[NavNode], list[Diagnostic], set[PurePosixPath], tuple[AssetCopy, ...]]:
    from md2site.links import CleanLinkTables, build_clean_tables, scan_uri_scheme

    pages_by_rel: dict[PurePosixPath, Page] = {p.rel: p for p in pages}
    tables: CleanLinkTables = build_clean_tables(pages_by_rel)
    alias_table: AliasTable = build_alias_table(pages, [], url_prefix=config.url_prefix)
    page_candidates = sorted(p.rel.as_posix() for p in pages)

    docs_res = config.docs_dir.resolve()
    try:
        rel_dir = nav_dir.resolve().relative_to(docs_res)
        base_dir_rel = (
            PurePosixPath(".") if rel_dir == Path(".") else PurePosixPath(rel_dir.as_posix())
        )
    except ValueError:
        base_dir_rel = PurePosixPath(".")
    if is_mkdocs:
        base_dir_rel = PurePosixPath(".")

    # Index non-Markdown files under docs_dir once for non-MD links in SUMMARY.md
    docs_non_md: dict[str, Path] = {}
    for root_str, dirnames, filenames in os.walk(docs_res):
        dirnames[:] = sorted(
            d for d in dirnames if not d.startswith(".") and d not in _EXCLUDE_DIRS
        )
        root_p = Path(root_str)
        if root_p == config.output_dir.resolve():
            dirnames.clear()
            continue
        rel_sub = root_p.relative_to(docs_res)
        for fname in sorted(filenames):
            if fname.startswith("."):
                continue
            rposix = fname if rel_sub == Path(".") else f"{rel_sub.as_posix()}/{fname}"
            if rposix not in tables.pages_by_str:
                docs_non_md[rposix] = root_p / fname

    diags: list[Diagnostic] = []
    seen_pages: set[PurePosixPath] = set()
    extra_assets: list[AssetCopy] = []

    def _lookup_page(norm_path: str) -> Page | None:
        if not norm_path:
            return tables.dir_index_map.get("")
        if norm_path in tables.pages_by_str:
            return tables.pages_by_str[norm_path]
        if norm_path in tables.by_out_path:
            return tables.by_out_path[norm_path]
        no_slash = norm_path.rstrip("/")
        if norm_path.endswith("/"):
            return tables.dir_index_map.get(no_slash)
        if no_slash in tables.by_clean_file:
            return tables.by_clean_file[no_slash]
        if no_slash in tables.dir_index_map:
            return tables.dir_index_map[no_slash]
        # Alias fallback
        if alias_table.exact:
            alias_key = normalize_alias_key(f"/{norm_path}", url_prefix=config.url_prefix)
            if alias_key and alias_key in alias_table.exact:
                return alias_table.exact[alias_key].page
        return None

    def _build(items: Sequence[_RawNavEntry]) -> list[NavNode]:
        out: list[NavNode] = []
        for entry in items:
            if entry.kind == "sep":
                out.append(
                    NavNode(label="", page=None, children=[], is_dir=False, is_separator=True)
                )
                continue
            if entry.kind == "header":
                out.append(
                    NavNode(label=entry.label, page=None, children=[], is_dir=False, is_header=True)
                )
                continue

            child_nodes = _build(entry.children) if entry.children else []
            has_children = bool(child_nodes)

            # Pure section container (e.g. `- Guide:` with nested list, or bullet label)
            if entry.target is None:
                inferred = _infer_dir_from_children(child_nodes)
                out.append(
                    NavNode(
                        label=entry.label,
                        page=None,
                        children=child_nodes,
                        is_dir=has_children,
                        dir_rel=inferred,
                    )
                )
                continue

            raw_tgt = entry.target.strip()
            if raw_tgt == "":
                diags.append(
                    Diagnostic(
                        level="info",
                        code=MD2S020,
                        file=nav_display_file,
                        line=entry.line,
                        message=f"Draft navigation entry '{entry.label}' has empty target",
                        target="",
                    )
                )
                out.append(
                    NavNode(
                        label=entry.label,
                        page=None,
                        children=child_nodes,
                        is_dir=has_children,
                        dir_rel=_infer_dir_from_children(child_nodes),
                    )
                )
                continue

            # External HTTP/HTTPS/custom schemes or protocol-relative URLs
            scheme = scan_uri_scheme(raw_tgt)
            if scheme is not None or raw_tgt.startswith("//"):
                ext_val = "#" if scheme in ("javascript", "vbscript") else raw_tgt
                out.append(
                    NavNode(
                        label=entry.label,
                        page=None,
                        children=child_nodes,
                        is_dir=has_children,
                        external_href=ext_val,
                    )
                )
                continue

            path_part = raw_tgt.split("#", 1)[0].split("?", 1)[0].strip()
            if not path_part:
                # Fragment-only or query-only fallback to index if any
                path_part = "index.md"

            norm_rel, escaped = _norm_rel_join(base_dir_rel, path_part)
            if escaped or norm_rel is None:
                diags.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S020,
                        file=nav_display_file,
                        line=entry.line,
                        message=f"Navigation target '{raw_tgt}' escapes docs_dir",
                        target=raw_tgt,
                        suggestion=suggest_match(path_part.lstrip("./"), page_candidates),
                    )
                )
                out.append(
                    NavNode(
                        label=entry.label,
                        page=None,
                        children=child_nodes,
                        is_dir=has_children,
                        dir_rel=_infer_dir_from_children(child_nodes),
                    )
                )
                continue

            matched = _lookup_page(norm_rel)
            if matched is not None:
                lbl = entry.label if entry.label else matched.title
                if matched.hidden:
                    out.append(
                        NavNode(
                            label=lbl,
                            page=None,
                            children=child_nodes,
                            is_dir=has_children,
                            dir_rel=matched.rel.parent
                            if matched.rel.parent != PurePosixPath(".")
                            else None,
                        )
                    )
                    continue
                if matched.rel in seen_pages:
                    diags.append(
                        Diagnostic(
                            level="info",
                            code=MD2S020,
                            file=nav_display_file,
                            line=entry.line,
                            message=(
                                f"Duplicate navigation entry for '{matched.rel.as_posix()}' "
                                "rendered as label"
                            ),
                            target=raw_tgt,
                        )
                    )
                    out.append(
                        NavNode(
                            label=lbl,
                            page=None,
                            children=child_nodes,
                            is_dir=has_children,
                            dir_rel=_infer_dir_from_children(child_nodes),
                        )
                    )
                    continue
                seen_pages.add(matched.rel)
                sec_dir: PurePosixPath | None = None
                if has_children:
                    sec_dir = (
                        matched.out_rel.parent
                        if matched.out_rel.name == "index.html"
                        else _infer_dir_from_children(child_nodes)
                    )
                out.append(
                    NavNode(
                        label=lbl,
                        page=matched,
                        children=child_nodes,
                        is_dir=has_children,
                        dir_rel=sec_dir,
                    )
                )
                continue

            # Non-Markdown local file under docs_dir -> external-style asset link
            if norm_rel in docs_non_md:
                src_asset = docs_non_md[norm_rel]
                dest_rel = PurePosixPath(norm_rel)
                extra_assets.append(AssetCopy(src=src_asset, dest_rel=dest_rel))
                lbl = entry.label if entry.label else dest_rel.name
                out.append(
                    NavNode(
                        label=lbl,
                        page=None,
                        children=child_nodes,
                        is_dir=has_children,
                        external_href=norm_rel,
                    )
                )
                continue

            # Missing target -> MD2S020 with suggestion + non-link label
            diags.append(
                Diagnostic(
                    level="warning",
                    code=MD2S020,
                    file=nav_display_file,
                    line=entry.line,
                    message=f"Navigation target not found: {raw_tgt}",
                    target=raw_tgt,
                    suggestion=suggest_match(norm_rel, page_candidates),
                )
            )
            lbl = entry.label if entry.label else PurePosixPath(norm_rel).stem
            out.append(
                NavNode(
                    label=lbl,
                    page=None,
                    children=child_nodes,
                    is_dir=has_children,
                    dir_rel=_infer_dir_from_children(child_nodes),
                )
            )
        return out

    return _build(raw_items), diags, seen_pages, tuple(extra_assets)


def _infer_dir_from_children(children: Sequence[NavNode]) -> PurePosixPath | None:
    for c in children:
        if c.page is not None:
            parent = c.page.out_rel.parent
            if parent != PurePosixPath("."):
                return parent
        if c.dir_rel is not None and c.dir_rel != PurePosixPath("."):
            return c.dir_rel
    return None


def _build_unlisted_group(
    pages: Sequence[Page],
    seen_pages: set[PurePosixPath],
) -> tuple[NavNode | None, int]:
    unlisted = [p for p in pages if not p.hidden and p.rel not in seen_pages]
    if not unlisted:
        return None, 0
    pages_by_dir, subdirs_by_dir = _index_visible_dirs(unlisted)
    root_dir = PurePosixPath(".")
    nodes = _build_auto_children(root_dir, pages_by_dir, subdirs_by_dir)
    for cand in pages_by_dir.get(root_dir, []):
        if cand.out_rel == PurePosixPath("index.html"):
            nodes.insert(0, NavNode(label=cand.title, page=cand, children=[], is_dir=False))
            break
    if not nodes:
        return None, 0
    return (
        NavNode(
            label="Other pages",
            page=None,
            children=nodes,
            is_dir=True,
            dir_rel=PurePosixPath("_other"),
        ),
        len(unlisted),
    )


def import_navigation(
    config: Config,
    pages: Sequence[Page],
) -> ImportedNavResult:
    """Resolve and build imported navigation when configured or auto-discovered."""
    kind, nav_path, sel_diags = resolve_nav_source(config)
    if kind in ("config", "none", "missing") or nav_path is None:
        return ImportedNavResult(
            nav=[],
            diagnostics=sel_diags,
            nav_source=nav_path,
            nav_source_kind=kind,
            unlisted_count=0,
        )

    nav_display = _display_nav_path(nav_path, config)
    try:
        raw_text = nav_path.read_bytes().decode("utf-8-sig", errors="replace")
    except OSError as exc:
        return ImportedNavResult(
            nav=[],
            diagnostics=(
                *sel_diags,
                Diagnostic(
                    level="warning",
                    code=MD2S020,
                    file=nav_display,
                    line=None,
                    message=f"Unable to read navigation file '{nav_display}': {exc}",
                    target=nav_display,
                ),
            ),
            nav_source=nav_path,
            nav_source_kind=kind,
            unlisted_count=0,
        )

    if kind == "mkdocs":
        raw_items, parse_diags = parse_mkdocs_nav(raw_text, nav_display_file=nav_display)
    else:
        raw_items, parse_diags = parse_summary_or_sidebar(
            raw_text, nav_display_file=nav_display, is_summary=(kind == "summary")
        )

    nodes, res_diags, seen_pages, extra_assets = _resolve_nav_nodes(
        raw_items,
        config=config,
        pages=pages,
        nav_dir=nav_path.parent,
        nav_display_file=nav_display,
        is_mkdocs=(kind == "mkdocs"),
    )

    unlisted_grp, unlisted_cnt = _build_unlisted_group(pages, seen_pages)
    if unlisted_grp is not None and config.nav_unlisted == "append":
        nodes.append(unlisted_grp)

    return ImportedNavResult(
        nav=nodes,
        diagnostics=(*sel_diags, *parse_diags, *res_diags),
        nav_source=nav_path,
        nav_source_kind=kind,
        unlisted_count=unlisted_cnt,
        extra_assets=extra_assets,
    )
