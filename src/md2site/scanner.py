"""Deterministic recursive Markdown directory scanner."""

from __future__ import annotations

import hashlib
import os
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Any

from md2site.config import Config, ConfigError
from md2site.diagnostics_catalog import MD2S008, MD2S009, MD2S016, MD2S027
from md2site.frontmatter import split_front_matter
from md2site.globs import CompiledGlob, compile_glob
from md2site.model import Diagnostic, Page
from md2site.navimport import active_nav_page_file
from md2site.paths import assign_out_rels
from md2site.titles import page_title

DEFAULT_EXCLUDE_DIRS = frozenset({".git", "node_modules", ".venv", "__pycache__"})
MARKDOWN_EXTENSIONS = frozenset({".md", ".markdown"})
MDX_MARKDOWN_EXTENSIONS = frozenset({".md", ".mdx", ".markdown"})
DOC_LIKE_SKIP_EXTENSIONS = frozenset({".mdx", ".rst", ".adoc", ".txt"})
_PASSTHROUGH_TXT_NAMES = frozenset({"robots.txt", "humans.txt", "ads.txt"})


def _glob_to_regex(pattern: str) -> CompiledGlob:
    """Compile a POSIX glob pattern using the linear-time NFA matcher."""
    return compile_glob(pattern)


class ExcludeMatcher:
    """Compiled matcher for config exclude globs."""

    def __init__(self, patterns: tuple[str, ...]) -> None:
        self._dir_patterns: list[tuple[bool, CompiledGlob]] = []
        self._file_patterns: list[tuple[bool, CompiledGlob]] = []
        for raw in patterns:
            norm = raw.strip().replace("\\", "/")
            if not norm:
                continue
            is_dir_only = norm.endswith("/")
            pat = norm.rstrip("/")
            has_slash = "/" in pat
            compiled = compile_glob(pat)
            if is_dir_only:
                self._dir_patterns.append((has_slash, compiled))
            else:
                self._file_patterns.append((has_slash, compiled))
                self._dir_patterns.append((has_slash, compiled))

    def matches_dir_str(self, posix: str, name: str) -> bool:
        for has_slash, matcher in self._dir_patterns:
            target = posix if has_slash else name
            if matcher.match(target) or matcher.match(posix):
                return True
        return False

    def matches_file_str(self, posix: str, name: str) -> bool:
        for has_slash, matcher in self._file_patterns:
            target = posix if has_slash else name
            if matcher.match(target) or matcher.match(posix):
                return True
        return False

    def matches_dir(self, rel: PurePosixPath) -> bool:
        return self.matches_dir_str(rel.as_posix(), rel.name)

    def matches_file(self, rel: PurePosixPath) -> bool:
        return self.matches_file_str(rel.as_posix(), rel.name)


_ExcludeMatcher = ExcludeMatcher


def _coerce_order(meta: dict[str, Any], rel_str: str, diags: list[Diagnostic]) -> float | None:
    if "order" not in meta or meta["order"] is None:
        return None
    val = meta["order"]
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)
    diags.append(
        Diagnostic(
            level="warning",
            code=MD2S009,
            file=rel_str,
            line=1,
            message=f"Invalid front matter 'order': expected number, got {type(val).__name__}",
        )
    )
    return None


def _coerce_bool(meta: dict[str, Any], key: str, rel_str: str, diags: list[Diagnostic]) -> bool:
    if key not in meta or meta[key] is None:
        return False
    val = meta[key]
    if isinstance(val, bool):
        return val
    diags.append(
        Diagnostic(
            level="warning",
            code=MD2S009,
            file=rel_str,
            line=1,
            message=f"Invalid front matter '{key}': expected boolean, got {type(val).__name__}",
        )
    )
    return False


def _coerce_str_tuple(
    meta: dict[str, Any], key: str, rel_str: str, diags: list[Diagnostic]
) -> tuple[str, ...]:
    if key not in meta or meta[key] is None:
        return ()
    val = meta[key]
    if isinstance(val, list):
        return tuple(str(item) for item in val if item is not None and str(item) != "")
    if isinstance(val, str):
        if key == "tags":
            return tuple(part.strip() for part in val.split(",") if part.strip())
        return (val,) if val else ()
    diags.append(
        Diagnostic(
            level="warning",
            code=MD2S009,
            file=rel_str,
            line=1,
            message=f"Invalid front matter '{key}': expected list of strings",
        )
    )
    return ()


