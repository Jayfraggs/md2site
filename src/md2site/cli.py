"""Command-line interface for md2site."""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from md2site import __version__
from md2site.assets import clean_output_dir
from md2site.baseline import BaselineError, write_baseline_file
from md2site.build import BuildResult, run_pipeline
from md2site.config import Config, ConfigError, load_config, parse_jobs_value
from md2site.diagnostics import format_diagnostic, to_json
from md2site.diagnostics_catalog import MD2S018
from md2site.model import Diagnostic

if TYPE_CHECKING:
    from md2site.extcheck import ExternalOptions

_HELP_EPILOG = """\
examples:
  md2site init docs
  md2site build docs --strict
  md2site check docs --json
  md2site watch docs --port 8000 --open
  md2site hook < hook-payload.json
"""


def build_parser() -> argparse.ArgumentParser:
    """Construct the top-level CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="md2site",
        description="Compile a folder of Markdown into a static, offline-capable HTML docs site.",
        epilog=_HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # md2site init [PATH] [--force] [--with-skill]
    init_parser = subparsers.add_parser(
        "init",
        help="Initialize md2site config and supporting files in a docs directory.",
    )
    init_parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Target docs directory (default: .).",
    )
    init_parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing files if present.",
    )
    init_parser.add_argument(
        "--with-skill",
        action="store_true",
        help="Install SKILL.md into <git root>/.claude/skills/md2site/SKILL.md.",
    )

    # md2site build [PATH] [--config FILE] [--mode ...] [--out DIR]
    #               [--strict] [--json] [--quiet] [--drafts]
    build_parser_cmd = subparsers.add_parser(
        "build",
        help="Build the static HTML documentation site.",
    )
    build_parser_cmd.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Target docs directory (default: .).",
    )
    build_parser_cmd.add_argument(
        "--config",
        metavar="FILE",
        default=None,
        help="Path to md2site.config.json.",
    )
    build_parser_cmd.add_argument(
        "--mode",
        choices=("relative", "editor", "remote", "auto"),
        default=None,
        help="Override source_link_mode for this run.",
    )
    build_parser_cmd.add_argument(
        "--out",
        metavar="DIR",
        default=None,
        help="Override output directory.",
    )
    build_parser_cmd.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any warnings or errors are emitted.",
    )
    build_parser_cmd.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON summary and diagnostics to stdout.",
    )
    build_parser_cmd.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress non-error human-readable output.",
    )
    build_parser_cmd.add_argument(
        "--drafts",
        action="store_true",
        help="Include pages marked draft: true.",
    )
    build_parser_cmd.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Show informational diagnostics in terminal output.",
    )
    build_parser_cmd.add_argument(
        "--baseline",
        nargs="?",
        const="",
        default=None,
        metavar="FILE",
        help="Apply baseline JSON file (default: configured baseline or md2site-baseline.json).",
    )
    build_parser_cmd.add_argument(
        "--no-cache",
        action="store_true",
        help="Disable reading and writing the warm incremental build cache.",
    )
    build_parser_cmd.add_argument(
        "--jobs",
        default=None,
        metavar="N|auto",
        help="Number of worker processes for parallel builds (default: config jobs or 1).",
    )

    # md2site check [PATH] [--config FILE] [--strict] [--json] [-v] [--baseline [FILE]]
    check_parser = subparsers.add_parser(
        "check",
        help="Validate links and references without writing output.",
    )
    check_parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Target docs directory (default: .).",
    )
    check_parser.add_argument(
        "--config",
        metavar="FILE",
        default=None,
        help="Path to md2site.config.json.",
    )
    check_parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any warnings or errors are present.",
    )
    check_parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON summary and diagnostics to stdout.",
    )
    check_parser.add_argument(
        "--suggest-patch",
        action="store_true",
        help="Propose high-confidence unified diffs for fixable link diagnostics.",
    )
    check_parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Show informational diagnostics in terminal output.",
    )
    check_parser.add_argument(
        "--baseline",
        nargs="?",
        const="",
        default=None,
        metavar="FILE",
        help="Demote baselined diagnostics to info (default: md2site-baseline.json).",
    )
    check_parser.add_argument(
        "--external",
        action="store_true",
        help="Also check external http(s) links over the network (opt-in; cached; polite).",
    )
    check_parser.add_argument(
        "--refresh",
        action="store_true",
        help="With --external: ignore cached results and re-check every URL.",
    )
    check_parser.add_argument(
        "--allow-private",
        action="store_true",
        help="With --external: also check localhost/private-network URLs (off by default).",
    )
    check_parser.add_argument(
        "--update-baseline",
        nargs="?",
        const="",
        default=None,
        metavar="FILE",
        help="Write/refresh the deterministic baseline JSON file and exit 0.",
    )

    # md2site fix [PATH] [--config FILE] [--write] [--force] [--json]
    fix_parser = subparsers.add_parser(
        "fix",
        help="Propose or apply high-confidence fixes for broken local link targets.",
    )
    fix_parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Target docs directory (default: .).",
    )
    fix_parser.add_argument(
        "--config",
        metavar="FILE",
        default=None,
        help="Path to md2site.config.json.",
    )
    fix_parser.add_argument(
        "--write",
        action="store_true",
        help="Apply proposed patches in place (default is dry run).",
    )
    fix_parser.add_argument(
        "--force",
        action="store_true",
        help="Allow --write even when touched files have uncommitted git changes.",
    )
    fix_parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON summary, diagnostics, and patches to stdout.",
    )

    fix_parser.add_argument(
        "--external",
        action="store_true",
        help="Also check external http(s) links over the network (opt-in; cached; polite).",
    )
    fix_parser.add_argument(
        "--refresh",
        action="store_true",
        help="With --external: ignore cached results and re-check every URL.",
    )
    fix_parser.add_argument(
        "--allow-private",
        action="store_true",
        help="With --external: also check localhost/private-network URLs (off by default).",
    )

    # md2site watch [PATH] [--config FILE] [--host 127.0.0.1] [--port 8000] [--open]
    watch_parser = subparsers.add_parser(
        "watch",
        help="Serve the built site locally and rebuild on changes.",
    )
    watch_parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Target docs directory (default: .).",
    )
    watch_parser.add_argument(
        "--config",
        metavar="FILE",
        default=None,
        help="Path to md2site.config.json.",
    )
    watch_parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host interface to bind (default: 127.0.0.1).",
    )
    watch_parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port to bind (default: 8000).",
    )
    watch_parser.add_argument(
        "--open",
        action="store_true",
        dest="open_browser",
        help="Open the local URL in the default browser.",
    )

    # md2site hook
    subparsers.add_parser(
        "hook",
        help="Handle agent post-edit hook JSON payload on stdin.",
    )

    # md2site explain [CODE] [--list] [--json]
    explain_parser = subparsers.add_parser(
        "explain",
        help="Explain a diagnostic code (cause, example, fix).",
    )
    explain_parser.add_argument(
        "code",
        nargs="?",
        default=None,
        help="Diagnostic code to explain (e.g. MD2S005).",
    )
    explain_parser.add_argument(
        "--list",
        action="store_true",
        help="List all valid diagnostic codes.",
    )
    explain_parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON output.",
    )

    # md2site components [NAME] [--examples] [--json]
    components_parser = subparsers.add_parser(
        "components",
        help="List md2site components or inspect a single component contract.",
    )
    components_parser.add_argument(
        "name",
        nargs="?",
        default=None,
        help="Component name to inspect (e.g. badges, tldr, page_header).",
    )
    components_parser.add_argument(
        "--examples",
        action="store_true",
        help="Print runnable Markdown example snippets.",
    )
    components_parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON output.",
    )

    # md2site new [TYPE] [PATH] [--title T] [--prompt-file F | --prompt TEXT] ...
    new_parser = subparsers.add_parser(
        "new",
        help="Create a new page from a built-in or user-defined template.",
    )
    new_parser.add_argument(
        "type",
        nargs="?",
        default=None,
        help="Template type (use --list to see all available templates).",
    )
    new_parser.add_argument(
        "path",
        nargs="?",
        default=None,
        help="Output file path inside docs_dir.",
    )
    new_parser.add_argument(
        "--config",
        metavar="FILE",
        default=None,
        help="Path to md2site.config.json.",
    )
    new_parser.add_argument(
        "--title",
        default=None,
        help="Page title.",
    )
    prompt_group = new_parser.add_mutually_exclusive_group()
    prompt_group.add_argument(
        "--prompt-file",
        metavar="FILE",
        default=None,
        help="Read prompt text from a file.",
    )
    prompt_group.add_argument(
        "--prompt",
        default=None,
        help="Inline prompt text for front matter.",
    )
    new_parser.add_argument(
        "--sources",
        default=None,
        help="Comma-separated list of source file paths.",
    )
    new_parser.add_argument(
        "--status",
        default=None,
        help="Initial status badge/header value.",
    )
    new_parser.add_argument(
        "--owner",
        default=None,
        help="Page owner.",
    )
    new_parser.add_argument(
        "--date",
        default=None,
        help="Override date (YYYY-MM-DD or 'today'; defaults to SOURCE_DATE_EPOCH).",
    )
    new_parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an existing target file.",
    )
    new_parser.add_argument(
        "--list",
        action="store_true",
        dest="list_templates",
        help="List all available templates.",
    )
    new_parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON output.",
    )

    # md2site config-schema
    subparsers.add_parser(
        "config-schema",
        help="Print the JSON Schema (Draft 2020-12) for md2site.config.json.",
    )

    # md2site tokens [PATH] [--config FILE] [--format json|css|md] [--out FILE]
    tokens_parser = subparsers.add_parser(
        "tokens",
        help="Export effective light/dark design tokens as DTCG JSON, CSS, or Markdown.",
    )
    tokens_parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Target docs directory (default: .).",
    )
    tokens_parser.add_argument(
        "--config",
        metavar="FILE",
        default=None,
        help="Path to md2site.config.json.",
    )
    tokens_parser.add_argument(
        "--format",
        dest="token_format",
        choices=("json", "css", "md"),
        default="json",
        help="Output format (default: json).",
    )
    tokens_parser.add_argument(
        "--out",
        metavar="FILE",
        default=None,
        help="Write output to FILE instead of stdout.",
    )

    # md2site graph [PATH] [--config FILE] [--orphans] [--dead-ends] [--top N] [--json] [--dot]
    graph_parser = subparsers.add_parser(
        "graph",
        help="Inspect the internal page link graph (counts, orphans, dead ends, JSON, DOT).",
    )
    graph_parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Target docs directory (default: .).",
    )
    graph_parser.add_argument(
        "--config",
        metavar="FILE",
        default=None,
        help="Path to md2site.config.json.",
    )
    graph_parser.add_argument(
        "--orphans",
        action="store_true",
        help="List pages with zero inbound links.",
    )
    graph_parser.add_argument(
        "--dead-ends",
        action="store_true",
        help="List pages with zero outbound links.",
    )
    graph_parser.add_argument(
        "--top",
        type=int,
        default=None,
        metavar="N",
        help="Show top N most-linked pages.",
    )
    graph_parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit full link graph as JSON.",
    )
    graph_parser.add_argument(
        "--dot",
        action="store_true",
        help="Emit link graph in Graphviz DOT format.",
    )

    # md2site doctor [PATH] [--config FILE] [--json]
    doctor_parser = subparsers.add_parser(
        "doctor",
        help="Inspect repository health, foreign syntax, and recommended settings.",
    )
    doctor_parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Target docs directory (default: .).",
    )
    doctor_parser.add_argument(
        "--config",
        metavar="FILE",
        default=None,
        help="Path to md2site.config.json.",
    )
    doctor_parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable doctor report JSON to stdout.",
    )

    # md2site clean [PATH] [--config FILE] [--out DIR] [--quiet]
    clean_parser = subparsers.add_parser(
        "clean",
        help="Remove manifest-tracked build artifacts and warm cache inside output_dir.",
    )
    clean_parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Target docs directory (default: .).",
    )
    clean_parser.add_argument(
        "--config",
        metavar="FILE",
        default=None,
        help="Path to md2site.config.json.",
    )
    clean_parser.add_argument(
        "--out",
        metavar="DIR",
        default=None,
        help="Override output directory.",
    )
    clean_parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress output.",
    )

    return parser


def _print_grouped_diagnostics(
    diagnostics: list[Diagnostic],
    *,
    max_per_code: int = 200,
    verbose: bool = False,
) -> None:
    visible = diagnostics if verbose else [d for d in diagnostics if d.level != "info"]
    if not visible:
        return

    grouped: dict[str, list[tuple[Diagnostic, int]]] = defaultdict(list)
    seen_targets: dict[tuple[str, str, str], int] = {}

    for diag in visible:
        if diag.target is not None:
            key = (diag.file, diag.code, diag.target)
            pos = seen_targets.get(key)
            if pos is not None:
                bucket = grouped[diag.file]
                first_diag, count = bucket[pos]
                bucket[pos] = (first_diag, count + 1)
                continue
            seen_targets[key] = len(grouped[diag.file])
        grouped[diag.file].append((diag, 1))

    shown_by_code: dict[str, int] = defaultdict(int)
    suppressed_by_code: dict[str, int] = defaultdict(int)
    lines: list[str] = []

    for file_rel in sorted(grouped):
        for diag, count in grouped[file_rel]:
            code = diag.code
            if max_per_code > 0 and shown_by_code[code] >= max_per_code:
                suppressed_by_code[code] += count
                continue
            shown_by_code[code] += 1
            text = format_diagnostic(diag)
            if count > 1:
                text += f"  (+{count - 1} more on this page)"
            lines.append(text)

    if suppressed_by_code:
        suppressed_total = sum(suppressed_by_code.values())
        breakdown = ", ".join(f"{c}: {n}" for c, n in sorted(suppressed_by_code.items()))
        lines.append(
            f"... {suppressed_total} more diagnostics suppressed ({breakdown}); "
            f"showing up to {max_per_code} per code (use --json for all {len(visible)})."
        )

    if lines:
        sys.stderr.write("\n".join(lines) + "\n")


def _load_cli_config(
    path: str,
    *,
    config_file: str | None = None,
    mode: str | None = None,
    out_dir: str | None = None,
) -> Config:
    cfg = load_config(path, config_file=config_file)
    if mode is not None:
        cfg = replace(cfg, source_link_mode=mode)
    if out_dir is not None:
        cfg = replace(cfg, output_dir=Path(out_dir).resolve())
    return cfg


def _handle_init(args: argparse.Namespace) -> int:
    from md2site.init_cmd import InitError, run_init

    try:
        res = run_init(args.path, force=args.force, with_skill=args.with_skill)
    except (InitError, OSError) as exc:
        print(f"md2site init: {exc}", file=sys.stderr)
        return 2

    print(f"Initialized md2site in {res.target_dir}", file=sys.stderr)
    print(f"  created {res.config_path}", file=sys.stderr)
    print(f"  created {res.custom_css_path}", file=sys.stderr)
    print(f"  ensured {res.output_dir}", file=sys.stderr)
    if res.skill_written and res.skill_path is not None:
        print(f"  created {res.skill_path}", file=sys.stderr)
    if res.gitignore_updated and res.gitignore_path is not None:
        print(f"  added {res.gitignore_entry} to {res.gitignore_path}", file=sys.stderr)
    for notice in res.notices:
        print(f"  note: {notice}", file=sys.stderr)
    return 0


def _handle_build(args: argparse.Namespace) -> int:
    try:
        cfg = _load_cli_config(
            args.path,
            config_file=args.config,
            mode=args.mode,
            out_dir=args.out,
        )
        raw_jobs = getattr(args, "jobs", None)
        if raw_jobs is not None:
            cfg = replace(cfg, jobs=parse_jobs_value(raw_jobs, field_name="--jobs"))
        if not args.quiet:
            for warn in cfg.warnings:
                print(f"warning: {warn}", file=sys.stderr)
        result = run_pipeline(
            cfg,
            drafts=args.drafts,
            write=True,
            baseline_path=getattr(args, "baseline", None),
            use_cache=not getattr(args, "no_cache", False),
        )
    except (ConfigError, BaselineError, OSError) as exc:
        print(f"md2site build: {exc}", file=sys.stderr)
        return 2

    diags = result.diagnostics
    has_errors = any(d.level == "error" for d in diags)
    has_actionable = any(d.level in ("error", "warning") for d in diags)
    verbose = bool(getattr(args, "verbose", False))

    if args.json_output:
        page_count = len(result.site.pages)
        duration_ms = result.duration_ms
        del result
        print(
            to_json(
                diags,
                pages=page_count,
                duration_ms=duration_ms,
            ),
            file=sys.stdout,
        )
    elif not args.quiet:
        _print_grouped_diagnostics(
            diags,
            max_per_code=cfg.max_diagnostics_shown,
            verbose=verbose,
        )
        err_cnt = sum(1 for d in diags if d.level == "error")
        warn_cnt = sum(1 for d in diags if d.level == "warning")
        info_cnt = sum(1 for d in diags if d.level == "info")
        info_part = f", {info_cnt} infos" if verbose else ""
        bl_part = (
            f" ({result.baseline_new_count} new, {result.baselined_count} baselined)"
            if result.baseline_active
            else ""
        )
        print(
            f"Built {len(result.site.pages)} pages "
            f"({len(result.written_files)} written, {result.skipped_count} unchanged, "
            f"{len(result.removed_files)} removed) in {result.duration_ms} ms "
            f"[{err_cnt} errors, {warn_cnt} warnings{info_part}]{bl_part}",
            file=sys.stderr,
        )
        if verbose:
            print(
                f"{result.cache_rendered_count} pages re-rendered, "
                f"{result.cache_reused_count} reused, "
                f"{result.cache_parsed_count} parsed",
                file=sys.stderr,
            )
            if result.site.nav_source_kind in ("config", "mkdocs", "summary", "sidebar"):
                src_name = result.site.nav_source.name if result.site.nav_source else "config"
                print(
                    f"Navigation: {result.site.nav_source_kind} ({src_name}); "
                    f"unlisted: {result.site.nav_unlisted_count} ({cfg.nav_unlisted})",
                    file=sys.stderr,
                )

    if has_errors or (args.strict and has_actionable):
        return 1
    return 0


def _external_options(args: argparse.Namespace) -> ExternalOptions | None:
    """Build ``ExternalOptions`` from CLI flags (``None`` when ``--external`` is absent)."""
    from md2site.extcheck import ExternalOptions

    if not getattr(args, "external", False):
        return None

    def _progress(done: int, total: int) -> None:
        sys.stderr.write(f"\rChecking external links: {done}/{total}")
        if done == total:
            sys.stderr.write("\r" + " " * 40 + "\r")
        sys.stderr.flush()

    use_progress = sys.stderr.isatty() and not getattr(args, "json_output", False)
    return ExternalOptions(
        refresh=bool(args.refresh),
        allow_private=bool(args.allow_private),
        progress=_progress if use_progress else None,
    )


def _external_flags_error(args: argparse.Namespace, prog: str) -> bool:
    if not getattr(args, "external", False) and (
        getattr(args, "refresh", False) or getattr(args, "allow_private", False)
    ):
        print(f"{prog}: --refresh and --allow-private require --external", file=sys.stderr)
        return True
    return False


def _print_external_report(result: BuildResult, *, verbose: bool) -> None:
    """Print the host-grouped external-link report and summary to stderr."""
    from urllib.parse import urlsplit

    ext = result.external
    if ext is None:
        return
    by_host: dict[str, list[str]] = {}
    for diag in result.diagnostics:
        if diag.code != MD2S018 or diag.suppressed or diag.baselined:
            continue
        if diag.level == "info" and not verbose:
            continue
        url = diag.target or ""
        host = urlsplit(url).netloc.rsplit("@", 1)[-1] or "(invalid)"
        by_host.setdefault(host, []).append(format_diagnostic(diag))
    lines: list[str] = []
    for host in sorted(by_host):
        lines.append(f"{host}:")
        lines.extend(f"  {text}" for text in sorted(by_host[host]))
    st = ext.stats
    lines.append(
        f"External links: {st.ok} ok, "
        f"{st.redirected} redirected, {st.broken} broken, {st.unverifiable} unverifiable "
        f"(cached {st.cached})"
    )
    sys.stderr.write("\n".join(lines) + "\n")


def _handle_check(args: argparse.Namespace) -> int:
    bl_arg = getattr(args, "baseline", None)
    upd_arg = getattr(args, "update_baseline", None)
    if bl_arg is not None and upd_arg is not None:
        print(
            "md2site check: --baseline and --update-baseline cannot be combined",
            file=sys.stderr,
        )
        return 2

    try:
        cfg = _load_cli_config(args.path, config_file=args.config)
        if not args.json_output:
            for warn in cfg.warnings:
                print(f"warning: {warn}", file=sys.stderr)
        if upd_arg is not None:
            if _external_flags_error(args, "md2site check"):
                return 2
            result = run_pipeline(
                cfg,
                drafts=False,
                write=False,
                apply_configured_baseline=False,
                external=_external_options(args),
            )
            bl_path, bl_entries = write_baseline_file(cfg, result.diagnostics, upd_arg)
            if args.json_output:
                print(
                    to_json(
                        result.diagnostics,
                        pages=len(result.site.pages),
                        duration_ms=result.duration_ms,
                    ),
                    file=sys.stdout,
                )
            else:
                covered = sum(e.count for e in bl_entries)
                print(
                    f"Updated baseline {bl_path} "
                    f"({len(bl_entries)} entries covering {covered} diagnostics)",
                    file=sys.stderr,
                )
            return 0

        if _external_flags_error(args, "md2site check"):
            return 2
        result = run_pipeline(
            cfg,
            drafts=False,
            write=False,
            baseline_path=bl_arg,
            external=_external_options(args),
        )
    except (ConfigError, BaselineError, OSError) as exc:
        print(f"md2site check: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("md2site check: interrupted (partial external cache saved)", file=sys.stderr)
        return 130

    diags = result.diagnostics
    has_actionable = any(d.level in ("error", "warning") for d in diags)
    verbose = bool(getattr(args, "verbose", False))
    page_count = len(result.site.pages)
    duration_ms = result.duration_ms
    suggest_patch = bool(getattr(args, "suggest_patch", False))
    proposals = None
    unified_diff = ""
    if suggest_patch:
        from md2site.patches import format_unified_diffs, generate_patches

        proposals = generate_patches(result.site, diags)
        if not args.json_output and proposals:
            unified_diff = format_unified_diffs(cfg, proposals)

    ext_json = result.external.stats.as_json() if result.external else None
    if args.json_output:
        del result
        print(
            to_json(
                diags,
                pages=page_count,
                duration_ms=duration_ms,
                patches=proposals,
                include_fixable=suggest_patch,
                external=ext_json,
            ),
            file=sys.stdout,
        )
    else:
        _print_grouped_diagnostics(
            [d for d in diags if d.code != MD2S018] if result.external else diags,
            max_per_code=cfg.max_diagnostics_shown,
            verbose=verbose,
        )
        _print_external_report(result, verbose=verbose)
        err_cnt = sum(1 for d in diags if d.level == "error")
        warn_cnt = sum(1 for d in diags if d.level == "warning")
        info_cnt = sum(1 for d in diags if d.level == "info")
        info_part = f", {info_cnt} infos" if verbose else ""
        bl_part = (
            f" ({result.baseline_new_count} new, {result.baselined_count} baselined)"
            if result.baseline_active
            else ""
        )
        print(
            f"Checked {page_count} pages in {duration_ms} ms "
            f"[{err_cnt} errors, {warn_cnt} warnings{info_part}]{bl_part}",
            file=sys.stderr,
        )
        if verbose and result.site.nav_source_kind in ("config", "mkdocs", "summary", "sidebar"):
            src_name = result.site.nav_source.name if result.site.nav_source else "config"
            print(
                f"Navigation: {result.site.nav_source_kind} ({src_name}); "
                f"unlisted: {result.site.nav_unlisted_count} ({cfg.nav_unlisted})",
                file=sys.stderr,
            )
        if unified_diff:
            sys.stdout.write(unified_diff)

    return 1 if has_actionable else 0


def _handle_watch(args: argparse.Namespace) -> int:
    from md2site.watcher import watch_and_serve

    try:
        cfg = _load_cli_config(args.path, config_file=args.config)
        for warn in cfg.warnings:
            print(f"warning: {warn}", file=sys.stderr)
        return watch_and_serve(
            cfg,
            path_arg=args.path,
            config_file=args.config,
            host=args.host,
            port=args.port,
            open_browser=args.open_browser,
            emit_msg=lambda msg: print(msg, file=sys.stderr),
        )
    except (ConfigError, OSError) as exc:
        print(f"md2site watch: {exc}", file=sys.stderr)
        return 2


def _handle_explain(args: argparse.Namespace) -> int:
    from md2site.explain import explain_code, list_codes

    if args.list:
        print(list_codes(as_json=args.json_output), file=sys.stdout)
        return 0
    if not args.code:
        print(
            "md2site explain: provide a diagnostic code (e.g. MD2S005) or --list",
            file=sys.stderr,
        )
        return 2
    rc, output = explain_code(args.code, as_json=args.json_output)
    if rc != 0:
        print(output, file=sys.stderr)
        return rc
    print(output, file=sys.stdout)
    return 0


def _handle_components(args: argparse.Namespace) -> int:
    import json

    from md2site.components import (
        ALL_COMPONENT_NAMES,
        COMPONENTS,
        COMPONENTS_BY_NAME,
        component_to_dict,
    )
    from md2site.newcmd import component_template_usage

    usage = component_template_usage()

    if args.name is None:
        if args.json_output:
            comps_payload = []
            for c in COMPONENTS:
                d = component_to_dict(c)
                d["template_usage"] = usage.get(c.name, [])
                comps_payload.append(d)
            payload = {
                "version": 1,
                "components": comps_payload,
            }
            print(json.dumps(payload, indent=2), file=sys.stdout)
            return 0
        if getattr(args, "examples", False):
            for idx, comp in enumerate(COMPONENTS):
                if idx > 0:
                    print("", file=sys.stdout)
                print(f"## {comp.name}", file=sys.stdout)
                print(comp.example, file=sys.stdout)
            return 0
        for comp in COMPONENTS:
            js_note = " (js)" if comp.needs_js else ""
            print(
                f"{comp.name:<22} {comp.status:<8} {comp.tier:<6} {comp.kind}{js_note}",
                file=sys.stdout,
            )
        return 0

    key = args.name.strip().lower().replace("-", "_")
    comp = COMPONENTS_BY_NAME.get(key)
    if comp is None:
        avail = ", ".join(ALL_COMPONENT_NAMES)
        print(
            f"md2site components: unknown component {args.name!r}. Available: {avail}",
            file=sys.stderr,
        )
        return 2

    if args.json_output:
        d = component_to_dict(comp)
        d["template_usage"] = usage.get(comp.name, [])
        payload = {"version": 1, "component": d}
        print(json.dumps(payload, indent=2), file=sys.stdout)
        return 0

    if getattr(args, "examples", False):
        print(comp.example, file=sys.stdout)
        return 0

    cfg = ", ".join(comp.config_keys) if comp.config_keys else "none"
    used_by = ", ".join(usage.get(comp.name, [])) or "none"
    lines = [
        f"{comp.name} ({comp.status}, tier={comp.tier}, kind={comp.kind}, since={comp.since})",
        f"Syntax:      {comp.syntax}",
        f"Contract:    {comp.contract}",
        f"Config keys: {cfg}",
        f"Needs JS:    {'yes' if comp.needs_js else 'no'}",
        f"Templates:   {used_by}",
        f"A11y:        {comp.a11y}",
        f"Search text: {comp.search_text}",
        "",
        "Example:",
        comp.example,
    ]
    print("\n".join(lines), file=sys.stdout)
    return 0


def _resolve_new_dirs(config_file: str | None) -> tuple[Path, Path | None]:
    cwd = Path.cwd().resolve()
    if config_file is not None:
        cfg = load_config(".", config_file=config_file)
        return cfg.docs_dir, cfg.repo_root
    if (cwd / "md2site.config.json").is_file():
        cfg = load_config(cwd)
        return cfg.docs_dir, cfg.repo_root
    if (cwd / "docs" / "md2site.config.json").is_file():
        cfg = load_config(cwd / "docs")
        return cfg.docs_dir, cfg.repo_root
    git_root: Path | None = None
    for candidate in (cwd, *cwd.parents):
        if (candidate / ".git").exists():
            git_root = candidate
            break
    if (cwd / "docs").is_dir():
        return (cwd / "docs").resolve(), git_root or cwd
    return cwd, git_root or cwd


def _handle_new(args: argparse.Namespace) -> int:
    import json

    from md2site.newcmd import (
        NewError,
        discover_templates,
        run_new,
        template_to_dict,
    )

    try:
        docs_dir, repo_root = _resolve_new_dirs(args.config)
        templates, notices = discover_templates(repo_root)
    except (ConfigError, NewError, OSError) as exc:
        print(f"md2site new: {exc}", file=sys.stderr)
        return 2

    if args.list_templates:
        if args.json_output:
            payload = {
                "version": 1,
                "templates": [template_to_dict(t) for t in templates],
                "notices": notices,
            }
            print(json.dumps(payload, indent=2), file=sys.stdout)
            return 0
        for note in notices:
            print(f"info: {note}", file=sys.stderr)
        for t in templates:
            tag = " [user]" if t.source == "user" else ""
            print(f"{t.name:<16} {t.summary}{tag}", file=sys.stdout)
        return 0

    if not args.type or not args.path:
        print(
            "md2site new: TYPE and PATH are required (or pass --list to list templates).",
            file=sys.stderr,
        )
        return 2

    # Allow repo-root-relative paths like "docs/guide/foo.md" when cwd is above docs_dir.
    raw_path = args.path
    candidate_cwd = Path.cwd() / raw_path
    try:
        if not Path(raw_path).is_absolute() and candidate_cwd.resolve().is_relative_to(
            docs_dir.resolve()
        ):
            raw_path = str(candidate_cwd.resolve().relative_to(docs_dir.resolve()))
    except OSError:
        pass

    try:
        res = run_new(
            args.type,
            raw_path,
            docs_dir=docs_dir,
            repo_root=repo_root,
            title=args.title,
            prompt_text=args.prompt,
            prompt_file=args.prompt_file,
            sources_raw=args.sources,
            status=args.status,
            owner=args.owner,
            date=args.date,
            force=args.force,
        )
    except (NewError, OSError) as exc:
        print(f"md2site new: {exc}", file=sys.stderr)
        return 2

    if args.json_output:
        payload = {
            "version": 1,
            "path": res.path.as_posix(),
            "template": res.template,
            "source": res.source,
            "next_command": res.next_command,
            "notices": list(res.notices),
        }
        print(json.dumps(payload, indent=2), file=sys.stdout)
        return 0

    for note in res.notices:
        print(f"info: {note}", file=sys.stderr)
    print(f"Created {res.path}", file=sys.stdout)
    print(f"Next:   {res.next_command}", file=sys.stdout)
    return 0


def _handle_fix(args: argparse.Namespace) -> int:
    from md2site.patches import apply_patches, format_unified_diffs, generate_patches

    try:
        cfg = _load_cli_config(args.path, config_file=args.config)
        if not args.json_output:
            for warn in cfg.warnings:
                print(f"warning: {warn}", file=sys.stderr)
        if _external_flags_error(args, "md2site fix"):
            return 2
        ext_opts = _external_options(args)
        initial = run_pipeline(cfg, drafts=False, write=False, external=ext_opts)
    except (ConfigError, OSError) as exc:
        print(f"md2site fix: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("md2site fix: interrupted (partial external cache saved)", file=sys.stderr)
        return 130

    proposals = generate_patches(initial.site, initial.diagnostics)
    if not args.write:
        if args.json_output:
            print(
                to_json(
                    initial.diagnostics,
                    pages=len(initial.site.pages),
                    duration_ms=initial.duration_ms,
                    patches=proposals,
                    include_fixable=True,
                    external=initial.external.stats.as_json() if initial.external else None,
                ),
                file=sys.stdout,
            )
        else:
            diff_text = format_unified_diffs(cfg, proposals)
            if diff_text:
                sys.stdout.write(diff_text)
                print(
                    f"Dry run: {len(proposals)} patch(es) proposed "
                    f"across {len({p.file for p in proposals})} file(s); pass --write to apply.",
                    file=sys.stderr,
                )
            else:
                print("No high-confidence fixes proposed.", file=sys.stderr)
        return 0

    try:
        report = apply_patches(cfg, proposals, force=args.force)
    except OSError as exc:
        print(f"md2site fix: {exc}", file=sys.stderr)
        return 2
    if report.dirty_files:
        dirty_list = ", ".join(report.dirty_files)
        print(
            f"md2site fix: refusing --write with uncommitted git changes in: {dirty_list} "
            "(pass --force to override)",
            file=sys.stderr,
        )
        return 2

    if not args.json_output:
        if report.applied_files:
            rels = [
                p.resolve().relative_to(cfg.docs_dir.resolve()).as_posix()
                for p in report.applied_files
            ]
            print(
                f"Applied {len(report.proposals)} patch(es) to {len(report.applied_files)} "
                f"file(s): {', '.join(rels)}",
                file=sys.stderr,
            )
        else:
            print("No changes applied.", file=sys.stderr)

    recheck = run_pipeline(cfg, drafts=False, write=False, external=ext_opts)
    rem_diags = recheck.diagnostics
    if args.json_output:
        rem_patches = generate_patches(recheck.site, rem_diags)
        print(
            to_json(
                rem_diags,
                pages=len(recheck.site.pages),
                duration_ms=recheck.duration_ms,
                patches=rem_patches,
                include_fixable=True,
                external=recheck.external.stats.as_json() if recheck.external else None,
            ),
            file=sys.stdout,
        )
    else:
        _print_grouped_diagnostics(rem_diags, max_per_code=cfg.max_diagnostics_shown)
        err_cnt = sum(1 for d in rem_diags if d.level == "error")
        warn_cnt = sum(1 for d in rem_diags if d.level == "warning")
        print(
            f"Re-checked {len(recheck.site.pages)} pages in {recheck.duration_ms} ms "
            f"[{err_cnt} errors, {warn_cnt} warnings]",
            file=sys.stderr,
        )

    return 1 if any(d.level in ("error", "warning") for d in rem_diags) else 0


def _handle_graph(args: argparse.Namespace) -> int:
    from md2site.graph import format_graph_report, graph_to_dot, graph_to_json

    if args.top is not None and args.top < 0:
        print("md2site graph: --top must be >= 0", file=sys.stderr)
        return 2
    try:
        cfg = _load_cli_config(args.path, config_file=args.config)
        if not args.json_output and not args.dot:
            for warn in cfg.warnings:
                print(f"warning: {warn}", file=sys.stderr)
        result = run_pipeline(cfg, drafts=False, write=False)
    except (ConfigError, OSError) as exc:
        print(f"md2site graph: {exc}", file=sys.stderr)
        return 2

    top_n = 10 if args.top is None else args.top
    if args.json_output:
        print(graph_to_json(result.site, top_n=top_n), file=sys.stdout)
    elif args.dot:
        sys.stdout.write(graph_to_dot(result.site))
    else:
        print(
            format_graph_report(
                result.site,
                show_orphans=args.orphans,
                show_dead_ends=args.dead_ends,
                top_n=args.top,
            ),
            file=sys.stdout,
        )
    return 0


def _handle_doctor(args: argparse.Namespace) -> int:
    import json

    from md2site.doctor import format_doctor_report, run_doctor

    try:
        cfg = _load_cli_config(args.path, config_file=args.config)
        report = run_doctor(cfg)
    except (ConfigError, OSError) as exc:
        print(f"md2site doctor: {exc}", file=sys.stderr)
        return 2

    if args.json_output:
        print(json.dumps(report.to_dict(), indent=2), file=sys.stdout)
    else:
        sys.stdout.write(format_doctor_report(report))
    return 0


def _handle_clean(args: argparse.Namespace) -> int:
    try:
        cfg = _load_cli_config(
            args.path,
            config_file=args.config,
            out_dir=args.out,
        )
        removed_files, removed_cache = clean_output_dir(cfg.output_dir, cfg)
    except (ConfigError, OSError) as exc:
        print(f"md2site clean: {exc}", file=sys.stderr)
        return 2

    if not args.quiet:
        cache_note = " and warm cache" if removed_cache else ""
        print(
            f"Cleaned {removed_files} file(s){cache_note} in {cfg.output_dir}",
            file=sys.stderr,
        )
    return 0


def _handle_tokens(args: argparse.Namespace) -> int:
    from md2site.tokens import (
        collect_tokens,
        export_tokens_css,
        export_tokens_dtcg_json,
        export_tokens_markdown,
    )

    try:
        cfg = _load_cli_config(args.path, config_file=args.config)
    except (ConfigError, OSError) as exc:
        print(f"md2site tokens: {exc}", file=sys.stderr)
        return 2

    bundle = collect_tokens(cfg)
    fmt = args.token_format
    if fmt == "css":
        output = export_tokens_css(bundle)
    elif fmt == "md":
        output = export_tokens_markdown(bundle)
    else:
        output = export_tokens_dtcg_json(bundle)

    if args.out is not None:
        out_path = Path(args.out)
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(output, encoding="utf-8")
        except OSError as exc:
            print(f"md2site tokens: failed to write {out_path}: {exc}", file=sys.stderr)
            return 2
        return 0

    print(output, end="", file=sys.stdout)
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "init":
        return _handle_init(args)
    if args.command == "build":
        return _handle_build(args)
    if args.command == "check":
        return _handle_check(args)
    if args.command == "watch":
        return _handle_watch(args)
    if args.command == "hook":
        from md2site.hook import run_hook

        rc, err_msg = run_hook()
        if err_msg:
            print(err_msg, file=sys.stderr)
        return rc
    if args.command == "explain":
        return _handle_explain(args)
    if args.command == "components":
        return _handle_components(args)
    if args.command == "new":
        return _handle_new(args)
    if args.command == "config-schema":
        import json

        from md2site.config_schema import build_config_json_schema

        sys.stdout.write(
            json.dumps(build_config_json_schema(), indent=2, sort_keys=True, ensure_ascii=False)
            + "\n"
        )
        return 0
    if args.command == "tokens":
        return _handle_tokens(args)
    if args.command == "fix":
        return _handle_fix(args)
    if args.command == "graph":
        return _handle_graph(args)
    if args.command == "doctor":
        return _handle_doctor(args)
    if args.command == "clean":
        return _handle_clean(args)

    print(f"md2site {args.command}: not implemented yet", file=sys.stderr)
    return 2
