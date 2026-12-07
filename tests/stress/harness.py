"""Subprocess measurement harness, budget checker, and deterministic tree hashing."""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil

try:
    import resource
except ImportError:  # pragma: no cover - Windows lacks POSIX resource module
    resource = None  # type: ignore[assignment]
import subprocess
import sys
import tempfile
import time
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import pytest

try:
    import psutil
except ImportError:  # pragma: no cover - optional fallback when psutil absent
    psutil = None  # type: ignore[assignment]


STRESS_DIR = Path(__file__).resolve().parent
BUDGETS_PATH = STRESS_DIR / "budgets.toml"
BASELINE_PATH = STRESS_DIR / "baseline.json"
REPORT_PATH = STRESS_DIR / "stress-report.json"

_TRACEBACK_NEEDLE = "Traceback (most recent call last)"


@dataclass
class Measure:
    """Measured execution metrics for one subprocess md2site invocation."""

    rc: int
    secs: float
    peak_rss_mb: float
    out_bytes: int
    out_files: int
    stderr_tail: str
    traceback: bool
    timed_out: bool
    stderr_bytes: int = 0
    avg_page_bytes: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def tree_hash(out_dir: Path) -> str:
    """Return a deterministic SHA-256 hash over relative POSIX paths and file contents."""
    if not out_dir.exists():
        return hashlib.sha256(b"").hexdigest()
    hasher = hashlib.sha256()
    files = sorted(
        (
            p
            for p in out_dir.rglob("*")
            if p.is_file() and ".md2site-cache" not in p.relative_to(out_dir).parts
        ),
        key=lambda p: p.relative_to(out_dir).as_posix(),
    )
    for path in files:
        rel = path.relative_to(out_dir).as_posix().encode("utf-8")
        hasher.update(rel)
        hasher.update(b"\x00")
        hasher.update(path.read_bytes())
        hasher.update(b"\x00")
    return hasher.hexdigest()


def dir_stats(out_dir: Path) -> tuple[int, int, int]:
    """Return ``(total_bytes, file_count, avg_html_page_bytes)`` for ``out_dir``."""
    if not out_dir.exists():
        return 0, 0, 0
    total_bytes = 0
    file_count = 0
    html_bytes = 0
    html_count = 0
    for path in out_dir.rglob("*"):
        if not path.is_file():
            continue
        size = path.stat().st_size
        total_bytes += size
        file_count += 1
        if path.suffix.lower() == ".html":
            html_bytes += size
            html_count += 1
    avg_html = html_bytes // html_count if html_count else 0
    return total_bytes, file_count, avg_html


def _sample_proc_rss_mb(proc_obj: Any) -> float:
    if psutil is None:
        return 0.0
    try:
        rss_bytes = proc_obj.memory_info().rss
        for child in proc_obj.children(recursive=True):
            try:
                rss_bytes += child.memory_info().rss
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return rss_bytes / (1024 * 1024)
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return 0.0


