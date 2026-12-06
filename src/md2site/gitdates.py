"""Single-pass Git last-modified date collector for md2site."""

from __future__ import annotations

import contextlib
import subprocess
from collections.abc import Sequence
from pathlib import Path, PurePosixPath

from md2site.config import Config
from md2site.model import Page

_COMMIT_MARKER = "__MD2S_COMMIT__"


def collect_git_dates(config: Config, pages: Sequence[Page]) -> dict[PurePosixPath, str]:
    """Return latest ISO-8601 committer timestamps keyed by ``Page.rel``.

    Runs at most one streaming ``git log`` pass over ``config.docs_dir`` and
    terminates early once every page has been matched. Returns ``{}`` immediately
    without spawning a subprocess when ``config.git_dates`` is False, and falls
    back silently when ``git`` is unavailable or ``docs_dir`` is outside a
    Git repository.
    """
    if not config.git_dates or not pages:
        return {}

    docs_dir: Path = config.docs_dir.resolve()
    if not docs_dir.is_dir():
        return {}

    pending: dict[str, PurePosixPath] = {page.rel.as_posix(): page.rel for page in pages}
    dates: dict[PurePosixPath, str] = {}

    cmd = [
        "git",
        "-c",
        "core.quotepath=false",
        "-C",
        str(docs_dir),
        "log",
        f"--format={_COMMIT_MARKER}%cI",
        "--name-only",
        "--relative",
        "--",
        ".",
    ]
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError:
        return {}

    current_date: str | None = None
    terminated_early = False
    try:
        stdout = proc.stdout
        if stdout is None:
            return {}
        for raw_line in stdout:
            line = raw_line.rstrip("\r\n")
            if line.startswith(_COMMIT_MARKER):
                candidate = line[len(_COMMIT_MARKER) :].strip()
                current_date = candidate or None
                continue
            if not line or current_date is None:
                continue
            norm = line.replace("\\", "/")
            if norm in pending:
                rel = pending.pop(norm)
                dates[rel] = current_date
                if not pending:
                    terminated_early = True
                    proc.terminate()
                    break
    except OSError:
        return dates
    finally:
        if proc.stdout is not None:
            with contextlib.suppress(OSError):
                proc.stdout.close()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()

    if not terminated_early and proc.returncode not in (0, None) and not dates:
        return {}
    return dates


def apply_git_dates(config: Config, pages: Sequence[Page]) -> dict[PurePosixPath, str]:
    """Populate ``page.meta['_git_updated']`` from Git history when ``config.git_dates`` is on."""
    dates = collect_git_dates(config, pages)
    if not dates:
        return {}
    for page in pages:
        iso = dates.get(page.rel)
        if iso:
            page.meta["_git_updated"] = iso
    return dates


__all__ = ["apply_git_dates", "collect_git_dates"]
