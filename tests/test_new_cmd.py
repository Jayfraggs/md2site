"""Tests for ``md2site new``, templates pack, generated docs, and skill recipes."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.cli import main
from md2site.components import COMPONENTS_BY_NAME, render_components_markdown
from md2site.config import Config
from md2site.frontmatter import split_front_matter
from md2site.newcmd import (
    MAX_USER_TEMPLATE_BYTES,
    NewError,
    load_builtin_templates,
    render_recipes_markdown,
    render_templates_docs,
    run_new,
)

_REPO_ROOT = Path(__file__).resolve().parent.parent

_EXPECTED_TEMPLATES = (
    "explainer",
    "plan",
    "pr-writeup",
    "code-review",
    "incident",
    "status",
    "decision",
    "comparison",
    "runbook",
    "html-artifact",
    "gallery",
    "design-system",
    "widget-page",
)


def test_builtin_templates_metadata_and_line_budget() -> None:
    specs = load_builtin_templates()
    names = [s.name for s in specs]
    assert names == list(_EXPECTED_TEMPLATES)
    tpl_dir = _REPO_ROOT / "src" / "md2site" / "templates_pack"
    for spec in specs:
        assert spec.summary.strip()
        assert spec.when.strip()
        for comp_name in spec.components:
            assert comp_name in COMPONENTS_BY_NAME, (
                f"Template {spec.name!r} references unknown component {comp_name!r}"
            )
        lines = (tpl_dir / spec.file).read_text(encoding="utf-8").splitlines()
        assert len(lines) <= 120, f"{spec.file} has {len(lines)} lines (> 120)"


def test_cli_new_list_and_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    monkeypatch.chdir(tmp_path)

    rc = main(["new", "--list"])
    assert rc == 0
    out = capsys.readouterr().out
    for name in _EXPECTED_TEMPLATES:
        assert name in out

    rc_json = main(["new", "--list", "--json"])
    assert rc_json == 0
    data = json.loads(capsys.readouterr().out)
    assert data["version"] == 1
    assert [t["name"] for t in data["templates"]] == list(_EXPECTED_TEMPLATES)


@pytest.mark.parametrize("tpl_name", _EXPECTED_TEMPLATES)
def test_every_builtin_template_builds_strict_zero_diagnostics(
    tpl_name: str,
    tmp_path: Path,
) -> None:
    docs_dir = tmp_path / "docs"
    out_dir = tmp_path / "_site"
    docs_dir.mkdir()
    (docs_dir / "index.md").write_text("# Home\n\nWelcome.\n", encoding="utf-8")
    src_file = tmp_path / "src" / "app.py"
    src_file.parent.mkdir()
    src_file.write_text("def main() -> None:\n    pass\n", encoding="utf-8")

    ext = ".html" if tpl_name == "html-artifact" else ".md"
    res = run_new(
        tpl_name,
        f"sample-{tpl_name}{ext}",
        docs_dir=docs_dir,
        repo_root=tmp_path,
        title=f"Sample {tpl_name}",
        prompt_text="Generate a sample page for verification.",
        sources_raw="src/app.py",
        owner="@alice",
        date="2026-12-10",
    )
    assert res.path.is_file()

    cfg = Config(docs_dir=docs_dir, output_dir=out_dir, repo_root=tmp_path)
    build_res = run_pipeline(cfg, write=True)
    assert build_res.diagnostics == [], (
        f"Template {tpl_name!r} emitted diagnostics: {build_res.diagnostics}"
    )


def test_new_determinism_and_source_date_epoch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1765324800")

    r1 = run_new("status", "a.md", docs_dir=docs_dir, repo_root=tmp_path, title="Weekly")
    r2 = run_new("status", "b.md", docs_dir=docs_dir, repo_root=tmp_path, title="Weekly")
    assert r1.path.read_bytes() == r2.path.read_bytes()
    assert "2025-12-10" in r1.path.read_text(encoding="utf-8")


def test_new_safety_traversal_symlinks_overwrite_and_dirs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    docs_dir = tmp_path / "docs"
    outside_dir = tmp_path / "outside"
    docs_dir.mkdir()
    outside_dir.mkdir()
    (docs_dir / "existing_dir").mkdir()
    monkeypatch.chdir(tmp_path)

    for bad in ("../outside/evil.md", "sub/../../outside/evil.md", str(outside_dir / "abs.md"), ""):
        rc = main(["new", "explainer", bad])
        assert rc == 2
        capsys.readouterr()

    # Symlink escape inside docs_dir pointing outside docs_dir
    escape_link = docs_dir / "escape"
    try:
        escape_link.symlink_to(outside_dir, target_is_directory=True)
    except OSError:
        pytest.skip("Symlinks not supported in this environment")
    with pytest.raises(NewError, match="escapes"):
        run_new("explainer", "escape/pwn.md", docs_dir=docs_dir, repo_root=tmp_path)
    assert not (outside_dir / "pwn.md").exists()

    # Directory target refused
    with pytest.raises(NewError, match="directory"):
        run_new("explainer", "existing_dir", docs_dir=docs_dir, repo_root=tmp_path)

    # Overwrite refused without --force, allowed with --force
    created = run_new("plan", "sub/my-plan.md", docs_dir=docs_dir, repo_root=tmp_path, title="V1")
    assert created.path.is_file()
    with pytest.raises(NewError, match="--force"):
        run_new("plan", "sub/my-plan.md", docs_dir=docs_dir, repo_root=tmp_path, title="V2")
    run_new("plan", "sub/my-plan.md", docs_dir=docs_dir, repo_root=tmp_path, title="V2", force=True)
    assert "V2" in created.path.read_text(encoding="utf-8")


def test_new_yaml_edge_cases_and_prompt_file(tmp_path: Path) -> None:
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    prompt_file = tmp_path / "prompt.txt"
    tricky_prompt = "Line 1\r\n---\r\n</script>\x00\nLine 4: {{title}}"
    prompt_file.write_bytes(tricky_prompt.encode("utf-8"))

    tricky_titles = [
        "",
        "Title: [x] # comment {{prompt}} --- % value",
        "Unicode 🚀 日本語 — em-dash",
        "A" * 10_240,
    ]
    for idx, title in enumerate(tricky_titles):
        res = run_new(
            "explainer",
            f"edge-{idx}.md",
            docs_dir=docs_dir,
            repo_root=tmp_path,
            title=title,
            prompt_file=str(prompt_file),
            sources_raw=" src/a.py , , docs/b.md ",
        )
        text = res.path.read_text(encoding="utf-8")
        meta, _, _, err = split_front_matter(text, parser="builtin")
        assert err is None, f"Front matter error for title {idx}: {err}"
        assert meta["title"] == title
        assert meta["sources"] == ["src/a.py", "docs/b.md"]

    cfg = Config(docs_dir=docs_dir, output_dir=tmp_path / "_site", repo_root=tmp_path)
    build_res = run_pipeline(cfg, write=True)
    # Only source_chips missing-file notices for src/a.py and docs/b.md if any, no parse errors
    assert all(d.code != "MD2S009" for d in build_res.diagnostics)


def test_new_hypothesis_yaml_roundtrip(tmp_path: Path) -> None:
    hypothesis = pytest.importorskip("hypothesis")
    st = pytest.importorskip("hypothesis.strategies")
    try:
        import yaml as pyyaml  # type: ignore[import-untyped]
    except ImportError:
        pyyaml = None

    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    counter = {"i": 0}

    @hypothesis.given(
        title=st.text(min_size=0, max_size=200),
        prompt=st.text(min_size=0, max_size=300),
        sources=st.lists(st.text(min_size=1, max_size=40), max_size=5),
    )
    @hypothesis.settings(max_examples=40, deadline=None)
    def _check(title: str, prompt: str, sources: list[str]) -> None:
        # Filter commas from individual source items since --sources splits on comma.
        clean_sources = [
            s.replace(",", "_").strip() for s in sources if s.replace(",", "_").strip()
        ]
        idx = counter["i"]
        counter["i"] += 1
        res = run_new(
            "explainer",
            f"fuzz-{idx}.md",
            docs_dir=docs_dir,
            repo_root=tmp_path,
            title=title,
            prompt_text=prompt,
            sources_raw=",".join(clean_sources),
        )
        text = res.path.read_text(encoding="utf-8")
        meta, _, _, err = split_front_matter(text, parser="builtin")
        assert err is None
        assert meta["title"] == title
        assert meta["prompt"] == prompt
        assert meta["sources"] == clean_sources
        if pyyaml is not None:
            fm_block = text.split("---", 2)[1]
            ymeta = pyyaml.safe_load(fm_block)
            assert ymeta["title"] == title
            assert ymeta["prompt"] == prompt
            assert ymeta["sources"] == clean_sources

    _check()


def test_user_templates_override_and_limits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    docs_dir = tmp_path / "docs"
    tpl_dir = tmp_path / ".md2site" / "templates"
    docs_dir.mkdir()
    tpl_dir.mkdir(parents=True)
    (tpl_dir / "explainer.md").write_text(
        "---\ntemplate: Custom explainer override\ntitle: {{title}}\n---\n\n# {{title}}\n",
        encoding="utf-8",
    )
    (tpl_dir / "custom-note.md").write_text(
        "---\ntemplate: Quick engineering note\ntitle: {{title}}\n---\n\n# {{title}}\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    rc = main(["new", "--list"])
    assert rc == 0
    captured = capsys.readouterr()
    assert "overrides built-in template" in captured.err
    assert "custom-note" in captured.out
    assert "Custom explainer override" in captured.out

    rc2 = main(["new", "custom-note", "note.md", "--title", "My Note"])
    assert rc2 == 0
    assert (docs_dir / "note.md").is_file()

    # Oversized user template (> 64 KB) rejected
    (tpl_dir / "huge.md").write_text("x" * (MAX_USER_TEMPLATE_BYTES + 1), encoding="utf-8")
    rc3 = main(["new", "--list"])
    assert rc3 == 2
    assert "exceeds" in capsys.readouterr().err


def test_components_examples_and_template_usage(capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(["components", "--examples"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "## badges" in out
    assert "## charts" in out

    rc_json = main(["components", "charts", "--json"])
    assert rc_json == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["component"]["template_usage"] == ["status"]


def test_init_with_skill_installs_skill_and_recipes(tmp_path: Path) -> None:
    rc = main(["init", str(tmp_path / "docs"), "--with-skill"])
    assert rc == 0
    skill_dir = tmp_path / "docs" / ".claude" / "skills" / "md2site"
    assert (skill_dir / "SKILL.md").is_file()
    assert (skill_dir / "RECIPES.md").is_file()


def test_generated_docs_and_skill_budgets_in_sync() -> None:
    assert (_REPO_ROOT / "docs" / "components.md").read_text(
        encoding="utf-8"
    ) == render_components_markdown()
    assert (_REPO_ROOT / "docs" / "templates.md").read_text(
        encoding="utf-8"
    ) == render_templates_docs()

    recipes_path = _REPO_ROOT / "src" / "md2site" / "skill" / "RECIPES.md"
    recipes_text = recipes_path.read_text(encoding="utf-8")
    assert recipes_text == render_recipes_markdown()
    assert len(recipes_text.splitlines()) <= 200

    skill_text = (_REPO_ROOT / "src" / "md2site" / "skill" / "SKILL.md").read_text(encoding="utf-8")
    assert "RECIPES.md" in skill_text
    assert len(skill_text.splitlines()) < 120


def test_html_artifact_template_no_remote_resources(tmp_path: Path) -> None:
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    res = run_new(
        "html-artifact",
        "widget.html",
        docs_dir=docs_dir,
        repo_root=tmp_path,
        title="Calc",
    )
    cfg = Config(docs_dir=docs_dir, output_dir=tmp_path / "_site", repo_root=tmp_path)
    build_res = run_pipeline(cfg, write=True)
    assert all(d.code != "MD2S023" for d in build_res.diagnostics)
    html_out = (tmp_path / "_site" / "widget.html").read_text(encoding="utf-8")
    assert "widget.raw.html" in html_out
    assert "clipboard" in res.path.read_text(encoding="utf-8")
    assert os.path.isfile(tmp_path / "_site" / "widget.raw.html")