def _is_inside_output(path: Path, output_dir: Path) -> bool:
    resolved = path.resolve()
    return resolved == output_dir or output_dir in resolved.parents


def _inc_deps_unchanged(
    inc_deps: list[tuple[str, tuple[int, int, int, int] | None, str]],
    header_mtime_ns: int,
) -> bool:
    """Verify every recorded include dependency (and missing candidate probe) is unchanged."""
    for idx, (dep_abs, dep_stat, dep_sha) in enumerate(inc_deps):
        try:
            st = os.stat(dep_abs)
            cur_st: tuple[int, int, int, int] | None = (
                int(st.st_mtime_ns),
                int(st.st_ctime_ns),
                int(st.st_size),
                int(st.st_ino),
            )
        except OSError:
            cur_st = None
        if dep_sha == "":
            if cur_st is not None:
                return False
            continue
        if cur_st is None:
            return False
        if (
            dep_stat is not None
            and cur_st == dep_stat
            and (header_mtime_ns <= 0 or cur_st[0] < header_mtime_ns)
        ):
            continue
        try:
            with open(dep_abs, "rb") as fh:
                cur_sha = hashlib.sha256(fh.read()).hexdigest()
        except OSError:
            return False
        if cur_sha != dep_sha:
            return False
        inc_deps[idx] = (dep_abs, cur_st, dep_sha)
    return True


