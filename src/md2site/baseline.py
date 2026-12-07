"""Line-number-independent diagnostic baselines for incremental adoption."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from md2site.config import Config
from md2site.diagnostics import sort_key
from md2site.diagnostics_catalog import MD2S022
from md2site.model import Diagnostic

DEFAULT_BASELINE_FILENAME = "md2site-baseline.json"


class BaselineError(ValueError):
    """Raised when reading or writing a baseline file fails or violates repo bounds."""


@dataclass(frozen=True, slots=True)
class BaselineEntry:
    """One counted baseline entry keyed without line numbers."""

    code: str
    file: str
    key: str
    count: int


@dataclass(frozen=True, slots=True)
class BaselineApplyResult:
    """Result of applying a baseline to a sorted diagnostic sequence."""

    diagnostics: tuple[Diagnostic, ...]
    new_count: int
    baselined_count: int
    stale_count: int


def baseline_diagnostic_key(diag: Diagnostic) -> str:
    """Return a deterministic, line-number-independent key for a diagnostic."""
    if diag.target:
        return f"target:{diag.target}"
    digest = hashlib.sha256(diag.message.encode("utf-8")).hexdigest()[:16]
    return f"msg:{digest}"


def _entry_tuple(diag: Diagnostic) -> tuple[str, str, str]:
    return (diag.code, diag.file, baseline_diagnostic_key(diag))


def _is_baselinable(diag: Diagnostic) -> bool:
    return diag.level in ("error", "warning") and not diag.suppressed and diag.code != MD2S022


def resolve_baseline_path(
    config: Config,
    explicit_path: str | None = None,
    *,
    require_within_repo: bool = False,
) -> Path | None:
    """Resolve explicit CLI or configured baseline path cleanly."""
    raw = config.baseline if explicit_path is None else explicit_path
    stripped = raw.strip()
    if explicit_path == "":
        stripped = config.baseline.strip() or DEFAULT_BASELINE_FILENAME
    elif not stripped:
        return None

    cand = Path(stripped)
    if cand.is_absolute():
        resolved = cand.resolve()
    else:
        base_dir = config.config_path.parent if config.config_path is not None else config.repo_root
        resolved = (base_dir / cand).resolve()

    if require_within_repo:
        repo_res = config.repo_root.resolve()
        if not resolved.is_relative_to(repo_res):
            raise BaselineError(
                f"Refusing to access baseline outside repository root ({repo_res}): {resolved}"
            )
    return resolved


def build_baseline_entries(diagnostics: Sequence[Diagnostic]) -> tuple[BaselineEntry, ...]:
    """Aggregate actionable diagnostics into sorted count-based baseline entries."""
    counts: Counter[tuple[str, str, str]] = Counter(
        _entry_tuple(d) for d in diagnostics if _is_baselinable(d)
    )
    return tuple(
        BaselineEntry(code=code, file=file_rel, key=key, count=cnt)
        for (code, file_rel, key), cnt in sorted(counts.items())
    )


def serialize_baseline(entries: Sequence[BaselineEntry]) -> str:
    """Render deterministic JSON bytes for ``md2site-baseline.json``."""
    ordered = sorted(entries, key=lambda e: (e.code, e.file, e.key))
    payload = {
        "version": 1,
        "entries": [
            {
                "code": e.code,
                "file": e.file,
                "key": e.key,
                "count": e.count,
            }
            for e in ordered
        ],
    }
    return json.dumps(payload, indent=2) + "\n"


def write_baseline_file(
    config: Config,
    diagnostics: Sequence[Diagnostic],
    explicit_path: str | None = None,
) -> tuple[Path, tuple[BaselineEntry, ...]]:
    """Write ``md2site-baseline.json`` deterministically, refusing paths outside ``repo_root``."""
    resolved = resolve_baseline_path(
        config,
        explicit_path if explicit_path is not None else "",
        require_within_repo=True,
    )
    if resolved is None:
        raise BaselineError("Baseline path could not be resolved.")
    entries = build_baseline_entries(diagnostics)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_text(serialize_baseline(entries), encoding="utf-8")
    return resolved, entries


def load_baseline_file(path: Path) -> tuple[BaselineEntry, ...]:
    """Parse and validate a baseline JSON file."""
    if not path.is_file():
        raise BaselineError(f"Baseline file not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        raise BaselineError(f"Failed to read baseline {path}: {exc}") from exc

    if not isinstance(raw, dict) or raw.get("version") != 1:
        raise BaselineError(f"Invalid baseline {path}: expected object with version=1")
    raw_entries = raw.get("entries")
    if not isinstance(raw_entries, list):
        raise BaselineError(f"Invalid baseline {path}: 'entries' must be a list")

    merged: Counter[tuple[str, str, str]] = Counter()
    for idx, item in enumerate(raw_entries):
        if not isinstance(item, dict):
            raise BaselineError(f"Invalid baseline {path}: entry[{idx}] must be an object")
        code = item.get("code")
        file_rel = item.get("file")
        key = item.get("key")
        count = item.get("count")
        if (
            not isinstance(code, str)
            or not code
            or not isinstance(file_rel, str)
            or not isinstance(key, str)
            or isinstance(count, bool)
            or not isinstance(count, int)
            or count < 1
        ):
            raise BaselineError(f"Invalid baseline {path}: malformed entry[{idx}]")
        merged[(code, file_rel, key)] += count

    return tuple(
        BaselineEntry(code=c, file=f, key=k, count=cnt) for (c, f, k), cnt in sorted(merged.items())
    )


def apply_baseline(
    diagnostics: Sequence[Diagnostic],
    entries: Sequence[BaselineEntry],
    baseline_label: str,
) -> BaselineApplyResult:
    """Demote baselined diagnostics (up to entry count) to ``info`` with ``baselined=True``."""
    ordered = sorted(diagnostics, key=sort_key)
    allowed: dict[tuple[str, str, str], int] = {(e.code, e.file, e.key): e.count for e in entries}
    remaining = dict(allowed)

    out: list[Diagnostic] = []
    baselined_count = 0
    new_count = 0

    for diag in ordered:
        if not _is_baselinable(diag):
            out.append(diag)
            continue
        k = _entry_tuple(diag)
        rem = remaining.get(k, 0)
        if rem > 0:
            remaining[k] = rem - 1
            out.append(replace(diag, level="info", baselined=True))
            baselined_count += 1
        else:
            out.append(diag)
            new_count += 1

    stale_count = 0
    for (code, file_rel, key), rem in sorted(remaining.items()):
        if rem <= 0:
            continue
        orig = allowed[(code, file_rel, key)]
        stale_count += 1
        if rem == orig:
            msg = f"Stale baseline entry in {baseline_label} for {code} ({key}): matches nothing"
        else:
            matched = orig - rem
            msg = (
                f"Partially stale baseline entry in {baseline_label} for {code} ({key}): "
                f"baseline={orig}, matched={matched}"
            )
        out.append(
            Diagnostic(
                level="info",
                code=MD2S022,
                file=file_rel,
                line=None,
                message=msg,
                target=key,
            )
        )

    out.sort(key=sort_key)
    return BaselineApplyResult(
        diagnostics=tuple(out),
        new_count=new_count,
        baselined_count=baselined_count,
        stale_count=stale_count,
    )
