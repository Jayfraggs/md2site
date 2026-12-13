"""Curated relevance suite (ratchet) and JS/Python scorer parity over real corpora."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.search_ref import search_entries
from tests.search_relevance.corpora import CORPUS_DOCS, build_corpus

REL = Path(__file__).resolve().parent / "search_relevance"
QUERIES = json.loads((REL / "queries.json").read_text(encoding="utf-8"))
BASELINE = json.loads((REL / "baseline.json").read_text(encoding="utf-8"))
CORE = Path(__file__).resolve().parent.parent / "src/md2site/static/js/search-core.js"
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(NODE is None, reason="node not available")

_JS = (
    f"const C=require({json.dumps(str(CORE))});"
    "const P=JSON.parse(require('fs').readFileSync(0,'utf8'));"
    "console.log(JSON.stringify(P.qs.map(x=>C.searchWithMeta(P.c[x.corpus],x.query,{limit:10})"
    ".results.map(r=>r.url))))"
)


@pytest.fixture(scope="module")
def corpora(tmp_path_factory: pytest.TempPathFactory) -> dict[str, list[dict[str, Any]]]:
    tmp = tmp_path_factory.mktemp("rel")
    return {name: build_corpus(name, tmp) for name in sorted(CORPUS_DOCS)}


def _js_results(
    corpora: dict[str, list[dict[str, Any]]], qs: list[dict[str, Any]]
) -> list[list[str]]:
    assert NODE
    proc = subprocess.run(
        [NODE, "-e", _JS],
        input=json.dumps({"qs": qs, "c": corpora}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=120,
    )
    out: list[list[str]] = json.loads(proc.stdout)
    return out


def test_query_set_shape() -> None:
    assert len(QUERIES) >= 80
    cats = {q["category"] for q in QUERIES}
    assert {
        "title",
        "prefix",
        "typo",
        "stem",
        "phrase",
        "field",
        "negation",
        "cjk",
        "heading",
        "diacritics",
        "multiword",
        "tag_alias",
    } <= cats
    assert {q["corpus"] for q in QUERIES} == set(CORPUS_DOCS)


def test_relevance_ratchet(corpora: dict[str, list[dict[str, Any]]]) -> None:
    results = _js_results(corpora, QUERIES)
    n = len(QUERIES)
    top1 = top3 = 0
    mrr = 0.0
    misses = []
    forbidden = []
    for q, urls in zip(QUERIES, results, strict=True):
        pages = [u.split("#")[0] for u in urls]
        expected = set(q["expect_top3"])
        ranks = [i + 1 for i, p in enumerate(pages) if p in expected]
        rank = ranks[0] if ranks else None
        top1 += rank == 1
        top3 += rank is not None and rank <= 3
        mrr += 1 / rank if rank else 0.0
        if rank is None or rank > 3:
            misses.append((q["query"], q["expect_top3"], pages[:3]))
        must_not = set(q.get("must_not_include") or [])
        bad = [p for p in pages[:10] if p in must_not]
        if bad:
            forbidden.append((q["query"], bad))
    assert not misses, misses
    assert not forbidden, forbidden
    assert top3 / n >= 0.95
    assert top1 / n >= 0.85
    assert mrr / n >= 0.9
    # ratchet: never regress below the committed baseline (minus rounding slack)
    assert top1 / n >= BASELINE["top1"] - 0.005
    assert top3 / n >= BASELINE["top3"] - 0.005
    assert mrr / n >= BASELINE["mrr"] - 0.005


def test_js_python_parity_on_queries(corpora: dict[str, list[dict[str, Any]]]) -> None:
    subset = [q for q in QUERIES if q["corpus"] != "docs"] + [
        q for q in QUERIES if q["corpus"] == "docs"
    ][:6]
    js = _js_results(corpora, subset)
    for q, urls in zip(subset, js, strict=True):
        ref = [r["url"] for r in search_entries(corpora[q["corpus"]], q["query"], limit=10)]
        assert urls == ref, q["query"]
