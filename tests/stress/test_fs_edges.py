"""Filesystem edge-case tests: symlink loops, hardlinks, weird file/dir types, deep paths."""

from __future__ import annotations

import contextlib
import os
from pathlib import Path

import pytest

from tests.stress.harness import is_bad, run_build, run_check

pytestmark = [pytest.mark.stress, pytest.mark.timeout(60)]


def _fs_is_case_sensitive(probe_dir: Path) -> bool:
    probe_dir.mkdir(parents=True, exist_ok=True)
    (probe_dir / "probe.txt").write_text("1", encoding="utf-8")
    return not (probe_dir / "PROBE.txt").exists()


def test_symlink_loops_and_type_edges(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Home\n\nMain page.\n", encoding="utf-8")
    (docs / "target.md").write_text("# Target\n\nContent.\n", encoding="utf-8")

    # Directory named x.md (not a Markdown file!)
    (docs / "x.md").mkdir()
    (docs / "x.md" / "inside.md").write_text("# Inside x.md Dir\n", encoding="utf-8")

    # Symlink edges
    with contextlib.suppress(OSError, NotImplementedError):
        sub = docs / "sub"
        sub.mkdir()
        # Self-referencing directory symlink loop
        (sub / "loop_dir").symlink_to(sub, target_is_directory=True)
        # .md path that is actually a symlink to a directory
        (docs / "fake_file.md").symlink_to(sub, target_is_directory=True)

    # Hardlink to target.md
    with contextlib.suppress(OSError, NotImplementedError):
        os.link(docs / "target.md", docs / "hardlinked.md")

    m = run_build(docs, out=tmp_path / "out", timeout=20.0)
    assert is_bad(m, allowed_rcs=(0, 1)) is None
    assert (tmp_path / "out" / "index.html").is_file()
    assert (tmp_path / "out" / "x.md" / "inside.html").is_file()

    # Mutual file symlink loop must exit cleanly (rc 0/1/2), never a traceback
    loop_docs = tmp_path / "loop_docs"
    loop_docs.mkdir()
    (loop_docs / "index.md").write_text("# Loop Home\n", encoding="utf-8")
    with contextlib.suppress(OSError, NotImplementedError):
        (loop_docs / "a_loop.md").symlink_to(loop_docs / "b_loop.md")
        (loop_docs / "b_loop.md").symlink_to(loop_docs / "a_loop.md")
        m_loop = run_build(loop_docs, out=tmp_path / "loop_out", timeout=20.0)
        assert is_bad(m_loop, allowed_rcs=(0, 1, 2)) is None


def test_case_colliding_filenames_emit_collision_or_handle_cleanly(tmp_path: Path) -> None:
    if not _fs_is_case_sensitive(tmp_path / "case_probe"):
        pytest.skip("Host filesystem is case-insensitive")
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Home\n\n- [L](page.md)\n- [U](Page.md)\n", encoding="utf-8")
    (docs / "page.md").write_text("# Lower\n", encoding="utf-8")
    (docs / "Page.md").write_text("# Upper\n", encoding="utf-8")

    m, parsed, _out, _err = run_check(docs, timeout=15.0)
    assert not m.traceback
    assert m.rc in (0, 1)
    assert parsed is not None
    # On POSIX case-sensitive FS, distinct files page.html and Page.html both work cleanly
    assert m.rc == 0 or any(d["code"] in ("MD2S006", "MD2S008") for d in parsed["diagnostics"])


def test_very_deep_nested_directory_paths(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Home\n", encoding="utf-8")

    depth = 30 if os.name == "nt" else 70
    curr = docs
    for i in range(depth):
        curr = curr / f"d{i:02d}"
        try:
            curr.mkdir()
        except OSError:
            if os.name == "nt":
                pytest.skip("Windows MAX_PATH limit without long-path support")
            raise
    (curr / "leaf.md").write_text(
        "# Deep Leaf\n\n" + "../" * depth + "index.md\n", encoding="utf-8"
    )

    m = run_build(docs, out=tmp_path / "out", timeout=20.0)
    assert is_bad(m, allowed_rcs=(0, 1)) is None
