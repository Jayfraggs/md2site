"""Central registry of deprecated configuration keys, values, and CLI flags."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DeprecationEntry:
    """Single deprecation record used by runtime warnings, docs, and tests."""

    surface: str  # "config" | "config_value" | "cli"
    old: str
    replacement: str
    since: str
    remove_not_before: str
    message: str


DEPRECATIONS: tuple[DeprecationEntry, ...] = (
    DeprecationEntry(
        surface="config",
        old="allow_html",
        replacement="html_policy",
        since="0.4.0",
        remove_not_before="0.8.0",
        message="'allow_html' is deprecated; use 'html_policy' ('allow'|'sanitize'|'escape').",
    ),
)

DEPRECATION_POLICY_TEXT = (
    "Deprecated config keys, values, and CLI flags remain functional for at least "
    "2 minor releases and emit an MD2S031 info diagnostic naming the replacement."
)
