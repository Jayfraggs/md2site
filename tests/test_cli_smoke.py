"""Smoke tests for the md2site CLI skeleton."""

from __future__ import annotations

import subprocess
import sys

import pytest

from md2site import __version__
from md2site.cli import main


def test_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--version"])
    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    assert __version__ in captured.out
    assert captured.err == ""


def test_python_m_md2site_version() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "md2site", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert __version__ in proc.stdout


@pytest.mark.parametrize("command", ["init", "build", "check", "watch", "hook"])
def test_subcommand_stubs_exit_2_on_stderr(
    command: str, capsys: pytest.CaptureFixture[str]
) -> None:
    rc = main([command])
    assert rc == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.strip() == f"md2site {command}: not implemented yet"


@pytest.mark.parametrize(
    "argv",
    [
        ["init", "docs", "--force", "--with-skill"],
        [
            "build",
            "docs",
            "--config",
            "md2site.config.json",
            "--mode",
            "auto",
            "--out",
            "_site",
            "--strict",
            "--json",
            "--quiet",
            "--drafts",
        ],
        ["check", "docs", "--config", "md2site.config.json", "--strict", "--json"],
        [
            "watch",
            "docs",
            "--config",
            "md2site.config.json",
            "--host",
            "127.0.0.1",
            "--port",
            "9000",
            "--open",
        ],
        ["hook"],
    ],
)
def test_all_prd_flags_accepted(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(argv)
    assert rc == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert f"md2site {argv[0]}: not implemented yet" in captured.err


def test_unknown_flag_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--definitely-unknown-flag"])
    assert exc_info.value.code == 2
    captured = capsys.readouterr()
    assert captured.err != ""
