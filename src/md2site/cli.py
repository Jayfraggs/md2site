"""Command-line interface for md2site."""

from __future__ import annotations

import argparse
import sys

from md2site import __version__


def build_parser() -> argparse.ArgumentParser:
    """Construct the top-level CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="md2site",
        description="Compile a folder of Markdown into a static, offline-capable HTML docs site.",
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

    # md2site check [PATH] [--config FILE] [--strict] [--json]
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
        help="Exit non-zero if any diagnostics are present.",
    )
    check_parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON summary and diagnostics to stdout.",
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

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    print(f"md2site {args.command}: not implemented yet", file=sys.stderr)
    return 2
