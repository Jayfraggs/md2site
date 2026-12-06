"""Baseline regression guard comparing current stress results against tests/stress/baseline.json."""

from __future__ import annotations

from typing import Any

import pytest

from tests.stress.harness import BASELINE_PATH, load_baseline

pytestmark = [pytest.mark.stress]


def test_no_regression_against_baseline(
    request: pytest.FixtureRequest,
    stress_results: dict[str, dict[str, Any]],
    stress_time_factor: float,
) -> None:
    """Fail if any non-xfail case regresses >25% in time or >30% in RSS vs baseline."""
    if request.config.getoption("--update-baseline"):
        pytest.skip("Updating baseline.json in this run")
    baseline = load_baseline(BASELINE_PATH)
    if not baseline:
        pytest.skip("No baseline.json present yet")
    if len(stress_results) < 5:
        pytest.skip("Not enough session measurements collected (run full stress suite)")

    regressions: list[str] = []
    for key, cur in sorted(stress_results.items()):
        if cur["status"] != "PASS" or key not in baseline:
            continue
        base = baseline[key]
        if base.get("status") != "PASS":
            continue

        cur_t = float(cur["secs"])
        base_t = float(base["secs"]) * stress_time_factor
        if cur_t - base_t > 0.6 and base_t > 0 and (cur_t - base_t) / base_t > 0.25:
            regressions.append(
                f"{key}: time {cur_t:.2f}s vs baseline {base_t:.2f}s "
                f"(+{(cur_t - base_t) / base_t * 100:.0f}%)"
            )

        cur_r = float(cur["peak_rss_mb"])
        base_r = float(base["peak_rss_mb"])
        if cur_r - base_r > 20.0 and base_r > 0 and (cur_r - base_r) / base_r > 0.30:
            regressions.append(
                f"{key}: RSS {cur_r:.1f} MB vs baseline {base_r:.1f} MB "
                f"(+{(cur_r - base_r) / base_r * 100:.0f}%)"
            )

    assert not regressions, "Performance regressions vs baseline:\n  " + "\n  ".join(regressions)