def scan(
    config: Config,
    *,
    include_drafts: bool = False,
    warm_cache: Any = None,
    collect_cache_info: bool = False,
    preserved_draft_entries: dict[str, Any] | None = None,
    scan_extra: dict[str, Any] | None = None,
) -> tuple[list[Page], list[Diagnostic]]:
    """Deterministically scan ``config.docs_dir`` for Markdown pages."""
    docs_dir = config.docs_dir.resolve()
    if not docs_dir.is_dir():
        raise ConfigError(f"docs_dir does not exist or is not a directory: {docs_dir}")

    output_dir = config.output_dir.resolve()
    output_dir_str = str(output_dir)
    matcher = ExcludeMatcher(config.exclude)
    has_dir_pat = bool(matcher._dir_patterns)
    has_file_pat = bool(matcher._file_patterns)
    diagnostics: list[Diagnostic] = []

    raw_entries: list[tuple[str, PurePosixPath, str, bool, tuple[int, int, int, int] | None]] = []
    raw_html_entries: list[tuple[str, PurePosixPath, str, bool]] = []
    plain_html_count = 0
    skipped_doc_exts: Counter[str] = Counter()
    need_non_md = scan_extra is not None
    non_md_rels: list[PurePosixPath] = []
    non_md_stats: list[tuple[str, int, int]] = []
    docs_dirs: set[PurePosixPath] = set()

    allowed_exts = MDX_MARKDOWN_EXTENSIONS if config.mdx else MARKDOWN_EXTENSIONS
    excluded_nav_file = active_nav_page_file(config)
    excluded_nav_name = excluded_nav_file.name if excluded_nav_file is not None else ""
    want_stat = warm_cache is not None or collect_cache_info

    artifact_enabled = config.artifacts.enabled
    artifact_globs: tuple[CompiledGlob, ...] = ()
    if artifact_enabled != False and config.artifacts.paths:  # noqa: E712
        from md2site.artifacts import compile_artifact_globs

        artifact_globs = compile_artifact_globs(config)

    def _record_non_md(entry: os.DirEntry[str], entry_rel_str: str) -> None:
        if not need_non_md:
            return
        non_md_rels.append(PurePosixPath(entry_rel_str))
        try:
            nst = entry.stat(follow_symlinks=True)
            non_md_stats.append((entry_rel_str, int(nst.st_mtime_ns), int(nst.st_size)))
        except OSError:
            non_md_stats.append((entry_rel_str, 0, -1))

    def _walk(current_dir_str: str, rel_dir_str: str) -> None:
        nonlocal plain_html_count
        with os.scandir(current_dir_str) as it:
            entries = sorted(it, key=lambda e: e.name)

        for entry in entries:
            name = entry.name
            entry_rel_str = name if not rel_dir_str else f"{rel_dir_str}/{name}"
            e_path_str = entry.path

            if entry.is_dir(follow_symlinks=False):
                if name in DEFAULT_EXCLUDE_DIRS or name.startswith("."):
                    continue
                if e_path_str == output_dir_str or (
                    entry.is_symlink() and _is_inside_output(Path(e_path_str), output_dir)
                ):
                    continue
                if os.path.exists(os.path.join(e_path_str, ".md2site-manifest.json")):
                    continue
                if has_dir_pat and matcher.matches_dir_str(entry_rel_str, name):
                    continue
                if need_non_md:
                    docs_dirs.add(PurePosixPath(entry_rel_str))
                _walk(e_path_str, entry_rel_str)
            elif entry.is_file(follow_symlinks=True):
                is_sym = entry.is_symlink()
                if e_path_str == output_dir_str or (
                    is_sym and _is_inside_output(Path(e_path_str), output_dir)
                ):
                    continue
                if (
                    excluded_nav_file is not None
                    and name == excluded_nav_name
                    and Path(e_path_str).resolve() == excluded_nav_file
                ):
                    continue
                if has_file_pat and matcher.matches_file_str(entry_rel_str, name):
                    continue
                dot_idx = name.rfind(".")
                suffix = name[dot_idx:].lower() if dot_idx != -1 else ""
                if suffix in (".html", ".htm"):
                    if artifact_enabled is False:
                        plain_html_count += 1
                        _record_non_md(entry, entry_rel_str)
                        continue
                    try:
                        fsize = entry.stat(follow_symlinks=True).st_size
                    except OSError:
                        _record_non_md(entry, entry_rel_str)
                        continue
                    if fsize > config.artifacts.max_bytes:
                        diagnostics.append(
                            Diagnostic(
                                level="warning",
                                code=MD2S027,
                                file=entry_rel_str,
                                line=None,
                                message=(
                                    f"HTML file {entry_rel_str} exceeds artifacts.max_bytes "
                                    f"({config.artifacts.max_bytes}); treated as plain asset"
                                ),
                                target=entry_rel_str,
                            )
                        )
                        _record_non_md(entry, entry_rel_str)
                        continue
                    if artifact_enabled == "auto":
                        from md2site.artifacts import (
                            MAX_ARTIFACT_HEAD_BYTES,
                            decode_artifact_bytes,
                            has_artifact_meta_marker,
                            is_artifact_path_match,
                        )

                        rel_p = PurePosixPath(entry_rel_str)
                        if not is_artifact_path_match(rel_p, artifact_globs):
                            try:
                                with open(e_path_str, "rb") as hfh:
                                    head_bytes = hfh.read(MAX_ARTIFACT_HEAD_BYTES)
                            except OSError:
                                _record_non_md(entry, entry_rel_str)
                                continue
                            head_text, dec_err = decode_artifact_bytes(head_bytes)
                            if dec_err is not None or head_text is None:
                                diagnostics.append(
                                    Diagnostic(
                                        level="warning",
                                        code=MD2S027,
                                        file=entry_rel_str,
                                        line=None,
                                        message=f"{dec_err}; treated as plain asset",
                                        target=entry_rel_str,
                                    )
                                )
                                _record_non_md(entry, entry_rel_str)
                                continue
                            if not has_artifact_meta_marker(head_text):
                                plain_html_count += 1
                                _record_non_md(entry, entry_rel_str)
                                continue
                    raw_html_entries.append(
                        (entry_rel_str, PurePosixPath(entry_rel_str), e_path_str, is_sym)
                    )
                    continue
                if suffix not in allowed_exts:
                    if (
                        suffix in DOC_LIKE_SKIP_EXTENSIONS
                        or (config.obsidian and suffix == ".canvas")
                    ) and name.lower() not in _PASSTHROUGH_TXT_NAMES:
                        skipped_doc_exts[suffix] += 1
                    _record_non_md(entry, entry_rel_str)
                    continue
                st_tuple: tuple[int, int, int, int] | None = None
                if want_stat:
                    try:
                        st = entry.stat(follow_symlinks=True)
                        st_tuple = (
                            int(st.st_mtime_ns),
                            int(st.st_ctime_ns),
                            int(st.st_size),
                            int(st.st_ino),
                        )
                    except OSError:
                        st_tuple = None
                raw_entries.append(
                    (entry_rel_str, PurePosixPath(entry_rel_str), e_path_str, is_sym, st_tuple)
                )

    if not _is_inside_output(docs_dir, output_dir):
        _walk(str(docs_dir), "")

    if scan_extra is not None:
        scan_extra["docs_non_md"] = sorted(non_md_rels, key=lambda p: p.as_posix())
        scan_extra["docs_dirs"] = docs_dirs
        scan_extra["non_md_stats"] = sorted(non_md_stats)

    for ext in sorted(skipped_doc_exts):
        count = skipped_doc_exts[ext]
        noun = "file was" if count == 1 else "files were"
        diagnostics.append(
            Diagnostic(
                level="info",
                code=MD2S016,
                file=".",
                line=None,
                message=f"{count} {ext} {noun} not built",
                target=ext,
            )
        )

    restore_meta_fn = None
    if warm_cache is not None:
        from md2site.cache import CachedPageEntry, restore_page_meta

        restore_meta_fn = restore_page_meta
    elif collect_cache_info and preserved_draft_entries is not None:
        from md2site.cache import CachedPageEntry  # noqa: F401

    candidates: list[dict[str, Any]] = []
    header_mtime_ns = warm_cache.header_mtime_ns if warm_cache is not None else 0
    cached_pages_map = warm_cache.pages if warm_cache is not None else None

    for rel_str, rel, src_path_str, is_sym, cur_stat in raw_entries:
        src_path = Path(src_path_str)
        resolved_src = src_path.resolve() if is_sym else src_path
        resolved_src_str = str(resolved_src) if is_sym else src_path_str
        cached = cached_pages_map.get(rel_str) if cached_pages_map is not None else None

        if cached is not None and cur_stat is not None and cached.src_abs == resolved_src_str:
            stat_hit = cur_stat == cached.src_stat and (
                header_mtime_ns <= 0 or cur_stat[0] < header_mtime_ns
            )
            if stat_hit and _inc_deps_unchanged(cached.inc_deps, header_mtime_ns):
                if cached.draft and not include_drafts:
                    if preserved_draft_entries is not None:
                        preserved_draft_entries[rel_str] = cached
                    continue
                assert restore_meta_fn is not None
                meta_restored = restore_meta_fn(cached.meta_public)
                meta_restored["_warm_cached_parse"] = cached
                meta_restored["_cached_anchors"] = list(cached.anchors)
                if cached.page_desc:
                    meta_restored["_cached_desc"] = cached.page_desc
                if cached.parse_diags:
                    meta_restored["_parse_diagnostics"] = list(cached.parse_diags)
                if cached.scan_diags:
                    diagnostics.extend(cached.scan_diags)
                candidates.append(
                    {
                        "src": resolved_src,
                        "rel": rel,
                        "title": cached.title,
                        "order": cached.order,
                        "hidden": cached.hidden,
                        "draft": cached.draft,
                        "aliases": cached.aliases,
                        "tags": cached.tags,
                        "meta": meta_restored,
                        "body": None,
                        "body_offset": 0,
                        "headings": list(cached.headings),
                        "text": cached.text,
                    }
                )
                continue

        with open(src_path_str, "rb") as fh:
            raw_bytes = fh.read()
        cur_sha = (
            hashlib.sha256(raw_bytes).hexdigest()
            if (warm_cache is not None or collect_cache_info)
            else ""
        )
        if (
            cached is not None
            and cur_stat is not None
            and cached.src_abs == resolved_src_str
            and cur_sha == cached.src_sha256
            and _inc_deps_unchanged(cached.inc_deps, header_mtime_ns)
        ):
            cached.src_stat = cur_stat
            if cached.draft and not include_drafts:
                if preserved_draft_entries is not None:
                    preserved_draft_entries[rel_str] = cached
                continue
            assert restore_meta_fn is not None
            meta_restored = restore_meta_fn(cached.meta_public)
            meta_restored["_warm_cached_parse"] = cached
            meta_restored["_cached_anchors"] = list(cached.anchors)
            if cached.page_desc:
                meta_restored["_cached_desc"] = cached.page_desc
            if cached.parse_diags:
                meta_restored["_parse_diagnostics"] = list(cached.parse_diags)
            if cached.scan_diags:
                diagnostics.extend(cached.scan_diags)
            candidates.append(
                {
                    "src": resolved_src,
                    "rel": rel,
                    "title": cached.title,
                    "order": cached.order,
                    "hidden": cached.hidden,
                    "draft": cached.draft,
                    "aliases": cached.aliases,
                    "tags": cached.tags,
                    "meta": meta_restored,
                    "body": None,
                    "body_offset": 0,
                    "headings": list(cached.headings),
                    "text": cached.text,
                }
            )
            continue

        page_scan_diags: list[Diagnostic] = []
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw_bytes.decode("utf-8-sig", errors="replace")
            page_scan_diags.append(
                Diagnostic(
                    level="warning",
                    code=MD2S009,
                    file=rel_str,
                    line=None,
                    message="File is not valid UTF-8; invalid byte sequences were replaced",
                )
            )

        meta, body, body_offset, fm_err = split_front_matter(
            text,
            max_bytes=config.max_front_matter_bytes,
            parser=config.frontmatter.parser,
        )
        if fm_err is not None:
            page_scan_diags.append(
                Diagnostic(
                    level="warning",
                    code=MD2S009,
                    file=rel_str,
                    line=1,
                    message=fm_err,
                )
            )

        draft = _coerce_bool(meta, "draft", rel_str, page_scan_diags)
        if draft and not include_drafts:
            diagnostics.extend(page_scan_diags)
            if (
                (collect_cache_info or warm_cache is not None)
                and preserved_draft_entries is not None
                and cur_stat is not None
            ):
                from md2site.cache import CachedPageEntry, sanitize_meta_for_cache

                preserved_draft_entries[rel_str] = CachedPageEntry(
                    rel=rel_str,
                    out_rel="",
                    src_abs=str(resolved_src),
                    src_stat=cur_stat,
                    src_sha256=cur_sha,
                    inc_deps=[],
                    title="",
                    order=None,
                    hidden=False,
                    draft=True,
                    aliases=(),
                    tags=(),
                    meta_public=sanitize_meta_for_cache(meta),
                    headings=[],
                    anchors=[],
                    text="",
                    llms_raw_body=None,
                    scan_diags=list(page_scan_diags),
                    parse_diags=[],
                    outgoing_refs=[],
                )
            continue

        hidden = _coerce_bool(meta, "hidden", rel_str, page_scan_diags)
        order = _coerce_order(meta, rel_str, page_scan_diags)
        aliases = _coerce_str_tuple(meta, "aliases", rel_str, page_scan_diags)
        tags = _coerce_str_tuple(meta, "tags", rel_str, page_scan_diags)
        if config.obsidian:
            from md2site.obsidian import expand_tag_hierarchy

            singular_tag = _coerce_str_tuple(meta, "tag", rel_str, page_scan_diags)
            tags = expand_tag_hierarchy((*tags, *singular_tag))
        title = page_title(meta, body, rel.name, obsidian=config.obsidian)
        diagnostics.extend(page_scan_diags)

        if collect_cache_info or warm_cache is not None:
            if cur_stat is None:
                try:
                    st = resolved_src.stat()
                    cur_stat = (
                        int(st.st_mtime_ns),
                        int(st.st_ctime_ns),
                        int(st.st_size),
                        int(st.st_ino),
                    )
                except OSError:
                    cur_stat = (0, 0, len(raw_bytes), 0)
            meta["_warm_src_info"] = (str(resolved_src), cur_stat, cur_sha)
            meta["_warm_scan_diags"] = list(page_scan_diags)

        candidates.append(
            {
                "src": resolved_src,
                "rel": rel,
                "title": title,
                "order": order,
                "hidden": hidden,
                "draft": draft,
                "aliases": aliases,
                "tags": tags,
                "meta": meta,
                "body": body,
                "body_offset": body_offset,
                "headings": [],
                "text": "",
            }
        )

    cached_all_hits = (
        warm_cache is not None
        and len(candidates) > 0
        and all(
            "_warm_cached_parse" in c["meta"] and c["meta"]["_warm_cached_parse"].out_rel
            for c in candidates
        )
    )
    if cached_all_hits and warm_cache is not None:
        cached_visible_rels = {
            k for k, v in warm_cache.pages.items() if v.out_rel and (include_drafts or not v.draft)
        }
        cur_rels = {c["rel"].as_posix() for c in candidates}
        if cur_rels == cached_visible_rels:
            out_map = {
                c["rel"]: PurePosixPath(c["meta"]["_warm_cached_parse"].out_rel) for c in candidates
            }
            path_diags = []
        else:
            out_map, path_diags = assign_out_rels([c["rel"] for c in candidates])
    else:
        out_map, path_diags = assign_out_rels([c["rel"] for c in candidates])
    diagnostics.extend(path_diags)

    pages: list[Page] = []
    for c in candidates:
        page = Page(
            src=c["src"],
            rel=c["rel"],
            out_rel=out_map[c["rel"]],
            title=c["title"],
            order=c["order"],
            hidden=c["hidden"],
            draft=c["draft"],
            aliases=c["aliases"],
            tags=c["tags"],
            meta=c["meta"],
            headings=c["headings"],
            text=c["text"],
        )
        page._body = c["body"]
        page._body_line_offset = c["body_offset"]
        pages.append(page)

    if raw_html_entries:
        from md2site.artifacts import (
            MAX_TOTAL_ARTIFACT_BYTES,
            artifact_raw_out_rel,
            decode_artifact_bytes,
            effective_artifact_mode,
            parse_artifact_html,
        )

        pages_by_rel = {p.rel: p for p in pages}
        sidecar_rels_to_drop: set[PurePosixPath] = set()
        existing_out_rels = {p.out_rel for p in pages} | {
            (r.with_suffix(".html") if r.suffix.lower() == ".htm" else r)
            for _, r, _, _ in raw_html_entries
        }
        total_art_bytes = 0
        warned_total_bytes = False

        for rel_str, rel, src_path_str, is_sym in raw_html_entries:
            src_path = Path(src_path_str)
            resolved_src = src_path.resolve() if is_sym else src_path
            try:
                raw_bytes = resolved_src.read_bytes()
            except OSError as exc:
                diagnostics.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S027,
                        file=rel_str,
                        line=None,
                        message=f"Could not read HTML artifact ({exc}); treated as plain asset",
                        target=rel_str,
                    )
                )
                if scan_extra is not None:
                    scan_extra["docs_non_md"].append(rel)
                continue

            total_art_bytes += len(raw_bytes)
            if total_art_bytes > MAX_TOTAL_ARTIFACT_BYTES and not warned_total_bytes:
                warned_total_bytes = True
                diagnostics.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S027,
                        file=rel_str,
                        line=None,
                        message="Total HTML artifact bytes exceed 50 MB threshold",
                        target=rel_str,
                    )
                )

            html_text, dec_err = decode_artifact_bytes(raw_bytes)
            if dec_err is not None or html_text is None:
                diagnostics.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S027,
                        file=rel_str,
                        line=None,
                        message=f"{dec_err}; treated as plain asset",
                        target=rel_str,
                    )
                )
                if scan_extra is not None:
                    scan_extra["docs_non_md"].append(rel)
                continue

            parsed = parse_artifact_html(html_text, resolved_src)
            if parsed.error is not None:
                diagnostics.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S027,
                        file=rel_str,
                        line=None,
                        message=(
                            f"HTML artifact parse failed ({parsed.error}); treated as plain asset"
                        ),
                        target=rel_str,
                    )
                )
                if scan_extra is not None:
                    scan_extra["docs_non_md"].append(rel)
                continue

            if parsed.draft and not include_drafts:
                continue

            out_rel = rel.with_suffix(".html") if rel.suffix.lower() == ".htm" else rel
            art_meta: dict[str, Any] = {
                "_artifact_mode": parsed.mode or config.artifacts.mode,
                "_artifact_trust": parsed.trust,
                "_artifact_anchors": parsed.anchors,
                "_artifact_links": parsed.links,
                "_artifact_has_base": parsed.has_base,
                "_artifact_base_line": parsed.base_line,
                "_artifact_remote_refresh_hosts": parsed.remote_refresh_hosts,
                "_artifact_first_p": parsed.first_paragraph,
            }
            if parsed.description:
                art_meta["description"] = parsed.description
            if parsed.date:
                art_meta["date"] = parsed.date
            if parsed.status:
                art_meta["status"] = parsed.status
            if parsed.thumbnail:
                art_meta["thumbnail"] = parsed.thumbnail

            sidecar_rel = PurePosixPath(f"{rel.as_posix()}.md")
            if sidecar_rel in pages_by_rel:
                sidecar_page = pages_by_rel[sidecar_rel]
                art_meta["_artifact_sidecar_body"] = sidecar_page._body or ""
                art_meta["_artifact_sidecar_offset"] = sidecar_page._body_line_offset
                sidecar_rels_to_drop.add(sidecar_rel)

            if effective_artifact_mode(art_meta, config) == "embed":
                raw_out = artifact_raw_out_rel(out_rel)
                art_meta["_artifact_raw_out_rel"] = raw_out
                if raw_out in existing_out_rels:
                    diagnostics.append(
                        Diagnostic(
                            level="warning",
                            code=MD2S008,
                            file=rel_str,
                            line=None,
                            message=(
                                f"Artifact raw copy '{raw_out.as_posix()}' collides with an "
                                "existing output file"
                            ),
                            target=raw_out.as_posix(),
                        )
                    )
                else:
                    existing_out_rels.add(raw_out)

            art_page = Page(
                src=resolved_src,
                rel=rel,
                out_rel=out_rel,
                title=parsed.title,
                order=parsed.order,
                hidden=parsed.hidden,
                draft=parsed.draft,
                aliases=parsed.aliases,
                tags=parsed.tags,
                meta=art_meta,
                headings=parsed.headings,
                text=parsed.text,
                kind="artifact",
            )
            pages.append(art_page)

        if sidecar_rels_to_drop:
            pages = [p for p in pages if p.rel not in sidecar_rels_to_drop]
        if scan_extra is not None:
            scan_extra["docs_non_md"] = sorted(
                scan_extra["docs_non_md"], key=lambda p: p.as_posix()
            )

    if plain_html_count > 0:
        diagnostics.append(
            Diagnostic(
                level="info",
                code=MD2S027,
                file=".",
                line=None,
                message=(
                    f"{plain_html_count} .html file(s) in docs are plain assets; "
                    "mark with md2site:artifact or set artifacts.paths"
                ),
                target="artifacts",
            )
        )

    pages.sort(key=lambda p: p.rel.as_posix())
    return pages, diagnostics


