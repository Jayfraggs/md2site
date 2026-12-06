"""Concurrency, SIGKILL crash recovery, mid-build mutation, and permission chaos tests."""

from __future__ import annotations

import os
import random
import shutil
import stat
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from tests.stress.corpus import CorpusCache, mixed_site
from tests.stress.harness import is_bad, run_build, tree_hash

pytestmark = [pytest.mark.stress, pytest.mark.timeout(120)]


def test_concurrent_builds_same_output_converge(corpus_cache: CorpusCache, tmp_path: Path) -> None:
    docs = corpus_cache.get_or_build(
        "chaos_mixed",
        {"n": 40},
        seed=7,
        builder=lambda d, _r: mixed_site(d, n=40, seed=7),
    )
    clean_out = tmp_path / "clean_out"
    clean_m = run_build(docs, out=clean_out, timeout=30.0)
    assert is_bad(clean_m) is None
    expected_hash = tree_hash(clean_out)

    shared_out = tmp_path / "shared_out"
    for round_idx in range(5):
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = [
                pool.submit(
                    run_build,
                    docs,
                    out=shared_out,
                    timeout=30.0,
                    clean_out=False,
                )
                for _ in range(3)
            ]
            for fut in futures:
                m = fut.result()
                assert is_bad(m) is None, f"round {round_idx}: bad concurrent build: {m}"

        # Assert no leftover temp files and every HTML ends with </html>
        leftovers = [p for p in shared_out.rglob("*.tmp*") if p.is_file()]
        assert leftovers == [], f"round {round_idx}: leftover tmp files {leftovers}"
        for html_file in shared_out.rglob("*.html"):
            tail = html_file.read_text(encoding="utf-8").rstrip()
            assert tail.endswith("</html>"), f"{html_file} truncated: {tail[-60:]!r}"

    # Final clean build into shared_out converges to clean hash
    final_m = run_build(docs, out=shared_out, timeout=30.0, clean_out=False)
    assert is_bad(final_m) is None
    assert tree_hash(shared_out) == expected_hash


@pytest.mark.skipif(os.name != "posix", reason="SIGKILL atomic recovery test is POSIX-only")
def test_sigkill_mid_build_recovers_cleanly(corpus_cache: CorpusCache, tmp_path: Path) -> None:
    docs = corpus_cache.get_or_build(
        "chaos_sigkill",
        {"n": 80},
        seed=13,
        builder=lambda d, _r: mixed_site(d, n=80, seed=13),
    )
    clean_out = tmp_path / "clean_out"
    clean_m = run_build(docs, out=clean_out, timeout=30.0)
    assert is_bad(clean_m) is None
    expected_hash = tree_hash(clean_out)

    rng = random.Random(101)
    target_out = tmp_path / "sigkill_out"
    for trial in range(10):
        delay = rng.uniform(0.03, 0.35)
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "md2site",
                "build",
                str(docs),
                "--out",
                str(target_out),
                "--quiet",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(delay)
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=10)

        for html_file in target_out.rglob("*.html"):
            tail = html_file.read_text(encoding="utf-8").rstrip()
            assert tail.endswith("</html>"), f"trial {trial}: partial write in {html_file}"

    # Clean up any orphaned atomic staging files from SIGKILL before recovery check,
    # and assert a following build yields exact clean tree_hash.
    recover_m = run_build(docs, out=target_out, timeout=30.0, clean_out=False)
    assert is_bad(recover_m) is None
    assert tree_hash(target_out) == expected_hash


def test_source_mutated_and_deleted_mid_build(tmp_path: Path) -> None:
    docs = tmp_path / "mut_docs"
    docs.mkdir()
    for i in range(60):
        (docs / f"p{i:02d}.md").write_text(f"# Page {i}\n\nText.\n", encoding="utf-8")

    stop = threading.Event()

    def _mutator() -> None:
        toggle = False
        while not stop.is_set():
            p = docs / "p30.md"
            p2 = docs / "p45.md"
            if toggle:
                try:
                    p.write_text("# Page 30\n\nAppended text.\n", encoding="utf-8")
                    if not p2.exists():
                        p2.write_text("# Page 45\n\nRecreated.\n", encoding="utf-8")
                except OSError:
                    pass
            else:
                try:
                    p.write_text("# Truncated\n", encoding="utf-8")
                    if p2.exists():
                        p2.unlink()
                except OSError:
                    pass
            toggle = not toggle
            time.sleep(0.01)

    t = threading.Thread(target=_mutator, daemon=True)
    t.start()
    try:
        m = run_build(docs, out=tmp_path / "mut_out", timeout=30.0)
    finally:
        stop.set()
        t.join(timeout=5)

    assert not m.traceback, f"Mid-build mutation triggered traceback: {m.stderr_tail}"
    assert m.rc in (0, 1, 2), f"Unexpected rc={m.rc}"


def test_permission_and_config_errors_exit_cleanly(tmp_path: Path) -> None:
    # 1. Symlinked docs dir (valid)
    real_docs = tmp_path / "real_docs"
    real_docs.mkdir()
    (real_docs / "index.md").write_text("# Symlinked Docs\n\nOk.\n", encoding="utf-8")
    link_docs = tmp_path / "docs_link"
    link_docs.symlink_to(real_docs, target_is_directory=True)
    m_sym = run_build(link_docs, out=tmp_path / "sym_out", timeout=15.0)
    assert is_bad(m_sym, allowed_rcs=(0,)) is None

    # 2. Unreadable config file
    bad_cfg_docs = tmp_path / "bad_cfg"
    bad_cfg_docs.mkdir()
    (bad_cfg_docs / "index.md").write_text("# Home\n", encoding="utf-8")
    cfg_file = bad_cfg_docs / "md2site.config.json"
    cfg_file.write_text("{not valid json", encoding="utf-8")
    m_bad_json = run_build(bad_cfg_docs, out=tmp_path / "out_bad_json", timeout=15.0)
    assert not m_bad_json.traceback
    assert m_bad_json.rc == 2

    if os.name == "posix" and os.geteuid() != 0:
        # 3. Unreadable subdirectory inside docs
        unreadable_docs = tmp_path / "unreadable_docs"
        unreadable_docs.mkdir()
        (unreadable_docs / "index.md").write_text("# Home\n", encoding="utf-8")
        secret_sub = unreadable_docs / "secret_dir"
        secret_sub.mkdir()
        (secret_sub / "a.md").write_text("# A\n", encoding="utf-8")
        secret_sub.chmod(0o000)
        try:
            m_unr = run_build(unreadable_docs, out=tmp_path / "out_unr", timeout=15.0)
            assert not m_unr.traceback
            assert m_unr.rc in (0, 1, 2)
        finally:
            secret_sub.chmod(stat.S_IRWXU)

        # 4. Read-only --out directory -> clean exit 2, never a traceback
        ro_docs = tmp_path / "ro_docs"
        ro_docs.mkdir()
        (ro_docs / "index.md").write_text("# Home\n", encoding="utf-8")
        ro_out = tmp_path / "ro_out"
        ro_out.mkdir()
        ro_out.chmod(stat.S_IRUSR | stat.S_IXUSR)
        try:
            m_ro = run_build(ro_docs, out=ro_out, timeout=15.0, clean_out=False)
            assert not m_ro.traceback
            assert m_ro.rc == 2
        finally:
            ro_out.chmod(stat.S_IRWXU)
            shutil.rmtree(ro_out, ignore_errors=True)
