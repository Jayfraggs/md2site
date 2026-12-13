"""Warm build cache, --jobs equivalence, and cache crash-recovery stress tests (Prompt 38)."""

from __future__ import annotations

import gc
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

try:
    import resource
except ImportError:  # Windows
    resource = None  # type: ignore[assignment]

from md2site.build import run_pipeline
from md2site.config import Config
from tests.stress.corpus import CorpusCache, mixed_site, scale_tree
from tests.stress.harness import Measure, check_budget, dir_stats, run_build, tree_hash

pytestmark = [pytest.mark.stress, pytest.mark.timeout(180)]


def _current_rss_mb() -> float:
    try:
        import psutil

        return psutil.Process().memory_info().rss / (1024.0 * 1024.0)
    except Exception:
        if resource is None:
            return 0.0
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def _inproc_measure(fn: Callable[[], int], out_dir: Path) -> Measure:
    gc.collect()
    t0 = time.perf_counter()
    rc = fn()
    secs = time.perf_counter() - t0
    rss_mb = _current_rss_mb()
    out_bytes, out_files, avg_page_bytes = dir_stats(out_dir)
    return Measure(
        secs=secs,
        peak_rss_mb=rss_mb,
        out_bytes=out_bytes,
        out_files=out_files,
        avg_page_bytes=avg_page_bytes,
        stderr_bytes=0,
        rc=rc,
        timed_out=False,
        traceback=False,
        stderr_tail="",
    )


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def test_warm_noop_1000_budget_and_cache_size(
    tmp_path: Path,
    stress_time_factor: float,
    budgets: dict[str, dict[str, Any]],
    corpus_cache: CorpusCache,
    stress_recorder: Callable[..., None],
) -> None:
    """1,000-page no-op warm build fits <= 0.25s budget and cache <= 3x output."""
    docs = corpus_cache.get_or_build(
        "scale_tree",
        {"n": 1000, "dirs": 50},
        seed=42,
        builder=lambda d, s: scale_tree(d, n=1000, dirs=50, seed=42),
    )
    out = tmp_path / "site_1k"
    cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path)
    cold = run_pipeline(cfg, write=True, use_cache=True)
    assert all(d.level != "error" for d in cold.diagnostics)

    def _noop() -> int:
        res = run_pipeline(cfg, write=True, use_cache=True)
        assert res.cache_reused_count == len(res.site.pages)
        assert res.cache_parsed_count == 0
        return 1 if any(d.level in ("error", "warning") for d in res.diagnostics) else 0

    m = _inproc_measure(_noop, out)
    check_budget(
        m,
        "warm_noop_1000",
        budgets,
        time_factor=stress_time_factor,
        params="n=1000,dirs=50,noop",
        record_fn=stress_recorder,
    )

    cache_bytes = _dir_size_bytes(out / ".md2site-cache")
    assert cache_bytes > 0
    assert cache_bytes <= 3 * m.out_bytes, (
        f"Cache size {cache_bytes} exceeds 3x output size {m.out_bytes}"
    )


def test_warm_edit_1000_budget_and_equivalence(
    tmp_path: Path,
    stress_time_factor: float,
    budgets: dict[str, dict[str, Any]],
    stress_recorder: Callable[..., None],
) -> None:
    """1,000-page single-body edit warm build fits <= 0.40s budget and matches cold build."""
    docs = tmp_path / "docs_edit_1k"
    docs.mkdir()
    scale_tree(docs, n=1000, dirs=50, seed=42)
    out = tmp_path / "site_edit_1k"
    cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path)
    run_pipeline(cfg, write=True, use_cache=True)

    target = sorted(docs.rglob("*.md"))[50]
    target.write_text(target.read_text(encoding="utf-8") + "\nSingle warm body edit.\n", "utf-8")

    def _edit() -> int:
        res = run_pipeline(cfg, write=True, use_cache=True)
        assert res.cache_parsed_count == 1
        assert res.cache_reused_count >= len(res.site.pages) - 1
        return 1 if any(d.level in ("error", "warning") for d in res.diagnostics) else 0

    m = _inproc_measure(_edit, out)
    check_budget(
        m,
        "warm_edit_1000",
        budgets,
        time_factor=stress_time_factor,
        params="n=1000,dirs=50,1_body_edit",
        record_fn=stress_recorder,
    )

    cold_out = tmp_path / "cold_edit_1k"
    run_pipeline(replace(cfg, output_dir=cold_out), write=True, use_cache=False)
    assert tree_hash(out) == tree_hash(cold_out)


def test_warm_noop_8000_budget(
    tmp_path: Path,
    stress_profile: str,
    stress_time_factor: float,
    budgets: dict[str, dict[str, Any]],
    corpus_cache: CorpusCache,
    stress_recorder: Callable[..., None],
) -> None:
    """8,000-page no-op warm build fits <= 1.50s budget (full profile)."""
    if stress_profile == "quick":
        pytest.skip("warm_noop_8000 requires --stress-profile full")
    docs = corpus_cache.get_or_build(
        "scale_tree",
        {"n": 8000, "dirs": 50},
        seed=42,
        builder=lambda d, s: scale_tree(d, n=8000, dirs=50, seed=42),
    )
    out = tmp_path / "site_8k"
    cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path)
    run_pipeline(cfg, write=True, use_cache=True)

    def _noop8k() -> int:
        res = run_pipeline(cfg, write=True, use_cache=True)
        assert res.cache_reused_count == len(res.site.pages)
        assert res.cache_parsed_count == 0
        return 1 if any(d.level in ("error", "warning") for d in res.diagnostics) else 0

    m = _inproc_measure(_noop8k, out)
    check_budget(
        m,
        "warm_noop_8000",
        budgets,
        time_factor=stress_time_factor,
        params="n=8000,dirs=50,noop",
        record_fn=stress_recorder,
    )