def try_incremental_scan(
    config: Config,
    prev_pages_by_src: dict[Path, Page],
    changed_paths: set[Path],
    *,
    warm_cache: Any,
    include_drafts: bool = False,
    preserved_draft_entries: dict[str, Any] | None = None,
    prev_non_md_diags: list[Diagnostic] | None = None,
) -> tuple[list[Page], list[Diagnostic]] | None:
    """Fast-path scan for watch mode when only known Markdown files were edited."""
    if warm_cache is None or not changed_paths:
        return None
    for cp in changed_paths:
        if cp not in prev_pages_by_src or not cp.is_file():
            return None

    from md2site.cache import restore_page_meta

    cached_pages = warm_cache.pages
    if not include_drafts and preserved_draft_entries is not None:
        for rel_k, cent in cached_pages.items():
            if cent.draft:
                preserved_draft_entries[rel_k] = cent

    diagnostics: list[Diagnostic] = list(prev_non_md_diags) if prev_non_md_diags else []
    pages: list[Page] = []

    for src_p, old_p in prev_pages_by_src.items():
        rel_str = old_p.rel.as_posix()
        if src_p not in changed_paths:
            cached = cached_pages.get(rel_str)
            if cached is None or (cached.draft and not include_drafts):
                return None
            meta_r = restore_page_meta(cached.meta_public) if cached.meta_public else {}
            meta_r["_warm_cached_parse"] = cached
            meta_r["_cached_anchors"] = list(cached.anchors)
            if cached.page_desc:
                meta_r["_cached_desc"] = cached.page_desc
            if cached.parse_diags:
                meta_r["_parse_diagnostics"] = list(cached.parse_diags)
            if cached.scan_diags:
                diagnostics.extend(cached.scan_diags)
            pages.append(
                Page(
                    src=src_p,
                    rel=old_p.rel,
                    out_rel=old_p.out_rel,
                    title=cached.title,
                    order=cached.order,
                    hidden=cached.hidden,
                    draft=cached.draft,
                    aliases=cached.aliases,
                    tags=cached.tags,
                    meta=meta_r,
                    headings=list(cached.headings),
                    text=cached.text,
                )
            )
            continue

        try:
            st = os.stat(src_p)
            cur_stat = (int(st.st_mtime_ns), int(st.st_ctime_ns), int(st.st_size), int(st.st_ino))
            with open(src_p, "rb") as fh:
                raw_bytes = fh.read()
        except OSError:
            return None
        cur_sha = hashlib.sha256(raw_bytes).hexdigest()
        page_scan_diags: list[Diagnostic] = []
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw_bytes.decode("utf-8-sig", errors="replace")
            page_scan_diags.append(
                Diagnostic(
                    level="warning",
                    code=MD2S009,
                    file=rel_str,
                    line=None,
                    message="File is not valid UTF-8; invalid byte sequences were replaced",
                )
            )
        meta, body, body_offset, fm_err = split_front_matter(
            text,
            max_bytes=config.max_front_matter_bytes,
            parser=config.frontmatter.parser,
        )
        if fm_err is not None:
            page_scan_diags.append(
                Diagnostic(level="warning", code=MD2S009, file=rel_str, line=1, message=fm_err)
            )
        draft = _coerce_bool(meta, "draft", rel_str, page_scan_diags)
        if draft != old_p.draft:
            return None
        hidden = _coerce_bool(meta, "hidden", rel_str, page_scan_diags)
        order = _coerce_order(meta, rel_str, page_scan_diags)
        aliases = _coerce_str_tuple(meta, "aliases", rel_str, page_scan_diags)
        tags = _coerce_str_tuple(meta, "tags", rel_str, page_scan_diags)
        if config.obsidian:
            from md2site.obsidian import expand_tag_hierarchy

            singular_tag = _coerce_str_tuple(meta, "tag", rel_str, page_scan_diags)
            tags = expand_tag_hierarchy((*tags, *singular_tag))
        title = page_title(meta, body, old_p.rel.name, obsidian=config.obsidian)
        for ak in ("permalink", "url", "slug", "redirect_from"):
            if meta.get(ak) != old_p.meta.get(ak):
                return None
        if (
            hidden != old_p.hidden
            or order != old_p.order
            or aliases != old_p.aliases
            or tags != old_p.tags
            or title != old_p.title
        ):
            return None
        diagnostics.extend(page_scan_diags)
        meta["_warm_src_info"] = (str(src_p), cur_stat, cur_sha)
        meta["_warm_scan_diags"] = list(page_scan_diags)
        new_p = Page(
            src=src_p,
            rel=old_p.rel,
            out_rel=old_p.out_rel,
            title=title,
            order=order,
            hidden=hidden,
            draft=draft,
            aliases=aliases,
            tags=tags,
            meta=meta,
            headings=[],
            text="",
        )
        new_p._body = body
        new_p._body_line_offset = body_offset
        pages.append(new_p)

    pages.sort(key=lambda p: p.rel.as_posix())
    return pages, diagnostics
