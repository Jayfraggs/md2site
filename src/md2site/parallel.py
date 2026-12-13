"""Spawn-safe multiprocessing workers for parallel page parsing and rendering."""

from __future__ import annotations

import multiprocessing
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from markdown_it import MarkdownIt

from md2site.cache import (
    StatTuple,
    extract_outgoing_refs,
    restore_page_meta,
    sanitize_meta_for_cache,
    sha256_bytes,
    stat_file_tuple,
)
from md2site.config import Config
from md2site.diagnostics import MD2S016
from md2site.foreign import _has_fast_trigger, detect_foreign_syntax_diagnostics
from md2site.frontmatter import split_front_matter
from md2site.graph import build_link_graph
from md2site.includes import IncludeCache, LineOriginMap, expand_includes
from md2site.links import SiteIndex, build_index, extract_page_anchors, resolve_site_with_index
from md2site.llms import is_llms_eligible
from md2site.markdown import make_engine, parse, render
from md2site.model import Diagnostic, Heading, NavNode, Page, Site
from md2site.render import RenderSession, render_page
from md2site.site_files import extract_meta_description
from md2site.tags import build_tag_index

PARALLEL_MIN_PAGES = 200

_PARSE_WORKER_STATE: dict[str, Any] = {}
_RENDER_WORKER_STATE: dict[str, Any] = {}


@dataclass(frozen=True)
class ParallelParseResult:
    """Lightweight parse result returned from a Stage A worker (no AST tokens)."""

    rel: str
    inc_deps: list[tuple[str, StatTuple | None, str]]
    line_origins: tuple[tuple[int, tuple[str, int] | None], ...]
    body_line_offset: int
    include_diags: list[Diagnostic]
    headings: list[Heading]
    anchors: list[tuple[str, str]]
    text: str
    llms_raw_body: str | None
    parse_diags: list[Diagnostic]
    outgoing_refs: list[dict[str, Any]]
    meta_public: dict[str, Any]
    has_mermaid: bool
    has_math: bool
    inline_sup: Any
    page_desc: str = ""
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class ParallelRenderResult:
    """Per-page resolved/rendered output returned from a Stage B worker."""

    rel: str
    html_bytes: bytes
    res_diags: list[Diagnostic]
    res_assets: list[tuple[str, str]]
    graph_targets: list[str]


def _chunk_list(items: Sequence[Any], num_chunks: int) -> list[list[Any]]:
    n = len(items)
    if n == 0:
        return []
    k = max(1, min(num_chunks, n))
    q, r = divmod(n, k)
    chunks: list[list[Any]] = []
    idx = 0
    for i in range(k):
        sz = q + (1 if i < r else 0)
        chunks.append(list(items[idx : idx + sz]))
        idx += sz
    return chunks


def _init_parse_worker(config: Config) -> None:
    _PARSE_WORKER_STATE.clear()
    _PARSE_WORKER_STATE["config"] = config
    _PARSE_WORKER_STATE["engine"] = make_engine(config)
    _PARSE_WORKER_STATE["include_cache"] = IncludeCache()


