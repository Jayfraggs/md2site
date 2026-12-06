"""Shared pytest options, fixtures, and stress reporting hooks for md2site tests."""

from __future__ import annotations

import pytest

from tests.stress.conftest import (
    stress_addoption,
    stress_sessionfinish,
    stress_terminal_summary,
)


def pytest_addoption(parser: pytest.Parser) -> None:
    """Register golden snapshot and stress suite CLI flags."""
    parser.addoption(
        "--update-golden",
        action="store_true",
        default=False,
        help="Regenerate golden HTML files under tests/golden/.",
    )
    stress_addoption(parser)


@pytest.fixture
def update_golden(request: pytest.FixtureRequest) -> bool:
    """Return True when pytest was invoked with ``--update-golden``."""
    return bool(request.config.getoption("--update-golden"))


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    stress_sessionfinish(session, exitstatus)


def pytest_terminal_summary(
    terminalreporter: pytest.TerminalReporter, exitstatus: int, config: pytest.Config
) -> None:
    stress_terminal_summary(terminalreporter, exitstatus, config)
