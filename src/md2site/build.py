"""Two-pass build and check pipeline orchestrator for md2site."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from md2site.assets import (
    clean_stale_files,
    copy_if_changed,
    emit_copies,
    emit_static,
    plan_static_rel_paths,
    validate_safe_output_dir,
    write_if_changed,
)
from md2site.config import Config
from md2site.links import resolve_site
from md2site.llms import build_llms_outputs, is_llms_eligible
from md2site.markdown import make_engine, parse, render
from md2site.model import Diagnostic, Site
from md2site.nav import resolve_nav
from md2site.render import (
    RenderSession,
    build_nav_data_js,
    render_404,
    render_landing,
    render_page,
    render_synthetic_dir_index,
)
from md2site.scanner import scan
from md2site.search import build_search_payloads
from md2site.site_files import build_robots_txt, build_sitemap_xml, collect_passthrough_files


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


def run_pipeline(
    config: Config,
    *,
    drafts: bool = False,
    write: bool = True,
) -> BuildResult:
    """Execute the two-pass md2site pipeline.

    When ``write`` is False (``md2site check``), stops immediately after
    ``resolve_site`` without touching the output directory on disk.
    """
    t0 = time.perf_counter()

    # Pass 1: scan
    pages, scan_diags = scan(config, include_drafts=drafts)

    # Pass 2a: parse (reuse one MarkdownIt engine per run)
    engine = make_engine(config)
    raw_bodies: dict[PurePosixPath, str] | None = {} if (write and config.llms.enabled) else None
    for page in pages:
        if page._body is not None:
            if raw_bodies is not None and is_llms_eligible(page):
                raw_bodies[page.rel] = page._body
            parse(page, page._body, engine, body_line_offset=page._body_line_offset)
            page._body = None
        else:
            raw_text = page.src.read_bytes().decode("utf-8-sig", errors="replace")
            parse(page, raw_text, engine)

    # Pass 2b: index + resolve
    cfg_label = config.config_path.name if config.config_path is not None else "md2site.config.json"
    nav, nav_diags = resolve_nav(pages, config.nav, config_file=cfg_label)
    site = Site(
        config=config,
        pages=pages,
        nav=nav,
        by_rel={},
        assets=[],
        diagnostics=[*scan_diags, *nav_diags],
    )
    resolve_site(site)

    if not write:
        duration_ms = int((time.perf_counter() - t0) * 1000)
        return BuildResult(
            site=site,
            diagnostics=list(site.diagnostics),
            written_files=[],
            skipped_count=0,
            removed_files=[],
            duration_ms=duration_ms,
        )

    out_dir = config.output_dir
    validate_safe_output_dir(out_dir, config)

    has_mermaid = any(bool(config.mermaid and p.meta.get("_has_mermaid")) for p in site.pages)
    has_math = any(bool(config.math.enabled and p.meta.get("_has_math")) for p in site.pages)
    search_payloads = build_search_payloads(site) if config.search.enabled else None
    search_sharded = bool(search_payloads and search_payloads.sharded)
    session = RenderSession.create(site, search_sharded=search_sharded)
    nav_data_js = build_nav_data_js(session) if session.nav_windowed else None

    written: list[Path] = []
    skipped = 0

    static_written = emit_static(
        config,
        out_dir,
        has_mermaid=has_mermaid,
        has_math=has_math,
        search_index_js=search_payloads.index_js if search_payloads else None,
        search_meta_js=search_payloads.meta_js if search_payloads else None,
        search_body_shards=search_payloads.body_shards if search_payloads else (),
        nav_data_js=nav_data_js,
    )
    written.extend(static_written)
    static_expected = plan_static_rel_paths(
        config,
        has_mermaid=has_mermaid,
        has_math=has_math,
        has_search_index=config.search.enabled,
        search_shard_count=len(search_payloads.body_shards) if search_payloads else 0,
        search_sharded=search_sharded,
        nav_windowed=session.nav_windowed,
    )
    skipped += max(0, len(static_expected) - len(static_written))

    copies_written = emit_copies(site, out_dir)
    written.extend(copies_written)
    skipped += max(0, len(site.assets) - len(copies_written))

    expected_rel_paths: list[PurePosixPath] = [*static_expected, *(a.dest_rel for a in site.assets)]
    has_root_index = False
    created_dirs: set[Path] = {out_dir}
    root_index_rel = PurePosixPath("index.html")

    for page in site.pages:
        if page.out_rel == root_index_rel:
            has_root_index = True
        body_html = render(page, engine)
        full_html = render_page(site, page, body_html, session=session)
        dest_html = out_dir / page.out_rel
        expected_rel_paths.append(page.out_rel)
        if write_if_changed(dest_html, full_html.encode("utf-8"), created_dirs=created_dirs):
            written.append(dest_html)
        else:
            skipped += 1

    for syn_out_rel, dir_node in session.synthetic_dirs:
        syn_html = render_synthetic_dir_index(site, syn_out_rel, dir_node, session=session)
        syn_dest = out_dir / syn_out_rel
        expected_rel_paths.append(syn_out_rel)
        if write_if_changed(syn_dest, syn_html.encode("utf-8"), created_dirs=created_dirs):
            written.append(syn_dest)
        else:
            skipped += 1

    generated_landing = False
    if not has_root_index:
        landing_html = render_landing(site, session=session)
        landing_dest = out_dir / root_index_rel
        expected_rel_paths.append(root_index_rel)
        if write_if_changed(landing_dest, landing_html.encode("utf-8"), created_dirs=created_dirs):
            written.append(landing_dest)
        else:
            skipped += 1
        generated_landing = True

    # Emit 404.html (unless user wrote docs_dir/404.md)
    not_found_rel = PurePosixPath("404.html")
    if not_found_rel not in expected_rel_paths:
        not_found_html = render_404(site, session=session)
        not_found_dest = out_dir / not_found_rel
        expected_rel_paths.append(not_found_rel)
        if write_if_changed(
            not_found_dest, not_found_html.encode("utf-8"), created_dirs=created_dirs
        ):
            written.append(not_found_dest)
        else:
            skipped += 1

    # Emit passthrough files from docs_dir root and .well-known/**
    passthrough_items = collect_passthrough_files(config)
    passthrough_dests: set[PurePosixPath] = set()
    for asset in passthrough_items:
        dest_file = out_dir / asset.dest_rel
        expected_rel_paths.append(asset.dest_rel)
        passthrough_dests.add(asset.dest_rel)
        if copy_if_changed(asset.src, dest_file):
            written.append(dest_file)
        else:
            skipped += 1

    # Emit sitemap.xml and robots.txt when site_url is configured
    sitemap_xml = build_sitemap_xml(config, site.pages)
    if sitemap_xml is not None:
        sitemap_rel = PurePosixPath("sitemap.xml")
        sitemap_dest = out_dir / sitemap_rel
        expected_rel_paths.append(sitemap_rel)
        if write_if_changed(sitemap_dest, sitemap_xml.encode("utf-8"), created_dirs=created_dirs):
            written.append(sitemap_dest)
        else:
            skipped += 1

        robots_rel = PurePosixPath("robots.txt")
        if robots_rel not in passthrough_dests:
            robots_txt = build_robots_txt(config)
            if robots_txt is not None:
                robots_dest = out_dir / robots_rel
                expected_rel_paths.append(robots_rel)
                if write_if_changed(
                    robots_dest, robots_txt.encode("utf-8"), created_dirs=created_dirs
                ):
                    written.append(robots_dest)
                else:
                    skipped += 1

    if config.nojekyll:
        nojekyll_rel = PurePosixPath(".nojekyll")
        nojekyll_dest = out_dir / nojekyll_rel
        expected_rel_paths.append(nojekyll_rel)
        if write_if_changed(nojekyll_dest, b"", created_dirs=created_dirs):
            written.append(nojekyll_dest)
        else:
            skipped += 1

    llms_outputs = build_llms_outputs(site, raw_bodies=raw_bodies)
    if raw_bodies is not None:
        raw_bodies.clear()
    if llms_outputs is not None:
        llms_rel = PurePosixPath("llms.txt")
        llms_dest = out_dir / llms_rel
        expected_rel_paths.append(llms_rel)
        if write_if_changed(
            llms_dest, llms_outputs.llms_txt.encode("utf-8"), created_dirs=created_dirs
        ):
            written.append(llms_dest)
        else:
            skipped += 1

        if llms_outputs.llms_full_txt is not None:
            full_rel = PurePosixPath("llms-full.txt")
            full_dest = out_dir / full_rel
            expected_rel_paths.append(full_rel)
            if write_if_changed(
                full_dest, llms_outputs.llms_full_txt.encode("utf-8"), created_dirs=created_dirs
            ):
                written.append(full_dest)
            else:
                skipped += 1

        for md_rel, md_text in llms_outputs.md_copies:
            md_dest = out_dir / md_rel
            expected_rel_paths.append(md_rel)
            if write_if_changed(md_dest, md_text.encode("utf-8"), created_dirs=created_dirs):
                written.append(md_dest)
            else:
                skipped += 1

    removed_files = clean_stale_files(out_dir, expected_rel_paths, config)
    duration_ms = int((time.perf_counter() - t0) * 1000)

    return BuildResult(
        site=site,
        diagnostics=list(site.diagnostics),
        written_files=written,
        skipped_count=skipped,
        removed_files=removed_files,
        duration_ms=duration_ms,
        generated_landing=generated_landing,
    )
