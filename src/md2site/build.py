"""Two-pass build and check pipeline orchestrator for md2site."""

from __future__ import annotations

import os
import shutil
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
from md2site.baseline import apply_baseline, load_baseline_file, resolve_baseline_path
from md2site.config import Config
from md2site.diagnostics import MD2S016, MD2S019, sort_key
from md2site.foreign import _has_fast_trigger, detect_foreign_syntax_diagnostics
from md2site.frontmatter import split_front_matter
from md2site.gitdates import apply_git_dates
from md2site.includes import IncludeCache, LineOriginMap, expand_includes
from md2site.links import resolve_site_with_index
from md2site.llms import build_llms_outputs, is_llms_eligible
from md2site.markdown import make_engine, parse, render
from md2site.model import AssetCopy, Diagnostic, Site
from md2site.nav import resolve_nav
from md2site.navimport import import_navigation
from md2site.redirects import render_netlify_redirects, render_redirect_stub
from md2site.render import (
    RenderSession,
    build_nav_data_js,
    render_404,
    render_landing,
    render_page,
    render_synthetic_dir_index,
    render_tag_detail_page,
    render_tags_index_page,
)
from md2site.scanner import scan
from md2site.search import build_search_payloads
from md2site.site_files import build_robots_txt, build_sitemap_xml, collect_passthrough_files
from md2site.suppress import apply_suppressions
from md2site.tags import build_tag_index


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


