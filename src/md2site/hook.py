"""Agent post-edit hook handler for ``md2site hook``."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from md2site.build import run_pipeline
from md2site.config import Config, ConfigError, load_config
from md2site.diagnostics import format_diagnostics

_MD_EXTENSIONS = frozenset({".md", ".mdx", ".markdown"})
_DEFAULT_DOC_DIR_NAMES = frozenset({"docs", "doc", "documentation"})


def _extract_file_path(payload: object) -> str | None:
    if not isinstance(payload, dict):
        return None
    tool_input = payload.get("tool_input")
    if isinstance(tool_input, dict):
        fp = tool_input.get("file_path")
        if isinstance(fp, str) and fp.strip():
            return fp.strip()
    for key in ("file_path", "path"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _discover_config_for_file(file_path: Path) -> Config | None:
    """Find an explicit or implied md2site config covering ``file_path``."""
    resolved = file_path.resolve()
    parent = resolved.parent
    ancestors = [parent, *parent.parents]

    # Stop upward search at git root if inside a git repository.
    bounded: list[Path] = []
    for anc in ancestors:
        bounded.append(anc)
        if (anc / ".git").exists():
            break

    # 1. Explicit md2site.config.json in an ancestor directory
    for anc in bounded:
        cfg_file = anc / "md2site.config.json"
        if cfg_file.is_file():
            cfg = load_config(anc, config_file=cfg_file)
            docs_res = cfg.docs_dir.resolve()
            out_res = cfg.output_dir.resolve()
            if _is_within(resolved, docs_res) and not _is_within(resolved, out_res):
                return cfg
            return None

    # 2. Zero-config implied docs/ directory inside repo/ancestors
    for anc in bounded:
        if anc.name.lower() in _DEFAULT_DOC_DIR_NAMES:
            cfg = load_config(anc)
            out_res = cfg.output_dir.resolve()
            if _is_within(resolved, anc.resolve()) and not _is_within(resolved, out_res):
                return cfg
            return None

    return None


def run_hook(
    stdin_text: str | None = None,
    *,
    cwd: Path | None = None,
) -> tuple[int, str]:
    """Process an agent post-edit JSON hook payload.

    Returns ``(exit_code, stderr_message)``. Exits ``0`` silently for non-Markdown
    files, malformed payloads, or files outside an md2site project. Runs check
    and quiet build for matching Markdown files, returning ``2`` with compact
    diagnostics on stderr when diagnostics are present.
    """
    raw = sys.stdin.read() if stdin_text is None else stdin_text
    if not raw.strip():
        return 0, ""

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return 0, ""

    raw_path = _extract_file_path(payload)
    if raw_path is None:
        return 0, ""

    candidate = Path(raw_path)
    if candidate.suffix.lower() not in _MD_EXTENSIONS:
        return 0, ""

    base_cwd = cwd
    if base_cwd is None and isinstance(payload, dict):
        payload_cwd = payload.get("cwd")
        if isinstance(payload_cwd, str) and payload_cwd.strip():
            cwd_path = Path(payload_cwd)
            if cwd_path.is_dir():
                base_cwd = cwd_path
    if base_cwd is None:
        base_cwd = Path.cwd()

    resolved_file = (candidate if candidate.is_absolute() else base_cwd / candidate).resolve()
    if not resolved_file.is_file():
        return 0, ""

    try:
        cfg = _discover_config_for_file(resolved_file)
        if cfg is None:
            return 0, ""
        result = run_pipeline(cfg, drafts=False, write=True)
    except (ConfigError, OSError):
        return 0, ""

    diags = [d for d in result.diagnostics if d.level != "info"]
    if diags:
        from md2site.patches import generate_patches

        lines = [format_diagnostics(diags)]
        patches = generate_patches(result.site, diags, max_patches=10)
        if patches:
            hints = ", ".join(
                f"{p.file}:{p.line} ({p.old_dest} -> {p.new_dest})" for p in patches[:3]
            )
            lines.append(f"Suggested patch hints: {hints} (run `md2site fix --write` to apply)")
        codes = sorted({d.code for d in diags})
        explain_targets = " ".join(codes[:3])
        lines.append(
            f"Run `md2site explain {codes[0]}` for details "
            f"(codes: {explain_targets}; use `md2site check --suggest-patch` for full diff; "
            f"silence with `<!-- md2site-ignore {codes[0]} -->` if intentional)."
        )
        return 2, "\n".join(lines)
    return 0, ""
