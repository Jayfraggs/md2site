"""Unit and CLI tests for SKILL.md, init --with-skill, and md2site hook."""

from __future__ import annotations

import importlib.resources
import json
import subprocess
import sys
from pathlib import Path

import pytest

from md2site.cli import main
from md2site.frontmatter import split_front_matter
from md2site.hook import run_hook


def test_packaged_skill_md_frontmatter_length_and_codes() -> None:
    skill_text = (
        importlib.resources.files("md2site").joinpath("skill", "SKILL.md").read_text("utf-8")
    )
    meta, body, _offset, err = split_front_matter(skill_text)
    assert err is None
    assert meta["name"] == "md2site"
    assert isinstance(meta.get("description"), str) and len(meta["description"]) > 20
    assert len(body.splitlines()) <= 120
    for code_num in range(1, 16):
        assert f"MD2S{code_num:03d}" in body
    assert "md2site check --json" in body
    assert "md2site check --json --suggest-patch" in body
    assert "md2site fix --write" in body
    assert "md2site explain" in body
    assert "llms.txt" in body
    assert "md2site build" in body


def test_init_with_skill_writes_idempotent_and_respects_force(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    docs = repo / "docs"
    docs.mkdir()

    assert main(["init", str(docs), "--with-skill"]) == 0
    err = capsys.readouterr().err
    skill_dest = repo / ".claude" / "skills" / "md2site" / "SKILL.md"
    assert skill_dest.is_file()
    assert str(skill_dest) in err

    # Idempotent with --force
    assert main(["init", str(docs), "--force", "--with-skill"]) == 0
    err2 = capsys.readouterr().err
    assert "already up to date" in err2

    # Modified skill refuses overwrite without --force
    skill_dest.write_text("custom modified skill", encoding="utf-8")
    assert main(["init", str(docs), "--with-skill"]) == 2
    assert "--force" in capsys.readouterr().err

    # --force overwrites modified skill
    assert main(["init", str(docs), "--force", "--with-skill"]) == 0
    assert "name: md2site" in skill_dest.read_text(encoding="utf-8")


def test_hook_payload_cases(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    docs = repo / "docs"
    src = repo / "src"
    other = repo / "notes"
    docs.mkdir()
    src.mkdir()
    other.mkdir()

    (src / "app.py").write_text("print(1)\n", encoding="utf-8")
    (other / "scratch.md").write_text("# Scratch [bad](./missing.md)\n", encoding="utf-8")
    clean_md = docs / "clean.md"
    clean_md.write_text("# Clean\n\nAll good.\n", encoding="utf-8")

    # 1. Garbage / empty / missing file_path -> 0 silent
    for raw in ("", "not json", "[]", json.dumps({"tool_input": {}})):
        rc, msg = run_hook(raw, cwd=repo)
        assert rc == 0
        assert msg == ""

    # 2. Non-markdown file -> 0 silent
    rc, msg = run_hook(json.dumps({"tool_input": {"file_path": "src/app.py"}}), cwd=repo)
    assert rc == 0 and msg == ""

    # 3. Markdown outside any docs dir -> 0 silent
    rc, msg = run_hook(json.dumps({"tool_input": {"file_path": "notes/scratch.md"}}), cwd=repo)
    assert rc == 0 and msg == ""

    # 4. Clean Markdown inside docs/ (relative and absolute) -> 0 silent and builds _site
    rc, msg = run_hook(json.dumps({"tool_input": {"file_path": "docs/clean.md"}}), cwd=repo)
    assert rc == 0 and msg == ""
    assert (docs / "_site" / "clean.html").is_file()

    rc, msg = run_hook(json.dumps({"file_path": str(clean_md.resolve())}), cwd=repo)
    assert rc == 0 and msg == ""

    # 5. Broken link in Markdown -> exit 2 + stderr contains code, file:line, patch & explain hint
    broken_md = docs / "a.md"
    broken_md.write_text("# A\n\nSee [Missing](./clen.md).\n", encoding="utf-8")
    rc, msg = run_hook(json.dumps({"tool_input": {"file_path": "docs/a.md"}}), cwd=repo)
    assert rc == 2
    assert "a.md:3" in msg
    assert "MD2S001" in msg
    assert "md2site explain MD2S001" in msg
    assert "clean.md" in msg


def test_hook_cli_subprocess_pipe(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    docs = repo / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("# A\n\n[Broken](./nope.md)\n", encoding="utf-8")

    payload = json.dumps({"tool_input": {"file_path": "docs/a.md"}})
    proc_bad = subprocess.run(
        [sys.executable, "-m", "md2site", "hook"],
        input=payload,
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_bad.returncode == 2
    assert proc_bad.stdout == ""
    assert "a.md:3" in proc_bad.stderr
    assert "MD2S001" in proc_bad.stderr

    (docs / "a.md").write_text("# A\n\nFixed.\n", encoding="utf-8")
    proc_ok = subprocess.run(
        [sys.executable, "-m", "md2site", "hook"],
        input=payload,
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_ok.returncode == 0
    assert proc_ok.stdout == ""
    assert proc_ok.stderr == ""
