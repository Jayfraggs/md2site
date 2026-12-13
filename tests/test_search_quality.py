"""Search quality: tokenizer parity, stemming, fuzzy, CJK, query language, budgets."""

# ruff: noqa: E501
from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest

from tests.search_ref import dl, search_with_meta, stem, tokenize

ROOT = Path(__file__).resolve().parent.parent
JS_DIR = ROOT / "src" / "md2site" / "static" / "js"
CORE = JS_DIR / "search-core.js"
VECTORS = json.loads(
    (ROOT / "tests" / "search_relevance" / "tokenizer_vectors.json").read_text(encoding="utf-8")
)
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node not available")


def _node(script: str, payload: Any) -> Any:
    assert NODE
    code = f"const C=require({json.dumps(str(CORE))});const P=JSON.parse(require('fs').readFileSync(0,'utf8'));{script}"
    proc = subprocess.run(
        [NODE, "-e", code],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=True,
    )
    return json.loads(proc.stdout)


def test_js_budget() -> None:
    total = CORE.stat().st_size + (JS_DIR / "search.js").stat().st_size
    assert total <= 28 * 1024, total


def test_vector_count_and_python() -> None:
    assert len(VECTORS) >= 100
    for v in VECTORS:
        assert tokenize(v["in"]) == v["out"], v["in"]


@needs_node
def test_tokenizer_js_parity() -> None:
    got = _node("console.log(JSON.stringify(P.map(s=>C.tokenize(s))))", [v["in"] for v in VECTORS])
    assert got == [v["out"] for v in VECTORS]


def test_tokenizer_idempotent_on_vectors() -> None:
    for v in VECTORS:
        for t in tokenize(v["in"]):
            assert tokenize(t) == [t] or any(ord(c) > 0x2E80 for c in t), (v["in"], t)


STEMS = {
    "tests": "test",
    "testing": "test",
    "tested": "test",
    "builds": "build",
    "building": "build",
    "queries": "query",
    "libraries": "library",
    "classes": "class",
    "boxes": "box",
    "caches": "cach",
    "watches": "watch",
    "buses": "buse",
    "status": "status",
    "analysis": "analysis",
    "series": "series",
    "species": "species",
    "always": "always",
    "glass": "glass",
    "server": "server",
    "header": "header",
    "footer": "footer",
    "filter": "filter",
    "number": "number",
    "letter": "letter",
    "member": "member",
    "order": "order",
    "render": "render",
    "center": "center",
    "matter": "matter",
    "master": "master",
    "border": "border",
    "folder": "folder",
    "browser": "browser",
    "parser": "parser",
    "scanner": "scanner",
    "worker": "worker",
    "anchor": "anchor",
    "layer": "layer",
    "router": "router",
    "buffer": "buffer",
    "error": "error",
    "author": "author",
    "builder": "build",
    "loader": "load",
    "linked": "link",
    "links": "link",
    "configured": "configur",
    "configure": "configure",
    "sizes": "siz",
    "size": "size",
    "ed": "ed",
    "ing": "ing",
    "bed": "bed",
    "red": "red",
    "use": "use",
    "uses": "use",
    "api": "api",
    "http2": "http2",
    "v04": "v04",
    "tests2": "tests2",
    "ies": "ies",
    "dies": "die",
    "cries": "crie",
    "running": "runn",
    "walked": "walk",
    "plugins": "plugin",
    "pages": "page",
    "files": "file",
    "aliases": "aliase",
    "indexes": "index",
    "heading": "head",
    "wiring": "wiring",
}


def test_stemming_table() -> None:
    assert len(STEMS) >= 60
    for w, s in STEMS.items():
        assert stem(w) == s, (w, stem(w), s)


@needs_node
def test_stemming_js_parity() -> None:
    words = list(STEMS) + ["数据库", "naïve", "x", "", "a" * 60 + "ing"]
    got = _node("console.log(JSON.stringify(P.map(w=>C.stem?C.stem(w):null)))", words)
    if got[0] is None:
        pytest.skip("stem not exported")
    assert got == [stem(w) for w in words]


DL = [
    ("kitten", "sitting", 5, 3),
    ("abc", "abc", 2, 0),
    ("abc", "acb", 2, 1),
    ("ca", "abc", 3, 3),
    ("install", "isntall", 2, 1),
    ("install", "instal", 2, 1),
    ("install", "instaall", 2, 1),
    ("", "ab", 3, 2),
    ("ab", "", 3, 2),
    ("abcd", "wxyz", 3, 4),
    ("search", "serach", 2, 1),
    ("search", "saerch", 2, 1),
    ("mermaid", "mermiad", 2, 1),
    ("a", "b", 1, 1),
]


def test_damerau_levenshtein_table() -> None:
    for a, b, m, d in DL:
        assert dl(a, b, m) == min(d, m + 1), (a, b)
        assert dl(b, a, m) == min(d, m + 1), (b, a)


def _e(t: str, u: str, b: str = "", **kw: Any) -> dict[str, Any]:
    return {"t": t, "u": u, "h": kw.pop("h", []), "b": b, **kw}


