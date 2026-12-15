"""Implementation of the ``md2site init`` command."""

from __future__ import annotations

import importlib.resources
import json
from dataclasses import dataclass
from pathlib import Path

from md2site.config import default_config_dict

_CUSTOM_CSS_STUB = """\
/* Custom styles for md2site (loaded after built-in styles).
 * Example: override the light/dark accent color:
 *
 * :root {
 *   --accent: #0ea5e9;
 * }
 * [data-theme="dark"] {
 *   --accent: #38bdf8;
 * }
 */
"""


class InitError(RuntimeError):
    """Raised when ``md2site init`` cannot proceed safely."""


@dataclass(frozen=True)
class InitResult:
    """Summary of files created and notices from ``md2site init``."""

    target_dir: Path
    config_path: Path
    custom_css_path: Path
    output_dir: Path
    gitignore_path: Path | None
    gitignore_entry: str | None
    gitignore_updated: bool
    notices: tuple[str, ...]
    skill_path: Path | None = None
    skill_written: bool = False


def _find_git_root(start: Path) -> Path | None:
    resolved = start.resolve()
    for candidate in (resolved, *resolved.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def _read_packaged_skill(filename: str = "SKILL.md") -> bytes:
    skill_ref = importlib.resources.files("md2site").joinpath("skill", filename)
    return skill_ref.read_bytes()


def run_init(
    path: Path | str = ".",
    *,
    force: bool = False,
    with_skill: bool = False,
) -> InitResult:
    """Initialize md2site config, custom.css stub, output dir, .gitignore, and optional skill."""
    target = Path(path)
    if target.exists() and not target.is_dir():
        raise InitError(f"Target path is not a directory: {target}")
    target.mkdir(parents=True, exist_ok=True)
    target_dir = target.resolve()

    config_path = target_dir / "md2site.config.json"
    custom_css_path = target_dir / "custom.css"
    output_dir = target_dir / "_site"

    if not force:
        existing = [p for p in (config_path, custom_css_path) if p.exists()]
        if existing:
            names = ", ".join(p.name for p in existing)
            raise InitError(f"Refusing to overwrite existing file(s) ({names}); pass --force")

    git_root = _find_git_root(target_dir)
    notices: list[str] = []

    skill_path: Path | None = None
    skill_written = False
    skill_files: list[tuple[Path, bytes, str]] = []
    if with_skill:
        skill_base = git_root if git_root is not None else target_dir
        skill_dir = skill_base / ".claude" / "skills" / "md2site"
        skill_path = skill_dir / "SKILL.md"
        for fname in ("SKILL.md", "RECIPES.md"):
            fbytes = _read_packaged_skill(fname)
            fpath = skill_dir / fname
            if fpath.exists() and not force:
                try:
                    if fpath.read_bytes() != fbytes:
                        raise InitError(
                            f"Refusing to overwrite modified skill file ({fpath}); pass --force"
                        )
                except OSError as exc:
                    raise InitError(f"Unable to read existing skill file {fpath}: {exc}") from exc
            skill_files.append((fpath, fbytes, fname))

    cfg_dict = default_config_dict()
    cfg_dict["copy_markdown"] = True
    config_payload = json.dumps(cfg_dict, indent=2) + "\n"
    config_path.write_text(config_payload, encoding="utf-8")
    custom_css_path.write_text(_CUSTOM_CSS_STUB, encoding="utf-8")
    output_dir.mkdir(parents=True, exist_ok=True)

    if with_skill and skill_files:
        for fpath, fbytes, fname in skill_files:
            if fpath.exists() and not force:
                notices.append(f"{fname} already up to date at {fpath}")
            else:
                fpath.parent.mkdir(parents=True, exist_ok=True)
                if not fpath.exists() or fpath.read_bytes() != fbytes:
                    fpath.write_bytes(fbytes)
                    if fname == "SKILL.md":
                        skill_written = True
                else:
                    notices.append(f"{fname} already up to date at {fpath}")
        if git_root is None:
            notices.append("Outside a git repository; installed SKILL.md under target directory.")

    gitignore_path: Path | None = None
    gitignore_entry: str | None = None
    gitignore_updated = False

    if git_root is None:
        notices.append("Outside a git repository; skipped .gitignore update.")
    else:
        gitignore_path = git_root / ".gitignore"
        rel_out = output_dir.relative_to(git_root).as_posix().rstrip("/")
        gitignore_entry = f"{rel_out}/"
        existing_lines: list[str] = []
        raw_gi = ""
        if gitignore_path.is_file():
            raw_gi = gitignore_path.read_text(encoding="utf-8")
            existing_lines = [line.strip() for line in raw_gi.splitlines()]

        if gitignore_entry in existing_lines or rel_out in existing_lines:
            notices.append(f"{gitignore_entry} already present in {gitignore_path}")
        else:
            prefix = "" if (not raw_gi or raw_gi.endswith("\n")) else "\n"
            gitignore_path.write_text(f"{raw_gi}{prefix}{gitignore_entry}\n", encoding="utf-8")
            gitignore_updated = True

    return InitResult(
        target_dir=target_dir,
        config_path=config_path,
        custom_css_path=custom_css_path,
        output_dir=output_dir,
        gitignore_path=gitignore_path,
        gitignore_entry=gitignore_entry,
        gitignore_updated=gitignore_updated,
        notices=tuple(notices),
        skill_path=skill_path,
        skill_written=skill_written,
    )
