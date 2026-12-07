"""Tests for diagnostic ``info`` level plumbing, CLI flags, hook behavior, and JSON schema."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from md2site.cli import main
from md2site.diagnostics import MD2S016, MD2S021, MD2S022
from md2site.hook import run_hook
from tests.test_patches_and_fix import _validate_against_schema

_SCHEMA_PATH = (
    Path(__file__).resolve().parent.parent / "docs" / "schema" / "check-output.schema.json"
)


def _load_schema() -> dict[str, object]:
    return json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))


def test_info_diagnostics_do_not_fail_check_strict_build_or_hook(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text(
        '# Home { onclick="alert(1)" }\n\nWelcome!\n',
        encoding="utf-8",
    )
    (docs / "guide.rst").write_text("RST skipped\n===========\n", encoding="utf-8")

    # 1. check exits 0 and hides info diagnostics by default
    rc_chk = main(["check", str(docs)])
    assert rc_chk == 0
    cap_chk = capsys.readouterr()
    assert "MD2S016" not in cap_chk.err
    assert "MD2S021" not in cap_chk.err
    assert "[0 errors, 0 warnings]" in cap_chk.err

    # 2. check -v shows info diagnostics and info count in summary, still exits 0
    rc_verb = main(["check", str(docs), "-v"])
    assert rc_verb == 0
    cap_verb = capsys.readouterr()
    assert "MD2S016" in cap_verb.err
    assert "MD2S021" in cap_verb.err
    assert "[info]" in cap_verb.err
    assert "2 infos" in cap_verb.err

    # 3. build --strict exits 0 when only info diagnostics exist
    rc_bld = main(["build", str(docs), "--strict"])
    assert rc_bld == 0
    cap_bld = capsys.readouterr()
    assert "MD2S016" not in cap_bld.err
    assert "MD2S021" not in cap_bld.err

    # 4. build -v --strict shows info diagnostics and still exits 0
    rc_bld_v = main(["build", str(docs), "--strict", "-v"])
    assert rc_bld_v == 0
    cap_bld_v = capsys.readouterr()
    assert "2 infos" in cap_bld_v.err

    # 5. JSON validates against check-output.schema.json, version=1, summary.infos=2
    rc_json = main(["check", str(docs), "--json"])
    assert rc_json == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["version"] == 1
    assert payload["summary"]["errors"] == 0
    assert payload["summary"]["warnings"] == 0
    assert payload["summary"]["infos"] == 2
    _validate_against_schema(payload, _load_schema())
    codes = {d["code"]: d for d in payload["diagnostics"]}
    assert codes[MD2S016]["level"] == "info"
    assert codes[MD2S021]["level"] == "info"

    # 6. hook ignores info diagnostics cleanly (exit 0, silent)
    hook_payload = json.dumps({"tool_input": {"file_path": str(docs / "index.md")}})
    rc_hook, hook_err = run_hook(hook_payload)
    assert rc_hook == 0
    assert hook_err == ""


def test_hook_prints_suppression_hint_on_actionable_warning(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Home\n\n[Missing](#nope)\n", encoding="utf-8")

    hook_payload = json.dumps({"tool_input": {"file_path": str(docs / "index.md")}})
    rc_hook, hook_err = run_hook(hook_payload)
    assert rc_hook == 2
    assert "MD2S005" in hook_err
    assert "<!-- md2site-ignore MD2S005 -->" in hook_err


def test_explain_md2s022_and_schema_supports_suppression_flags(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = main(["explain", MD2S022, "--json"])
    assert rc == 0
    info = json.loads(capsys.readouterr().out)
    assert info["code"] == MD2S022
    assert info["level"] == "info"
    assert info["since"] == "0.4.0"
