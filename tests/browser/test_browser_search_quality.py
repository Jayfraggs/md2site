"""Chromium search quality: DOM/ref parity for curated queries, latency, non-blocking load."""

from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any

import pytest

from md2site.build import run_pipeline
from md2site.config import Config, SearchConfig
from tests.browser.plugin import ContextFactory
from tests.search_ref import search_entries as ref_search_entries
from tests.search_relevance.corpora import CORPUS_DOCS, ROOT
from tests.test_search_sharding import _build_searchable_corpus

pytestmark = pytest.mark.browser

QUERIES = json.loads(
    (Path(__file__).resolve().parent.parent / "search_relevance" / "queries.json").read_text(
        encoding="utf-8"
    )
)


def _build(name: str, tmp: Path) -> Path:
    out = tmp / f"site_{name}"
    cfg = Config(
        docs_dir=CORPUS_DOCS[name],
        output_dir=out,
        repo_root=ROOT,
        search=SearchConfig(enabled=True),
    )
    run_pipeline(cfg, write=True)
    return out


@pytest.mark.parametrize("corpus", ["cjk", "mkdocs_syntax", "docs"])
def test_curated_queries_dom_matches_reference(
    corpus: str,
    browser_engine: str,
    make_ctx: ContextFactory,
    tmp_path: Path,
) -> None:
    _ = browser_engine
    out = _build(corpus, tmp_path)
    _, page, _ = make_ctx.new_page(viewport={"width": 1280, "height": 800})
    page.goto((out / "index.html").as_uri(), wait_until="load")
    page.keyboard.press("Control+k")
    inp = page.locator("#search-input")
    inp.wait_for(state="visible", timeout=3000)
    page.wait_for_function("Array.isArray(window.__MD2SITE_INDEX__)")
    entries: list[dict[str, Any]] = page.evaluate("window.__MD2SITE_INDEX__")
    qs = [q["query"] for q in QUERIES if q["corpus"] == corpus]
    assert qs
    for q in qs:
        inp.fill(q)
        dom = page.evaluate(
            """() => Array.from(document.querySelectorAll('#search-results a.search-result-link'))
                .slice(0, 3).map(a => a.getAttribute('href').replace(/^(\\.\\/|\\.\\.\\/)+/, ''))"""
        )
        exp = [r["url"] for r in ref_search_entries(entries, q, limit=10)[:3]]
        assert dom == exp, q


def test_zero_results_did_you_mean_slash_a11y_and_privacy(
    browser_engine: str, make_ctx: ContextFactory, tmp_path: Path
) -> None:
    _ = browser_engine
    out = _build("mkdocs_syntax", tmp_path)
    _, page, _ = make_ctx.new_page(viewport={"width": 1280, "height": 800})
    page.goto((out / "index.html").as_uri(), wait_until="load")

    # Typing '/' inside an editable input must NOT hijack focus or open search
    page.evaluate(
        "() => { const i = document.createElement('input');"
        " i.id = 'probe-inp'; document.body.prepend(i); }"
    )
    probe = page.locator("#probe-inp")
    probe.click()
    page.keyboard.type("/")
    assert probe.input_value() == "/"
    assert page.locator(".search-modal").count() == 0

    # Pressing '/' outside editable targets opens search
    page.evaluate("() => document.activeElement && document.activeElement.blur()")
    page.keyboard.press("/")
    inp = page.locator("#search-input")
    inp.wait_for(state="visible", timeout=3000)
    page.wait_for_function("Array.isArray(window.__MD2SITE_INDEX__)")

    inp.fill("admonitoin zzzzqq")
    page.wait_for_timeout(100)
    assert page.locator("#search-results a.search-result-link").count() == 0

    inp.fill("unterminatd")
    page.wait_for_timeout(100)
    assert page.locator("#search-results a.search-result-link").count() >= 1
    status = page.locator("#search-status")
    assert status.get_attribute("aria-live") == "polite"
    assert "result" in status.inner_text()

    # Privacy: no queries persisted in localStorage or sessionStorage
    assert page.evaluate("() => localStorage.length + sessionStorage.length") == 0


def test_4000_page_latency_and_non_blocking_shards(
    browser_engine: str, make_ctx: ContextFactory, tmp_path: Path
) -> None:
    _ = browser_engine
    docs = _build_searchable_corpus(tmp_path / "src", num_pages=4000, body_repeat=3)
    out = tmp_path / "site_4000"
    cfg = Config(
        docs_dir=docs,
        output_dir=out,
        repo_root=tmp_path,
        search=SearchConfig(enabled=True, shard_threshold_bytes=50_000),
    )
    run_pipeline(cfg, write=True)
    _, page, _ = make_ctx.new_page(viewport={"width": 1280, "height": 800})
    page.add_init_script(
        "window.__LT__=[];try{new PerformanceObserver(l=>{for(const e of l.getEntries())"
        "window.__LT__.push(e.duration)}).observe({entryTypes:['longtask']})}catch(e){}"
    )
    page.goto((out / "index.html").as_uri(), wait_until="load")
    page.keyboard.press("Control+k")
    inp = page.locator("#search-input")
    inp.wait_for(state="visible", timeout=3000)
    page.wait_for_function("Array.isArray(window.__MD2SITE_INDEX__)", timeout=3000)
    page.keyboard.press("Escape")
    # Warm-cache open -> query -> first meta result time inside browser
    first_meta_ms: float = page.evaluate(
        """() => {
            const t0 = performance.now();
            document.getElementById('search-open').click();
            const inp = document.getElementById('search-input');
            inp.value = 'topic 0042';
            inp.dispatchEvent(new Event('input', {bubbles: true}));
            return document.querySelectorAll('#search-results a').length >= 1
                ? (performance.now() - t0) : 9999;
        }"""
    )
    assert first_meta_ms <= 150, first_meta_ms
    inp.fill("")

    for ch in "kwalpha0042":  # type while shards are still loading
        page.keyboard.type(ch)
        page.wait_for_timeout(15)
    page.wait_for_function(
        "window.__MD2SITE_META__ && window.__MD2SITE_SHARDS__ && "
        "Object.keys(window.__MD2SITE_SHARDS__).length >= window.__MD2SITE_META__.shards",
        timeout=60000,
    )
    page.wait_for_timeout(500)
    longtasks: list[float] = page.evaluate("window.__LT__")
    times: list[float] = page.evaluate(
        """() => {
            const C = window.__MD2SITE_SEARCH_CORE__, ix = window.__MD2SITE_INDEX__;
            const qs = ['cluster3','overview','topic 0042','kwalpha0100','runtime notes',
              'clustr4','symbol kwalpha2000','beta gamma','component cluster1','topic 3999'];
            C.searchWithMeta(ix, 'warm');
            const out = [];
            for (let r = 0; r < 4; r++) for (const q of qs) {
              const t = performance.now(); C.searchWithMeta(ix, q); out.push(performance.now() - t);
            }
            return out;
        }"""
    )
    med = statistics.median(times)
    p95 = sorted(times)[int(len(times) * 0.95) - 1]
    assert med <= 30, (med, p95)
    assert p95 <= 80, (med, p95)
    assert max(longtasks, default=0) <= 250, longtasks