def _parse_worker_chunk(
    tasks: list[tuple[str, str, str, int]],
) -> list[ParallelParseResult]:
    config: Config = _PARSE_WORKER_STATE["config"]
    engine: MarkdownIt = _PARSE_WORKER_STATE["engine"]
    inc_cache: IncludeCache = _PARSE_WORKER_STATE["include_cache"]

    out: list[ParallelParseResult] = []
    for rel_str, src_str, body_text, body_offset in tasks:
        src_path = Path(src_str)
        page = Page(
            src=src_path,
            rel=PurePosixPath(rel_str),
            out_rel=PurePosixPath("index.html"),
            title="",
            order=None,
            hidden=False,
            draft=False,
            aliases=(),
            tags=(),
            meta={},
        )

        inc_diags: list[Diagnostic] = []
        inc_deps: list[tuple[str, StatTuple | None, str]] = []
        line_origins: tuple[tuple[int, tuple[str, int] | None], ...] = ()
        inc_had_mdbook_info = False

        if config.includes.enabled and ("{{" in body_text or "--8<--" in body_text):
            inc_res = expand_includes(
                body_text,
                source_path=src_path,
                page_rel=rel_str,
                config=config,
                body_line_offset=body_offset,
                cache=inc_cache,
            )
            body_text = inc_res.text
            line_origins = inc_res.line_map.origins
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

        llms_raw = body_text if (config.llms.enabled and len(body_text) <= 131_072) else None
        parse(page, body_text, engine, body_line_offset=body_offset)
        if config.foreign_syntax_warnings and _has_fast_trigger(body_text):
            foreign_diags = detect_foreign_syntax_diagnostics(
                body_text,
                page_rel=rel_str,
                body_line_offset=body_offset,
                is_mdx_handled=(page.rel.suffix.lower() == ".mdx" and config.mdx),
                skip_mdbook_directive=inc_had_mdbook_info,
            )
            if foreign_diags:
                existing_pdiags = list(page.meta.get("_parse_diagnostics", []))
                existing_pdiags.extend(foreign_diags)
                page.meta["_parse_diagnostics"] = existing_pdiags

        anchors = extract_page_anchors(page, allow_html=config.allow_html)
        outgoing = extract_outgoing_refs(
            page.tokens,
            toc_marker=config.toc_marker,
            autolink_code_paths=config.autolink_code_paths,
        )
        p_desc = "" if "description" in page.meta else extract_meta_description(page, "")
        p_diags = list(page.meta.get("_parse_diagnostics", []))
        meta_pub = sanitize_meta_for_cache(page.meta)
        out.append(
            ParallelParseResult(
                rel=rel_str,
                inc_deps=inc_deps,
                line_origins=line_origins,
                body_line_offset=body_offset,
                include_diags=inc_diags,
                headings=list(page.headings),
                anchors=anchors,
                text=page.text,
                llms_raw_body=llms_raw,
                parse_diags=p_diags,
                outgoing_refs=outgoing,
                meta_public=meta_pub,
                has_mermaid=bool(page.meta.get("_has_mermaid")),
                has_math=bool(page.meta.get("_has_math")),
                inline_sup=page.meta.get("_inline_suppressions"),
                page_desc=p_desc,
                tags=page.tags,
            )
        )
    return out


def parallel_parse_pages(
    config: Config,
    pages: Sequence[Page],
    *,
    jobs: int,
) -> dict[str, ParallelParseResult]:
    """Parse ``pages`` across ``jobs`` spawn-safe worker processes, returning results by ``rel``."""
    tasks: list[tuple[str, str, str, int]] = []
    for p in pages:
        if p._body is not None:
            body_text = p._body
            body_offset = p._body_line_offset
        else:
            raw_text = p.src.read_bytes().decode("utf-8-sig", errors="replace")
            _, body_text, body_offset, _ = split_front_matter(
                raw_text,
                max_bytes=config.max_front_matter_bytes,
                parser=config.frontmatter.parser,
            )
        tasks.append((p.rel.as_posix(), str(p.src), body_text, body_offset))

    chunks = _chunk_list(tasks, jobs * 4)
    ctx = multiprocessing.get_context("spawn")
    results: dict[str, ParallelParseResult] = {}
    with ProcessPoolExecutor(
        max_workers=jobs,
        mp_context=ctx,
        initializer=_init_parse_worker,
        initargs=(config,),
    ) as pool:
        for chunk_res in pool.map(_parse_worker_chunk, chunks):
            for item in chunk_res:
                results[item.rel] = item
    return results


