"""Scaling benchmarks (250 -> 2000 quick; up to 8000 full) and log-log slope assertions."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from tests.stress.corpus import (
    CorpusCache,
    asset_heavy,
    deep_tree,
    flat_tree,
    mixed_site,
    scale_tree,
)
from tests.stress.harness import (
    Measure,
    check_budget,
    compute_log_log_slope,
    run_build,
)

pytestmark = [pytest.mark.stress, pytest.mark.timeout(120)]

_QUICK_SIZES = (250, 500, 1000)
_FULL_SIZES = (250, 500, 1000, 2000, 4000, 8000)


@pytest.fixture(scope="module")
def scale_cache() -> dict[int, Measure]:
    return {}


def _run_scale(
    n: int,
    corpus_cache: CorpusCache,
    scale_cache: dict[int, Measure],
    time_factor: float = 1.0,
) -> Measure:
    if n not in scale_cache:
        docs = corpus_cache.get_or_build(
            "scale_tree",
            {"n": n, "dirs": 50},
            seed=42,
            builder=lambda d, s: scale_tree(d, n=n, dirs=50, seed=42),
        )
        scale_cache[n] = run_build(docs, timeout=90.0 * time_factor)
    return scale_cache[n]


@pytest.mark.parametrize("n", _FULL_SIZES)
def test_scale_tree_budget(
    n: int,
    stress_profile: str,
    stress_time_factor: float,
    budgets: dict[str, dict[str, Any]],
    corpus_cache: CorpusCache,
    scale_cache: dict[int, Measure],
    stress_recorder: Callable[..., None],
) -> None:
    if stress_profile == "quick" and n not in _QUICK_SIZES:
        pytest.skip(f"scale_{n} requires --stress-profile full")
    m = _run_scale(n, corpus_cache, scale_cache, stress_time_factor)
    check_budget(
        m,
        f"scale_{n}",
        budgets,
        time_factor=stress_time_factor,
        params=f"n={n},dirs=50",
        record_fn=stress_recorder,
    )


def test_scaling_log_log_slopes(
    stress_profile: str,
    stress_time_factor: float,
    budgets: dict[str, dict[str, Any]],
    corpus_cache: CorpusCache,
    scale_cache: dict[int, Measure],
    stress_recorder: Callable[..., None],
) -> None:
    ns = list(_QUICK_SIZES if stress_profile == "quick" else _FULL_SIZES[:5])
    measures = [_run_scale(n, corpus_cache, scale_cache, stress_time_factor) for n in ns]

    for n, m in zip(ns, measures, strict=True):
        assert not m.traceback, f"scale_{n} emitted traceback"
        assert m.rc in (0, 1), f"scale_{n} rc={m.rc}"

    time_slope = compute_log_log_slope(ns, [m.secs for m in measures])
    out_slope = compute_log_log_slope(ns, [float(m.out_bytes) for m in measures])
    rss_slope = compute_log_log_slope(ns, [max(m.peak_rss_mb, 1.0) for m in measures])

    entry = dict(budgets["scale_slope"])
    max_t = float(entry["max_time_slope"])
    max_o = float(entry["max_out_slope"])
    max_r = float(entry["max_rss_slope"])

    breaches: list[str] = []
    if time_slope > max_t:
        breaches.append(f"time_slope={time_slope:.2f} > {max_t:.2f}")
    if out_slope > max_o:
        breaches.append(f"out_slope={out_slope:.2f} > {max_o:.2f}")
    if rss_slope > max_r:
        breaches.append(f"rss_slope={rss_slope:.2f} > {max_r:.2f}")

    # Record synthetic summary measure for report/baseline
    summary = Measure(
        rc=0,
        secs=round(time_slope, 3),
        peak_rss_mb=round(rss_slope, 3),
        out_bytes=int(round(out_slope * 1024 * 1024)),
        out_files=len(ns),
        stderr_tail="",
        traceback=False,
        timed_out=False,
        avg_page_bytes=measures[-1].avg_page_bytes,
    )
    ki = entry.get("known_issue")
    if breaches:
        msg = (
            f"Scaling slopes ({ns[0]}->{ns[-1]}): {', '.join(breaches)} "
            f"[measured time={time_slope:.2f}, out={out_slope:.2f}, rss={rss_slope:.2f}]"
        )
        if ki:
            stress_recorder(
                key="scale_slope",
                measure=summary,
                budget=entry,
                status="XFAIL",
                params=f"ns={ns}",
            )
            pytest.xfail(f"known_issue #{ki}: {msg}")
        stress_recorder(
            key="scale_slope",
            measure=summary,
            budget=entry,
            status="FAIL",
            params=f"ns={ns}",
        )
        pytest.fail(msg)

    if ki:
        stress_recorder(
            key="scale_slope",
            measure=summary,
            budget=entry,
            status="XPASS",
            params=f"ns={ns}",
        )
        pytest.fail(
            f"XPASS strict [scale_slope]: time={time_slope:.2f}, out={out_slope:.2f}, "
            f"rss={rss_slope:.2f}; remove known_issue={ki!r} from budgets.toml"
        )

    stress_recorder(
        key="scale_slope",
        measure=summary,
        budget=entry,
        status="PASS",
        params=f"ns={ns}",
    )


@pytest.mark.parametrize("n", (1000, 2000))
def test_flat_directory_pages(
    n: int,
    stress_profile: str,
    stress_time_factor: float,
    budgets: dict[str, dict[str, Any]],
    corpus_cache: CorpusCache,
    stress_recorder: Callable[..., None],
) -> None:
    if stress_profile == "quick" and n > 1000:
        pytest.skip("flat_2000 requires --stress-profile full")
    docs = corpus_cache.get_or_build(
        "flat_tree",
        {"n": n},
        seed=42,
        builder=lambda d, _r: flat_tree(d, n=n, seed=42),
    )
    m = run_build(docs, timeout=75.0 * stress_time_factor)
    check_budget(
        m,
        f"flat_{n}",
        budgets,
        time_factor=stress_time_factor,
        params=f"n={n},flat",
        record_fn=stress_recorder,
    )


def test_deep_40_chain(
    stress_time_factor: float,
    budgets: dict[str, dict[str, Any]],
    corpus_cache: CorpusCache,
    stress_recorder: Callable[..., None],
) -> None:
    docs = corpus_cache.get_or_build(
        "deep_tree",
        {"depth": 40},
        seed=42,
        builder=lambda d, _r: deep_tree(d, depth=40, seed=42),
    )
    m = run_build(docs, timeout=30.0)
    check_budget(
        m,
        "deep_40",
        budgets,
        time_factor=stress_time_factor,
        params="depth=40",
        record_fn=stress_recorder,
    )


def test_mixed_300_pages(
    stress_time_factor: float,
    budgets: dict[str, dict[str, Any]],
    corpus_cache: CorpusCache,
    stress_recorder: Callable[..., None],
) -> None:
    docs = corpus_cache.get_or_build(
        "mixed_site",
        {"n": 300},
        seed=42,
        builder=lambda d, _r: mixed_site(d, n=300, seed=42),
    )
    m = run_build(docs, timeout=30.0)
    check_budget(
        m,
        "mixed_300",
        budgets,
        time_factor=stress_time_factor,
        params="n=300,mixed",
        record_fn=stress_recorder,
    )


def test_asset_heavy_100(
    stress_time_factor: float,
    budgets: dict[str, dict[str, Any]],
    corpus_cache: CorpusCache,
    stress_recorder: Callable[..., None],
) -> None:
    docs = corpus_cache.get_or_build(
        "asset_heavy",
        {"n": 100, "bytes": 65_536},
        seed=42,
        builder=lambda d, _r: asset_heavy(d, n=100, asset_bytes=65_536, seed=42),
    )
    m = run_build(docs, timeout=30.0)
    check_budget(
        m,
        "asset_heavy_100",
        budgets,
        time_factor=stress_time_factor,
        params="n=100,64KB",
        record_fn=stress_recorder,
    )