def _run_subprocess(
    cmd: Sequence[str],
    *,
    out_dir: Path | None = None,
    timeout: float = 120.0,
    env: Mapping[str, str] | None = None,
) -> tuple[Measure, str, str]:
    """Run ``cmd`` in an isolated subprocess while sampling peak RSS and draining streams."""
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)

    timed_out = False
    peak_rss_mb = 0.0
    rusage_before = (
        resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        if psutil is None and os.name == "posix"
        else 0
    )

    with (
        tempfile.TemporaryFile(mode="w+b") as out_f,
        tempfile.TemporaryFile(mode="w+b") as err_f,
    ):
        t0 = time.perf_counter()
        proc = subprocess.Popen(
            list(cmd),
            stdout=out_f,
            stderr=err_f,
            env=merged_env,
        )
        ps_proc = None
        if psutil is not None:
            try:
                ps_proc = psutil.Process(proc.pid)
            except psutil.Error:
                ps_proc = None

        while proc.poll() is None:
            if ps_proc is not None:
                peak_rss_mb = max(peak_rss_mb, _sample_proc_rss_mb(ps_proc))
            if time.perf_counter() - t0 > timeout:
                timed_out = True
                if ps_proc is not None:
                    try:
                        for ch in ps_proc.children(recursive=True):
                            ch.kill()
                    except psutil.Error:
                        pass
                proc.kill()
                break
            time.sleep(0.02)

        rc = proc.wait()
        secs = time.perf_counter() - t0

        out_f.seek(0)
        err_f.seek(0)
        stdout_raw = out_f.read()
        stderr_raw = err_f.read()

    if psutil is None and os.name == "posix":
        rusage_after = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        div = (1024 * 1024) if sys.platform == "darwin" else 1024
        peak_rss_mb = max(peak_rss_mb, max(rusage_before, rusage_after) / div)

    stdout_text = stdout_raw.decode("utf-8", errors="replace")
    stderr_text = stderr_raw.decode("utf-8", errors="replace")
    has_tb = _TRACEBACK_NEEDLE in stderr_text or _TRACEBACK_NEEDLE in stdout_text
    stderr_tail = stderr_text[-1000:]

    if out_dir is not None and out_dir.exists():
        out_bytes, out_files, avg_page_bytes = dir_stats(out_dir)
    else:
        out_bytes, out_files, avg_page_bytes = 0, 0, 0

    measure = Measure(
        rc=rc,
        secs=round(secs, 4),
        peak_rss_mb=round(peak_rss_mb, 2),
        out_bytes=out_bytes,
        out_files=out_files,
        stderr_tail=stderr_tail,
        traceback=has_tb,
        timed_out=timed_out,
        stderr_bytes=len(stderr_raw),
        avg_page_bytes=avg_page_bytes,
    )
    return measure, stdout_text, stderr_text


def run_build(
    docs: Path,
    *,
    out: Path | None = None,
    args: Sequence[str] = (),
    timeout: float = 120.0,
    env: Mapping[str, str] | None = None,
    clean_out: bool = True,
) -> Measure:
    """Run ``python -m md2site build <docs> --out <out>`` and return ``Measure``."""
    out_dir = out if out is not None else docs.parent / f"_out_{docs.name}"
    if clean_out and out_dir.exists():
        shutil.rmtree(out_dir, ignore_errors=True)
    cmd = [
        sys.executable,
        "-m",
        "md2site",
        "build",
        str(docs),
        "--out",
        str(out_dir),
        *args,
    ]
    if "--quiet" not in args:
        cmd.append("--quiet")
    measure, _stdout, _stderr = _run_subprocess(cmd, out_dir=out_dir, timeout=timeout, env=env)
    return measure


def run_check(
    docs: Path,
    *,
    args: Sequence[str] = ("--json",),
    timeout: float = 120.0,
    env: Mapping[str, str] | None = None,
) -> tuple[Measure, dict[str, Any] | None, str, str]:
    """Run ``python -m md2site check`` and return ``(Measure, parsed_json, stdout, stderr)``."""
    cmd = [sys.executable, "-m", "md2site", "check", str(docs), *args]
    measure, stdout_text, stderr_text = _run_subprocess(cmd, out_dir=None, timeout=timeout, env=env)
    parsed: dict[str, Any] | None = None
    if "--json" in args and stdout_text.strip():
        try:
            parsed = json.loads(stdout_text)
        except json.JSONDecodeError:
            parsed = None
    return measure, parsed, stdout_text, stderr_text


def is_bad(
    measure: Measure,
    *,
    allowed_rcs: tuple[int, ...] = (0, 1),
    allow_timeout: bool = False,
) -> str | None:
    """Return failure reason if run crashed, timed out unexpectedly, or had a traceback."""
    if measure.traceback:
        return (
            f"subprocess emitted Python traceback (rc={measure.rc}): {measure.stderr_tail[-300:]}"
        )
    if measure.timed_out and not allow_timeout:
        return f"subprocess timed out after {measure.secs:.2f}s"
    if not measure.timed_out and measure.rc not in allowed_rcs:
        return (
            f"unexpected exit code {measure.rc} (expected {allowed_rcs}): "
            f"{measure.stderr_tail[-300:]}"
        )
    return None


def load_budgets(path: Path = BUDGETS_PATH) -> dict[str, dict[str, Any]]:
    """Load structured budgets from TOML."""
    return tomllib.loads(path.read_text(encoding="utf-8"))


