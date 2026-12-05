"""Smoke tests for the md2site CLI parser, --version, --help, and hook stub."""

from __future__ import annotations

import subprocess
import sys

import pytest

from md2site import __version__
from md2site.cli import build_parser, main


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


def test_help_includes_examples(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])
    assert exc_info.value.code == 0
    out = capsys.readouterr().out
    assert "md2site init" in out
    assert "md2site build" in out
    assert "md2site check" in out
    assert "md2site watch" in out


def test_hook_empty_stdin_exits_0_silently(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import io

    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    rc = main(["hook"])
    assert rc == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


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
def test_all_prd_flags_accepted(argv: list[str]) -> None:
    parser = build_parser()
    ns = parser.parse_args(argv)
    assert ns.command == argv[0]


def test_unknown_flag_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--definitely-unknown-flag"])
    assert exc_info.value.code == 2
    captured = capsys.readouterr()
    assert captured.err != ""