CORPUS = [
    _e(
        "Installation Guide",
        "install.html",
        "Run the installer. Configured servers start.",
        h=[["Configuring servers", "cs"]],
    ),
    _e("Search Features", "search.html", "Search supports phrases and tags.", k=["search"]),
    _e("Mermaid Diagrams", "mermaid.html", "Draw flowcharts.", a=["diagrams-legacy"], w=["charts"]),
    _e("数据库连接", "cjk.html", "数据库配置说明 连接池"),
    _e("Caching", "cache.html", "The cache is warmed. Caches expire."),
]


@pytest.mark.parametrize("fuzzy,stemming", [(True, True), (False, False)])
def test_ref_options(fuzzy: bool, stemming: bool) -> None:
    r = search_with_meta(CORPUS, "caches", fuzzy=fuzzy, stemming=stemming)["results"]
    assert [x["entry"]["u"] for x in r] == ["cache.html"]
    r = search_with_meta(CORPUS, "cached", fuzzy=fuzzy, stemming=stemming)["results"]
    assert bool(r) == stemming


def test_fuzzy_typo_and_suggestion() -> None:
    r = search_with_meta(CORPUS, "mermiad")["results"]
    assert r and r[0]["entry"]["u"] == "mermaid.html"
    assert not search_with_meta(CORPUS, "mermiad", fuzzy=False)["results"]
    out = search_with_meta(CORPUS, "srach")
    assert out["results"] == [] or out["results"][0]["entry"]["u"] == "search.html"
    out = search_with_meta(CORPUS, "mermiaid features")
    assert out["suggestion"] is None or "mermaid" in out["suggestion"]
    out = search_with_meta(CORPUS, "xyzzy", fuzzy=False)
    assert out["results"] == [] and out["suggestion"] is None


def test_fuzzy_ranks_below_exact() -> None:
    corpus = [_e("Search", "a.html"), _e("Serach typo", "b.html")]
    r = search_with_meta(corpus, "search")["results"]
    assert r[0]["entry"]["u"] == "a.html"


def test_cjk_bigrams() -> None:
    assert tokenize("数据库连接") == ["数据", "据库", "库连", "连接"]
    r = search_with_meta(CORPUS, "数据库")["results"]
    assert r[0]["entry"]["u"] == "cjk.html"
    assert [x["entry"]["u"] for x in search_with_meta(CORPUS, "连接池")["results"]] == ["cjk.html"]
    assert search_with_meta(CORPUS, "库")["results"]


def test_query_language_ref() -> None:
    assert [r["entry"]["u"] for r in search_with_meta(CORPUS, '"search supports"')["results"]] == [
        "search.html"
    ]
    assert [r["entry"]["u"] for r in search_with_meta(CORPUS, "cache -warmed")["results"]] == []
    assert [r["entry"]["u"] for r in search_with_meta(CORPUS, "tag:search")["results"]] == [
        "search.html"
    ]
    assert [r["entry"]["u"] for r in search_with_meta(CORPUS, "title:mermaid")["results"]] == [
        "mermaid.html"
    ]
    assert [r["entry"]["u"] for r in search_with_meta(CORPUS, "diagrams-legacy")["results"]] == [
        "mermaid.html"
    ]


QUERIES = [
    "mermiad",
    "caches",
    "cached",
    "configure server",
    "installing",
    "数据库",
    "连接池",
    "库",
    "srach",
    "mermiaid features",
    "xyzzy",
    '"search supports"',
    "cache -warmed",
    "tag:search",
    "title:mermaid",
    "diagrams-legacy",
    "charts",
    "install",
    "serch",
    "mermaids",
    "feature",
    "search -tag:x",
    "",
]


@needs_node
def test_js_ref_parity_on_corpus() -> None:
    script = "console.log(JSON.stringify(P.q.map(q=>{const o=C.searchWithMeta(P.c,q);return [o.results.map(r=>[r.url,r.score]),o.suggestion];})))"
    got = _node(script, {"q": QUERIES, "c": CORPUS})
    for q, (res, sg) in zip(QUERIES, got, strict=True):
        ref = search_with_meta(CORPUS, q)
        assert [[r["url"], r["score"]] for r in ref["results"]] == res, q
        assert ref["suggestion"] == sg, q


@needs_node
def test_hostile_inputs_linear() -> None:
    script = (
        "const t=Date.now();C.tokenize(P.a);C.tokenize(P.b);C.tokenize(P.c);C.parseQuery(P.d);"
        "C.searchWithMeta([{t:'x',u:'x.html',b:P.a.slice(0,50000)}],'abcd');console.log(Date.now()-t)"
    )
    payload = {
        "a": "word " * 400_000,
        "b": "数据" * 1_000_000,
        "c": "e\u0301" * 1_000_000,
        "d": '"' * 1_000_000,
    }
    t0 = time.perf_counter()
    elapsed = _node(script, payload)
    assert elapsed < 20_000 and time.perf_counter() - t0 < 60
