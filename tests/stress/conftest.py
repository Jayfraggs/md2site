"""Shared options, fixtures, and reporting hooks for the stress suite."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from typing import Any

import pytest

from tests.stress.corpus import CorpusCache
from tests.stress.harness import (
    BASELINE_PATH,
    REPORT_PATH,
    Measure,
    load_baseline,
    load_budgets,
    save_baseline,
)


def stress_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("stress", "Stress and scaling benchmark options")
    group.addoption(
        "--stress-profile",
        choices=("quick", "full"),
        default="quick",
        help="Stress suite size profile: quick (<3 min) or full (up to 8,000 pages).",
    )
    group.addoption(
        "--update-baseline",
        action="store_true",
        default=False,
        help="Write measured stress results into tests/stress/baseline.json and print diff.",
    )


@pytest.fixture(scope="session")
def stress_profile(request: pytest.FixtureRequest) -> str:
    return str(request.config.getoption("--stress-profile"))


@pytest.fixture(scope="session")
def stress_time_factor() -> float:
    raw = os.environ.get("STRESS_TIME_FACTOR", "1.0")
    try:
        return max(0.1, float(raw))
    except ValueError:
        return 1.0


@pytest.fixture(scope="session")
def budgets() -> dict[str, dict[str, Any]]:
    return load_budgets()


@pytest.fixture(scope="session")
def corpus_cache(tmp_path_factory: pytest.TempPathFactory) -> CorpusCache:
    return CorpusCache(tmp_path_factory.mktemp("stress_corpora"))


@pytest.fixture(scope="session")
def stress_results(request: pytest.FixtureRequest) -> dict[str, dict[str, Any]]:
    store: dict[str, dict[str, Any]] = {}
    request.config._stress_results = store  # type: ignore[attr-defined]
    return store


@pytest.fixture(scope="session")
def stress_recorder(stress_results: dict[str, dict[str, Any]]) -> Callable[..., None]:
    def _record(
        *,
        key: str,
        measure: Measure,
        budget: dict[str, Any],
        status: str,
        params: str = "",
    ) -> None:
        stress_results[key] = {
            "key": key,
            "secs": measure.secs,
            "peak_rss_mb": measure.peak_rss_mb,
            "out_bytes": measure.out_bytes,
            "out_files": measure.out_files,
            "avg_page_bytes": measure.avg_page_bytes,
            "rc": measure.rc,
            "timed_out": measure.timed_out,
            "traceback": measure.traceback,
            "status": status,
            "budget": budget,
            "params": params,
        }

    return _record


def stress_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    _ = exitstatus
    results: dict[str, dict[str, Any]] | None = getattr(session.config, "_stress_results", None)
    if not results:
        return

    REPORT_PATH.write_text(json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    if session.config.getoption("--update-baseline"):
        prev = load_baseline(BASELINE_PATH)
        new_base: dict[str, dict[str, Any]] = dict(prev)
        for key, item in sorted(results.items()):
            new_base[key] = {
                "secs": item["secs"],
                "peak_rss_mb": item["peak_rss_mb"],
                "out_bytes": item["out_bytes"],
                "out_files": item["out_files"],
                "avg_page_bytes": item["avg_page_bytes"],
                "status": item["status"],
            }
        save_baseline(new_base, BASELINE_PATH)
        session.config._baseline_diff = (prev, new_base)  # type: ignore[attr-defined]


def stress_terminal_summary(
    terminalreporter: pytest.TerminalReporter, exitstatus: int, config: pytest.Config
) -> None:
    _ = exitstatus
    results: dict[str, dict[str, Any]] | None = getattr(config, "_stress_results", None)
    if not results:
        return

    terminalreporter.write_sep("-", "Stress Suite Summary")
    header = f"{'Case':<26} {'Secs':>8} {'RSS MB':>8} {'Out MB':>8} {'Budget':>14} {'Status':>7}"
    terminalreporter.write_line(header)
    terminalreporter.write_line("-" * len(header))
    for key in sorted(results):
        item = results[key]
        out_mb = item["out_bytes"] / (1024 * 1024)
        b_secs = item["budget"].get("max_secs")
        b_str = f"<= {b_secs:.1f}s" if b_secs is not None else "-"
        terminalreporter.write_line(
            f"{key:<26} {item['secs']:>7.2f}s {item['peak_rss_mb']:>7.1f} "
            f"{out_mb:>7.1f} {b_str:>14} {item['status']:>7}"
        )

    diff = getattr(config, "_baseline_diff", None)
    if diff is not None:
        prev, new_base = diff
        terminalreporter.write_sep("-", f"Updated {BASELINE_PATH}")
        for key in sorted(new_base):
            old_t = prev.get(key, {}).get("secs")
            new_t = new_base[key]["secs"]
            if old_t is None:
                terminalreporter.write_line(
                    f"  + {key}: {new_t:.2f}s ({new_base[key]['peak_rss_mb']:.1f} MB)"
                )
            else:
                terminalreporter.write_line(
                    f"  ~ {key}: {old_t:.2f}s -> {new_t:.2f}s "
                    f"({prev[key]['peak_rss_mb']:.1f} -> {new_base[key]['peak_rss_mb']:.1f} MB)"
                )