def check_budget(
    measure: Measure,
    key: str,
    budgets: Mapping[str, Mapping[str, Any]],
    *,
    time_factor: float = 1.0,
    params: str = "",
    record_fn: Callable[..., None] | None = None,
    allowed_rcs: tuple[int, ...] = (0, 1),
) -> None:
    """Enforce timeouts/tracebacks/exit-codes and TOML budgets with strict known_issue handling."""
    entry = dict(budgets.get(key, {}))
    known_issue = entry.get("known_issue")

    # Tracebacks or bad exit codes are ALWAYS hard failures (never xfailed).
    if measure.traceback:
        if record_fn is not None:
            record_fn(key=key, measure=measure, budget=entry, status="FAIL", params=params)
        pytest.fail(f"[{key} ({params})] Python traceback detected: {measure.stderr_tail[-300:]}")
    if not measure.timed_out and measure.rc not in allowed_rcs:
        if record_fn is not None:
            record_fn(key=key, measure=measure, budget=entry, status="FAIL", params=params)
        pytest.fail(
            f"[{key} ({params})] unexpected rc={measure.rc} (allowed {allowed_rcs}): "
            f"{measure.stderr_tail[-300:]}"
        )

    breaches: list[str] = []
    if measure.timed_out:
        breaches.append(f"timed out at {measure.secs:.2f}s")
    if "max_secs" in entry:
        limit_secs = float(entry["max_secs"]) * time_factor
        if measure.secs > limit_secs:
            breaches.append(f"time {measure.secs:.2f}s > budget {limit_secs:.2f}s")
    if "max_rss_mb" in entry:
        limit_rss = float(entry["max_rss_mb"])
        if measure.peak_rss_mb > limit_rss:
            breaches.append(f"peak_rss {measure.peak_rss_mb:.1f} MB > budget {limit_rss:.1f} MB")
    if "max_out_mb" in entry:
        out_mb = measure.out_bytes / (1024 * 1024)
        limit_out = float(entry["max_out_mb"])
        if out_mb > limit_out:
            breaches.append(f"out_size {out_mb:.1f} MB > budget {limit_out:.1f} MB")
    if "max_avg_kb" in entry and measure.avg_page_bytes > 0:
        avg_kb = measure.avg_page_bytes / 1024
        limit_avg = float(entry["max_avg_kb"])
        if avg_kb > limit_avg:
            breaches.append(f"avg_page {avg_kb:.1f} KB > budget {limit_avg:.1f} KB")

    if breaches:
        reason = f"[{key} ({params})] " + "; ".join(breaches)
        if known_issue:
            if record_fn is not None:
                record_fn(key=key, measure=measure, budget=entry, status="XFAIL", params=params)
            pytest.xfail(f"known_issue #{known_issue}: {reason}")
        if record_fn is not None:
            record_fn(key=key, measure=measure, budget=entry, status="FAIL", params=params)
        pytest.fail(reason)

    if known_issue:
        if record_fn is not None:
            record_fn(key=key, measure=measure, budget=entry, status="XPASS", params=params)
        pytest.fail(
            f"XPASS strict [{key}]: passed within budget; "
            f"remove known_issue={known_issue!r} from budgets.toml"
        )

    if record_fn is not None:
        record_fn(key=key, measure=measure, budget=entry, status="PASS", params=params)


def compute_log_log_slope(xs: Sequence[float], ys: Sequence[float]) -> float:
    """Ordinary least squares slope of log(ys) vs log(xs)."""
    pts = [(math.log(x), math.log(max(y, 1e-9))) for x, y in zip(xs, ys, strict=True) if x > 0]
    if len(pts) < 2:
        return 0.0
    n = len(pts)
    mean_x = sum(x for x, _ in pts) / n
    mean_y = sum(y for _, y in pts) / n
    num = sum((x - mean_x) * (y - mean_y) for x, y in pts)
    den = sum((x - mean_x) ** 2 for x, _ in pts)
    return num / den if den > 0 else 0.0


def load_baseline(path: Path = BASELINE_PATH) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_baseline(data: Mapping[str, Any], path: Path = BASELINE_PATH) -> None:
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