def _serialize_nav(nodes: Sequence[NavNode]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for n in nodes:
        out.append(
            {
                "label": n.label,
                "page": n.page.rel.as_posix() if n.page is not None else None,
                "children": _serialize_nav(n.children),
                "is_dir": n.is_dir,
                "dir_rel": n.dir_rel.as_posix() if n.dir_rel is not None else None,
                "external_href": n.external_href,
                "is_separator": n.is_separator,
                "is_header": n.is_header,
                "section_out_rel": (
                    n.section_out_rel.as_posix() if n.section_out_rel is not None else None
                ),
            }
        )
    return out


def _deserialize_nav(
    raw_nodes: Sequence[dict[str, Any]],
    by_rel_str: dict[str, Page],
) -> list[NavNode]:
    out: list[NavNode] = []
    for item in raw_nodes:
        p_rel = item["page"]
        d_rel = item["dir_rel"]
        s_rel = item["section_out_rel"]
        out.append(
            NavNode(
                label=str(item["label"]),
                page=by_rel_str[p_rel] if p_rel is not None else None,
                children=_deserialize_nav(item["children"], by_rel_str),
                is_dir=bool(item["is_dir"]),
                dir_rel=PurePosixPath(d_rel) if d_rel is not None else None,
                external_href=item["external_href"],
                is_separator=bool(item["is_separator"]),
                is_header=bool(item["is_header"]),
                section_out_rel=PurePosixPath(s_rel) if s_rel is not None else None,
            )
        )
    return out


def _init_render_worker(init_payload: dict[str, Any]) -> None:
    _RENDER_WORKER_STATE.clear()
    config: Config = init_payload["config"]
    raw_stubs: list[dict[str, Any]] = init_payload["page_stubs"]
    pages: list[Page] = []
    by_rel_str: dict[str, Page] = {}
    for st in raw_stubs:
        meta = restore_page_meta(st["meta_public"])
        meta["_cached_anchors"] = list(st["anchors"])
        if st.get("git_updated"):
            meta["_git_updated"] = st["git_updated"]
        p = Page(
            src=Path(st["src"]),
            rel=PurePosixPath(st["rel"]),
            out_rel=PurePosixPath(st["out_rel"]),
            title=st["title"],
            order=st["order"],
            hidden=st["hidden"],
            draft=st["draft"],
            aliases=tuple(st["aliases"]),
            tags=tuple(st["tags"]),
            meta=meta,
            headings=[Heading(lvl, txt, hid) for lvl, txt, hid in st["headings"]],
            text=st["text"],
        )
        pages.append(p)
        by_rel_str[st["rel"]] = p

    nav = _deserialize_nav(init_payload["nav_tree"], by_rel_str)
    site = Site(
        config=config,
        pages=pages,
        nav=nav,
        by_rel={p.rel: p for p in pages},
        assets=[],
        diagnostics=[],
        nav_source=Path(init_payload["nav_source"]) if init_payload.get("nav_source") else None,
        nav_source_kind=str(init_payload.get("nav_source_kind", "auto")),
        nav_unlisted_count=int(init_payload.get("nav_unlisted_count", 0)),
    )
    site_index: SiteIndex = build_index(site)
    edges = [(PurePosixPath(s), PurePosixPath(d)) for s, d in init_payload.get("graph_edges", ())]
    site.graph = build_link_graph(pages, edges)
    tag_index = build_tag_index(pages, config, [])
    session = RenderSession.create(
        site,
        search_sharded=bool(init_payload["search_sharded"]),
        tag_index=tag_index,
    )

    _RENDER_WORKER_STATE["config"] = config
    _RENDER_WORKER_STATE["site"] = site
    _RENDER_WORKER_STATE["by_rel_str"] = by_rel_str
    _RENDER_WORKER_STATE["site_index"] = site_index
    _RENDER_WORKER_STATE["session"] = session
    _RENDER_WORKER_STATE["engine"] = make_engine(config)
    _RENDER_WORKER_STATE["include_cache"] = IncludeCache()


def _render_worker_chunk(tasks: list[str]) -> list[ParallelRenderResult]:
    config: Config = _RENDER_WORKER_STATE["config"]
    site: Site = _RENDER_WORKER_STATE["site"]
    by_rel_str: dict[str, Page] = _RENDER_WORKER_STATE["by_rel_str"]
    site_index: SiteIndex = _RENDER_WORKER_STATE["site_index"]
    session: RenderSession = _RENDER_WORKER_STATE["session"]
    engine: MarkdownIt = _RENDER_WORKER_STATE["engine"]
    inc_cache: IncludeCache = _RENDER_WORKER_STATE["include_cache"]

    out: list[ParallelRenderResult] = []
    for rel_str in tasks:
        page = by_rel_str[rel_str]
        raw_text = page.src.read_bytes().decode("utf-8-sig", errors="replace")
        _, body_text, body_offset, _ = split_front_matter(
            raw_text,
            max_bytes=config.max_front_matter_bytes,
            parser=config.frontmatter.parser,
        )
        line_map: LineOriginMap | None = None
        if config.includes.enabled and ("{{" in body_text or "--8<--" in body_text):
            inc_res = expand_includes(
                body_text,
                source_path=page.src,
                page_rel=rel_str,
                config=config,
                body_line_offset=body_offset,
                cache=inc_cache,
            )
            body_text = inc_res.text
            if inc_res.line_map.origins:
                line_map = inc_res.line_map

        # Fresh Page clone per item so worker site stubs remain unmodified
        work_meta = dict(page.meta)
        work_meta.pop("_cached_anchors", None)
        work_meta.pop("_parse_diagnostics", None)
        work_page = Page(
            src=page.src,
            rel=page.rel,
            out_rel=page.out_rel,
            title=page.title,
            order=page.order,
            hidden=page.hidden,
            draft=page.draft,
            aliases=page.aliases,
            tags=page.tags,
            meta=work_meta,
        )
        parse(work_page, body_text, engine, body_line_offset=body_offset)
        # Preserve original _git_updated if git_dates ran cleanly
        if "_git_updated" in page.meta:
            work_page.meta["_git_updated"] = page.meta["_git_updated"]

        site_index.pages_by_rel[work_page.rel] = work_page
        local_diags: list[Diagnostic] = []
        single_site = Site(
            config=site.config,
            pages=site.pages,
            nav=site.nav,
            by_rel=site.by_rel,
            assets=[],
            diagnostics=local_diags,
            graph=site.graph,
        )
        resolve_site_with_index(
            single_site,
            index=site_index,
            pages=[work_page],
            collect_page_targets=True,
        )
        site_index.pages_by_rel[work_page.rel] = page

        parse_diag_set = set(work_page.meta.get("_parse_diagnostics", ()))
        res_diags: list[Diagnostic] = []
        for d in single_site.diagnostics:
            if d.file != rel_str or d in parse_diag_set:
                continue
            if line_map is not None and d.line is not None:
                res_diags.append(line_map.remap(d))
            else:
                res_diags.append(d)

        body_html = render(work_page, engine)
        full_html = render_page(site, work_page, body_html, session=session)
        res_assets = list(work_page.meta.get("_resolved_assets", ()))
        g_targets = [p.as_posix() for p in work_page.meta.get("_graph_targets", ())]
        out.append(
            ParallelRenderResult(
                rel=rel_str,
                html_bytes=full_html.encode("utf-8"),
                res_diags=res_diags,
                res_assets=res_assets,
                graph_targets=g_targets,
            )
        )
    return out


def parallel_render_pages(
    site: Site,
    render_pages: Sequence[Page],
    *,
    anchors_by_rel: dict[str, list[tuple[str, str]]],
    graph_edges: Sequence[tuple[PurePosixPath, PurePosixPath]],
    search_sharded: bool,
    jobs: int,
) -> dict[str, ParallelRenderResult]:
    """Resolve and render ``render_pages`` across ``jobs`` spawn-safe worker processes."""
    stubs: list[dict[str, Any]] = []
    for p in sorted(site.pages, key=lambda item: item.rel.as_posix()):
        rel_str = p.rel.as_posix()
        stubs.append(
            {
                "rel": rel_str,
                "out_rel": p.out_rel.as_posix(),
                "src": str(p.src),
                "title": p.title,
                "order": p.order,
                "hidden": p.hidden,
                "draft": p.draft,
                "aliases": list(p.aliases),
                "tags": list(p.tags),
                "headings": [[h.level, h.text, h.id] for h in p.headings],
                "anchors": anchors_by_rel.get(rel_str, []),
                "text": p.text if is_llms_eligible(p) or p.text else "",
                "meta_public": sanitize_meta_for_cache(p.meta),
                "git_updated": p.meta.get("_git_updated"),
            }
        )

    init_payload = {
        "config": site.config,
        "page_stubs": stubs,
        "nav_tree": _serialize_nav(site.nav),
        "nav_source": str(site.nav_source) if site.nav_source is not None else None,
        "nav_source_kind": site.nav_source_kind,
        "nav_unlisted_count": site.nav_unlisted_count,
        "graph_edges": [(s.as_posix(), d.as_posix()) for s, d in graph_edges],
        "search_sharded": search_sharded,
    }
    task_rels = [p.rel.as_posix() for p in render_pages]
    chunks = _chunk_list(task_rels, jobs * 4)
    ctx = multiprocessing.get_context("spawn")
    results: dict[str, ParallelRenderResult] = {}
    with ProcessPoolExecutor(
        max_workers=jobs,
        mp_context=ctx,
        initializer=_init_render_worker,
        initargs=(init_payload,),
    ) as pool:
        for chunk_res in pool.map(_render_worker_chunk, chunks):
            for item in chunk_res:
                results[item.rel] = item
    return results
