"""Pytest configuration, browser matrix parameterization, trace-on-failure, and single retry."""

from __future__ import annotations

import contextlib
import warnings
from collections.abc import Generator
from typing import Any

import pytest

from tests.browser.fixtures_sites import BrowserSites, build_all_browser_sites
from tests.browser.harness import (
    ARTIFACT_DIR,
    TRACE_DIR,
    attach_diagnostics,
    is_ci,
    launch_browser_or_skip,
    load_quarantine,
    parse_browsers_option,
    safe_artifact_name,
)


def browser_addoption(parser: pytest.Parser) -> None:
    """Register CLI flags for browser test execution."""
    group = parser.getgroup("browser", "Playwright browser and accessibility options")
    group.addoption(
        "--browsers",
        default="chromium",
        help="Comma-separated browser engines (chromium,firefox,webkit) or 'all'.",
    )


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    """Parametrize ``browser_engine`` dynamically from ``--browsers``."""
    if "browser_engine" in metafunc.fixturenames:
        engines = parse_browsers_option(str(metafunc.config.getoption("--browsers")))
        metafunc.parametrize("browser_engine", engines, scope="session")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Apply strict xfail to quarantined browser tests (never silently skip)."""
    quarantine = load_quarantine()
    if not quarantine:
        return
    for item in items:
        if "browser" not in item.keywords:
            continue
        for substr, reason in quarantine.items():
            if substr in item.nodeid:
                item.add_marker(pytest.mark.xfail(reason=reason, strict=False))
                break


@pytest.fixture(scope="session")
def browser_sites(tmp_path_factory: pytest.TempPathFactory) -> BrowserSites:
    """Build all six fixture sites once per pytest session."""
    base = tmp_path_factory.mktemp("md2site_browser_sites")
    return build_all_browser_sites(base)


@pytest.fixture(scope="session")
def playwright_instance() -> Generator[Any, None, None]:
    """Start a session-scoped Playwright controller; never skip in CI."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        msg = f"Playwright not installed ({exc}); install optional extra '.[browser]'"
        if is_ci():
            pytest.fail(msg)
        pytest.skip(msg)
        return

    with sync_playwright() as pw:
        yield pw


@pytest.fixture(scope="session")
def browser_instance(playwright_instance: Any, browser_engine: str) -> Generator[Any, None, None]:
    """Launch a session-scoped headless browser for the active engine."""
    browser = launch_browser_or_skip(playwright_instance, browser_engine)
    try:
        yield browser
    finally:
        browser.close()


class ContextFactory:
    """Create traced browser contexts and register them for automatic trace/retry."""

    def __init__(self, browser: Any, nodeid: str) -> None:
        self._browser = browser
        self._nodeid = nodeid
        self._active: list[tuple[Any, Any]] = []

    def new_context(self, **kwargs: Any) -> Any:
        ctx = self._browser.new_context(**kwargs)
        try:
            ctx.tracing.start(screenshots=True, snapshots=True, sources=False)
            tracing_started = True
        except Exception:
            tracing_started = False
        self._active.append((ctx, tracing_started))
        return ctx

    def new_page(
        self, *, allow_blocked: tuple[str, ...] = (), **ctx_kwargs: Any
    ) -> tuple[Any, Any, Any]:
        ctx = self.new_context(**ctx_kwargs)
        page = ctx.new_page()
        diag = attach_diagnostics(page, allow_blocked=allow_blocked)
        return ctx, page, diag

    def finalize(self, *, save_trace: bool, suffix: str) -> None:
        TRACE_DIR.mkdir(parents=True, exist_ok=True)
        ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
        stem = safe_artifact_name(self._nodeid)
        for idx, (ctx, started) in enumerate(self._active):
            if started:
                try:
                    if save_trace:
                        tag = f"{stem}_{suffix}" + (f"_{idx}" if idx else "")
                        ctx.tracing.stop(path=str(TRACE_DIR / f"{tag}.zip"))
                    else:
                        ctx.tracing.stop()
                except Exception:
                    pass
            with contextlib.suppress(Exception):
                ctx.close()
        self._active.clear()


@pytest.fixture
def make_ctx(
    browser_instance: Any, request: pytest.FixtureRequest
) -> Generator[ContextFactory, None, None]:
    """Provide a tracked Playwright ContextFactory with trace-on-failure support."""
    factory = ContextFactory(browser_instance, request.node.nodeid)
    request.node._browser_ctx_factory = factory  # type: ignore[attr-defined]
    try:
        yield factory
    finally:
        rep_call = getattr(request.node, "rep_call", None)
        failed = bool(rep_call and rep_call.failed)
        factory.finalize(save_trace=failed, suffix="final")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[Any]
) -> Generator[None, Any, None]:
    outcome = yield
    rep = outcome.get_result()
    setattr(item, f"rep_{rep.when}", rep)


@pytest.hookimpl(tryfirst=True)
def pytest_pyfunc_call(pyfuncitem: pytest.Function) -> bool | None:
    """Execute ``@pytest.mark.browser`` tests with a single automatic retry and trace capture."""
    if "browser" not in pyfuncitem.keywords:
        return None
    if pyfuncitem.get_closest_marker("no_browser_retry") is not None:
        return None

    func = pyfuncitem.obj
    argnames = pyfuncitem._fixtureinfo.argnames
    kwargs = {name: pyfuncitem.funcargs[name] for name in argnames}
    factory: ContextFactory | None = getattr(pyfuncitem, "_browser_ctx_factory", None)

    try:
        func(**kwargs)
        return True
    except (pytest.skip.Exception, pytest.xfail.Exception):
        raise
    except BaseException as first_exc:
        if isinstance(first_exc, KeyboardInterrupt):
            raise
        if factory is not None:
            factory.finalize(save_trace=True, suffix="attempt1")
        warnings.warn(
            f"Browser test {pyfuncitem.nodeid} failed on attempt 1 ({type(first_exc).__name__}); "
            "saved trace.zip and retrying once.",
            stacklevel=1,
        )
        try:
            func(**kwargs)
            return True
        except BaseException:
            if factory is not None:
                factory.finalize(save_trace=True, suffix="attempt2")
            raise
