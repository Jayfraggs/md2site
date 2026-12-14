"""Unit and integration tests for Prompt 46: page header, source chips, and copy_markdown."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.cli import main
from md2site.config import Config
from md2site.diagnostics import MD2S002, MD2S007, MD2S009, MD2S021, MD2S026
from md2site.pageheader import status_badge_variant


@pytest.mark.parametrize(
    ("raw_status", "expected"),
    [
        ("draft", "neutral"),
        ("Review", "info"),
        ("in-review", "info"),
        ("ACCEPTED", "success"),
        ("approved", "success"),
        ("shipped", "success"),
        ("done", "success"),
        ("wip", "warning"),
        ("in-progress", "warning"),
        ("blocked", "danger"),
        ("rejected", "danger"),
        ("deprecated", "danger"),
        ("cancelled", "danger"),
        ("custom-unknown", "neutral"),
    ],
)
def test_status_badge_mapping(raw_status: str, expected: str) -> None:
    assert status_badge_variant(raw_status) == expected


def test_header_fields_dates_commit_and_pr(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "site"
    docs.mkdir()
    (docs / "index.md").write_text(
        "---\n"
        "title: Design\n"
        "status: Accepted\n"
        "author: Ada Lovelace\n"
        "date: 2026-12-01\n"
        "updated: not-a-date\n"
        "branch: feat/header\n"
        "commit: abcdef1234567890fedcba\n"
        "pr: 42\n"
        "---\n"
        "# Design\n\nBody.\n",
        encoding="utf-8",
    )
    cfg = Config(
        docs_dir=docs,
        output_dir=out,
        repo_root=tmp_path,
        remote_repo_url="https://github.com/org/repo",
    )
    res = run_pipeline(cfg, write=True)
    html = (out / "index.html").read_text(encoding="utf-8")
    assert '<span class="badge badge-success">Accepted</span>' in html
    assert "<dt>Owner</dt><dd>Ada Lovelace</dd>" in html
    assert '<time datetime="2026-12-01">2026-12-01</time>' in html
    assert "<dt>Updated</dt><dd>not-a-date</dd>" in html
    assert '<code title="abcdef1234567890fedcba">abcdef123456</code>' in html
    assert 'href="https://github.com/org/repo/pull/42"' in html
    assert any(d.code == MD2S009 and d.level == "info" for d in res.diagnostics)


@pytest.mark.parametrize("mode", ["relative", "editor", "remote", "auto"])
def test_source_chip_modes_and_windows_separators(tmp_path: Path, mode: str) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "site"
    (docs / "sub").mkdir(parents=True)
    (docs / "sub" / "mod.py").write_text("x = 1\n", encoding="utf-8")
    (docs / "index.md").write_text(
        "---\ntitle: Chips\nsources:\n  - docs\\sub\\mod.py:10-20\n---\n# Chips\n\nBody.\n",
        encoding="utf-8",
    )
    cfg = Config(
        docs_dir=docs,
        output_dir=out,
        repo_root=tmp_path,
        source_link_mode=mode,
        remote_repo_url="https://github.com/org/repo",
        remote_branch="main",
        editor_scheme="vscode",
    )
    res = run_pipeline(cfg, write=True)
    assert res.diagnostics == []
    html = (out / "index.html").read_text(encoding="utf-8")
    assert r">docs\sub\mod.py:10-20<" in html
    if mode == "relative":
        assert 'href="sub/mod.py"' in html
        assert "#L10" not in html
    elif mode == "editor":
        assert 'href="vscode://file/' in html
        assert ':10"' in html
    elif mode == "remote":
        assert 'href="https://github.com/org/repo/blob/main/docs/sub/mod.py#L10-L20"' in html
    elif mode == "auto":
        assert 'href="sub/mod.py"' in html
        assert 'data-remote="https://github.com/org/repo/blob/main/docs/sub/mod.py#L10-L20"' in html


def test_source_chip_missing_and_escaping(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "site"
    docs.mkdir()
    (docs / "index.md").write_text(
        "---\n"
        "title: Bad chips\n"
        "sources:\n"
        "  - nope.ts\n"
        "  - ../../etc/passwd\n"
        "---\n"
        "# Bad chips\n\nBody.\n",
        encoding="utf-8",
    )
    cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path)
    res = run_pipeline(cfg, write=True)
    codes = {(d.code, d.line) for d in res.diagnostics}
    assert (MD2S002, 4) in codes
    assert (MD2S007, 5) in codes
    html = (out / "index.html").read_text(encoding="utf-8")
    assert 'data-missing="true"' in html


def test_prompt_panel_truncation_escaping_and_search_exclusion(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "site"
    docs.mkdir()
    long_prompt = "\n".join(f"line {i} secret-prompt-token" for i in range(200))
    (docs / "index.md").write_text(
        "---\n"
        "title: Prompt test\n"
        "prompt_open: true\n"
        "prompt: |\n"
        + "\n".join(f"  {ln}" for ln in long_prompt.splitlines())
        + "\n  </pre></script><details>\n"
        "---\n"
        "# Prompt test\n\nVisible body.\n",
        encoding="utf-8",
    )
    cfg = Config(
        docs_dir=docs,
        output_dir=out,
        repo_root=tmp_path,
        prompt_max_bytes=200,
        copy_markdown=True,
        copy_prompt_in_markdown=True,
    )
    res = run_pipeline(cfg, write=True)
    assert any(d.code == MD2S021 and d.level == "info" for d in res.diagnostics)
    html = (out / "index.html").read_text(encoding="utf-8")
    assert '<details class="prompt-panel" open>' in html
    assert "(truncated)" in html
    assert "components.js" in html
    assert "secret-prompt-token" not in res.site.pages[0].text
    payload = (out / "assets" / "md" / "index.html.js").read_text(encoding="utf-8")
    assert "</script" not in payload
    assert "```text" in payload


def test_copy_markdown_hostile_payload_and_max_pages(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    out = tmp_path / "site"
    docs.mkdir()
    (docs / "index.md").write_text(
        "# Hostile\n\n</script>\u2028\u2029\\backslash 🚀\n",
        encoding="utf-8",
    )
    cfg = Config(docs_dir=docs, output_dir=out, repo_root=tmp_path, copy_markdown=True)
    run_pipeline(cfg, write=True)
    payload = (out / "assets" / "md" / "index.html.js").read_text(encoding="utf-8")
    assert "</script" not in payload
    assert "\\u2028" in payload
    assert "\\u2029" in payload

    # Exceeding copy_markdown_max_pages disables copy_markdown with one info
    out2 = tmp_path / "site2"
    (docs / "two.md").write_text("# Two\n\nBody.\n", encoding="utf-8")
    cfg2 = Config(
        docs_dir=docs,
        output_dir=out2,
        repo_root=tmp_path,
        copy_markdown=True,
        copy_markdown_max_pages=1,
    )
    res2 = run_pipeline(cfg2, write=True)
    assert any(d.code == MD2S021 and d.level == "info" for d in res2.diagnostics)
    assert not (out2 / "assets" / "md" / "index.html.js").exists()


def test_staleness_with_and_without_build_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text(
        "---\n"
        "title: Stale check\n"
        "status: accepted\n"
        "generated_at: 2026-01-01\n"
        "stale_after: 30\n"
        "---\n"
        "# Stale check\n\nBody.\n",
        encoding="utf-8",
    )
    cfg_no_date = Config(docs_dir=docs, output_dir=tmp_path / "s1", repo_root=tmp_path)
    res_no = run_pipeline(cfg_no_date, write=True)
    assert any(d.code == MD2S026 and "skipped" in d.message for d in res_no.diagnostics)
    assert "stale</span>" not in (tmp_path / "s1" / "index.html").read_text(encoding="utf-8")

    cfg_with_date = Config(
        docs_dir=docs, output_dir=tmp_path / "s2", repo_root=tmp_path, build_date="2026-03-01"
    )
    res_yes = run_pipeline(cfg_with_date, write=True)
    assert any(d.code == MD2S026 and "Page is stale" in d.message for d in res_yes.diagnostics)
    assert "stale</span>" in (tmp_path / "s2" / "index.html").read_text(encoding="utf-8")


def test_init_enables_copy_markdown(tmp_path: Path) -> None:
    rc = main(["init", str(tmp_path)])
    assert rc == 0
    cfg_json = json.loads((tmp_path / "md2site.config.json").read_text(encoding="utf-8"))
    assert cfg_json["copy_markdown"] is True
