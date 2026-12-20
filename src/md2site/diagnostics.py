"""Structured diagnostics collection and JSON/terminal formatting."""

from __future__ import annotations

import difflib
import json
from collections.abc import Sequence

from md2site.diagnostics_catalog import (
    CODE_DESCRIPTIONS as CODE_DESCRIPTIONS,
)
from md2site.diagnostics_catalog import (
    MD2S001 as MD2S001,
)
from md2site.diagnostics_catalog import (
    MD2S002 as MD2S002,
)
from md2site.diagnostics_catalog import (
    MD2S003 as MD2S003,
)
from md2site.diagnostics_catalog import (
    MD2S004 as MD2S004,
)
from md2site.diagnostics_catalog import (
    MD2S005 as MD2S005,
)
from md2site.diagnostics_catalog import (
    MD2S006 as MD2S006,
)
from md2site.diagnostics_catalog import (
    MD2S007 as MD2S007,
)
from md2site.diagnostics_catalog import (
    MD2S008 as MD2S008,
)
from md2site.diagnostics_catalog import (
    MD2S009 as MD2S009,
)
from md2site.diagnostics_catalog import (
    MD2S010 as MD2S010,
)
from md2site.diagnostics_catalog import (
    MD2S011 as MD2S011,
)
from md2site.diagnostics_catalog import (
    MD2S012 as MD2S012,
)
from md2site.diagnostics_catalog import (
    MD2S013 as MD2S013,
)
from md2site.diagnostics_catalog import (
    MD2S014 as MD2S014,
)
from md2site.diagnostics_catalog import (
    MD2S015 as MD2S015,
)
from md2site.diagnostics_catalog import (
    MD2S016 as MD2S016,
)
from md2site.diagnostics_catalog import (
    MD2S017 as MD2S017,
)
from md2site.diagnostics_catalog import (
    MD2S018 as MD2S018,
)
from md2site.diagnostics_catalog import (
    MD2S019 as MD2S019,
)
from md2site.diagnostics_catalog import (
    MD2S020 as MD2S020,
)
from md2site.diagnostics_catalog import (
    MD2S021 as MD2S021,
)
from md2site.diagnostics_catalog import (
    MD2S022 as MD2S022,
)
from md2site.diagnostics_catalog import (
    MD2S023 as MD2S023,
)
from md2site.diagnostics_catalog import (
    MD2S024 as MD2S024,
)
from md2site.diagnostics_catalog import (
    MD2S025 as MD2S025,
)
from md2site.diagnostics_catalog import (
    MD2S026 as MD2S026,
)
from md2site.diagnostics_catalog import (
    MD2S027 as MD2S027,
)
from md2site.diagnostics_catalog import (
    MD2S028 as MD2S028,
)
from md2site.diagnostics_catalog import (
    MD2S029 as MD2S029,
)
from md2site.diagnostics_catalog import (
    MD2S030 as MD2S030,
)
from md2site.diagnostics_catalog import (
    MD2S031 as MD2S031,
)
from md2site.model import Diagnostic


def sort_key(diag: Diagnostic) -> tuple[str, int, str, str, str]:
    """Deterministic sort key for diagnostics."""
    return (
        diag.file,
        diag.line if diag.line is not None else 0,
        diag.code,
        diag.message,
        diag.target or "",
    )


class Collector:
    """Mutable collector for diagnostics during a build or check run."""

    def __init__(self, initial: Sequence[Diagnostic] = ()) -> None:
        self._items: list[Diagnostic] = list(initial)

    def append(self, diag: Diagnostic) -> None:
        """Append a single diagnostic."""
        self._items.append(diag)

    def extend(self, diags: Sequence[Diagnostic]) -> None:
        """Append multiple diagnostics."""
        self._items.extend(diags)

    def add(
        self,
        *,
        level: str = "warning",
        code: str,
        file: str,
        line: int | None,
        message: str,
        target: str | None = None,
        suggestion: str | None = None,
    ) -> Diagnostic:
        """Create, append, and return a new diagnostic."""
        diag = Diagnostic(
            level=level,
            code=code,
            file=file,
            line=line,
            message=message,
            target=target,
            suggestion=suggestion,
        )
        self._items.append(diag)
        return diag

    def sorted_items(self) -> list[Diagnostic]:
        """Return all diagnostics in deterministic order."""
        return sorted(self._items, key=sort_key)

    @property
    def error_count(self) -> int:
        return sum(1 for item in self._items if item.level == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for item in self._items if item.level == "warning")

    @property
    def info_count(self) -> int:
        return sum(1 for item in self._items if item.level == "info")

    @property
    def has_errors(self) -> bool:
        return self.error_count > 0

    @property
    def has_diagnostics(self) -> bool:
        return len(self._items) > 0


