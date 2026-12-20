"""Two-pass build and check pipeline orchestrator for md2site."""

from __future__ import annotations

import gc
import json
import os
import shutil
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any

from md2site.assets import (
    clean_stale_files,
    copy_if_changed,
    emit_copies,
    emit_static,
    plan_static_rel_paths,
    validate_safe_output_dir,
    write_if_changed,
)
from md2site.baseline import apply_baseline, load_baseline_file, resolve_baseline_path
from md2site.cache import (
    CachedPageEntry,
    StatTuple,
    WarmCache,
    _diag_to_dict,
    _dict_to_diag,
    _repr_sha256,
    collect_page_search_entry_sig,
    compute_header_payload,
    compute_render_fp,
    compute_resolve_fp,
    extract_outgoing_refs,
    filter_resolved_diags_for_page,
    iter_site_render_flags,
    load_warm_cache,
    nav_fragment_hash,
    nav_tree_full_hash,
    sanitize_meta_for_cache,
    save_warm_cache,
    sha256_bytes,
    stat_file_tuple,
    verify_cached_output_file,
)
from md2site.config import Config, ConfigError
from md2site.diagnostics import MD2S002, MD2S010, MD2S011, MD2S016, MD2S019, MD2S021, sort_key
from md2site.extensions import resolve_extensions
from md2site.foreign import _has_fast_trigger, detect_foreign_syntax_diagnostics
from md2site.frontmatter import split_front_matter
from md2site.gitdates import apply_git_dates
from md2site.globs import compile_glob
from md2site.graph import build_link_graph
from md2site.includes import IncludeCache, LineOriginMap, expand_includes
from md2site.links import (
    SiteIndex,
    build_index,
    collect_meta_assets,
    extract_page_anchors,
    resolve_site_with_index,
)
from md2site.llms import (
    _llms_url,
    build_llms_outputs,
    is_llms_eligible,
    rewrite_markdown_for_llms,
)
from md2site.markdown import make_engine, parse, render
from md2site.model import AssetCopy, Diagnostic, Page, Site
from md2site.nav import breadcrumbs as compute_breadcrumbs
from md2site.nav import resolve_nav
from md2site.navimport import import_navigation
from md2site.parallel import PARALLEL_MIN_PAGES, parallel_parse_pages, parallel_render_pages
from md2site.redirects import render_netlify_redirects, render_redirect_stub
from md2site.render import (
    RenderSession,
    _build_backlinks_context,
    _resolve_edit_href,
    build_nav_data_js,
    extract_page_updated,
    is_windowed_nav,
    render_404,
    render_landing,
    render_page,
    render_synthetic_dir_index,
    render_tag_detail_page,
    render_tags_index_page,
)
from md2site.scanner import scan, try_incremental_scan
from md2site.search import build_search_payloads
from md2site.site_files import (
    build_robots_txt,
    build_sitemap_xml,
    collect_passthrough_files,
    extract_meta_description,
)
from md2site.suppress import apply_suppressions
from md2site.tags import build_tag_index, page_tag_links

if TYPE_CHECKING:
    from md2site.extcheck import ExternalOptions, ExternalResult


@dataclass
class BuildResult:
    """Result returned by ``run_pipeline``."""

    site: Site
    diagnostics: list[Diagnostic]
    written_files: list[Path]
    skipped_count: int
    removed_files: list[Path]
    duration_ms: int
    generated_landing: bool = False
    baseline_active: bool = False
    baseline_new_count: int = 0
    baselined_count: int = 0
    cache_parsed_count: int = 0
    cache_rendered_count: int = 0
    cache_reused_count: int = 0
    cache_active: bool = False
    external: ExternalResult | None = None
    _warm_cache: WarmCache | None = field(default=None, repr=False)


def _clear_type_conflict(out_dir: Path, dest: Path) -> None:
    """Remove stale file-vs-directory conflicts inside ``out_dir`` on rebuild."""
    resolved_out = out_dir.resolve()
    if dest.is_dir() and not dest.is_symlink():
        if resolved_out in dest.resolve().parents:
            shutil.rmtree(dest)
        return
    cur = dest.parent
    while cur != resolved_out and cur != cur.parent:
        if cur.is_file() or cur.is_symlink():
            if resolved_out in cur.parent.resolve().parents or cur.parent.resolve() == resolved_out:
                cur.unlink()
            return
        cur = cur.parent


def _write_site_file(
    out_dir: Path,
    dest: Path | str,
    data: bytes,
    *,
    created_dirs: set[str] | None = None,
    check_existing: bool = True,
) -> bool:
    try:
        return write_if_changed(
            dest, data, created_dirs=created_dirs, check_existing=check_existing
        )
    except (FileExistsError, IsADirectoryError, NotADirectoryError):
        dest_path = dest if isinstance(dest, Path) else Path(dest)
        _clear_type_conflict(out_dir, dest_path)
        if created_dirs is not None:
            created_dirs.clear()
        return write_if_changed(dest, data, created_dirs=created_dirs, check_existing=True)


def _out_dest_str(out_dir_str: str, rel_str: str) -> str:
    sep = os.sep
    return f"{out_dir_str}{sep}{rel_str.replace('/', sep) if sep != '/' else rel_str}"


def _parse_single_page(
    page: Page,
    config: Config,
    engine: Any,
    include_cache: IncludeCache,
    *,
    collect_llms_body: bool,
) -> tuple[
    list[tuple[str, StatTuple | None, str]],
    LineOriginMap | None,
    list[Diagnostic],
    str | None,
]:
    if page.kind == "artifact":
        sidecar_body = page.meta.get("_artifact_sidecar_body")
        if isinstance(sidecar_body, str) and sidecar_body.strip():
            saved_headings = list(page.headings)
            saved_text = page.text
            saved_title = page.title
            parse(page, sidecar_body, engine)
            page.headings = saved_headings
            page.title = saved_title
            page.text = (page.text + " " + saved_text).strip() if page.text else saved_text
        return [], None, [], None

    if page._body is not None:
        body_text = page._body
        body_offset = page._body_line_offset
    else:
        raw_text = page.src.read_bytes().decode("utf-8-sig", errors="replace")
        _, body_text, body_offset, _ = split_front_matter(
            raw_text,
            max_bytes=config.max_front_matter_bytes,
            parser=config.frontmatter.parser,
        )

    inc_deps: list[tuple[str, StatTuple | None, str]] = []
    inc_diags: list[Diagnostic] = []
    line_map: LineOriginMap | None = None
    inc_had_mdbook_info = False

    if config.includes.enabled and ("{{" in body_text or "--8<--" in body_text):
        inc_res = expand_includes(
            body_text,
            source_path=page.src,
            page_rel=page.rel.as_posix(),
            config=config,
            body_line_offset=body_offset,
            cache=include_cache,
        )
        body_text = inc_res.text
        if inc_res.line_map.origins:
            line_map = inc_res.line_map
        if inc_res.diagnostics:
            inc_diags.extend(inc_res.diagnostics)
            inc_had_mdbook_info = any(
                d.code == MD2S016 and (d.target or "").startswith("{{#")
                for d in inc_res.diagnostics
            )
        for dep_p in inc_res.dependencies:
            dep_st = stat_file_tuple(dep_p)
            dep_sha = ""
            if dep_st is not None:
                try:
                    dep_sha = sha256_bytes(dep_p.read_bytes())
                except OSError:
                    dep_sha = ""
            inc_deps.append((str(dep_p), dep_st, dep_sha))

    llms_body = body_text if (collect_llms_body and len(body_text) <= 131_072) else None
    parse(page, body_text, engine, body_line_offset=body_offset)
    if "description" not in page.meta:
        page.meta["_cached_desc"] = extract_meta_description(page, "")
    if config.foreign_syntax_warnings and _has_fast_trigger(body_text):
        foreign_diags = detect_foreign_syntax_diagnostics(
            body_text,
            page_rel=page.rel.as_posix(),
            body_line_offset=body_offset,
            is_mdx_handled=(page.rel.suffix.lower() == ".mdx" and config.mdx),
            skip_mdbook_directive=inc_had_mdbook_info,
        )
        if foreign_diags:
            existing_pdiags = list(page.meta.get("_parse_diagnostics", []))
            existing_pdiags.extend(foreign_diags)
            page.meta["_parse_diagnostics"] = existing_pdiags
    page._body = None
    return inc_deps, line_map, inc_diags, llms_body


def _render_fp_for_page(
    page: Page,
    *,
    site: Site,
    session: RenderSession,
    resolve_fp: str,
    full_nav_hash: str,
    header_payload: dict[str, Any],
    site_render_flags: list[Any],
    tag_index: Any,
    out_rel_strs: dict[PurePosixPath, str],
    nav_hash_cache: dict[str, Any],
) -> str:
    flat = session.flat_nav
    idx = session.flat_index.get(page.rel)
    prev_ctx: tuple[str, str] | None = None
    next_ctx: tuple[str, str] | None = None
    if idx is not None:
        nav_labels = session.nav_labels
        if idx > 0:
            pp = flat[idx - 1]
            prev_ctx = (nav_labels.get(pp.rel, pp.title), out_rel_strs[pp.rel])
        if idx + 1 < len(flat):
            np = flat[idx + 1]
            next_ctx = (nav_labels.get(np.rel, np.title), out_rel_strs[np.rel])

    if page.rel in session.out_trails_map:
        crumbs = [
            (lbl, c_out.as_posix() if c_out is not None else None)
            for lbl, c_out in session.out_trails_map[page.rel]
        ]
    else:
        raw_c = compute_breadcrumbs(site.nav, page, trails_map=session.trails_map)
        crumbs = [(lbl, out_rel_strs[cp.rel] if cp is not None else None) for lbl, cp in raw_c]

    edit_href = (
        _resolve_edit_href(site, page, repo_root_resolved=session.repo_root_resolved)
        if session.has_edit_config
        else None
    )
    meta = page.meta
    upd = (
        extract_page_updated(meta)
        if ("updated" in meta or "date" in meta or "_git_updated" in meta)
        else None
    )
    tag_chips = (
        [(t["label"], t["href"]) for t in page_tag_links(page, tag_index)]
        if (site.config.tags and page.tags)
        else []
    )
    bl_ctx = _build_backlinks_context(site, page, by_rel=session.pages_by_rel)
    backlinks_sig = (
        [[x["title"], x["href"]] for x in (*bl_ctx["inline"], *bl_ctx["more"])]
        if bl_ctx is not None
        else None
    )
    nfp = nav_fragment_hash(page, session, full_nav_hash=full_nav_hash, hash_cache=nav_hash_cache)
    return compute_render_fp(
        resolve_fp=resolve_fp,
        nav_fp=nfp,
        header_payload=header_payload,
        site_render_flags=site_render_flags,
        prev_next=[prev_ctx, next_ctx],
        breadcrumbs=crumbs,
        edit_href=edit_href,
        last_updated=upd,
        tag_chips=tag_chips,
        backlinks_sig=backlinks_sig,
        has_mermaid=bool(site.config.mermaid and meta.get("_has_mermaid")),
        has_math=bool(site.config.math.enabled and meta.get("_has_math")),
    )


