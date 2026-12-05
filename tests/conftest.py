"""Shared pytest options and fixtures for md2site tests."""

from __future__ import annotations

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    """Register the ``--update-golden`` flag for golden HTML snapshots."""
    parser.addoption(
        "--update-golden",
        action="store_true",
        default=False,
        help="Regenerate golden HTML files under tests/golden/.",
    )


@pytest.fixture
def update_golden(request: pytest.FixtureRequest) -> bool:
    """Return True when pytest was invoked with ``--update-golden``."""
    return bool(request.config.getoption("--update-golden"))