def suggest_match(
    target: str,
    candidates: Sequence[str],
    *,
    cutoff: float = 0.6,
) -> str | None:
    """Return the closest matching candidate string via difflib, or None."""
    if not target or not candidates:
        return None
    t_len = len(target)
    if cutoff > 0.0:
        min_len = int((cutoff * t_len) / (2.0 - cutoff))
        max_len = int(((2.0 - cutoff) * t_len) / cutoff) + 1
        filtered = [c for c in candidates if min_len <= len(c) <= max_len]
        if not filtered:
            return None
    else:
        filtered = list(candidates)
    matcher = difflib.SequenceMatcher(None, "", target)
    best_score = -1.0
    best_cand: str | None = None
    threshold = cutoff
    for cand in filtered:
        matcher.set_seq1(cand)
        if matcher.real_quick_ratio() >= threshold and matcher.quick_ratio() >= threshold:
            score = matcher.ratio()
            if score >= cutoff and (
                score > best_score
                or (score == best_score and best_cand is not None and cand > best_cand)
                or best_cand is None
            ):
                best_score = score
                best_cand = cand
                threshold = best_score
    return best_cand


def format_diagnostic(diag: Diagnostic) -> str:
    """Format a diagnostic for human-readable terminal output."""
    loc = f"{diag.file}:{diag.line}" if diag.line is not None else diag.file
    prefix = "[info] " if diag.level == "info" else ""
    line = f"{prefix}{loc}  {diag.code}  {diag.message}"
    if diag.suggestion:
        line += f"  → did you mean {diag.suggestion}"
    return line


def format_diagnostics(diagnostics: Sequence[Diagnostic]) -> str:
    """Format a sequence of diagnostics sorted deterministically."""
    ordered = sorted(diagnostics, key=sort_key)
    return "\n".join(format_diagnostic(d) for d in ordered)


def to_json(
    diagnostics: Sequence[Diagnostic],
    *,
    pages: int,
    duration_ms: int,
    patches: Sequence[object] | None = None,
    include_fixable: bool = False,
    external: dict[str, int] | None = None,
) -> str:
    """Serialize summary and diagnostics to the PRD §6.4 JSON document."""
    from md2site.diagnostics_catalog import CATALOG_BY_CODE

    ordered = sorted(diagnostics, key=sort_key)
    errors = sum(1 for d in ordered if d.level == "error")
    warnings = sum(1 for d in ordered if d.level == "warning")
    infos = sum(1 for d in ordered if d.level == "info")
    summary = {
        "pages": pages,
        "errors": errors,
        "warnings": warnings,
        "infos": infos,
        "duration_ms": duration_ms,
    }
    dumps = json.dumps
    patch_block = ""
    if patches is not None:
        patch_items = [
            {
                "file": getattr(p, "file", ""),
                "diff": getattr(p, "diff", ""),
                "code": getattr(p, "code", ""),
                "line": getattr(p, "line", 1),
            }
            for p in patches
        ]
        if patch_items:
            patches_json = ",\n    ".join(dumps(item) for item in patch_items)
            patch_block = f',\n  "patches": [\n    {patches_json}\n  ]'
        else:
            patch_block = ',\n  "patches": []'

    if external is not None:
        ext_json = dumps(
            {
                "checked": external["checked"],
                "cached": external["cached"],
                "duration_ms": external["duration_ms"],
            }
        )
        patch_block += f',\n  "external": {ext_json}'

    if not ordered:
        head = dumps({"version": 1, "summary": summary}, indent=2)[:-2]
        return f'{head},\n  "diagnostics": []{patch_block}\n}}'

    head = dumps({"version": 1, "summary": summary}, indent=2)[:-2]
    items_json_parts: list[str] = []
    for d in ordered:
        entry: dict[str, object] = {
            "level": d.level,
            "code": d.code,
            "file": d.file,
            "line": d.line,
            "message": d.message,
            "target": d.target,
            "suggestion": d.suggestion,
        }
        if include_fixable:
            spec = CATALOG_BY_CODE.get(d.code)
            entry["fixable"] = bool(spec.fixable) if spec is not None else False
        if d.suppressed:
            entry["suppressed"] = True
        if d.baselined:
            entry["baselined"] = True
        items_json_parts.append(dumps(entry))

    items_json = ",\n    ".join(items_json_parts)
    return f'{head},\n  "diagnostics": [\n    {items_json}\n  ]{patch_block}\n}}'
