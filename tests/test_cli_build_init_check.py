"""End-to-end CLI tests for init, build, check, exit codes, and determinism."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from md2site.cli import main


def _tree_hashes(root: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and ".md2site-cache" not in path.relative_to(root).parts:
            rel = path.relative_to(root).as_posix()
            result[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def test_zero_config_build_with_landing_page_and_determinism(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    docs = tmp_path / "docs"
    (docs / "guide").mkdir(parents=True)
    (docs / "guide" / "setup.md").write_text("# Setup\n\nHello.\n", encoding="utf-8")

    rc1 = main(["build", str(docs)])
    assert rc1 == 0
    err1 = capsys.readouterr().err
    assert "Built 1 pages" in err1

    site_dir = docs / "_site"
    assert (site_dir / "index.html").is_file()  # generated landing page
    assert (site_dir / "guide" / "setup.html").is_file()
    assert (site_dir / "assets" / "md2site.css").is_file()
    assert (site_dir / "assets" / "pygments.css").is_file()
    assert (site_dir / "assets" / "search-index.js").is_file()

    hashes1 = _tree_hashes(site_dir)

    # Second build writes 0 files and produces identical hashes
    rc2 = main(["build", str(docs)])
    assert rc2 == 0
    err2 = capsys.readouterr().err
    assert "(0 written," in err2
    hashes2 = _tree_hashes(site_dir)
    assert hashes1 == hashes2


def test_init_and_gitignore_inside_and_outside_git(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Outside git repo
    standalone = tmp_path / "standalone"
    standalone.mkdir()
    assert main(["init", str(standalone)]) == 0
    err = capsys.readouterr().err
    assert "Outside a git repository" in err
    assert (standalone / "md2site.config.json").is_file()
    assert (standalone / "custom.css").is_file()
    assert (standalone / "_site").is_dir()

    # Refuses overwrite without --force
    assert main(["init", str(standalone)]) == 2
    assert "--force" in capsys.readouterr().err

    # Inside git repo with nested docs folder
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    nested_docs = repo / "docs"
    nested_docs.mkdir()
    assert main(["init", str(nested_docs)]) == 0
    capsys.readouterr()
    gi = (repo / ".gitignore").read_text(encoding="utf-8")
    assert "docs/_site/" in gi.splitlines()

    # Idempotent on --force
    assert main(["init", str(nested_docs), "--force"]) == 0
    capsys.readouterr()
    gi_after = (repo / ".gitignore").read_text(encoding="utf-8")
    assert gi_after.count("docs/_site/") == 1

    # Init then build works seamlessly
    (nested_docs / "index.md").write_text("# Home\n", encoding="utf-8")
    assert main(["build", str(nested_docs)]) == 0


def test_build_flags_out_mode_drafts_strict_quiet_and_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "repo"
    docs = repo / "docs"
    src = repo / "src"
    (repo / ".git").mkdir(parents=True)
    docs.mkdir(parents=True)
    src.mkdir(parents=True)
    (src / "app.py").write_text("x = 1\n", encoding="utf-8")
    (docs / "index.md").write_text(
        "# Home\n\n[Code](../src/app.py#L5) and [Broken](./missing.md).\n",
        encoding="utf-8",
    )
    (docs / "draft.md").write_text("---\ndraft: true\n---\n# Draft\n", encoding="utf-8")

    custom_out = tmp_path / "custom_out"
    rc = main(
        [
            "build",
            str(docs),
            "--out",
            str(custom_out),
            "--mode",
            "editor",
            "--strict",
            "--json",
            "--drafts",
        ]
    )
    assert rc == 1
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["version"] == 1
    assert payload["summary"]["pages"] == 2  # index + draft
    assert payload["diagnostics"][0]["code"] == "MD2S001"
    assert (custom_out / "draft.html").is_file()
    index_html = (custom_out / "index.html").read_text(encoding="utf-8")
    assert "vscode://file/" in index_html

    # Quiet mode without --strict succeeds with exit 0 and empty stdout/stderr
    assert main(["build", str(docs), "--out", str(custom_out), "--quiet"]) == 0
    quiet_cap = capsys.readouterr()
    assert quiet_cap.out == ""
    assert quiet_cap.err == ""


def test_check_writes_nothing_and_exit_codes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Home\n\n[Bad](./missing.md)\n", encoding="utf-8")

    rc_bad = main(["check", str(docs), "--json"])
    assert rc_bad == 1
    assert not (docs / "_site").exists()
    out_data = json.loads(capsys.readouterr().out)
    assert out_data["summary"]["warnings"] == 1
    assert out_data["diagnostics"][0]["code"] == "MD2S001"

    # Fix broken link -> check exits 0
    (docs / "index.md").write_text("# Home\n\nAll good.\n", encoding="utf-8")
    rc_ok = main(["check", str(docs)])
    assert rc_ok == 0
    assert "Checked 1 pages" in capsys.readouterr().err


def test_missing_path_or_bad_config_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc_missing = main(["build", str(tmp_path / "does_not_exist")])
    assert rc_missing == 2
    assert "md2site build:" in capsys.readouterr().err

    bad_cfg = tmp_path / "md2site.config.json"
    bad_cfg.write_text("{invalid json", encoding="utf-8")
    rc_bad = main(["check", str(tmp_path)])
    assert rc_bad == 2
    assert "md2site check:" in capsys.readouterr().err


def test_check_groups_repeated_target_and_caps_per_code_but_json_complete(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    lines = [
        "# Flood Test",
        "[r1](./same_missing.md)",
        "[r2](./same_missing.md)",
        "[r3](./same_missing.md)",
    ]
    for i in range(6):
        lines.append(f"[m{i}](./missing_{i}.md)")
    for j in range(4):
        lines.append(f"[a{j}](./asset_{j}.png)")
    (docs / "index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (docs / "md2site.config.json").write_text(
        json.dumps({"max_diagnostics_shown": 3}),
        encoding="utf-8",
    )

    rc = main(["check", str(docs)])
    assert rc == 1
    err = capsys.readouterr().err
    assert "(+2 more on this page)" in err
    diag_lines = [ln for ln in err.splitlines() if ln.startswith("index.md:")]
    assert sum("  MD2S001  " in ln for ln in diag_lines) == 3
    assert sum("  MD2S002  " in ln for ln in diag_lines) == 3
    assert "more diagnostics suppressed" in err
    assert "MD2S001: 4, MD2S002: 1" in err
    assert "use --json for all 13" in err

    # --json must remain complete and untruncated
    rc_json = main(["check", str(docs), "--json"])
    assert rc_json == 1
    payload = json.loads(capsys.readouterr().out)
    assert len(payload["diagnostics"]) == 13
    assert payload["summary"]["warnings"] == 13
