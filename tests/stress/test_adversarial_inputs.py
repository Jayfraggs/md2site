"""Hostile-input, size-bomb, front-matter, link-storm, diagnostics-flood, and filename tests."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from typing import Any

import pytest

from tests.stress.adversarial import AdversarialCase, get_adversarial_catalog
from tests.stress.corpus import CorpusCache
from tests.stress.harness import check_budget, run_build, run_check

pytestmark = [pytest.mark.stress, pytest.mark.timeout(120)]

_CATALOG = get_adversarial_catalog()


@pytest.mark.parametrize("case", _CATALOG, ids=lambda c: c.key)
def test_adversarial_case(
    case: AdversarialCase,
    stress_profile: str,
    stress_time_factor: float,
    budgets: dict[str, dict[str, Any]],
    corpus_cache: CorpusCache,
    stress_recorder: Callable[..., None],
) -> None:
    if case.full_only and stress_profile == "quick":
        pytest.skip(f"{case.key} requires --stress-profile full")
    if case.mode == "windows_reserved" and os.name != "nt":
        pytest.skip("Windows reserved names test runs only on Windows")

    docs = corpus_cache.get_or_build(
        f"adv_{case.key}",
        {"key": case.key},
        seed=42,
        builder=lambda d, _r, b=case.builder: b(d),
    )

    effective_timeout = case.timeout * stress_time_factor

    if case.mode == "nfc_nfd":
        md_count = len(list(docs.glob("caf*.md")))
        if md_count < 2:
            pytest.skip("Host filesystem normalized NFC/NFD twins to a single entry")
        m, parsed, _out, _err = run_check(docs, timeout=effective_timeout)
        assert not m.traceback, f"{case.key} emitted traceback"
        assert parsed is not None
        codes = {d["code"] for d in parsed["diagnostics"]}
        assert "MD2S008" in codes, f"Expected MD2S008 for NFC/NFD collision, got {codes}"
        check_budget(
            m,
            case.key,
            budgets,
            time_factor=stress_time_factor,
            params=case.params,
            record_fn=stress_recorder,
        )
        return

    if case.mode == "invalid_utf8":
        m, parsed, _out, _err = run_check(docs, timeout=effective_timeout)
        assert not m.traceback, f"{case.key} emitted traceback"
        assert parsed is not None
        codes = [d["code"] for d in parsed["diagnostics"]]
        assert "MD2S009" in codes, f"Expected MD2S009 warning on invalid UTF-8 bytes, got {codes}"
        check_budget(
            m,
            case.key,
            budgets,
            time_factor=stress_time_factor,
            params=case.params,
            record_fn=stress_recorder,
        )
        return

    if case.mode == "diag_flood":
        # Run human-output check first so bounded stderr / timeout budget fails cleanly.
        m_txt, _none, _s_out, s_err = run_check(docs, args=(), timeout=effective_timeout)
        assert not m_txt.traceback, "diag_flood text emitted traceback"

        entry = dict(budgets.get(case.key, {}))
        max_stderr_mb = float(entry.get("max_stderr_mb", 1.0))
        stderr_mb = len(s_err.encode("utf-8")) / (1024 * 1024)
        ki = entry.get("known_issue")
        if m_txt.timed_out or stderr_mb > max_stderr_mb:
            msg = (
                f"timed out at {m_txt.secs:.2f}s"
                if m_txt.timed_out
                else f"human stderr output is {stderr_mb:.2f} MB > {max_stderr_mb:.2f} MB"
            )
            if ki:
                stress_recorder(
                    key=case.key,
                    measure=m_txt,
                    budget=entry,
                    status="XFAIL",
                    params=case.params or case.category,
                )
                pytest.xfail(f"known_issue #{ki}: {msg}")
            stress_recorder(
                key=case.key,
                measure=m_txt,
                budget=entry,
                status="FAIL",
                params=case.params or case.category,
            )
            pytest.fail(msg)

        # Verify --json output stays valid and complete when human output is bounded
        m_json, parsed, stdout_text, _ = run_check(
            docs, args=("--json",), timeout=effective_timeout
        )
        assert not m_json.traceback, "diag_flood --json emitted traceback"
        if parsed is None:
            parsed = json.loads(stdout_text)
        assert len(parsed["diagnostics"]) >= 100_000
        check_budget(
            m_json,
            case.key,
            budgets,
            time_factor=stress_time_factor,
            params=case.params or case.category,
            record_fn=stress_recorder,
        )
        return

    m = run_build(docs, timeout=effective_timeout)
    check_budget(
        m,
        case.key,
        budgets,
        time_factor=stress_time_factor,
        params=case.params or case.category,
        record_fn=stress_recorder,
    )
