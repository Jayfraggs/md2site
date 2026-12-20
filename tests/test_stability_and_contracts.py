"""Stabilization, schema, markup contract, CLI freeze, and supply-chain tests (Prompt 60)."""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from pathlib import Path

import pytest

import md2site
from md2site.cli import main
from md2site.components import COMPONENTS
from md2site.config import Config, default_config_dict
from md2site.config_schema import CONFIG_STABILITY, build_config_json_schema
from md2site.deprecations import DEPRECATIONS
from md2site.markdown import make_engine

_REPO_ROOT = Path(__file__).resolve().parent.parent


def test_public_python_api_surface() -> None:
    assert md2site.__all__ == ["__version__", "main"]
    assert isinstance(md2site.__version__, str)
    assert callable(md2site.main)


def test_config_schema_cli_and_file_parity(capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(["config-schema"])
    assert rc == 0
    cli_schema = json.loads(capsys.readouterr().out)
    file_schema = json.loads(
        (_REPO_ROOT / "docs" / "schema" / "config.schema.json").read_text(encoding="utf-8")
    )
    assert cli_schema == file_schema
    assert cli_schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert set(cli_schema["properties"]) == set(default_config_dict())
    for key in default_config_dict():
        assert key in CONFIG_STABILITY, f"Missing stability label for config key: {key}"
        assert cli_schema["properties"][key]["x-md2site-stability"] in {
            "stable",
            "experimental",
            "deprecated",
        }
    assert build_config_json_schema() == file_schema


def test_output_schemas_additive_only_against_snapshots() -> None:
    schema_dir = _REPO_ROOT / "docs" / "schema"
    snap_dir = schema_dir / ".snapshots"
    assert snap_dir.is_dir()
    for snap in sorted(snap_dir.glob("*.schema.json")):
        current_path = schema_dir / snap.name
        assert current_path.is_file(), f"Removed schema: {snap.name}"
        old = json.loads(snap.read_text(encoding="utf-8"))
        new = json.loads(current_path.read_text(encoding="utf-8"))
        old_props = set(old.get("properties", {}))
        new_props = set(new.get("properties", {}))
        assert old_props <= new_props, f"Removed properties in {snap.name}: {old_props - new_props}"


def test_markup_contract_goldens_and_lock() -> None:
    contracts_dir = _REPO_ROOT / "tests" / "contracts"
    lock_path = contracts_dir / "contracts.lock"
    assert lock_path.is_file()
    lock_entries: dict[str, str] = {}
    for line in lock_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, fname = line.split("  ", 1)
        lock_entries[fname] = digest

    cfg = Config(
        docs_dir=_REPO_ROOT / "docs", output_dir=_REPO_ROOT / "_site", repo_root=_REPO_ROOT
    )
    engine = make_engine(cfg)
    shipped = [c for c in sorted(COMPONENTS, key=lambda x: x.name) if c.status == "shipped"]
    assert len(lock_entries) == len(shipped)

    for comp in shipped:
        fname = f"{comp.name}.html"
        golden_path = contracts_dir / fname
        assert golden_path.is_file(), f"Missing contract golden: {fname}"
        expected = golden_path.read_text(encoding="utf-8")
        actual = engine.render(comp.example)
        assert actual == expected, f"Contract golden drifted for component {comp.name!r}"
        digest = hashlib.sha256(expected.encode("utf-8")).hexdigest()
        assert lock_entries[fname] == digest, f"contracts.lock mismatch for {fname}"


def test_cli_version_and_exit_codes(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--version"])
    assert exc_info.value.code == 0
    out = capsys.readouterr().out.strip()
    assert re.match(r"^md2site \d+\.\d+\.\d+", out), out

    with pytest.raises(SystemExit) as exc_bad:
        main(["nonexistent-subcommand"])
    assert exc_bad.value.code == 2


def test_deprecations_registry_well_formed() -> None:
    assert len(DEPRECATIONS) >= 1
    for entry in DEPRECATIONS:
        assert entry.surface in {"config", "config_value", "cli"}
        assert entry.old and entry.replacement and entry.since and entry.remove_not_before
        assert entry.old in entry.message and entry.replacement in entry.message


def test_runtime_dependencies_exact_five_with_upper_bounds() -> None:
    pyproject = tomllib.loads((_REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    deps = pyproject["project"]["dependencies"]
    assert len(deps) == 5, f"Expected exactly 5 runtime deps, got: {deps}"
    for dep in deps:
        assert "<" in dep, f"Runtime dependency missing upper bound: {dep}"


def test_repo_health_and_handoff_files_exist() -> None:
    required = [
        "SECURITY.md",
        "CONTRIBUTING.md",
        "CODE_OF_CONDUCT.md",
        "THIRD_PARTY_LICENSES.md",
        ".github/dependabot.yml",
        ".github/CODEOWNERS",
        ".github/PULL_REQUEST_TEMPLATE.md",
        "docs/stability.md",
        "docs/STATE.md",
        "docs/roadmap.md",
        "docs/non-goals.md",
        "docs/resuming-with-an-agent.md",
        "docs/history/README.md",
        "docs/schema/config.schema.json",
    ]
    for rel in required:
        assert (_REPO_ROOT / rel).is_file(), f"Missing required file: {rel}"