def run_pipeline(
    config: Config,
    *,
    drafts: bool = False,
    write: bool = True,
    baseline_path: str | None = None,
    apply_configured_baseline: bool = True,
) -> BuildResult:
    """Execute the two-pass md2site pipeline.

    When ``write`` is False (``md2site check``), stops immediately after
    ``resolve_site`` without touching the output directory on disk.
    """
    t0 = time.perf_counter()

    # Pass 1: scan
    pages, scan_diags = scan(config, include_drafts=drafts)

    # Pass 2a: expand includes + parse (reuse one MarkdownIt engine per run)
    engine = make_engine(config)
    include_cache = IncludeCache()
    include_diags: list[Diagnostic] = []
    line_maps: dict[str, LineOriginMap] = {}
    inc_dep_sets: dict[Path, set[PurePosixPath]] = {}
    raw_bodies: dict[PurePosixPath, str] | None = {} if (write and config.llms.enabled) else None
    for page in pages:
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
                line_maps[page.rel.as_posix()] = inc_res.line_map
            if inc_res.diagnostics:
                include_diags.extend(inc_res.diagnostics)
                inc_had_mdbook_info = any(
                    d.code == MD2S016 and (d.target or "").startswith("{{#")
                    for d in inc_res.diagnostics
                )
            for dep_path in inc_res.dependencies:
                inc_dep_sets.setdefault(dep_path, set()).add(page.rel)

        if raw_bodies is not None and len(body_text) <= 131_072 and is_llms_eligible(page):
            raw_bodies[page.rel] = body_text
        parse(page, body_text, engine, body_line_offset=body_offset)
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

    # Pass 2b: index + resolve
    cfg_label = config.config_path.name if config.config_path is not None else "md2site.config.json"
    nav_source: Path | None = None
    nav_source_kind = "auto"
    nav_unlisted_count = 0
    nav_extra_assets: tuple[AssetCopy, ...] = ()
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
    site = Site(
        config=config,
        pages=pages,
        nav=nav,
        by_rel={},
        assets=list(nav_extra_assets),
        diagnostics=[*scan_diags, *include_diags, *nav_diags],
        include_dependents=include_dependents,
        nav_source=nav_source,
        nav_source_kind=nav_source_kind,
        nav_unlisted_count=nav_unlisted_count,
    )
    remap_start = len(site.diagnostics)
    site_index = resolve_site_with_index(site)
    if nav_extra_assets:
        seen_asset_dests: set[PurePosixPath] = set()
        deduped_assets: list[AssetCopy] = []
        for a in site.assets:
            if a.dest_rel not in seen_asset_dests:
                seen_asset_dests.add(a.dest_rel)
                deduped_assets.append(a)
        site.assets = deduped_assets
    if line_maps:
        for idx in range(remap_start, len(site.diagnostics)):
            d = site.diagnostics[idx]
            if d.line is not None:
                lmap = line_maps.get(d.file)
                if lmap is not None:
                    site.diagnostics[idx] = lmap.remap(d)
    tag_index = build_tag_index(site.pages, config, site.diagnostics)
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

    if not write:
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
        )

    out_dir = config.output_dir
    validate_safe_output_dir(out_dir, config)
    cold_out = not out_dir.exists()
    if config.git_dates:
        apply_git_dates(config, site.pages)

    has_mermaid = any(bool(config.mermaid and p.meta.get("_has_mermaid")) for p in site.pages)
    has_math = any(bool(config.math.enabled and p.meta.get("_has_math")) for p in site.pages)
    search_payloads = build_search_payloads(site) if config.search.enabled else None
    search_sharded = bool(search_payloads and search_payloads.sharded)
    session = RenderSession.create(site, search_sharded=search_sharded, tag_index=tag_index)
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
    out_dir_str = str(out_dir)
    sep = os.sep
    created_dirs: set[str] = {out_dir_str}
    root_index_rel = PurePosixPath("index.html")

    for page in site.pages:
        if page.out_rel == root_index_rel:
            has_root_index = True
        body_html = render(page, engine)
        full_html = render_page(site, page, body_html, session=session)
        rel_str = page.out_rel.as_posix()
        dest_str = f"{out_dir_str}{sep}{rel_str.replace('/', sep) if sep != '/' else rel_str}"
        expected_rel_paths.append(page.out_rel)
        if _write_site_file(
            out_dir,
            dest_str,
            full_html.encode("utf-8"),
            created_dirs=created_dirs,
            check_existing=not cold_out,
        ):
            written.append(Path(dest_str))
        else:
            skipped += 1

    for syn_out_rel, dir_node in session.synthetic_dirs:
        syn_html = render_synthetic_dir_index(site, syn_out_rel, dir_node, session=session)
        rel_str = syn_out_rel.as_posix()
        syn_dest_str = f"{out_dir_str}{sep}{rel_str.replace('/', sep) if sep != '/' else rel_str}"
        expected_rel_paths.append(syn_out_rel)
        if _write_site_file(
            out_dir,
            syn_dest_str,
            syn_html.encode("utf-8"),
            created_dirs=created_dirs,
            check_existing=not cold_out,
        ):
            written.append(Path(syn_dest_str))
        else:
            skipped += 1

    if tag_index.tags:
        if tag_index.index_out_rel is not None:
            site.synthetic_out_rels.add(tag_index.index_out_rel)
            tags_idx_html = render_tags_index_page(site, tag_index, session=session)
            rel_str = tag_index.index_out_rel.as_posix()
            tags_idx_dest = (
                f"{out_dir_str}{sep}{rel_str.replace('/', sep) if sep != '/' else rel_str}"
            )
            expected_rel_paths.append(tag_index.index_out_rel)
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
            tag_html = render_tag_detail_page(site, tag_info, tag_index, session=session)
            rel_str = tag_info.out_rel.as_posix()
            tag_dest = f"{out_dir_str}{sep}{rel_str.replace('/', sep) if sep != '/' else rel_str}"
            expected_rel_paths.append(tag_info.out_rel)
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
        landing_html = render_landing(site, session=session)
        landing_dest = out_dir / root_index_rel
        expected_rel_paths.append(root_index_rel)
        if _write_site_file(
            out_dir, landing_dest, landing_html.encode("utf-8"), created_dirs=created_dirs
        ):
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
        if _write_site_file(
            out_dir, not_found_dest, not_found_html.encode("utf-8"), created_dirs=created_dirs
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
                expected_rel_paths.append(robots_rel)
                if _write_site_file(
                    out_dir, robots_dest, robots_txt.encode("utf-8"), created_dirs=created_dirs
                ):
                    written.append(robots_dest)
                else:
                    skipped += 1

    if config.nojekyll:
        nojekyll_rel = PurePosixPath(".nojekyll")
        nojekyll_dest = out_dir / nojekyll_rel
        expected_rel_paths.append(nojekyll_rel)
        if _write_site_file(out_dir, nojekyll_dest, b"", created_dirs=created_dirs):
            written.append(nojekyll_dest)
        else:
            skipped += 1

    llms_outputs = build_llms_outputs(site, raw_bodies=raw_bodies, index=site_index)
    if raw_bodies is not None:
        raw_bodies.clear()
    if llms_outputs is not None:
        llms_rel = PurePosixPath("llms.txt")
        llms_dest = out_dir / llms_rel
        expected_rel_paths.append(llms_rel)
        if _write_site_file(
            out_dir, llms_dest, llms_outputs.llms_txt.encode("utf-8"), created_dirs=created_dirs
        ):
            written.append(llms_dest)
        else:
            skipped += 1

        if llms_outputs.llms_full_txt is not None:
            full_rel = PurePosixPath("llms-full.txt")
            full_dest = out_dir / full_rel
            expected_rel_paths.append(full_rel)
            if _write_site_file(
                out_dir,
                full_dest,
                llms_outputs.llms_full_txt.encode("utf-8"),
                created_dirs=created_dirs,
            ):
                written.append(full_dest)
            else:
                skipped += 1

        for md_rel, md_text in llms_outputs.md_copies:
            rel_str = md_rel.as_posix()
            md_dest_str = (
                f"{out_dir_str}{sep}{rel_str.replace('/', sep) if sep != '/' else rel_str}"
            )
            expected_rel_paths.append(md_rel)
            if _write_site_file(
                out_dir,
                md_dest_str,
                md_text.encode("utf-8"),
                created_dirs=created_dirs,
                check_existing=not cold_out,
            ):
                written.append(Path(md_dest_str))
            else:
                skipped += 1

    if config.redirects.enabled and site_index.aliases and site_index.aliases.redirects:
        expected_set = set(expected_rel_paths)
        emitted_synthetic_collisions = False
        if "html" in config.redirects.formats:
            for redir_entry in site_index.aliases.redirects:
                if redir_entry.stub_out_rel in expected_set:
                    site.diagnostics.append(
                        Diagnostic(
                            level="warning",
                            code=MD2S019,
                            file=redir_entry.target_page.rel.as_posix(),
                            line=1,
                            message=(
                                f"Redirect stub '{redir_entry.stub_out_rel.as_posix()}' "
                                "collides with existing generated output (keeping existing file)"
                            ),
                            target=redir_entry.stub_out_rel.as_posix(),
                        )
                    )
                    emitted_synthetic_collisions = True
                    continue
                stub_html = render_redirect_stub(redir_entry, config)
                rel_str = redir_entry.stub_out_rel.as_posix()
                stub_dest_str = (
                    f"{out_dir_str}{sep}{rel_str.replace('/', sep) if sep != '/' else rel_str}"
                )
                expected_rel_paths.append(redir_entry.stub_out_rel)
                expected_set.add(redir_entry.stub_out_rel)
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
            netlify_txt = render_netlify_redirects(site_index.aliases.redirects)
            netlify_rel = PurePosixPath("_redirects")
            if netlify_txt and netlify_rel not in expected_set:
                netlify_dest = out_dir / netlify_rel
                expected_rel_paths.append(netlify_rel)
                expected_set.add(netlify_rel)
                if _write_site_file(
                    out_dir,
                    netlify_dest,
                    netlify_txt.encode("utf-8"),
                    created_dirs=created_dirs,
                ):
                    written.append(netlify_dest)
                else:
                    skipped += 1

        if emitted_synthetic_collisions:
            site.diagnostics.sort(
                key=lambda d: (
                    d.file,
                    d.line if d.line is not None else 0,
                    d.code,
                    d.message,
                )
            )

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
        baseline_active=baseline_active,
        baseline_new_count=baseline_new_count,
        baselined_count=baselined_count,
    )
