"""Tests for JSON schema validation, ``check --suggest-patch``, and ``md2site fix``."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

try:
    from hypothesis import given, settings
    from hypothesis import strategies as st

    _HAS_HYPOTHESIS = True
except ImportError:  # pragma: no cover - optional [stress] extra
    _HAS_HYPOTHESIS = False

from md2site.build import run_pipeline
from md2site.cli import main
from md2site.config import load_config
from md2site.patches import (
    MAX_SUGGESTED_PATCHES,
    apply_patches,
    format_unified_diffs,
    generate_patches,
)

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SCHEMA_PATH = _REPO_ROOT / "docs" / "schema" / "check-output.schema.json"
_SITE_BROKEN = _REPO_ROOT / "tests" / "fixtures" / "site_broken"


def _validate_against_schema(instance: Any, schema: dict[str, Any], loc: str = "$") -> None:
    """Validate ``instance`` against our JSON Schema draft 2020-12 subset."""
    expected_type = schema.get("type")
    if expected_type is not None:
        allowed = [expected_type] if isinstance(expected_type, str) else expected_type
        type_checks = {
            "object": isinstance(instance, dict),
            "array": isinstance(instance, list),
            "string": isinstance(instance, str),
            "integer": isinstance(instance, int) and not isinstance(instance, bool),
            "boolean": isinstance(instance, bool),
            "null": instance is None,
        }
        type_ok = any(type_checks.get(t, False) for t in allowed)
        assert type_ok, f"{loc}: expected type {allowed}, got {type(instance).__name__}"

    if "const" in schema:
        assert instance == schema["const"], f"{loc}: expected const {schema['const']!r}"
    if "enum" in schema:
        assert instance in schema["enum"], f"{loc}: {instance!r} not in {schema['enum']!r}"
    if "pattern" in schema and isinstance(instance, str):
        assert re.match(schema["pattern"], instance), f"{loc}: {instance!r} fails pattern"
    if "minimum" in schema and isinstance(instance, (int, float)):
        assert instance >= schema["minimum"], f"{loc}: {instance} < {schema['minimum']}"

    if isinstance(instance, dict):
        for req in schema.get("required", []):
            assert req in instance, f"{loc}: missing required key {req!r}"
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            extra = set(instance) - set(props)
            assert not extra, f"{loc}: unexpected keys {sorted(extra)}"
        for key, val in instance.items():
            if key in props:
                _validate_against_schema(val, props[key], f"{loc}.{key}")

    if isinstance(instance, list) and "items" in schema:
        item_schema = schema["items"]
        for idx, item in enumerate(instance):
            _validate_against_schema(item, item_schema, f"{loc}[{idx}]")


def test_json_schema_validates_real_outputs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    schema = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"

    for fixture_docs in (
        _REPO_ROOT / "tests" / "fixtures" / "site_full" / "docs",
        _SITE_BROKEN / "docs",
    ):
        main(["check", str(fixture_docs), "--json"])
        payload = json.loads(capsys.readouterr().out)
        assert payload["version"] == 1
        _validate_against_schema(payload, schema)

    main(["check", str(_SITE_BROKEN / "docs"), "--json", "--suggest-patch"])
    patch_payload = json.loads(capsys.readouterr().out)
    assert patch_payload["version"] == 1
    assert "patches" in patch_payload
    _validate_against_schema(patch_payload, schema)


def test_suggest_patch_and_fix_loop_on_site_broken(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    work = tmp_path / "site_broken"
    shutil.copytree(_SITE_BROKEN, work)
    docs = work / "docs"

    # check --suggest-patch JSON catches MD2S001 (./guide/setp.md) and MD2S006 (./guide/Setup.md),
    # skipping MD2S003 (ambiguous), low-confidence MD2S002 (missng.png vs logo.png), etc.
    rc = main(["check", str(docs), "--json", "--suggest-patch"])
    assert rc == 1
    data = json.loads(capsys.readouterr().out)
    patch_codes = sorted(p["code"] for p in data["patches"])
    assert patch_codes == ["MD2S001", "MD2S006"]

    # Human mode prints unified diff to stdout that `git apply --check` accepts cleanly
    rc_human = main(["check", str(docs), "--suggest-patch"])
    assert rc_human == 1
    human_cap = capsys.readouterr()
    assert "./guide/setup.md" in human_cap.out
    assert "MD2S001" in human_cap.err

    patch_file = work / "fix.patch"
    target_nl = "\r\n" if b"\r\n" in (docs / "index.md").read_bytes() else "\n"
    patch_file.write_text(human_cap.out, encoding="utf-8", newline=target_nl)
    git_chk = subprocess.run(
        ["git", "apply", "--check", str(patch_file)],
        cwd=docs,
        capture_output=True,
        text=True,
        check=False,
    )
    assert git_chk.returncode == 0, git_chk.stderr

    # Dry-run fix leaves files untouched
    orig_index = (docs / "index.md").read_text(encoding="utf-8")
    rc_dry = main(["fix", str(docs)])
    assert rc_dry == 0
    dry_cap = capsys.readouterr()
    assert "./guide/setup.md" in dry_cap.out
    assert (docs / "index.md").read_text(encoding="utf-8") == orig_index

    # fix --write applies, re-runs check, and second suggest-patch proposes nothing
    rc_write = main(["fix", str(docs), "--write"])
    assert rc_write == 1  # remaining unfixable broken seeds
    write_cap = capsys.readouterr()
    assert "Applied 2 patch(es)" in write_cap.err
    assert "Re-checked 7 pages" in write_cap.err

    new_index = (docs / "index.md").read_text(encoding="utf-8")
    assert "- [Dead MD](./guide/setup.md)" in new_index
    assert "- Case mismatch: [Case](./guide/setup.md)" in new_index
    assert "missng.png" in new_index  # low-confidence untouched
    assert "[[shared]]" in new_index  # ambiguous untouched

    main(["check", str(docs), "--json", "--suggest-patch"])
    re_data = json.loads(capsys.readouterr().out)
    assert re_data["patches"] == []
    assert not any(d["code"] in ("MD2S001", "MD2S006") for d in re_data["diagnostics"])


def test_patch_engine_asset_anchor_safety_fences_crlf_bom(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    (docs / "assets").mkdir(parents=True)
    (docs / "assets" / "architecture.png").write_bytes(b"PNG")
    (docs / "guide.md").write_text("# Guide\n\n## Installation Steps\n", encoding="utf-8")

    # Seed BOM + CRLF file with fixable asset typo, fixable anchor typo, fenced fake,
    # repeated dest on one line, and ambiguous tie (v1.md vs v2.md)
    (docs / "v1.md").write_text("# V1\n", encoding="utf-8")
    (docs / "v2.md").write_text("# V2\n", encoding="utf-8")

    content_lines = [
        "# Index",
        "- Good asset typo: ![Arch](./assets/architectur.png)",
        "- Good anchor typo: [Inst](./guide.md#installation-step)",
        "- Repeated same line: [A](./guide.md#installation-step) [B](./guide.md#installation-step)",
        "- Tied clean target: [V](./v3.md)",
        "```markdown",
        "[Fenced](./assets/architectur.png)",
        "```",
    ]
    bom_crlf_bytes = b"\xef\xbb\xbf" + ("\r\n".join(content_lines) + "\r\n").encode("utf-8")
    idx_path = docs / "index.md"
    idx_path.write_bytes(bom_crlf_bytes)

    cfg = load_config(docs)
    res1 = run_pipeline(cfg, write=False)
    proposals = generate_patches(res1.site)
    assert [(p.code, p.line, p.new_dest) for p in proposals] == [
        ("MD2S002", 2, "./assets/architecture.png"),
        ("MD2S005", 3, "#installation-steps"),
    ]

    report = apply_patches(cfg, proposals)
    assert report.applied_files == (idx_path.resolve(),)
    raw_after = idx_path.read_bytes()
    assert raw_after.startswith(b"\xef\xbb\xbf")
    assert b"\r\n" in raw_after
    assert ("\r\n".join(raw_after[3:].decode("utf-8").splitlines()) + "\r\n").encode(
        "utf-8"
    ) == raw_after[3:]
    text_after = raw_after[3:].decode("utf-8")
    assert "![Arch](./assets/architecture.png)\r\n" in text_after
    assert "[Inst](./guide.md#installation-steps)\r\n" in text_after
    assert "[Fenced](./assets/architectur.png)" in text_after
    assert "[A](./guide.md#installation-step)" in text_after
    assert "[V](./v3.md)" in text_after


def test_fix_write_refuses_dirty_git_tree_without_force(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Tester"], cwd=tmp_path, check=True)

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "setup.md").write_text("# Setup\n", encoding="utf-8")
    (docs / "index.md").write_text("# Home\n\n- [S](./setp.md)\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)

    # Make index.md dirty in working tree
    (docs / "index.md").write_text("# Home\n\nDirty line\n- [S](./setp.md)\n", encoding="utf-8")

    rc_refuse = main(["fix", str(docs), "--write"])
    assert rc_refuse == 2
    assert "uncommitted git changes" in capsys.readouterr().err
    assert "./setp.md" in (docs / "index.md").read_text(encoding="utf-8")

    rc_force = main(["fix", str(docs), "--write", "--force"])
    assert rc_force == 0
    assert "./setup.md" in (docs / "index.md").read_text(encoding="utf-8")


if _HAS_HYPOTHESIS:

    @given(
        typo_pos=st.integers(min_value=0, max_value=7),
    )
    @settings(max_examples=8, deadline=None)
    def test_hypothesis_patches_never_increase_diagnostics_or_touch_prose(
        tmp_path_factory, typo_pos: int
    ) -> None:
        tmp = tmp_path_factory.mktemp("hyp_patch")
        docs = tmp / "docs"
        docs.mkdir()
        target_name = "installation.md"
        (docs / target_name).write_text("# Installation\n", encoding="utf-8")
        typo_name = target_name[:typo_pos] + target_name[typo_pos + 1 :]
        prose_prefix = "Prose mentions installation and keeps link label identical: "
        (docs / "index.md").write_text(
            f"# Home\n\n{prose_prefix}[Install Link](./{typo_name})\n",
            encoding="utf-8",
        )

        cfg = load_config(docs)
        before = run_pipeline(cfg, write=False)
        proposals = generate_patches(before.site)
        if not proposals:
            return
        apply_patches(cfg, proposals)
        after = run_pipeline(cfg, write=False)
        assert len(after.diagnostics) <= len(before.diagnostics)
        after_text = (docs / "index.md").read_text(encoding="utf-8")
        assert after_text.startswith(f"# Home\n\n{prose_prefix}[Install Link](")
else:

    @pytest.mark.skip(reason="hypothesis not installed")
    def test_hypothesis_patches_never_increase_diagnostics_or_touch_prose() -> None:
        pass


def test_patch_generation_capped_under_diagnostic_flood(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "target_guide.md").write_text("# Target\n", encoding="utf-8")
    lines = ["# Flood\n"] + [f"- [Item {i}](./target_guid.md)\n" for i in range(700)]
    (docs / "index.md").write_text("".join(lines), encoding="utf-8")

    cfg = load_config(docs)
    res = run_pipeline(cfg, write=False)
    proposals = generate_patches(res.site)
    assert len(proposals) == MAX_SUGGESTED_PATCHES
    assert format_unified_diffs(cfg, proposals)


def test_fix_preserves_crlf_no_eof_newline_and_refuses_readonly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import os

    if os.name != "posix" or os.geteuid() == 0:
        pytest.skip("POSIX non-root chmod read-only check")

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "good.md").write_text("# Good\n", encoding="utf-8")
    crlf_noeol = docs / "crlf_noeol.md"
    crlf_noeol.write_bytes(b"# CRLF\r\n\r\nSee [Good](goood.md)")

    rc_crlf = main(["fix", str(docs), "--write", "--force"])
    assert rc_crlf == 0
    capsys.readouterr()
    after_bytes = crlf_noeol.read_bytes()
    assert after_bytes == b"# CRLF\r\n\r\nSee [Good](good.md)"

    ro_file = docs / "readonly.md"
    ro_file.write_text("# RO\n\nSee [Good](goood.md)\n", encoding="utf-8")
    ro_file.chmod(0o444)
    try:
        rc_ro = main(["fix", str(docs), "--write", "--force"])
        assert rc_ro == 2
        assert "read-only" in capsys.readouterr().err
        assert "goood.md" in ro_file.read_text(encoding="utf-8")
    finally:
        ro_file.chmod(0o644)
