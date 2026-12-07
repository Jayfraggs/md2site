"""Session fixture sites for tests/browser/."""

from __future__ import annotations

import pytest

from tests.browser.fixtures_sites import BrowserSites, build_all_browser_sites


@pytest.fixture(scope="session")
def browser_sites(tmp_path_factory: pytest.TempPathFactory) -> BrowserSites:
    """Build all six fixture sites once per pytest session."""
    base = tmp_path_factory.mktemp("md2site_browser_sites")
    return build_all_browser_sites(base)