def run_pipeline(
    config: Config,
    *,
    drafts: bool = False,
    write: bool = True,
    baseline_path: str | None = None,
    apply_configured_baseline: bool = True,
    use_cache: bool = True,
    external: ExternalOptions | None = None,
    _in_memory_cache: WarmCache | None = None,
    _watch_changed_hints: set[Path] | None = None,
    _watch_mem: dict[str, Any] | None = None,
) -> BuildResult:
    """Execute the two-pass md2site pipeline with optional warm cache and parallelism.

    When ``write`` is False (``md2site check``), stops cleanly after link/diagnostic
    resolution without touching the output directory on disk.
    """
    t0 = time.perf_counter()
    cache_active = bool(write and use_cache and config.cache.enabled)

    warm_cache: WarmCache | None = None
    header_payload: dict[str, Any] = {}
    cache_diags: list[Diagnostic] = []
    if cache_active:
        validate_safe_output_dir(config.output_dir, config)
        header_payload = compute_header_payload(config, drafts=drafts)
        if config.output_dir.exists():
            warm_cache, cache_diags = load_warm_cache(
                config, header_payload, in_memory_cache=_in_memory_cache
            )

    preserved_drafts: dict[str, CachedPageEntry] = {}
    collect_info = cache_active or (write and config.jobs > 1)
    used_inc_scan = False
    scan_extra: dict[str, Any] | None = None
    if (
        cache_active
        and _watch_mem is not None
        and _watch_changed_hints
        and warm_cache is not None
        and _watch_mem.get("config_hash") == header_payload["config_hash"]
        and _watch_mem.get("drafts") == drafts
        and "pages_by_src" in _watch_mem
        and "scan_extra" in _watch_mem
    ):
        inc_res = try_incremental_scan(
            config,
            _watch_mem["pages_by_src"],
            _watch_changed_hints,
            warm_cache=warm_cache,
            include_drafts=drafts,
            preserved_draft_entries=preserved_drafts,
            prev_non_md_diags=_watch_mem.get("non_md_diags"),
        )
        if inc_res is not None:
            pages, scan_diags = inc_res
            scan_extra = _watch_mem["scan_extra"]
            used_inc_scan = True

    if not used_inc_scan:
        scan_extra = {} if collect_info else None
        pages, scan_diags = scan(
            config,
            include_drafts=drafts,
            warm_cache=warm_cache,
            collect_cache_info=collect_info,
            preserved_draft_entries=preserved_drafts if cache_active else None,
            scan_extra=scan_extra,
        )

    engine = make_engine(config)
    include_cache = IncludeCache()
    include_diags: list[Diagnostic] = []
    line_maps: dict[str, LineOriginMap] = {}
    inc_dep_sets: dict[Path, set[PurePosixPath]] = {}
    raw_bodies: dict[PurePosixPath, str] | None = (
        {} if (write and (config.llms.enabled or config.copy_markdown)) else None
    )

    inc_deps_by_rel: dict[str, list[tuple[str, StatTuple | None, str]]] = {}
    anchors_by_rel: dict[str, list[tuple[str, str]]] = {}
    outgoing_refs_by_rel: dict[str, list[dict[str, Any]]] = {}
    llms_raw_by_rel: dict[str, str | None] = {}
    parsed_tokens_ready: set[str] = set()

    parse_miss_pages: list[Page] = []
    for page in pages:
        rel_str = page.rel.as_posix()
        cached_entry: CachedPageEntry | None = page.meta.get("_warm_cached_parse")
        if cached_entry is not None:
            if config.obsidian and cached_entry.tags:
                from md2site.obsidian import expand_tag_hierarchy

                page.tags = expand_tag_hierarchy((*page.tags, *cached_entry.tags))
            inc_deps_by_rel[rel_str] = list(cached_entry.inc_deps)
            anchors_by_rel[rel_str] = list(cached_entry.anchors)
            outgoing_refs_by_rel[rel_str] = list(cached_entry.outgoing_refs)
            llms_raw_by_rel[rel_str] = cached_entry.llms_raw_body
            if (
                raw_bodies is not None
                and cached_entry.llms_raw_body is not None
                and is_llms_eligible(page)
            ):
                raw_bodies[page.rel] = cached_entry.llms_raw_body
            for dep_abs, _st, dep_sha in cached_entry.inc_deps:
                if dep_sha:
                    inc_dep_sets.setdefault(Path(dep_abs), set()).add(page.rel)
        else:
            parse_miss_pages.append(page)

    cache_parsed_count = len(parse_miss_pages)

    if write and config.jobs > 1 and len(parse_miss_pages) >= PARALLEL_MIN_PAGES:
        par_res = parallel_parse_pages(config, parse_miss_pages, jobs=config.jobs)
        for page in parse_miss_pages:
            rel_str = page.rel.as_posix()
            item = par_res[rel_str]
            page.headings = list(item.headings)
            page.text = item.text
            if config.obsidian and item.tags:
                from md2site.obsidian import expand_tag_hierarchy

                page.tags = expand_tag_hierarchy((*page.tags, *item.tags))
            page.meta["_cached_anchors"] = list(item.anchors)
            if item.parse_diags:
                page.meta["_parse_diagnostics"] = list(item.parse_diags)
            if item.has_mermaid:
                page.meta["_has_mermaid"] = True
            if item.has_math:
                page.meta["_has_math"] = True
            if item.inline_sup is not None:
                page.meta["_inline_suppressions"] = item.inline_sup
            if item.page_desc:
                page.meta["_cached_desc"] = item.page_desc
            page._body = None
            if item.line_origins:
                line_maps[rel_str] = LineOriginMap(
                    body_line_offset=item.body_line_offset,
                    origins=item.line_origins,
                )
            include_diags.extend(item.include_diags)
            for dep_abs, _st, dep_sha in item.inc_deps:
                if dep_sha:
                    inc_dep_sets.setdefault(Path(dep_abs), set()).add(page.rel)
            inc_deps_by_rel[rel_str] = list(item.inc_deps)
            anchors_by_rel[rel_str] = list(item.anchors)
            outgoing_refs_by_rel[rel_str] = list(item.outgoing_refs)
            llms_raw_by_rel[rel_str] = item.llms_raw_body
            if raw_bodies is not None and item.llms_raw_body is not None and is_llms_eligible(page):
                raw_bodies[page.rel] = item.llms_raw_body
    else:
        for page in parse_miss_pages:
            rel_str = page.rel.as_posix()
            inc_deps, lmap, inc_diags, llms_body = _parse_single_page(
                page,
                config,
                engine,
                include_cache,
                collect_llms_body=bool(raw_bodies is not None or cache_active),
            )
            if lmap is not None:
                line_maps[rel_str] = lmap
            include_diags.extend(inc_diags)
            for dep_abs, _st, dep_sha in inc_deps:
                if dep_sha:
                    inc_dep_sets.setdefault(Path(dep_abs), set()).add(page.rel)
            if raw_bodies is not None and llms_body is not None and is_llms_eligible(page):
                raw_bodies[page.rel] = llms_body
            parsed_tokens_ready.add(rel_str)
            if collect_info:
                inc_deps_by_rel[rel_str] = inc_deps
                anchors_by_rel[rel_str] = (
                    [(aid, "html_id") for aid in sorted(page.meta.get("_artifact_anchors", ()))]
                    if page.kind == "artifact"
                    else extract_page_anchors(page, allow_html=config.allow_html)
                )
                outgoing_refs_by_rel[rel_str] = extract_outgoing_refs(
                    page.tokens,
                    toc_marker=config.toc_marker,
                    autolink_code_paths=config.autolink_code_paths,
                )
                llms_raw_by_rel[rel_str] = llms_body

    # Pass 2b: nav + index + resolve
    cfg_label = config.config_path.name if config.config_path is not None else "md2site.config.json"
    if used_inc_scan and _watch_mem is not None and "nav" in _watch_mem:
        nav = _watch_mem["nav"]
        nav_diags = list(_watch_mem["nav_diags"])
        nav_source = _watch_mem["nav_source"]
        nav_source_kind = _watch_mem["nav_source_kind"]
        nav_unlisted_count = _watch_mem["nav_unlisted_count"]
        nav_extra_assets = _watch_mem["nav_extra_assets"]
    else:
        nav_source = None
        nav_source_kind = "auto"
        nav_unlisted_count = 0
        nav_extra_assets = ()
        if config.nav is not None:
            nav, nav_diags = resolve_nav(pages, config.nav, config_file=cfg_label)
            nav_source_kind = "config"
        else:
            imp = import_navigation(config, pages)
            nav_source = imp.nav_source
            nav_unlisted_count = imp.unlisted_count
            nav_extra_assets = imp.extra_assets
            if imp.nav_source_kind in ("summary", "sidebar", "mkdocs"):
                nav = imp.nav
                nav_diags = list(imp.diagnostics)
                nav_source_kind = imp.nav_source_kind
            else:
                nav, auto_diags = resolve_nav(pages, None, config_file=cfg_label)
                nav_diags = [*imp.diagnostics, *auto_diags]
                nav_source_kind = imp.nav_source_kind

    include_dependents = {dep: tuple(sorted(rels)) for dep, rels in sorted(inc_dep_sets.items())}
    resolved_ext = resolve_extensions(config)
    site = Site(
        config=config,
        pages=pages,
        nav=nav,
        by_rel={},
        assets=list(nav_extra_assets),
        diagnostics=[
            *cache_diags,
            *scan_diags,
            *include_diags,
            *nav_diags,
            *resolved_ext.diagnostics,
        ],
        include_dependents=include_dependents,
        nav_source=nav_source,
        nav_source_kind=nav_source_kind,
        nav_unlisted_count=nav_unlisted_count,
    )
    if write:
        ext_errors = [d for d in resolved_ext.diagnostics if d.level == "error"]
        if ext_errors:
            raise ConfigError(ext_errors[0].message)

    def _ensure_page_tokens(p: Page) -> None:
        r_str = p.rel.as_posix()
        if r_str in parsed_tokens_ready:
            return
        p.meta.pop("_cached_anchors", None)
        p.meta.pop("_parse_diagnostics", None)
        _deps, lmap, _inc_d, _llms_b = _parse_single_page(
            p,
            config,
            engine,
            include_cache,
            collect_llms_body=bool(raw_bodies is not None),
        )
        if raw_bodies is not None and _llms_b is not None and is_llms_eligible(p):
            raw_bodies[p.rel] = _llms_b
        if lmap is not None:
            line_maps[r_str] = lmap
        parsed_tokens_ready.add(r_str)

    # Tag index depends only on finalized page.tags from Stage A parsing
    tag_index = build_tag_index(site.pages, config, site.diagnostics)

    # Resolve phase: cold path vs warm selective resolution
    resolve_fps: dict[str, str] = {}
    res_diags_by_rel: dict[str, list[Diagnostic]] = {}
    res_assets_by_rel: dict[str, list[tuple[str, str]]] = {}
    graph_targets_by_rel: dict[str, list[str]] = {}
    deferred_stage_b_pages: set[str] = set()

    if not collect_info:
        saved_pre_diags = list(site.diagnostics)
        site.diagnostics.clear()
        site_index = resolve_site_with_index(
            site, engine=engine, include_cache=include_cache, tag_index=tag_index
        )
        if line_maps:
            for idx, d in enumerate(site.diagnostics):
                if d.line is not None:
                    lmap = line_maps.get(d.file)
                    if lmap is not None:
                        site.diagnostics[idx] = lmap.remap(d)
        if saved_pre_diags:
            site.diagnostics[:0] = saved_pre_diags
    else:
        cfg_hash = header_payload["config_hash"] if header_payload else ""
        scanned_non_md = scan_extra.get("docs_non_md") if scan_extra else None
        scanned_dirs = scan_extra.get("docs_dirs") if scan_extra else None
        non_md_stats = scan_extra.get("non_md_stats", ()) if scan_extra else ()
        page_rel_strs: list[str] = [p.rel.as_posix() for p in site.pages]
        page_out_strs: list[str] = [p.out_rel.as_posix() for p in site.pages]
        rel_str_by_rel: dict[PurePosixPath, str] = dict(
            zip((p.rel for p in site.pages), page_rel_strs, strict=True)
        )
        out_rel_str_by_rel: dict[PurePosixPath, str] = dict(
            zip((p.rel for p in site.pages), page_out_strs, strict=True)
        )

        index_page_sigs: list[str] = []
        page_index_sigs_by_rel: dict[str, str] = {}
        for p, r_s, o_s in zip(site.pages, page_rel_strs, page_out_strs, strict=True):
            cent = p.meta.get("_warm_cached_parse")
            if cent is not None and cent.index_sig and cent.out_rel == o_s:
                p_idx_sig = cent.index_sig
            else:
                p_anc = anchors_by_rel.get(r_s, ())
                meta = p.meta
                rf = meta.get("redirect_from")
                p_idx_sig = _repr_sha256(
                    (
                        r_s,
                        o_s,
                        p.title,
                        p.aliases,
                        p.hidden,
                        p.draft,
                        p.order,
                        meta.get("permalink"),
                        meta.get("url"),
                        meta.get("slug"),
                        rf if isinstance(rf, tuple) else repr(rf),
                        tuple(p_anc),
                    )
                )
            page_index_sigs_by_rel[r_s] = p_idx_sig
            index_page_sigs.append(p_idx_sig)
        site_index_sig = _repr_sha256((cfg_hash, tuple(non_md_stats), tuple(index_page_sigs)))

        site_index: SiteIndex | None = None
        cached_alias_diags: list[Diagnostic] = []

        def _get_site_index() -> SiteIndex:
            nonlocal site_index, cached_alias_diags
            if site_index is None:
                if (
                    _watch_mem is not None
                    and _watch_mem.get("site_index_sig") == site_index_sig
                    and _watch_mem.get("site_index") is not None
                ):
                    site_index = _watch_mem["site_index"]
                    new_map = {p.rel: p for p in site.pages}
                    site_index.pages_by_rel.clear()
                    site_index.pages_by_rel.update(new_map)
                    site.by_rel = site_index.pages_by_rel
                    w_adiags = _watch_mem.get("alias_diags")
                    if w_adiags:
                        cached_alias_diags = list(w_adiags)
                else:
                    alias_start = len(site.diagnostics)
                    site_index = build_index(
                        site, docs_non_md=scanned_non_md, docs_dirs=scanned_dirs
                    )
                    cached_alias_diags = list(site.diagnostics[alias_start:])
            return site_index

        index_sig_match = bool(
            warm_cache is not None and warm_cache.site_fps.get("site_index_sig") == site_index_sig
        )
        ext_assets_ok = True
        if index_sig_match and warm_cache is not None:
            raw_ext = warm_cache.site_fps.get("ext_res_assets", "")
            if raw_ext:
                docs_norm_str = str(config.docs_dir.resolve())
                for path_str, st_list in json.loads(raw_ext):
                    cur_ext_st = stat_file_tuple(path_str)
                    expected_st = (
                        (st_list[0], st_list[1], st_list[2], st_list[3])
                        if st_list is not None
                        else None
                    )
                    if (
                        cur_ext_st != expected_st
                        or (
                            cur_ext_st is not None
                            and warm_cache.header_mtime_ns > 0
                            and cur_ext_st[0] >= warm_cache.header_mtime_ns
                        )
                    ) and not path_str.startswith(docs_norm_str):
                        ext_assets_ok = False
                        break

        can_fast_reuse_resolve = index_sig_match and ext_assets_ok

        ignore_globs_compiled = tuple(compile_glob(g) for g in config.link_ignore)
        disk_stat_cache: dict[Path, StatTuple | None] = {}
        resolve_miss_pages: list[Page] = []

        if can_fast_reuse_resolve and warm_cache is not None:
            raw_adiags = warm_cache.site_fps.get("alias_diags", "")
            if raw_adiags:
                cached_alias_diags = [_dict_to_diag(d) for d in json.loads(raw_adiags)]
                site.diagnostics.extend(cached_alias_diags)
            for p, rel_str in zip(site.pages, page_rel_strs, strict=True):
                cached_entry = p.meta.get("_warm_cached_parse")
                if cached_entry is not None:
                    resolve_fps[rel_str] = cached_entry.resolve_fp
                    pdiags = p.meta.get("_parse_diagnostics")
                    if pdiags:
                        site.diagnostics.extend(pdiags)
                    if cached_entry.res_diags:
                        site.diagnostics.extend(cached_entry.res_diags)
                    if cached_entry.res_assets:
                        for src_str, dest_posix in cached_entry.res_assets:
                            site.assets.append(
                                AssetCopy(src=Path(src_str), dest_rel=PurePosixPath(dest_posix))
                            )
                        res_assets_by_rel[rel_str] = list(cached_entry.res_assets)
                    res_diags_by_rel[rel_str] = list(cached_entry.res_diags)
                    graph_targets_by_rel[rel_str] = list(cached_entry.graph_targets)
                else:
                    src_info = p.meta.get("_warm_src_info")
                    src_sha = src_info[2] if src_info else ""
                    rfp, g_targets = compute_resolve_fp(
                        p,
                        outgoing_refs=outgoing_refs_by_rel.get(rel_str, ()),
                        inc_deps=inc_deps_by_rel.get(rel_str, ()),
                        src_sha256=src_sha,
                        config_hash=cfg_hash,
                        site_index=_get_site_index(),
                        config=config,
                        disk_stat_cache=disk_stat_cache,
                        ignore_globs_compiled=ignore_globs_compiled,
                    )
                    resolve_fps[rel_str] = rfp
                    resolve_miss_pages.append(p)
                    graph_targets_by_rel[rel_str] = [dst.as_posix() for dst in g_targets]
        else:
            sidx = _get_site_index()
            for p, rel_str in zip(site.pages, page_rel_strs, strict=True):
                cached_entry = p.meta.get("_warm_cached_parse")
                if cached_entry is not None:
                    src_sha = cached_entry.src_sha256
                else:
                    src_info = p.meta.get("_warm_src_info")
                    src_sha = src_info[2] if src_info else ""

                rfp, g_targets = compute_resolve_fp(
                    p,
                    outgoing_refs=outgoing_refs_by_rel.get(rel_str, ()),
                    inc_deps=inc_deps_by_rel.get(rel_str, ()),
                    src_sha256=src_sha,
                    config_hash=cfg_hash,
                    site_index=sidx,
                    config=config,
                    disk_stat_cache=disk_stat_cache,
                    ignore_globs_compiled=ignore_globs_compiled,
                )
                resolve_fps[rel_str] = rfp

                if cached_entry is not None and cached_entry.resolve_fp == rfp:
                    # Warm resolve HIT: reuse cached per-page diagnostics, assets, and graph edges
                    pdiags = p.meta.get("_parse_diagnostics")
                    if pdiags:
                        site.diagnostics.extend(pdiags)
                    if cached_entry.res_diags:
                        site.diagnostics.extend(cached_entry.res_diags)
                    if cached_entry.res_assets:
                        for src_str, dest_posix in cached_entry.res_assets:
                            site.assets.append(
                                AssetCopy(src=Path(src_str), dest_rel=PurePosixPath(dest_posix))
                            )
                        res_assets_by_rel[rel_str] = list(cached_entry.res_assets)
                    res_diags_by_rel[rel_str] = list(cached_entry.res_diags)
                    graph_targets_by_rel[rel_str] = list(cached_entry.graph_targets)
                else:
                    resolve_miss_pages.append(p)
                    graph_targets_by_rel[rel_str] = [dst.as_posix() for dst in g_targets]

        changed_backlink_rels: set[str] = set()
        # Defer resolve+render to Stage B workers ONLY when >= PARALLEL_MIN_PAGES misses
        # and jobs > 1
        use_parallel_render = (
            write and config.jobs > 1 and len(resolve_miss_pages) >= PARALLEL_MIN_PAGES
        )
        if use_parallel_render:
            for p in resolve_miss_pages:
                rel_str = rel_str_by_rel[p.rel]
                deferred_stage_b_pages.add(rel_str)
                # Still surface parse diagnostics cleanly right away
                pdiags = p.meta.get("_parse_diagnostics")
                if pdiags:
                    site.diagnostics.extend(pdiags)
        elif resolve_miss_pages:
            sidx = _get_site_index()
            for p in resolve_miss_pages:
                _ensure_page_tokens(p)
            saved_pre_diags = list(site.diagnostics)
            site.diagnostics.clear()
            resolve_site_with_index(
                site,
                index=sidx,
                pages=resolve_miss_pages,
                collect_page_targets=True,
                engine=engine,
                include_cache=include_cache,
                tag_index=tag_index,
            )
            if line_maps:
                for idx, d in enumerate(site.diagnostics):
                    if d.line is not None:
                        lmap = line_maps.get(d.file)
                        if lmap is not None:
                            site.diagnostics[idx] = lmap.remap(d)

            new_resolved_diags = list(site.diagnostics)
            if saved_pre_diags:
                site.diagnostics[:0] = saved_pre_diags

            resolved_by_file: dict[str, list[Diagnostic]] = {}
            for _d in new_resolved_diags:
                resolved_by_file.setdefault(_d.file, []).append(_d)

            miss_edges_changed = False
            for p in resolve_miss_pages:
                rel_str = rel_str_by_rel[p.rel]
                obs_deps = p.meta.get("_obsidian_deps")
                if obs_deps:
                    cur_deps = list(inc_deps_by_rel.get(rel_str, ()))
                    seen_p = {d[0] for d in cur_deps}
                    for dep_s in obs_deps:
                        if dep_s not in seen_p:
                            dep_p = Path(dep_s)
                            dep_st = stat_file_tuple(dep_p)
                            dep_sha = ""
                            if dep_st is not None:
                                try:
                                    dep_sha = sha256_bytes(dep_p.read_bytes())
                                except OSError:
                                    dep_sha = ""
                            cur_deps.append((dep_s, dep_st, dep_sha))
                            seen_p.add(dep_s)
                    inc_deps_by_rel[rel_str] = cur_deps
                gt = list(p.meta.get("_graph_targets", ()))
                cached_entry = p.meta.get("_warm_cached_parse")
                scan_d_set = (
                    set(cached_entry.scan_diags)
                    if cached_entry is not None
                    else set(p.meta.get("_warm_scan_diags", ()))
                )
                parse_d_set = set(p.meta.get("_parse_diagnostics", ()))
                res_diags_by_rel[rel_str] = filter_resolved_diags_for_page(
                    resolved_by_file.get(rel_str, ()),
                    page_rel=rel_str,
                    parse_diag_set=parse_d_set,
                    scan_diag_set=scan_d_set,
                )
                p_assets = list(p.meta.get("_resolved_assets", ()))
                if p_assets:
                    res_assets_by_rel[rel_str] = p_assets
                    for src_str, dest_posix in p_assets:
                        site.assets.append(
                            AssetCopy(src=Path(src_str), dest_rel=PurePosixPath(dest_posix))
                        )
                new_gt_strs = [dst.as_posix() for dst in gt]
                graph_targets_by_rel[rel_str] = new_gt_strs
                prev_cent = (
                    cached_entry
                    if cached_entry is not None
                    else (warm_cache.pages.get(rel_str) if warm_cache is not None else None)
                )
                if prev_cent is not None:
                    old_tgts = set(prev_cent.graph_targets)
                    new_tgts = set(new_gt_strs)
                    if old_tgts != new_tgts:
                        miss_edges_changed = True
                        if config.backlinks:
                            changed_backlink_rels.update(old_tgts ^ new_tgts)
                else:
                    miss_edges_changed = True

            if (
                used_inc_scan
                and not miss_edges_changed
                and _watch_mem is not None
                and _watch_mem.get("site_graph") is not None
            ):
                site.graph = _watch_mem["site_graph"]

        def _ensure_site_graph() -> None:
            if site.graph is None:
                all_edges: list[tuple[PurePosixPath, PurePosixPath]] = []
                all_embed_edges: list[tuple[PurePosixPath, PurePosixPath]] = []
                for p in site.pages:
                    r_s = rel_str_by_rel[p.rel]
                    gts = graph_targets_by_rel.get(r_s)
                    if gts:
                        src_rel = p.rel
                        for gt_s in gts:
                            all_edges.append((src_rel, PurePosixPath(gt_s)))
                    emb_ts = p.meta.get("_embed_targets")
                    if emb_ts:
                        src_rel = p.rel
                        for emb_s in emb_ts:
                            all_embed_edges.append((src_rel, PurePosixPath(emb_s)))
                site.graph = build_link_graph(site.pages, all_edges, embed_edges=all_embed_edges)

        if not write:
            _ensure_site_graph()

        # Merge favicon and social_image meta assets cleanly once across all pages
        meta_extras, meta_warnings = collect_meta_assets(config, site.pages)
        for dest_rel, extra_asset in meta_extras.items():
            site.assets.append(AssetCopy(src=extra_asset.src, dest_rel=dest_rel))
        for warn_msg in meta_warnings:
            site.diagnostics.append(
                Diagnostic(
                    level="warning",
                    code=MD2S002,
                    file=cfg_label,
                    line=None,
                    message=warn_msg,
                    target=config.favicon,
                )
            )

    copy_markdown_active = (
        config.copy_markdown and len(site.pages) <= config.copy_markdown_max_pages
    )
    if config.copy_markdown and not copy_markdown_active:
        site.diagnostics.append(
            Diagnostic(
                level="info",
                code=MD2S021,
                file="md2site.config.json",
                line=None,
                message=(
                    f"copy_markdown disabled: {len(site.pages)} pages exceeds "
                    f"copy_markdown_max_pages ({config.copy_markdown_max_pages})"
                ),
            )
        )

    if config.glossary:
        from md2site.ext_abbr import apply_glossary_to_site

        apply_glossary_to_site(site.pages, config.glossary, site.diagnostics)

    from md2site.pageheader import build_page_header_html, resolve_build_date, resolve_file_chip

    hdr_build_date = resolve_build_date(config)
    hdr_missing_bd_warned = [False]
    hdr_seen_assets: set[PurePosixPath] = set()
    hdr_diags: list[Diagnostic] = []
    hdr_assets: list[AssetCopy] = []
    repo_root_res = config.repo_root.resolve()
    for p in site.pages:
        if p.out_rel in site.synthetic_out_rels:
            continue
        for tok in p.tokens:
            if tok.type == "step_chip":
                entry = str(tok.meta.get("entry", ""))
                ln = int(tok.meta.get("line", 1))
                tok.meta["chip"] = resolve_file_chip(
                    entry,
                    page=p,
                    config=config,
                    line_no=ln,
                    diagnostics=hdr_diags,
                    assets_out=hdr_assets,
                    seen_assets=hdr_seen_assets,
                    repo_root_resolved=repo_root_res,
                )
        hdr_html = build_page_header_html(
            p,
            config,
            diagnostics=hdr_diags,
            copy_markdown_enabled=copy_markdown_active,
            assets_out=hdr_assets,
            seen_assets=hdr_seen_assets,
            build_date=hdr_build_date,
            missing_build_date_warned=hdr_missing_bd_warned,
            repo_root_resolved=repo_root_res,
        )
        if hdr_html:
            p.meta["_page_header_html"] = hdr_html
        else:
            p.meta.pop("_page_header_html", None)
        if "components-js" in p.needs:
            p.meta["_needs"] = sorted(p.needs)
    if hdr_diags:
        site.diagnostics.extend(hdr_diags)
    if hdr_assets:
        site.assets.extend(hdr_assets)

    if site.assets:
        seen_asset_dests: set[PurePosixPath] = set()
        deduped_assets: list[AssetCopy] = []
        for a in sorted(site.assets, key=lambda item: (item.dest_rel.as_posix(), str(item.src))):
            if a.dest_rel not in seen_asset_dests:
                seen_asset_dests.add(a.dest_rel)
                deduped_assets.append(a)
        site.assets = deduped_assets

    if not write:
        external_result: ExternalResult | None = None
        if external is not None:
            from md2site.extcheck import run_external_check

            external_result = run_external_check(site, config, external)
            site.diagnostics = [*site.diagnostics, *external_result.diagnostics]
        site.diagnostics = apply_suppressions(site, site.diagnostics, config)
        baseline_active = False
        baseline_new_count = 0
        baselined_count = 0
        if apply_configured_baseline and (baseline_path is not None or config.baseline.strip()):
            resolved_bl = resolve_baseline_path(config, baseline_path)
            if resolved_bl is not None:
                entries = load_baseline_file(resolved_bl)
                bl_res = apply_baseline(site.diagnostics, entries, resolved_bl.name)
                site.diagnostics = list(bl_res.diagnostics)
                baseline_active = True
                baseline_new_count = bl_res.new_count
                baselined_count = bl_res.baselined_count
        site.diagnostics.sort(key=sort_key)
        duration_ms = int((time.perf_counter() - t0) * 1000)
        return BuildResult(
            site=site,
            diagnostics=list(site.diagnostics),
            written_files=[],
            skipped_count=0,
            removed_files=[],
            duration_ms=duration_ms,
            baseline_active=baseline_active,
            baseline_new_count=baseline_new_count,
            baselined_count=baselined_count,
            external=external_result,
        )

    out_dir = config.output_dir
    validate_safe_output_dir(out_dir, config)
    cold_out = not out_dir.exists()
    if config.git_dates:
        apply_git_dates(config, site.pages)

    has_mermaid = any(bool(config.mermaid and p.meta.get("_has_mermaid")) for p in site.pages)
    has_math = any(bool(config.math.enabled and p.meta.get("_has_math")) for p in site.pages)
    has_components_js = any(
        "components-js" in p.needs or "components-js" in (p.meta.get("_needs") or ())
        for p in site.pages
    )
    has_widgets = any(
        "widgets-js" in p.needs or "widgets-js" in (p.meta.get("_needs") or ()) for p in site.pages
    )

    # Search index caching: regenerate only if indexed page content changed or outputs missing
    search_payloads = None
    search_sharded = False
    search_shard_count = 0
    search_fp = ""
    search_reused = False
    new_file_stats: dict[str, tuple[StatTuple, str]] = {}

    out_dir_str = str(out_dir)
    search_sigs_by_rel: dict[str, str] = {}
    if config.search.enabled:
        valid_page_rels = {p.rel.as_posix() for p in site.pages if not p.draft}
        inbound_srcs: dict[str, set[str]] = {}
        if collect_info:
            for src_s, tgts in graph_targets_by_rel.items():
                if src_s not in valid_page_rels:
                    continue
                for dst_s in tgts:
                    if dst_s != src_s and dst_s in valid_page_rels:
                        inbound_srcs.setdefault(dst_s, set()).add(src_s)
        else:
            for p in site.pages:
                src_s = p.rel.as_posix()
                if src_s not in valid_page_rels:
                    continue
                for dst in p.meta.get("_graph_targets", ()):
                    dst_s = dst.as_posix()
                    if dst_s != src_s and dst_s in valid_page_rels:
                        inbound_srcs.setdefault(dst_s, set()).add(src_s)
        search_in_degrees = {dst_s: len(srcs) for dst_s, srcs in inbound_srcs.items()}

        if cache_active:
            sig_items: list[str] = []
            for p, r_s in zip(site.pages, page_rel_strs, strict=True):
                cent = p.meta.get("_warm_cached_parse")
                if cent is not None and cent.search_sig:
                    psig = cent.search_sig
                else:
                    psig = collect_page_search_entry_sig(p)
                search_sigs_by_rel[r_s] = psig
                sig_items.append(psig)
            in_deg_sig = tuple(
                (r, min(7, c.bit_length())) for r, c in sorted(search_in_degrees.items()) if c > 0
            )
            search_fp = _repr_sha256(
                (
                    config.search.enabled,
                    config.search.body_chars,
                    config.search.max_index_bytes,
                    config.search.shard_threshold_bytes,
                    config.search.fuzzy,
                    config.search.stemming,
                    in_deg_sig,
                    tuple(sig_items),
                )
            )
            if warm_cache is not None and warm_cache.site_fps.get("search") == search_fp:
                cached_sharded = warm_cache.site_fps.get("search_sharded") == "1"
                cached_scount = int(warm_cache.site_fps.get("search_shard_count", "0"))
                needed_search_files = (
                    [
                        "assets/search-index-meta.js",
                        *(f"assets/search-body-{i}.js" for i in range(cached_scount)),
                    ]
                    if cached_sharded
                    else ["assets/search-index.js"]
                )
                all_s_ok = True
                for srel in needed_search_files:
                    finfo = warm_cache.file_stats.get(srel)
                    if finfo is None or not verify_cached_output_file(
                        _out_dest_str(out_dir_str, srel),
                        cached_stat=finfo[0],
                        cached_sha256=finfo[1],
                        header_mtime_ns=warm_cache.header_mtime_ns,
                    ):
                        all_s_ok = False
                        break
                    new_file_stats[srel] = finfo
                if all_s_ok:
                    search_reused = True
                    search_sharded = cached_sharded
                    search_shard_count = cached_scount

        if not search_reused:
            search_payloads = build_search_payloads(site, in_degrees=search_in_degrees)
            search_sharded = search_payloads.sharded
            search_shard_count = len(search_payloads.body_shards)

    nav_windowed = is_windowed_nav(site)
    nav_src_stat = stat_file_tuple(site.nav_source) if site.nav_source is not None else None
    global_render_sig = ""
    if cache_active:
        global_render_sig = _repr_sha256(
            (
                site_index_sig,
                header_payload["template_static_hash"],
                header_payload["custom_css_hash"],
                nav_src_stat,
                has_mermaid,
                has_math,
                search_sharded,
                config.git_dates,
                config.backlinks,
                nav_windowed,
            )
        )

    global_render_match = bool(
        cache_active
        and warm_cache is not None
        and can_fast_reuse_resolve
        and warm_cache.site_fps.get("global_render_sig") == global_render_sig
        and "full_nav_hash" in warm_cache.site_fps
    )

    session: RenderSession | None = None

    def _get_session() -> RenderSession:
        nonlocal session
        if session is None:
            if (
                _watch_mem is not None
                and global_render_match
                and _watch_mem.get("global_render_sig") == global_render_sig
                and _watch_mem.get("session") is not None
            ):
                if collect_info:
                    if not config.backlinks and _watch_mem.get("site_graph") is not None:
                        site.graph = _watch_mem["site_graph"]
                    else:
                        _ensure_site_graph()
                reused_sess: RenderSession = _watch_mem["session"]
                reused_sess.site = site
                reused_sess.pages_by_rel = {p.rel: p for p in site.pages}
                session = reused_sess
            else:
                if collect_info and config.backlinks:
                    _ensure_site_graph()
                session = RenderSession.create(
                    site,
                    search_sharded=search_sharded,
                    tag_index=tag_index,
                    extensions=resolved_ext,
                )
        return session

    if not global_render_match:
        session = _get_session()

    nav_data_js: str | None = None
    nav_data_fp = ""
    nav_data_reused = False
    full_nav_hash = (
        warm_cache.site_fps["full_nav_hash"]
        if (global_render_match and warm_cache is not None)
        else (nav_tree_full_hash(site.nav) if cache_active else "")
    )
    if nav_windowed:
        if cache_active:
            nav_data_fp = sha256_bytes(f"{full_nav_hash}:{config.nav_sibling_limit}".encode())
            if warm_cache is not None and warm_cache.site_fps.get("nav_data") == nav_data_fp:
                nfinfo = warm_cache.file_stats.get("assets/nav-data.js")
                if nfinfo is not None and verify_cached_output_file(
                    _out_dest_str(out_dir_str, "assets/nav-data.js"),
                    cached_stat=nfinfo[0],
                    cached_sha256=nfinfo[1],
                    header_mtime_ns=warm_cache.header_mtime_ns,
                ):
                    nav_data_reused = True
                    new_file_stats["assets/nav-data.js"] = nfinfo
        if not nav_data_reused:
            nav_data_js = build_nav_data_js(_get_session())

    written: list[Path] = []
    skipped = 0

    extra_local_files = [
        (entry.src, entry.dest_rel)
        for entry in (*resolved_ext.extra_css, *resolved_ext.extra_js)
        if entry.src is not None and entry.dest_rel is not None
    ]
    extra_local_dests = [dest for _, dest in extra_local_files]

    static_written = emit_static(
        config,
        out_dir,
        has_mermaid=has_mermaid,
        has_math=has_math,
        has_components_js=has_components_js,
        has_widgets=has_widgets,
        search_index_js=search_payloads.index_js
        if (search_payloads and not search_reused)
        else None,
        search_meta_js=search_payloads.meta_js if (search_payloads and not search_reused) else None,
        search_body_shards=search_payloads.body_shards
        if (search_payloads and not search_reused)
        else (),
        nav_data_js=None if nav_data_reused else nav_data_js,
        skip_search_write=search_reused,
        skip_nav_data_write=nav_data_reused,
        extra_files=extra_local_files,
    )
    written.extend(static_written)
    static_expected = plan_static_rel_paths(
        config,
        has_mermaid=has_mermaid,
        has_math=has_math,
        has_components_js=has_components_js,
        has_widgets=has_widgets,
        has_search_index=config.search.enabled,
        search_shard_count=search_shard_count,
        search_sharded=search_sharded,
        nav_windowed=nav_windowed,
        extra_dests=extra_local_dests,
    )
    skipped += max(0, len(static_expected) - len(static_written))

    if cache_active and search_payloads is not None:
        if search_payloads.sharded and search_payloads.meta_js is not None:
            st_meta = stat_file_tuple(out_dir / "assets/search-index-meta.js")
            if st_meta is not None:
                new_file_stats["assets/search-index-meta.js"] = (
                    st_meta,
                    sha256_bytes(search_payloads.meta_js.encode("utf-8")),
                )
            for s_idx, s_js in enumerate(search_payloads.body_shards):
                srel = f"assets/search-body-{s_idx}.js"
                st_s = stat_file_tuple(out_dir / srel)
                if st_s is not None:
                    new_file_stats[srel] = (st_s, sha256_bytes(s_js.encode("utf-8")))
        elif search_payloads.index_js is not None:
            st_idx = stat_file_tuple(out_dir / "assets/search-index.js")
            if st_idx is not None:
                new_file_stats["assets/search-index.js"] = (
                    st_idx,
                    sha256_bytes(search_payloads.index_js.encode("utf-8")),
                )
    if cache_active and nav_data_js is not None:
        st_nd = stat_file_tuple(out_dir / "assets/nav-data.js")
        if st_nd is not None:
            new_file_stats["assets/nav-data.js"] = (
                st_nd,
                sha256_bytes(nav_data_js.encode("utf-8")),
            )

    copies_written = emit_copies(site, out_dir)
    written.extend(copies_written)
    skipped += max(0, len(site.assets) - len(copies_written))

    expected_rel_paths: list[str] = [
        *(p.as_posix() for p in static_expected),
        *(a.dest_rel.as_posix() for a in site.assets),
    ]
    if getattr(site, "_has_design_system", False) or config.design_system.export:
        from md2site.tokens import collect_tokens, export_tokens_css, export_tokens_dtcg_json

        tok_bundle = collect_tokens(config)
        tok_json = export_tokens_dtcg_json(tok_bundle).encode("utf-8")
        tok_css = export_tokens_css(tok_bundle).encode("utf-8")
        for rel_str, payload in (
            ("assets/design-tokens.json", tok_json),
            ("assets/design-tokens.css", tok_css),
        ):
            dest = out_dir / rel_str
            expected_rel_paths.append(rel_str)
            if write_if_changed(dest, payload):
                written.append(dest)
            else:
                skipped += 1
            st_tok = stat_file_tuple(dest)
            if st_tok is not None:
                new_file_stats[rel_str] = (st_tok, sha256_bytes(payload))
    has_root_index = False
    created_dirs: set[str] = {out_dir_str}
    root_index_rel = PurePosixPath("index.html")

    if copy_markdown_active:
        from md2site.search import _safe_js_json

        cm_index = site_index if site_index is not None else build_index(site.pages)
        cm_eligible = {
            p.out_rel
            for p in site.pages
            if not p.draft and p.out_rel not in site.synthetic_out_rels
        }
        for p in site.pages:
            if p.out_rel in site.synthetic_out_rels or p.kind == "artifact":
                continue
            body_str = raw_bodies.get(p.rel) if raw_bodies is not None else None
            if body_str is None and p.src.is_file():
                try:
                    raw_src = p.src.read_text(encoding="utf-8")
                    body_str = split_front_matter(
                        raw_src,
                        max_bytes=config.max_front_matter_bytes,
                        parser=config.frontmatter.parser,
                    ).body
                except OSError:
                    body_str = ""
            body_str = body_str or ""
            rewritten_md = rewrite_markdown_for_llms(
                body_str,
                page=p,
                index=cm_index,
                config=config,
                eligible_out_rels=cm_eligible,
            )
            prompt_fm = p.meta.get("prompt")
            if config.copy_prompt_in_markdown and isinstance(prompt_fm, str) and prompt_fm.strip():
                rewritten_md = (
                    rewritten_md.rstrip("\n") + "\n\n```text\n" + prompt_fm.rstrip("\n") + "\n```\n"
                )
            key_str = p.out_rel.as_posix()
            payload_rel = f"assets/md/{key_str}.js"
            js_body = (
                "window.__MD2SITE_MD__=window.__MD2SITE_MD__||{};"
                f"window.__MD2SITE_MD__[{_safe_js_json(key_str)}]={_safe_js_json(rewritten_md)};"
            )
            dest_js = out_dir / payload_rel
            if write_if_changed(dest_js, js_body.encode("utf-8"), created_dirs=created_dirs):
                written.append(dest_js)
            else:
                skipped += 1
            expected_rel_paths.append(payload_rel)

    # Determine per-page render hits vs misses
    render_fps: dict[str, str] = {}
    out_stats_by_rel: dict[str, tuple[StatTuple | None, str]] = {}
    render_hits: list[Page] = []
    render_misses: list[Page] = []

    if cache_active:
        resolve_miss_set = (
            {rel_str_by_rel[p.rel] for p in resolve_miss_pages} if resolve_miss_pages else set()
        )
        can_reuse_render_fps = global_render_match and not deferred_stage_b_pages
        site_flags: list[Any] | None = None
        nav_hash_cache: dict[str, Any] = {}
        out_rel_strs_by_rel = out_rel_str_by_rel
        header_mtime_ns_val = warm_cache.header_mtime_ns if warm_cache is not None else 0
        for page, rel_str, out_s in zip(site.pages, page_rel_strs, page_out_strs, strict=True):
            if out_s == "index.html":
                has_root_index = True
            cached_entry = page.meta.get("_warm_cached_parse")
            if (
                can_reuse_render_fps
                and cached_entry is not None
                and cached_entry.render_fp
                and rel_str not in resolve_miss_set
                and rel_str not in changed_backlink_rels
            ):
                rfp_render = cached_entry.render_fp
            else:
                sess = _get_session()
                if site_flags is None:
                    site_flags = iter_site_render_flags(sess, config)
                rfp_render = _render_fp_for_page(
                    page,
                    site=site,
                    session=sess,
                    resolve_fp=resolve_fps[rel_str],
                    full_nav_hash=full_nav_hash,
                    header_payload=header_payload,
                    site_render_flags=site_flags,
                    tag_index=tag_index,
                    out_rel_strs=out_rel_strs_by_rel,
                    nav_hash_cache=nav_hash_cache,
                )
            render_fps[rel_str] = rfp_render
            if (
                rel_str not in deferred_stage_b_pages
                and cached_entry is not None
                and cached_entry.resolve_fp == resolve_fps[rel_str]
                and cached_entry.render_fp == rfp_render
                and warm_cache is not None
                and verify_cached_output_file(
                    _out_dest_str(out_dir_str, out_s),
                    cached_stat=cached_entry.out_stat,
                    cached_sha256=cached_entry.out_sha256,
                    header_mtime_ns=header_mtime_ns_val,
                )
            ):
                render_hits.append(page)
                out_stats_by_rel[rel_str] = (cached_entry.out_stat, cached_entry.out_sha256)
                expected_rel_paths.append(out_s)
            else:
                render_misses.append(page)
    else:
        for page in site.pages:
            if page.out_rel == root_index_rel:
                has_root_index = True
        render_misses = list(site.pages)

    cache_reused_count = len(render_hits)
    cache_rendered_count = len(render_misses)
    skipped += cache_reused_count

    if config.jobs > 1 and len(render_misses) >= PARALLEL_MIN_PAGES:
        all_edges = [
            (p.rel, PurePosixPath(t))
            for p in site.pages
            for t in graph_targets_by_rel.get(p.rel.as_posix(), ())
        ]
        par_render = parallel_render_pages(
            site,
            render_misses,
            anchors_by_rel=anchors_by_rel,
            graph_edges=all_edges,
            search_sharded=search_sharded,
            jobs=config.jobs,
        )
        emitted_10 = any(d.code == MD2S010 for d in site.diagnostics)
        emitted_11 = any(d.code == MD2S011 for d in site.diagnostics)
        extra_par_assets: list[AssetCopy] = []
        for page in sorted(render_misses, key=lambda item: item.rel.as_posix()):
            rel_str = page.rel.as_posix()
            pres = par_render[rel_str]
            filtered_res_diags: list[Diagnostic] = []
            for d in pres.res_diags:
                if d.code == MD2S010:
                    if emitted_10:
                        continue
                    emitted_10 = True
                elif d.code == MD2S011:
                    if emitted_11:
                        continue
                    emitted_11 = True
                filtered_res_diags.append(d)
            if rel_str in deferred_stage_b_pages:
                site.diagnostics.extend(filtered_res_diags)
                res_diags_by_rel[rel_str] = filtered_res_diags
                res_assets_by_rel[rel_str] = list(pres.res_assets)
                graph_targets_by_rel[rel_str] = list(pres.graph_targets)
                for src_s, dest_p in pres.res_assets:
                    extra_par_assets.append(
                        AssetCopy(src=Path(src_s), dest_rel=PurePosixPath(dest_p))
                    )
            out_s_p = page.out_rel.as_posix()
            dest_str = _out_dest_str(out_dir_str, out_s_p)
            expected_rel_paths.append(out_s_p)
            if _write_site_file(
                out_dir,
                dest_str,
                pres.html_bytes,
                created_dirs=created_dirs,
                check_existing=not cold_out,
            ):
                written.append(Path(dest_str))
            else:
                skipped += 1
            if cache_active:
                out_stats_by_rel[rel_str] = (
                    stat_file_tuple(Path(dest_str)),
                    sha256_bytes(pres.html_bytes),
                )
        if extra_par_assets:
            existing_dests = {a.dest_rel for a in site.assets}
            new_par_assets = [a for a in extra_par_assets if a.dest_rel not in existing_dests]
            if new_par_assets:
                new_site_view = Site(
                    config=site.config,
                    pages=site.pages,
                    nav=site.nav,
                    by_rel=site.by_rel,
                    assets=new_par_assets,
                    diagnostics=[],
                )
                extra_written = emit_copies(new_site_view, out_dir)
                written.extend(extra_written)
                skipped += max(0, len(new_par_assets) - len(extra_written))
                expected_rel_paths.extend(a.dest_rel.as_posix() for a in new_par_assets)
                site.assets.extend(new_par_assets)
    else:
        for page in render_misses:
            rel_str = page.rel.as_posix()
            if rel_str not in parsed_tokens_ready and (not collect_info or not page.tokens):
                _ensure_page_tokens(page)
                temp_site = Site(
                    config=site.config,
                    pages=site.pages,
                    nav=site.nav,
                    by_rel=site.by_rel,
                    assets=[],
                    diagnostics=[],
                    graph=site.graph,
                )
                resolve_site_with_index(
                    temp_site,
                    index=_get_site_index() if collect_info else None,
                    pages=[page],
                    collect_page_targets=False,
                    engine=engine,
                    include_cache=include_cache,
                    tag_index=tag_index,
                )
            if page.kind == "artifact":
                from md2site.artifacts import effective_artifact_mode

                if effective_artifact_mode(page.meta, config) == "standalone":
                    html_bytes = page.src.read_bytes()
                else:
                    body_html = render(page, engine) if page.tokens else ""
                    full_html = render_page(site, page, body_html, session=_get_session())
                    html_bytes = full_html.encode("utf-8")
            else:
                body_html = render(page, engine)
                full_html = render_page(site, page, body_html, session=_get_session())
                if _watch_mem is not None:
                    page.tokens.clear()
                    page._body = None
                html_bytes = full_html.encode("utf-8")
            out_s_miss = out_rel_str_by_rel[page.rel] if collect_info else page.out_rel.as_posix()
            dest_str = _out_dest_str(out_dir_str, out_s_miss)
            expected_rel_paths.append(out_s_miss)
            if _write_site_file(
                out_dir,
                dest_str,
                html_bytes,
                created_dirs=created_dirs,
                check_existing=not cold_out,
            ):
                written.append(Path(dest_str))
            else:
                skipped += 1
            if cache_active:
                out_stats_by_rel[rel_str] = (
                    stat_file_tuple(dest_str),
                    sha256_bytes(html_bytes),
                )

    new_syn_fps: dict[str, str] = {}
    new_tag_fps: dict[str, str] = {}
    new_site_fps: dict[str, str] = {}
    if search_fp:
        new_site_fps["search"] = search_fp
        new_site_fps["search_sharded"] = "1" if search_sharded else "0"
        new_site_fps["search_shard_count"] = str(search_shard_count)
    if nav_data_fp:
        new_site_fps["nav_data"] = nav_data_fp

    header_mtime_ns = warm_cache.header_mtime_ns if warm_cache is not None else 0

    all_syn_reused = False
    if session is None and cache_active and global_render_match and warm_cache is not None:
        all_syn_ok = True
        temp_syn_paths: list[str] = []
        for syn_rel_s, syn_fp_val in warm_cache.syn_dir_fps.items():
            st_info = warm_cache.file_stats.get(syn_rel_s)
            if st_info is None or not verify_cached_output_file(
                _out_dest_str(out_dir_str, syn_rel_s),
                cached_stat=st_info[0],
                cached_sha256=st_info[1],
                header_mtime_ns=header_mtime_ns,
            ):
                all_syn_ok = False
                break
            temp_syn_paths.append(syn_rel_s)
            new_syn_fps[syn_rel_s] = syn_fp_val
            new_file_stats[syn_rel_s] = st_info
        if all_syn_ok:
            all_syn_reused = True
            expected_rel_paths.extend(temp_syn_paths)
            skipped += len(temp_syn_paths)
        else:
            new_syn_fps.clear()

    if not all_syn_reused:
        sess_syn = _get_session()
        for syn_out_rel, dir_node in sess_syn.synthetic_dirs:
            rel_str = syn_out_rel.as_posix()
            expected_rel_paths.append(rel_str)
            if cache_active:
                syn_fp = sha256_bytes(
                    f"{full_nav_hash}:{rel_str}:{search_sharded}:{nav_windowed}".encode()
                )
                new_syn_fps[rel_str] = syn_fp
                if (
                    warm_cache is not None
                    and warm_cache.syn_dir_fps.get(rel_str) == syn_fp
                    and rel_str in warm_cache.file_stats
                ):
                    st_info = warm_cache.file_stats[rel_str]
                    if verify_cached_output_file(
                        _out_dest_str(out_dir_str, rel_str),
                        cached_stat=st_info[0],
                        cached_sha256=st_info[1],
                        header_mtime_ns=header_mtime_ns,
                    ):
                        new_file_stats[rel_str] = st_info
                        skipped += 1
                        continue

            syn_html = render_synthetic_dir_index(site, syn_out_rel, dir_node, session=sess_syn)
            syn_bytes = syn_html.encode("utf-8")
            syn_dest_str = _out_dest_str(out_dir_str, rel_str)
            if _write_site_file(
                out_dir,
                syn_dest_str,
                syn_bytes,
                created_dirs=created_dirs,
                check_existing=not cold_out,
            ):
                written.append(Path(syn_dest_str))
            else:
                skipped += 1
            if cache_active:
                st_syn = stat_file_tuple(syn_dest_str)
                if st_syn is not None:
                    new_file_stats[rel_str] = (st_syn, sha256_bytes(syn_bytes))

    if tag_index.tags:
        sess_tag = _get_session()
        if tag_index.index_out_rel is not None:
            site.synthetic_out_rels.add(tag_index.index_out_rel)
            tags_idx_html = render_tags_index_page(site, tag_index, session=sess_tag)
            rel_str = tag_index.index_out_rel.as_posix()
            tags_idx_dest = _out_dest_str(out_dir_str, rel_str)
            expected_rel_paths.append(rel_str)
            if _write_site_file(
                out_dir,
                tags_idx_dest,
                tags_idx_html.encode("utf-8"),
                created_dirs=created_dirs,
                check_existing=not cold_out,
            ):
                written.append(Path(tags_idx_dest))
            else:
                skipped += 1

        for tag_info in tag_index.tags:
            site.synthetic_out_rels.add(tag_info.out_rel)
            tag_html = render_tag_detail_page(site, tag_info, tag_index, session=sess_tag)
            rel_str = tag_info.out_rel.as_posix()
            tag_dest = _out_dest_str(out_dir_str, rel_str)
            expected_rel_paths.append(rel_str)
            if _write_site_file(
                out_dir,
                tag_dest,
                tag_html.encode("utf-8"),
                created_dirs=created_dirs,
                check_existing=not cold_out,
            ):
                written.append(Path(tag_dest))
            else:
                skipped += 1

    generated_landing = False
    if not has_root_index:
        generated_landing = True
        reused_landing = False
        if cache_active and global_render_match and warm_cache is not None:
            flanding = warm_cache.file_stats.get("index.html")
            if flanding is not None and verify_cached_output_file(
                _out_dest_str(out_dir_str, "index.html"),
                cached_stat=flanding[0],
                cached_sha256=flanding[1],
                header_mtime_ns=header_mtime_ns,
            ):
                reused_landing = True
                expected_rel_paths.append("index.html")
                skipped += 1
                new_file_stats["index.html"] = flanding
        if not reused_landing:
            landing_html = render_landing(site, session=_get_session())
            landing_bytes = landing_html.encode("utf-8")
            landing_dest = out_dir / root_index_rel
            expected_rel_paths.append("index.html")
            if _write_site_file(out_dir, landing_dest, landing_bytes, created_dirs=created_dirs):
                written.append(landing_dest)
            else:
                skipped += 1
            if cache_active:
                st_land = stat_file_tuple(landing_dest)
                if st_land is not None:
                    new_file_stats["index.html"] = (st_land, sha256_bytes(landing_bytes))

    not_found_rel = PurePosixPath("404.html")
    if "404.html" not in expected_rel_paths:
        reused_404 = False
        if cache_active and global_render_match and warm_cache is not None:
            f404 = warm_cache.file_stats.get("404.html")
            if f404 is not None and verify_cached_output_file(
                _out_dest_str(out_dir_str, "404.html"),
                cached_stat=f404[0],
                cached_sha256=f404[1],
                header_mtime_ns=header_mtime_ns,
            ):
                reused_404 = True
                expected_rel_paths.append("404.html")
                skipped += 1
                new_file_stats["404.html"] = f404
        if not reused_404:
            not_found_html = render_404(site, session=_get_session())
            not_found_bytes = not_found_html.encode("utf-8")
            not_found_dest = out_dir / not_found_rel
            expected_rel_paths.append("404.html")
            if _write_site_file(
                out_dir, not_found_dest, not_found_bytes, created_dirs=created_dirs
            ):
                written.append(not_found_dest)
            else:
                skipped += 1
            if cache_active:
                st_404 = stat_file_tuple(not_found_dest)
                if st_404 is not None:
                    new_file_stats["404.html"] = (st_404, sha256_bytes(not_found_bytes))

    passthrough_items = collect_passthrough_files(config)
    passthrough_dests: set[PurePosixPath] = set()
    for asset in passthrough_items:
        dest_file = out_dir / asset.dest_rel
        expected_rel_paths.append(asset.dest_rel.as_posix())
        passthrough_dests.add(asset.dest_rel)
        if copy_if_changed(asset.src, dest_file):
            written.append(dest_file)
        else:
            skipped += 1

    sitemap_xml = build_sitemap_xml(config, site.pages)
    if sitemap_xml is not None:
        sitemap_rel = PurePosixPath("sitemap.xml")
        sitemap_dest = out_dir / sitemap_rel
        expected_rel_paths.append("sitemap.xml")
        if _write_site_file(
            out_dir, sitemap_dest, sitemap_xml.encode("utf-8"), created_dirs=created_dirs
        ):
            written.append(sitemap_dest)
        else:
            skipped += 1

        robots_rel = PurePosixPath("robots.txt")
        if robots_rel not in passthrough_dests:
            robots_txt = build_robots_txt(config)
            if robots_txt is not None:
                robots_dest = out_dir / robots_rel
                expected_rel_paths.append("robots.txt")
                if _write_site_file(
                    out_dir, robots_dest, robots_txt.encode("utf-8"), created_dirs=created_dirs
                ):
                    written.append(robots_dest)
                else:
                    skipped += 1

    if config.nojekyll:
        nojekyll_rel = PurePosixPath(".nojekyll")
        nojekyll_dest = out_dir / nojekyll_rel
        expected_rel_paths.append(".nojekyll")
        if _write_site_file(out_dir, nojekyll_dest, b"", created_dirs=created_dirs):
            written.append(nojekyll_dest)
        else:
            skipped += 1

    new_llms_mds: dict[str, str] = {}
    llms_global_sig = ""
    if config.llms.enabled:
        if cache_active:
            llms_global_sig = _repr_sha256(
                (
                    site_index_sig,
                    config.site_url,
                    config.description,
                    config.site_title,
                    config.llms.full,
                    config.llms.max_full_bytes,
                )
            )
            if (
                global_render_match
                and not resolve_miss_pages
                and warm_cache is not None
                and "llms" in warm_cache.site_fps
            ):
                llms_fp = warm_cache.site_fps["llms"]
            else:
                llms_elig_items = []
                for p in site.pages:
                    if not is_llms_eligible(p):
                        continue
                    p_rel_s = rel_str_by_rel[p.rel]
                    llms_elig_items.append(
                        (
                            p_rel_s,
                            out_rel_str_by_rel[p.rel],
                            p.title,
                            resolve_fps[p_rel_s],
                            p.meta.get("description"),
                        )
                    )
                llms_fp = _repr_sha256((tuple(llms_elig_items), full_nav_hash, llms_global_sig))
            new_site_fps["llms"] = llms_fp
        else:
            llms_fp = ""

        llms_reused = False
        if (
            cache_active
            and warm_cache is not None
            and warm_cache.site_fps.get("llms") == llms_fp
            and "llms_rels" in warm_cache.site_fps
        ):
            cached_llms_rels: list[str] = json.loads(warm_cache.site_fps["llms_rels"])
            all_llms_ok = True
            for lrel in cached_llms_rels:
                finfo = warm_cache.file_stats.get(lrel)
                if finfo is None or not verify_cached_output_file(
                    _out_dest_str(out_dir_str, lrel),
                    cached_stat=finfo[0],
                    cached_sha256=finfo[1],
                    header_mtime_ns=header_mtime_ns,
                ):
                    all_llms_ok = False
                    break
            if all_llms_ok:
                llms_reused = True
                new_site_fps["llms_rels"] = warm_cache.site_fps["llms_rels"]
                for lrel in cached_llms_rels:
                    new_file_stats[lrel] = warm_cache.file_stats[lrel]
                    expected_rel_paths.append(lrel)
                    skipped += 1

        new_llms_watch: dict[str, Any] | None = None
        llms_watch_done = False
        if (
            not llms_reused
            and used_inc_scan
            and _watch_mem is not None
            and warm_cache is not None
            and len(resolve_miss_pages) == 1
            and "llms_watch" in _watch_mem
            and raw_bodies is not None
        ):
            lw = _watch_mem["llms_watch"]
            ep = resolve_miss_pages[0]
            ep_rel_s = rel_str_by_rel[ep.rel]
            prev_ep = warm_cache.pages.get(ep_rel_s)
            ep_desc = (
                " ".join(ep.meta["description"].split())
                if isinstance(ep.meta.get("description"), str) and ep.meta["description"].strip()
                else ep.meta.get("_cached_desc", "")
            )
            prev_desc = (
                " ".join(prev_ep.meta_public["description"].split())
                if prev_ep is not None
                and isinstance(prev_ep.meta_public.get("description"), str)
                and prev_ep.meta_public["description"].strip()
                else (prev_ep.page_desc if prev_ep is not None else None)
            )
            if (
                prev_ep is not None
                and prev_ep.llms_md is not None
                and lw["global_sig"] == llms_global_sig
                and lw["nav_hash"] == full_nav_hash
                and is_llms_eligible(ep)
                and ep.rel in raw_bodies
                and ep_desc == prev_desc
                and "llms.txt" in warm_cache.file_stats
            ):
                elig_out_rels = {p.out_rel for p in site.pages if is_llms_eligible(p)}
                rewritten_ep = rewrite_markdown_for_llms(
                    raw_bodies[ep.rel],
                    page=ep,
                    index=_get_site_index(),
                    config=config,
                    eligible_out_rels=elig_out_rels,
                )
                if rewritten_ep and not rewritten_ep.endswith("\n"):
                    rewritten_ep += "\n"
                ep_out_s = out_rel_str_by_rel[ep.rel]
                ep_md_rel_s = (
                    ep_out_s[:-5] + ".md"
                    if ep_out_s.endswith(".html")
                    else ep.out_rel.with_suffix(".md").as_posix()
                )
                want_full = config.llms.full != "false"
                auto_limit = config.llms.max_full_bytes if config.llms.full == "auto" else None
                prev_has_full = lw["has_full"]
                full_ok = True
                new_full_txt: str | None = None
                if want_full and prev_has_full:
                    full_dest_check = out_dir / "llms-full.txt"
                    try:
                        prev_full_txt = full_dest_check.read_text(encoding="utf-8")
                    except OSError:
                        prev_full_txt = ""
                    ep_url = _llms_url(config, PurePosixPath(ep_md_rel_s))
                    prev_body_s = prev_ep.llms_md.strip()
                    old_chunk = (
                        f"# {ep.title}\nSource: {ep_url}\n\n{prev_body_s}"
                        if prev_body_s
                        else f"# {ep.title}\nSource: {ep_url}"
                    )
                    new_body_s = rewritten_ep.strip()
                    new_chunk = (
                        f"# {ep.title}\nSource: {ep_url}\n\n{new_body_s}"
                        if new_body_s
                        else f"# {ep.title}\nSource: {ep_url}"
                    )
                    if prev_full_txt and prev_full_txt.count(old_chunk) == 1:
                        candidate_full = prev_full_txt.replace(old_chunk, new_chunk, 1)
                        if (
                            auto_limit is not None
                            and len(candidate_full.encode("utf-8")) > auto_limit
                        ):
                            full_ok = False
                        else:
                            new_full_txt = candidate_full
                    else:
                        full_ok = False
                elif want_full and not prev_has_full:
                    full_ok = False

                if full_ok:
                    llms_watch_done = True
                    new_llms_mds[ep_rel_s] = rewritten_ep
                    new_file_stats["llms.txt"] = warm_cache.file_stats["llms.txt"]
                    expected_rel_paths.append("llms.txt")
                    skipped += 1
                    if new_full_txt is not None:
                        full_rel = PurePosixPath("llms-full.txt")
                        full_dest = out_dir / full_rel
                        full_bytes = new_full_txt.encode("utf-8")
                        expected_rel_paths.append("llms-full.txt")
                        if _write_site_file(
                            out_dir, full_dest, full_bytes, created_dirs=created_dirs
                        ):
                            written.append(full_dest)
                        else:
                            skipped += 1
                        st_lf = stat_file_tuple(full_dest)
                        if st_lf is not None:
                            new_file_stats["llms-full.txt"] = (st_lf, sha256_bytes(full_bytes))
                    cached_rels_list = json.loads(lw["llms_rels_json"])
                    for mrel_s in cached_rels_list:
                        if mrel_s in ("llms.txt", "llms-full.txt"):
                            continue
                        expected_rel_paths.append(mrel_s)
                        if mrel_s == ep_md_rel_s:
                            md_dest_str = _out_dest_str(out_dir_str, mrel_s)
                            md_bytes = rewritten_ep.encode("utf-8")
                            if _write_site_file(
                                out_dir,
                                md_dest_str,
                                md_bytes,
                                created_dirs=created_dirs,
                                check_existing=not cold_out,
                            ):
                                written.append(Path(md_dest_str))
                            else:
                                skipped += 1
                            st_md = stat_file_tuple(md_dest_str)
                            if st_md is not None:
                                new_file_stats[mrel_s] = (st_md, sha256_bytes(md_bytes))
                        else:
                            finfo_m = warm_cache.file_stats.get(mrel_s)
                            if finfo_m is not None:
                                new_file_stats[mrel_s] = finfo_m
                            skipped += 1
                    new_site_fps["llms_rels"] = lw["llms_rels_json"]
                    new_llms_watch = lw

        cached_rewritten: dict[str, str] = {}
        md_to_page_rel: dict[str, str] = {}
        if not llms_reused and not llms_watch_done:
            if cache_active:
                for p in site.pages:
                    if not is_llms_eligible(p):
                        continue
                    p_rel_s = rel_str_by_rel[p.rel]
                    md_rel_s = out_rel_str_by_rel[p.rel]
                    if md_rel_s.endswith(".html"):
                        md_rel_s = md_rel_s[:-5] + ".md"
                    else:
                        md_rel_s = p.out_rel.with_suffix(".md").as_posix()
                    md_to_page_rel[md_rel_s] = p_rel_s
                    cent = p.meta.get("_warm_cached_parse")
                    expected_lfp = f"{resolve_fps[p_rel_s]}:{llms_global_sig}"
                    if (
                        cent is not None
                        and cent.resolve_fp == resolve_fps[p_rel_s]
                        and cent.llms_md_fp == expected_lfp
                        and cent.llms_md is not None
                    ):
                        cached_rewritten[p_rel_s] = cent.llms_md
                    elif (
                        raw_bodies is not None
                        and p.rel not in raw_bodies
                        and config.includes.enabled
                        and inc_deps_by_rel.get(p_rel_s)
                    ):
                        raw_text = p.src.read_bytes().decode("utf-8-sig", errors="replace")
                        _, b_text, b_off, _ = split_front_matter(
                            raw_text,
                            max_bytes=config.max_front_matter_bytes,
                            parser=config.frontmatter.parser,
                        )
                        if "{{" in b_text or "--8<--" in b_text:
                            b_text = expand_includes(
                                b_text,
                                source_path=p.src,
                                page_rel=p_rel_s,
                                config=config,
                                body_line_offset=b_off,
                                cache=include_cache,
                            ).text
                        if len(b_text) <= 131_072:
                            raw_bodies[p.rel] = b_text
            llms_outputs = build_llms_outputs(
                site,
                raw_bodies=raw_bodies,
                index=_get_site_index() if collect_info else None,
                cached_rewritten=cached_rewritten if cached_rewritten else None,
                rewritten_out=new_llms_mds if cache_active else None,
            )
        else:
            llms_outputs = None
            if llms_reused and _watch_mem is not None and "llms_watch" in _watch_mem:
                lw_prev = _watch_mem["llms_watch"]
                if (
                    lw_prev["global_sig"] == llms_global_sig
                    and lw_prev["nav_hash"] == full_nav_hash
                ):
                    new_llms_watch = lw_prev
    else:
        llms_outputs = None
        new_llms_watch = None
    if raw_bodies is not None:
        raw_bodies.clear()
    if llms_outputs is not None:
        emitted_llms_rels: list[str] = []
        llms_rel = PurePosixPath("llms.txt")
        llms_dest = out_dir / llms_rel
        llms_bytes = llms_outputs.llms_txt.encode("utf-8")
        expected_rel_paths.append("llms.txt")
        emitted_llms_rels.append("llms.txt")
        if _write_site_file(out_dir, llms_dest, llms_bytes, created_dirs=created_dirs):
            written.append(llms_dest)
        else:
            skipped += 1
        if cache_active:
            st_l = stat_file_tuple(llms_dest)
            if st_l is not None:
                new_file_stats["llms.txt"] = (st_l, sha256_bytes(llms_bytes))

        if llms_outputs.llms_full_txt is not None:
            full_rel = PurePosixPath("llms-full.txt")
            full_dest = out_dir / full_rel
            full_bytes = llms_outputs.llms_full_txt.encode("utf-8")
            expected_rel_paths.append("llms-full.txt")
            emitted_llms_rels.append("llms-full.txt")
            if _write_site_file(
                out_dir,
                full_dest,
                full_bytes,
                created_dirs=created_dirs,
            ):
                written.append(full_dest)
            else:
                skipped += 1
            if cache_active:
                st_lf = stat_file_tuple(full_dest)
                if st_lf is not None:
                    new_file_stats["llms-full.txt"] = (st_lf, sha256_bytes(full_bytes))

        for md_rel, md_text in llms_outputs.md_copies:
            rel_str = md_rel.as_posix()
            md_dest_str = _out_dest_str(out_dir_str, rel_str)
            expected_rel_paths.append(rel_str)
            emitted_llms_rels.append(rel_str)
            p_rel_s = md_to_page_rel.get(rel_str, "")
            reused_md_disk = False
            if cache_active and warm_cache is not None and p_rel_s in cached_rewritten:
                finfo = warm_cache.file_stats.get(rel_str)
                if finfo is not None and verify_cached_output_file(
                    md_dest_str,
                    cached_stat=finfo[0],
                    cached_sha256=finfo[1],
                    header_mtime_ns=header_mtime_ns,
                ):
                    reused_md_disk = True
                    skipped += 1
                    new_file_stats[rel_str] = finfo
            if not reused_md_disk:
                md_bytes = md_text.encode("utf-8")
                if _write_site_file(
                    out_dir,
                    md_dest_str,
                    md_bytes,
                    created_dirs=created_dirs,
                    check_existing=not cold_out,
                ):
                    written.append(Path(md_dest_str))
                else:
                    skipped += 1
                if cache_active:
                    st_md = stat_file_tuple(md_dest_str)
                    if st_md is not None:
                        new_file_stats[rel_str] = (st_md, sha256_bytes(md_bytes))
        if cache_active:
            llms_rels_json = json.dumps(emitted_llms_rels, separators=(",", ":"))
            new_site_fps["llms_rels"] = llms_rels_json
            if _watch_mem is not None:
                new_llms_watch = {
                    "global_sig": llms_global_sig,
                    "nav_hash": full_nav_hash,
                    "has_full": llms_outputs.llms_full_txt is not None,
                    "llms_rels_json": llms_rels_json,
                }

    if config.redirects.enabled:
        has_any_alias = (not collect_info) or any(
            p.aliases
            or "permalink" in p.meta
            or "url" in p.meta
            or "slug" in p.meta
            or "redirect_from" in p.meta
            for p in site.pages
        )
        r_site_index = (
            (_get_site_index() if collect_info else site_index) if has_any_alias else None
        )
        if r_site_index is not None and r_site_index.aliases and r_site_index.aliases.redirects:
            expected_set = set(expected_rel_paths)
            if "html" in config.redirects.formats:
                for redir_entry in r_site_index.aliases.redirects:
                    stub_out_s = redir_entry.stub_out_rel.as_posix()
                    if stub_out_s in expected_set:
                        site.diagnostics.append(
                            Diagnostic(
                                level="warning",
                                code=MD2S019,
                                file=redir_entry.target_page.rel.as_posix(),
                                line=1,
                                message=(
                                    f"Redirect stub '{stub_out_s}' "
                                    "collides with existing generated output "
                                    "(keeping existing file)"
                                ),
                                target=stub_out_s,
                            )
                        )
                        continue
                    stub_html = render_redirect_stub(redir_entry, config)
                    stub_dest_str = _out_dest_str(out_dir_str, stub_out_s)
                    expected_rel_paths.append(stub_out_s)
                    expected_set.add(stub_out_s)
                    if _write_site_file(
                        out_dir,
                        stub_dest_str,
                        stub_html.encode("utf-8"),
                        created_dirs=created_dirs,
                        check_existing=not cold_out,
                    ):
                        written.append(Path(stub_dest_str))
                    else:
                        skipped += 1

            if "netlify" in config.redirects.formats:
                netlify_txt = render_netlify_redirects(r_site_index.aliases.redirects)
                netlify_rel = PurePosixPath("_redirects")
                if netlify_txt and "_redirects" not in expected_set:
                    netlify_dest = out_dir / netlify_rel
                    expected_rel_paths.append("_redirects")
                    expected_set.add("_redirects")
                    if _write_site_file(
                        out_dir,
                        netlify_dest,
                        netlify_txt.encode("utf-8"),
                        created_dirs=created_dirs,
                    ):
                        written.append(netlify_dest)
                    else:
                        skipped += 1

    # Save updated warm cache BEFORE clean_stale_files (though excluded regardless)
    saved_cache: WarmCache | None = warm_cache
    if cache_active:
        new_site_fps["site_index_sig"] = site_index_sig
        new_site_fps["global_render_sig"] = global_render_sig
        new_site_fps["full_nav_hash"] = full_nav_hash
        if cached_alias_diags:
            new_site_fps["alias_diags"] = json.dumps(
                [_diag_to_dict(d) for d in cached_alias_diags], separators=(",", ":")
            )
        docs_norm_str = str(config.docs_dir.resolve())
        seen_ext_paths: set[str] = set()
        ext_items: list[Any] = []
        for assets_list in res_assets_by_rel.values():
            for src_str, _dest_p in assets_list:
                if not src_str.startswith(docs_norm_str) and src_str not in seen_ext_paths:
                    seen_ext_paths.add(src_str)
                    st_e = stat_file_tuple(src_str)
                    ext_items.append([src_str, list(st_e) if st_e is not None else None])
        if ext_items:
            ext_items.sort(key=lambda it: it[0])
            new_site_fps["ext_res_assets"] = json.dumps(ext_items, separators=(",", ":"))

        if (
            warm_cache is not None
            and cache_parsed_count == 0
            and cache_rendered_count == 0
            and not written
            and not new_llms_mds
            and not preserved_drafts
            and len(site.pages) == len(warm_cache.pages)
            and len(render_hits) == len(site.pages)
        ):
            updated_entries = warm_cache.pages
        else:
            updated_entries = dict(preserved_drafts)
            for p, rel_str, out_s in zip(site.pages, page_rel_strs, page_out_strs, strict=True):
                cached_entry = p.meta.get("_warm_cached_parse")
                o_stat, o_sha = out_stats_by_rel.get(rel_str, (None, ""))
                if rel_str in new_llms_mds:
                    lmd_val: str | None = new_llms_mds[rel_str]
                    lmd_fp = f"{resolve_fps[rel_str]}:{llms_global_sig}"
                elif cached_entry is not None:
                    lmd_val = cached_entry.llms_md
                    lmd_fp = cached_entry.llms_md_fp
                else:
                    lmd_val = None
                    lmd_fp = ""
                psig = search_sigs_by_rel.get(rel_str, "")
                isig = page_index_sigs_by_rel.get(rel_str, "")
                pdesc_val = p.meta.get("_cached_desc")
                pdesc = pdesc_val if isinstance(pdesc_val, str) else ""

                if (
                    cached_entry is not None
                    and rel_str not in resolve_miss_set
                    and cached_entry.resolve_fp == resolve_fps.get(rel_str)
                ):
                    if (
                        cached_entry.render_fp == render_fps[rel_str]
                        and cached_entry.out_stat == o_stat
                        and cached_entry.out_sha256 == o_sha
                        and cached_entry.llms_md_fp == lmd_fp
                        and cached_entry.llms_md == lmd_val
                        and cached_entry.search_sig == psig
                        and cached_entry.index_sig == isig
                        and cached_entry.inc_deps
                        == inc_deps_by_rel.get(rel_str, cached_entry.inc_deps)
                        and cached_entry.out_rel == out_s
                    ):
                        updated_entries[rel_str] = cached_entry
                    else:
                        updated_entries[rel_str] = CachedPageEntry(
                            rel=rel_str,
                            out_rel=out_s,
                            src_abs=cached_entry.src_abs,
                            src_stat=cached_entry.src_stat,
                            src_sha256=cached_entry.src_sha256,
                            inc_deps=inc_deps_by_rel.get(rel_str, cached_entry.inc_deps),
                            title=p.title,
                            order=p.order,
                            hidden=p.hidden,
                            draft=p.draft,
                            aliases=p.aliases,
                            tags=p.tags,
                            meta_public=cached_entry.meta_public,
                            headings=list(p.headings),
                            anchors=list(cached_entry.anchors),
                            text=cached_entry.text,
                            llms_raw_body=None
                            if lmd_val is not None
                            else cached_entry.llms_raw_body,
                            scan_diags=list(cached_entry.scan_diags),
                            parse_diags=list(cached_entry.parse_diags),
                            outgoing_refs=list(cached_entry.outgoing_refs),
                            resolve_fp=resolve_fps[rel_str],
                            res_diags=list(cached_entry.res_diags),
                            res_assets=list(cached_entry.res_assets),
                            graph_targets=list(cached_entry.graph_targets),
                            render_fp=render_fps[rel_str],
                            out_stat=o_stat,
                            out_sha256=o_sha,
                            llms_md_fp=lmd_fp,
                            llms_md=lmd_val,
                            search_sig=psig,
                            page_desc=cached_entry.page_desc,
                            index_sig=isig,
                        )
                else:
                    src_info = p.meta.get("_warm_src_info")
                    if src_info is not None:
                        src_abs_s, s_stat, s_sha = src_info
                        scan_ds = list(p.meta.get("_warm_scan_diags", ()))
                    elif cached_entry is not None:
                        src_abs_s = cached_entry.src_abs
                        s_stat = cached_entry.src_stat
                        s_sha = cached_entry.src_sha256
                        scan_ds = list(cached_entry.scan_diags)
                    else:
                        src_abs_s = str(p.src)
                        s_stat = stat_file_tuple(p.src) or (0, 0, 0, 0)
                        s_sha = ""
                        scan_ds = []

                    meta_pub = (
                        cached_entry.meta_public
                        if cached_entry is not None
                        and rel_str not in parsed_tokens_ready
                        and not page_is_par_miss(p, parse_miss_pages)
                        else sanitize_meta_for_cache(p.meta)
                    )
                    updated_entries[rel_str] = CachedPageEntry(
                        rel=rel_str,
                        out_rel=out_s,
                        src_abs=src_abs_s,
                        src_stat=s_stat,
                        src_sha256=s_sha,
                        inc_deps=inc_deps_by_rel.get(rel_str, []),
                        title=p.title,
                        order=p.order,
                        hidden=p.hidden,
                        draft=p.draft,
                        aliases=p.aliases,
                        tags=p.tags,
                        meta_public=meta_pub,
                        headings=list(p.headings),
                        anchors=anchors_by_rel.get(rel_str, []),
                        text=p.text,
                        llms_raw_body=None if lmd_val is not None else llms_raw_by_rel.get(rel_str),
                        scan_diags=scan_ds,
                        parse_diags=list(p.meta.get("_parse_diagnostics", ())),
                        outgoing_refs=outgoing_refs_by_rel.get(rel_str, []),
                        resolve_fp=resolve_fps.get(rel_str, ""),
                        res_diags=res_diags_by_rel.get(rel_str, []),
                        res_assets=res_assets_by_rel.get(rel_str, []),
                        graph_targets=graph_targets_by_rel.get(rel_str, []),
                        render_fp=render_fps.get(rel_str, ""),
                        out_stat=o_stat,
                        out_sha256=o_sha,
                        llms_md_fp=lmd_fp,
                        llms_md=lmd_val,
                        search_sig=psig,
                        page_desc=pdesc
                        if pdesc
                        else (cached_entry.page_desc if cached_entry else ""),
                        index_sig=isig,
                    )

        for p in site.pages:
            p.meta.pop("_warm_cached_parse", None)

        cur_expected_set = set(expected_rel_paths)
        if (
            used_inc_scan
            and _watch_mem is not None
            and "prev_expected_set" in _watch_mem
            and cur_expected_set == _watch_mem["prev_expected_set"]
        ):
            removed_files = []
        else:
            removed_files = clean_stale_files(out_dir, expected_rel_paths, config)

        if _watch_mem is not None:
            _watch_mem.clear()
            _watch_mem.update(
                {
                    "config_hash": header_payload["config_hash"],
                    "drafts": drafts,
                    "pages_by_src": {p.src: p for p in site.pages},
                    "scan_extra": scan_extra,
                    "non_md_diags": [d for d in scan_diags if d.file == "."],
                    "nav": nav,
                    "nav_diags": nav_diags,
                    "nav_source": nav_source,
                    "nav_source_kind": nav_source_kind,
                    "nav_unlisted_count": nav_unlisted_count,
                    "nav_extra_assets": nav_extra_assets,
                    "site_index_sig": site_index_sig,
                    "site_index": site_index,
                    "alias_diags": cached_alias_diags,
                    "global_render_sig": global_render_sig,
                    "session": session,
                    "site_graph": site.graph,
                    "prev_expected_set": cur_expected_set,
                }
            )
            if new_llms_watch is not None:
                _watch_mem["llms_watch"] = new_llms_watch
        cache_dirty = (
            warm_cache is None
            or cache_parsed_count > 0
            or cache_rendered_count > 0
            or bool(written)
            or bool(removed_files)
            or set(updated_entries) != set(warm_cache.pages)
            or new_site_fps != warm_cache.site_fps
            or new_syn_fps != warm_cache.syn_dir_fps
        )
        if cache_dirty:
            try:
                saved_cache = save_warm_cache(
                    out_dir / config.cache.dir,
                    header_payload,
                    pages=updated_entries,
                    site_fps=new_site_fps,
                    syn_dir_fps=new_syn_fps,
                    tag_page_fps=new_tag_fps,
                    file_stats=new_file_stats,
                    compress_level=0 if (used_inc_scan and _watch_mem is not None) else 1,
                )
            except OSError as exc:
                from md2site.diagnostics_catalog import MD2S016

                site.diagnostics.append(
                    Diagnostic(
                        level="info",
                        code=MD2S016,
                        file=config.cache.dir,
                        line=None,
                        message=f"Could not write warm cache ({exc}); continuing without caching",
                        target=config.cache.dir,
                    )
                )
        if _watch_mem is not None and not used_inc_scan:
            gc.collect()
    else:
        removed_files = clean_stale_files(out_dir, expected_rel_paths, config)

    # Apply suppressions + baseline + deterministic sort BEFORE returning BuildResult
    site.diagnostics = apply_suppressions(site, site.diagnostics, config)
    baseline_active = False
    baseline_new_count = 0
    baselined_count = 0
    if apply_configured_baseline and (baseline_path is not None or config.baseline.strip()):
        resolved_bl = resolve_baseline_path(config, baseline_path)
        if resolved_bl is not None:
            entries = load_baseline_file(resolved_bl)
            bl_res = apply_baseline(site.diagnostics, entries, resolved_bl.name)
            site.diagnostics = list(bl_res.diagnostics)
            baseline_active = True
            baseline_new_count = bl_res.new_count
            baselined_count = bl_res.baselined_count
    site.diagnostics.sort(key=sort_key)

    duration_ms = int((time.perf_counter() - t0) * 1000)
    return BuildResult(
        site=site,
        diagnostics=list(site.diagnostics),
        written_files=written,
        skipped_count=skipped,
        removed_files=removed_files,
        duration_ms=duration_ms,
        generated_landing=generated_landing,
        baseline_active=baseline_active,
        baseline_new_count=baseline_new_count,
        baselined_count=baselined_count,
        cache_parsed_count=cache_parsed_count,
        cache_rendered_count=cache_rendered_count,
        cache_reused_count=cache_reused_count,
        cache_active=cache_active,
        _warm_cache=saved_cache,
    )


def page_is_par_miss(page: Page, miss_list: Sequence[Page]) -> bool:
    return any(m is page for m in miss_list)
