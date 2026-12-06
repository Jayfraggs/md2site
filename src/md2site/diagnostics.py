"""Structured diagnostics collection and JSON/terminal formatting."""

from __future__ import annotations

import difflib
import json
from collections.abc import Sequence

from md2site.model import Diagnostic

MD2S001 = "MD2S001"  # broken Markdown link (target .md not found)
MD2S002 = "MD2S002"  # broken file/asset link
MD2S003 = "MD2S003"  # ambiguous wikilink (resolved to nearest)
MD2S004 = "MD2S004"  # unresolved wikilink
MD2S005 = "MD2S005"  # broken anchor
MD2S006 = "MD2S006"  # case mismatch (works here, breaks on case-sensitive FS)
MD2S007 = "MD2S007"  # target escapes repo_root
MD2S008 = "MD2S008"  # output path / slug collision
MD2S009 = "MD2S009"  # bad front matter
MD2S010 = "MD2S010"  # remote/auto mode without remote_repo_url
MD2S011 = "MD2S011"  # cross-filesystem relative repo_file fallback
MD2S012 = "MD2S012"  # ambiguous clean link (both P.md and P/index.md exist)
MD2S013 = "MD2S013"  # duplicate explicit heading id ({#id} used twice on one page)
MD2S014 = "MD2S014"  # math expression exceeds math.max_length (left as literal text)
MD2S015 = "MD2S015"  # unterminated container/admonition/tab block (auto-closed at EOF)

CODE_DESCRIPTIONS: dict[str, str] = {
    MD2S001: "broken Markdown link (target .md not found)",
    MD2S002: "broken file/asset link",
    MD2S003: "ambiguous wikilink (resolved to nearest)",
    MD2S004: "unresolved wikilink",
    MD2S005: "broken anchor",
    MD2S006: "case mismatch (works here, breaks on case-sensitive FS)",
    MD2S007: "target escapes repo_root",
    MD2S008: "output path / slug collision",
    MD2S009: "bad front matter",
    MD2S010: "remote/auto mode without remote_repo_url",
    MD2S011: "relative source_link_mode fell back across filesystems",
    MD2S012: "ambiguous clean link (both file and directory index exist)",
    MD2S013: "duplicate explicit heading id ({#id} used twice on one page)",
    MD2S014: "math expression exceeds math.max_length (left as literal text)",
    MD2S015: "unterminated container/admonition/tab block (auto-closed at end of document)",
}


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
    line = f"{loc}  {diag.code}  {diag.message}"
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
) -> str:
    """Serialize summary and diagnostics to the PRD §6.4 JSON document."""
    ordered = sorted(diagnostics, key=sort_key)
    errors = sum(1 for d in ordered if d.level == "error")
    warnings = sum(1 for d in ordered if d.level == "warning")
    summary = {
        "pages": pages,
        "errors": errors,
        "warnings": warnings,
        "duration_ms": duration_ms,
    }
    if not ordered:
        return json.dumps({"version": 1, "summary": summary, "diagnostics": []}, indent=2)
    head = json.dumps({"version": 1, "summary": summary}, indent=2)[:-2]
    dumps = json.dumps
    items_json = ",\n    ".join(
        dumps(
            {
                "level": d.level,
                "code": d.code,
                "file": d.file,
                "line": d.line,
                "message": d.message,
                "target": d.target,
                "suggestion": d.suggestion,
            }
        )
        for d in ordered
    )
    return f'{head},\n  "diagnostics": [\n    {items_json}\n  ]\n}}'
