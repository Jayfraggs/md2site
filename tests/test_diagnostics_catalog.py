"""Tests for the single-source-of-truth diagnostics catalog and ``md2site explain``."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from md2site.cli import main
from md2site.diagnostics_catalog import (
    ALL_CODES,
    CATALOG,
    CATALOG_BY_CODE,
    render_diagnostics_markdown,
    render_readme_diagnostics_table,
    render_skill_diagnostics_table,
)

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SRC_DIR = _REPO_ROOT / "src" / "md2site"
_CODE_RE = re.compile(r"\bMD2S\d{3}\b")
_QUOTED_CODE_RE = re.compile(r"""["']MD2S\d{3}["']""")


def test_catalog_completeness_and_single_source_of_truth() -> None:
    expected_codes = [f"MD2S{i:03d}" for i in range(1, 18)] + [
        "MD2S018",
        "MD2S019",
        "MD2S020",
        "MD2S021",
        "MD2S022",
    ]
    assert list(ALL_CODES) == expected_codes
    assert len(CATALOG) == 22

    for spec in CATALOG:
        assert spec.title.strip()
        assert spec.level in ("info", "warning", "error")
        assert spec.summary.strip()
        assert spec.cause.strip()
        assert spec.example.strip()
        assert spec.fix.strip()
        assert isinstance(spec.fixable, bool)
        assert spec.since in ("0.1.0", "0.2.0", "0.3.0", "0.4.0")

    # Every MD2Sxxx code mentioned in src/md2site/*.py must exist in CATALOG_BY_CODE,
    # and string literals "MD2Sxxx" may ONLY appear in diagnostics_catalog.py.
    for py_path in sorted(_SRC_DIR.glob("*.py")):
        text = py_path.read_text(encoding="utf-8")
        for match in _CODE_RE.findall(text):
            assert match in CATALOG_BY_CODE, (
                f"Uncataloged diagnostic code {match} in {py_path.name}"
            )
        if py_path.name != "diagnostics_catalog.py":
            quoted = _QUOTED_CODE_RE.findall(text)
            assert not quoted, (
                f"Hardcoded diagnostic code string literal {quoted} in {py_path.name}; "
                "import the constant from md2site.diagnostics_catalog instead"
            )


def test_docs_diagnostics_and_readme_in_sync_with_catalog() -> None:
    docs_diag = _REPO_ROOT / "docs" / "diagnostics.md"
    assert docs_diag.is_file()
    assert docs_diag.read_text(encoding="utf-8") == render_diagnostics_markdown()

    readme_text = (_REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert render_readme_diagnostics_table() in readme_text

    skill_text = (_SRC_DIR / "skill" / "SKILL.md").read_text(encoding="utf-8")
    assert render_skill_diagnostics_table() in skill_text


@pytest.mark.parametrize("code", ALL_CODES)
def test_explain_every_code_human_and_json(code: str, capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(["explain", code])
    assert rc == 0
    captured = capsys.readouterr()
    assert code in captured.out
    assert CATALOG_BY_CODE[code].title in captured.out
    assert captured.err == ""

    rc_json = main(["explain", code.lower(), "--json"])
    assert rc_json == 0
    captured_json = capsys.readouterr()
    data = json.loads(captured_json.out)
    assert data["version"] == 1
    assert data["code"] == code
    assert data["title"] == CATALOG_BY_CODE[code].title
    assert data["fixable"] is CATALOG_BY_CODE[code].fixable
    assert captured_json.err == ""


def test_explain_list_and_unknown_code(capsys: pytest.CaptureFixture[str]) -> None:
    rc_list = main(["explain", "--list"])
    assert rc_list == 0
    out_list = capsys.readouterr().out
    for code in ALL_CODES:
        assert code in out_list

    rc_list_json = main(["explain", "--list", "--json"])
    assert rc_list_json == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["version"] == 1
    assert [entry["code"] for entry in payload["codes"]] == list(ALL_CODES)

    rc_bad = main(["explain", "MD2S999"])
    assert rc_bad == 2
    err_bad = capsys.readouterr().err
    assert "MD2S999" in err_bad
    assert "MD2S001" in err_bad
    assert "MD2S015" in err_bad

    rc_empty = main(["explain"])
    assert rc_empty == 2
    assert capsys.readouterr().err.strip()
