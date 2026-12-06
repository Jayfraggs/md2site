"""Implement ``md2site explain CODE`` and ``md2site explain --list``."""

from __future__ import annotations

import json

from md2site.diagnostics_catalog import ALL_CODES, CATALOG, CATALOG_BY_CODE, DiagnosticSpec


def _spec_to_dict(spec: DiagnosticSpec) -> dict[str, object]:
    return {
        "code": spec.code,
        "title": spec.title,
        "level": spec.level,
        "summary": spec.summary,
        "cause": spec.cause,
        "example": spec.example,
        "fix": spec.fix,
        "fixable": spec.fixable,
        "since": spec.since,
    }


def list_codes(*, as_json: bool = False) -> str:
    """Format all diagnostic codes for ``md2site explain --list``."""
    if as_json:
        payload = {"version": 1, "codes": [_spec_to_dict(spec) for spec in CATALOG]}
        return json.dumps(payload, indent=2)

    lines = ["Valid diagnostic codes:"]
    for spec in CATALOG:
        fix_tag = " [fixable]" if spec.fixable else ""
        lines.append(f"  {spec.code}  {spec.title} ({spec.level}, since {spec.since}){fix_tag}")
    return "\n".join(lines)


def explain_code(code: str, *, as_json: bool = False) -> tuple[int, str]:
    """Return ``(exit_code, formatted_output)`` for a diagnostic code lookup."""
    normalized = code.strip().upper()
    spec = CATALOG_BY_CODE.get(normalized)
    if spec is None:
        valid = ", ".join(ALL_CODES)
        return 2, f"Unknown diagnostic code '{code}'. Valid codes: {valid}"

    if as_json:
        payload = {"version": 1, **_spec_to_dict(spec)}
        return 0, json.dumps(payload, indent=2)

    lines = [
        f"{spec.code} — {spec.title}",
        f"Level:    {spec.level}",
        f"Fixable:  {'yes' if spec.fixable else 'no'}",
        f"Since:    {spec.since}",
        f"Cause:    {spec.cause}",
        f"Example:  {spec.example}",
        f"Fix:      {spec.fix}",
    ]
    return 0, "\n".join(lines)
