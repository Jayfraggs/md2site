"""Playwright engine management, trace-on-failure, quarantine loading, and network guards."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
AXE_MIN_JS_PATH = _REPO_ROOT / "tests" / "vendor" / "axe.min.js"
QUARANTINE_PATH = _REPO_ROOT / "tests" / "browser" / "quarantine.txt"
TRACE_DIR = _REPO_ROOT / "test-results" / "browser-traces"
ARTIFACT_DIR = _REPO_ROOT / "test-results" / "browser-artifacts"

SUPPORTED_BROWSERS = ("chromium", "firefox", "webkit")


def is_ci() -> bool:
    """Return True when running under GitHub Actions or CI."""
    return bool(os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"))


def parse_browsers_option(raw: str) -> list[str]:
    """Parse ``--browsers`` CLI option into validated ordered engine names."""
    val = (raw or "chromium").strip().lower()
    if val == "all":
        return list(SUPPORTED_BROWSERS)
    engines = [part.strip() for part in val.split(",") if part.strip()]
    unknown = [e for e in engines if e not in SUPPORTED_BROWSERS]
    if unknown:
        raise pytest.UsageError(
            f"Unsupported --browsers value(s): {unknown}. Allowed: {SUPPORTED_BROWSERS} or 'all'."
        )
    # Deduplicate preserving order
    seen: set[str] = set()
    ordered: list[str] = []
    for eng in engines:
        if eng not in seen:
            seen.add(eng)
            ordered.append(eng)
    return ordered or ["chromium"]


def load_quarantine(path: Path = QUARANTINE_PATH) -> dict[str, str]:
    """Load non-empty quarantine rules formatted as ``substr | owner | issue | date``."""
    if not path.exists():
        return {}
    rules: dict[str, str] = {}
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 3 or not parts[0] or not parts[1] or not parts[2]:
            raise ValueError(
                f"Invalid quarantine entry at {path}:{lineno} — "
                "expected 'node_substr | owner | issue | date'"
            )
        rules[parts[0]] = f"Quarantined ({parts[1]}, {parts[2]})"
    return rules


def safe_artifact_name(nodeid: str) -> str:
    """Turn a pytest nodeid into a filesystem-safe stem."""
    return re.sub(r"[^A-Za-z0-9._-]+", "_", nodeid).strip("_")[:140]


@dataclass
class PageDiagnostics:
    """Captured request and console telemetry for a Playwright page."""

    non_file_requests: list[str] = field(default_factory=list)
    console_errors: list[str] = field(default_factory=list)
    console_warnings: list[str] = field(default_factory=list)
    page_errors: list[str] = field(default_factory=list)

    def assert_clean(self) -> None:
        assert not self.non_file_requests, f"Non-file requests detected: {self.non_file_requests}"
        assert not self.page_errors, f"Uncaught page errors: {self.page_errors}"
        assert not self.console_errors, f"Console errors: {self.console_errors}"
        assert not self.console_warnings, f"Console warnings: {self.console_warnings}"


_VENDOR_WARNING_SUBSTRINGS = (
    "/assets/vendor/mermaid.min.js",
    "mathvariant=",
)


def attach_diagnostics(page: Any, *, allow_blocked: tuple[str, ...] = ()) -> PageDiagnostics:
    """Attach request, console, and pageerror listeners to a Playwright Page."""
    diag = PageDiagnostics()

    def _on_request(req: Any) -> None:
        url = str(req.url)
        if url.startswith(("file://", "data:", "blob:")):
            return
        diag.non_file_requests.append(url)

    def _on_console(msg: Any) -> None:
        mtype = msg.type
        text = str(msg.text)
        if any(pat in text for pat in allow_blocked):
            return
        if mtype == "error":
            diag.console_errors.append(text)
        elif mtype == "warning":
            if any(pat in text for pat in _VENDOR_WARNING_SUBSTRINGS):
                return
            diag.console_warnings.append(text)

    page.on("request", _on_request)
    page.on("console", _on_console)
    page.on("pageerror", lambda err: diag.page_errors.append(str(err)))
    return diag


def launch_browser_or_skip(playwright: Any, engine: str) -> Any:
    """Launch headless Playwright engine; skip locally if absent, fail in CI."""
    try:
        launcher = getattr(playwright, engine)
        return launcher.launch(headless=True)
    except Exception as exc:  # pragma: no cover - environment dependency
        msg = (
            f"Playwright {engine} failed to launch ({exc}); "
            f"run `python -m playwright install {engine}`"
        )
        if is_ci():
            pytest.fail(msg)
        pytest.skip(msg)
