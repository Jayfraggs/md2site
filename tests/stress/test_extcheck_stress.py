"""External link checker budget against local servers (Prompt 39, ``ext_500``)."""

from __future__ import annotations

import contextlib
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from md2site.build import run_pipeline
from md2site.config import load_config
from md2site.extcheck import ExternalOptions
from tests.stress.harness import Measure, check_budget
from tests.test_extcheck import Recorder, _Server, serve, write_docs

pytestmark = [pytest.mark.stress, pytest.mark.timeout(120)]

HOSTS = 25
PER_HOST = 20  # 25 x 20 = 500 distinct URLs


def test_ext_500_links_against_local_servers(
    tmp_path: Path,
    stress_time_factor: float,
    budgets: dict[str, dict[str, Any]],
    stress_recorder: Callable[..., None],
) -> None:
    """500 distinct links over 25 local hosts (default politeness) finish within budget."""
    with contextlib.ExitStack() as stack:
        servers: list[tuple[_Server, Recorder]] = [
            stack.enter_context(serve()) for _ in range(HOSTS)
        ]
        links = [
            f"[l{h}-{i}](http://127.0.0.1:{srv.port}/ok/{i})"
            for h, (srv, _) in enumerate(servers)
            for i in range(PER_HOST)
        ]
        docs = write_docs(tmp_path, {"index.md": "# Home\n\n" + "\n\n".join(links) + "\n"})
        cfg = load_config(docs)
        t0 = time.perf_counter()
        result = run_pipeline(cfg, write=False, external=ExternalOptions(allow_private=True))
        secs = time.perf_counter() - t0
        assert result.external is not None
        assert result.external.stats.checked == HOSTS * PER_HOST
        assert result.external.stats.ok == HOSTS * PER_HOST
        assert sum(len(rec.requests) for _, rec in servers) == HOSTS * PER_HOST
        assert max(rec.max_inflight for _, rec in servers) <= 2

    measure = Measure(
        secs=secs,
        peak_rss_mb=0.0,
        out_bytes=0,
        out_files=0,
        avg_page_bytes=0.0,
        stderr_bytes=0,
        rc=0,
        timed_out=False,
        traceback=False,
        stderr_tail="",
    )
    check_budget(
        measure,
        "ext_500",
        budgets,
        time_factor=stress_time_factor,
        params=f"hosts={HOSTS},per_host={PER_HOST}",
        record_fn=stress_recorder,
    )