def test_cold_cache_overhead_1000(
    tmp_path: Path,
    stress_time_factor: float,
    budgets: dict[str, dict[str, Any]],
    corpus_cache: CorpusCache,
    stress_recorder: Callable[..., None],
) -> None:
    """Measure cached cold build overhead vs --no-cache on 1,000 pages (calibrated <= 25%)."""
    docs = corpus_cache.get_or_build(
        "scale_tree",
        {"n": 1000, "dirs": 50},
        seed=42,
        builder=lambda d, s: scale_tree(d, n=1000, dirs=50, seed=42),
    )
    out_nc = tmp_path / "out_nc"
    out_c = tmp_path / "out_c"

    m_nc = run_build(docs, out=out_nc, args=("--no-cache",), timeout=60.0 * stress_time_factor)
    m_c = run_build(docs, out=out_c, timeout=60.0 * stress_time_factor)
    assert m_nc.rc in (0, 1)
    assert tree_hash(out_nc) == tree_hash(out_c)

    check_budget(
        m_c,
        "cache_cold_1000",
        budgets,
        time_factor=stress_time_factor,
        params="n=1000,cold_cached",
        record_fn=stress_recorder,
    )

    overhead = (m_c.secs - m_nc.secs) / max(m_nc.secs, 0.001)
    assert overhead <= 0.25 * stress_time_factor, (
        f"Cold cache overhead {overhead:.1%} ({m_nc.secs:.3f}s -> {m_c.secs:.3f}s) exceeded 25%"
    )


def test_jobs_equivalence_2000_mixed_site(
    tmp_path: Path,
    stress_time_factor: float,
    budgets: dict[str, dict[str, Any]],
    corpus_cache: CorpusCache,
    stress_recorder: Callable[..., None],
) -> None:
    """2,000-page mixed_site built with --jobs 1, 2, 4 produces byte-identical tree_hash."""
    docs = corpus_cache.get_or_build(
        "mixed_site",
        {"n": 2000},
        seed=42,
        builder=lambda d, s: mixed_site(d, n=2000, seed=42),
    )
    measures: dict[int, Measure] = {}
    hashes: dict[int, str] = {}
    for jobs in (1, 2, 4):
        out_j = tmp_path / f"out_j{jobs}"
        m = run_build(
            docs,
            out=out_j,
            args=("--no-cache", "--jobs", str(jobs)),
            timeout=90.0 * stress_time_factor,
        )
        assert not m.traceback
        assert m.rc in (0, 1)
        measures[jobs] = m
        hashes[jobs] = tree_hash(out_j)

    assert hashes[1] == hashes[2] == hashes[4], f"--jobs output mismatch: {hashes}"
    check_budget(
        measures[4],
        "jobs_equiv_2000",
        budgets,
        time_factor=stress_time_factor,
        params="n=2000,jobs=4",
        record_fn=stress_recorder,
    )


def test_chaos_sigkill_cache_write_recovers_cleanly(tmp_path: Path) -> None:
    """SIGKILL mid-cache-write followed by clean rebuild produces byte-identical cold output."""
    docs = tmp_path / "docs_sigkill"
    docs.mkdir()
    scale_tree(docs, n=500, dirs=10, seed=7)
    out = tmp_path / "site_sigkill"
    cold_ref = tmp_path / "site_ref"

    clean_m = run_build(docs, out=cold_ref, args=("--no-cache",), timeout=45.0)
    assert clean_m.rc in (0, 1)
    expected_hash = tree_hash(cold_ref)

    env = dict(os.environ)
    env["MD2SITE_CHECK_ONLY"] = "0"
    # Spawn a build process and SIGKILL it while populating output/.md2site-cache
    proc = subprocess.Popen(
        [sys.executable, "-m", "md2site", "build", str(docs), "--out", str(out), "--quiet"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    cache_dir = out / ".md2site-cache"
    deadline = time.monotonic() + 10.0
    killed = False
    while time.monotonic() < deadline and proc.poll() is None:
        if out.exists() and any(out.rglob("*.html")):
            os.kill(proc.pid, signal.SIGKILL)
            killed = True
            break
        time.sleep(0.01)
    proc.wait(timeout=10.0)
    assert killed or proc.returncode is not None

    # Also leave a corrupt partial temp & truncated cache file if SIGKILL hit before cache dir
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / "pages.json.z.tmp.99999").write_bytes(b"partial-tmp-garbage")
    pages_cache = cache_dir / "pages.json.z"
    if pages_cache.exists():
        raw = pages_cache.read_bytes()
        pages_cache.write_bytes(raw[: max(1, len(raw) // 2)])

    recovery = run_build(docs, out=out, clean_out=False, timeout=45.0)
    assert recovery.rc in (0, 1)
    assert not recovery.traceback
    assert tree_hash(out) == expected_hash
    # Subsequent warm build should also be healthy and identical
    warm2 = run_build(docs, out=out, clean_out=False, timeout=45.0)
    assert warm2.rc in (0, 1)
    assert tree_hash(out) == expected_hash
