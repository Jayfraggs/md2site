#!/usr/bin/env python3
"""Reference runner for fixture manifests (expected.json).

Usage:
    python run_manifest.py FIXTURE_DIR [--features tests/implemented_features.txt] [--only FEATURE ...] [--verbose]

* Copies FIXTURE_DIR/docs to a temp dir, writes md2site.config.json from each group's `config`,
  runs `python -m md2site build` and `python -m md2site check --json`, then evaluates every case.
* A case whose `feature` is not listed in --features is SKIPPED (so the suite can be green while
  features land one prompt at a time). Without --features everything runs.
* Cases with "tier": "could" report WARN instead of FAIL.
* Exit code 1 if any FAIL.

Agents: port this into pytest (tests/test_fixture_manifests.py), keeping the manifest format unchanged.
"""
from __future__ import annotations
import argparse, json, re, shutil, subprocess, sys, tempfile, posixpath
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, unquote


class _Anchors(HTMLParser):
    def __init__(self):
        super().__init__(); self.items = []; self._href = None; self._text = []
    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href"); self._text = []
    def handle_data(self, data):
        if self._href is not None: self._text.append(data)
    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.items.append((self._href, "".join(self._text).strip())); self._href = None


def out_path(rel: str) -> str:
    p = Path(rel)
    if p.suffix.lower() in (".md", ".markdown", ".mdx"):
        return str(p.with_suffix(".html")).replace("\\", "/")
    return rel


def scope_html(html: str, scope: str) -> str:
    if scope == "page":
        return html
    m = re.search(r"<article\b.*?</article>", html, re.S) or re.search(r"<main\b.*?</main>", html, re.S)
    return m.group(0) if m else html


def run(cmd, cwd=None):
    return subprocess.run([sys.executable, "-m", "md2site", *cmd], capture_output=True, text=True, cwd=cwd, timeout=300)


def eval_case(case, docs: Path, out: Path, diags: list[dict]):
    t = case["type"]
    if t == "diagnostics":
        got = [d for d in diags if not case.get("only_files") or any(d["file"].replace("\\", "/").endswith(f) for f in case["only_files"])]
        if "min_count" in case and len(diags) < case["min_count"]:
            return f"expected >= {case['min_count']} diagnostics, got {len(diags)}"
        if "contains_code" in case and not any(d["code"] == case["contains_code"] for d in diags):
            return f"no {case['contains_code']} diagnostic"
        if "absent" in case:
            normf = lambda f: f.replace("\\", "/").lstrip("./")
            for a in case["absent"]:
                hit = [d for d in diags if d["code"] == a["code"] and normf(d["file"]) == a["file"] and (a.get("line") is None or d.get("line") == a.get("line"))]
                if hit: return f"unexpected diagnostic {a['code']} at {a['file']}:{a.get('line')}: {hit[0]['message'][:90]}"
        if "expect" in case:
            norm = lambda f: f.replace("\\", "/").lstrip("./")
            actual = {(d["code"], norm(d["file"]), d.get("line")) for d in got}
            expected = {(e["code"], e["file"], e.get("line")) for e in case["expect"]}
            if case.get("exact") and actual != expected:
                return f"diagnostics differ.\n  missing: {sorted(expected - actual)}\n  extra:   {sorted(actual - expected)}"
            if not case.get("exact") and not expected <= actual:
                return f"missing diagnostics: {sorted(expected - actual)}"
            for e in case["expect"]:
                if "suggestion_contains" in e:
                    m = [d for d in got if d["code"] == e["code"] and norm(d["file"]) == e["file"] and d.get("line") == e.get("line")]
                    if not m or e["suggestion_contains"] not in (m[0].get("suggestion") or ""):
                        return f"suggestion for {e['code']} at {e['file']}:{e.get('line')} lacks {e['suggestion_contains']!r}"
        return None
    if t == "link":
        page = out / out_path(case["page"])
        if not page.exists(): return f"missing output page {page.name}"
        p = _Anchors(); p.feed(page.read_text(encoding="utf-8")); p.close()
        hits = [h for h, txt in p.items if txt == case["text"]]
        if not hits: return f"no <a> with text {case['text']!r}"
        href = hits[0]
        if "external_href" in case:
            return None if href == case["external_href"] else f"href {href!r} != {case['external_href']!r}"
        u = urlsplit(href)
        if u.scheme or href.startswith("/") or href.endswith("/"):
            return f"bad href shape {href!r} (scheme/root-absolute/trailing slash)"
        here = posixpath.dirname(out_path(case["page"]))
        target = out_path(case["page"]) if not u.path else posixpath.normpath(posixpath.join(here, unquote(u.path)))
        if target != case["target"]: return f"href {href!r} resolves to {target!r}, expected {case['target']!r}"
        if not (out / target).exists(): return f"target file {target!r} does not exist in output"
        if "fragment" in case and u.fragment != case["fragment"]: return f"fragment {u.fragment!r} != {case['fragment']!r}"
        if "query" in case and u.query != case["query"]: return f"query {u.query!r} != {case['query']!r}"
        return None
    if t == "html":
        page = out / out_path(case["page"])
        if not page.exists(): return f"missing output page {case['page']}"
        h = scope_html(page.read_text(encoding="utf-8"), case.get("scope", "article"))
        for s in case.get("contains", []):
            if s not in h: return f"missing substring {s!r}"
        for s in case.get("not_contains", []):
            if s in h: return f"unexpected substring {s!r}"
        for r in case.get("regex", []):
            if not re.search(r, h, re.S): return f"regex did not match: {r}"
        for s, n in case.get("count", {}).items():
            if h.count(s) != n: return f"count of {s!r} is {h.count(s)}, expected {n}"
        return None
    if t == "nav_order":
        page = out / out_path(case["page"])
        if not page.exists(): return f"missing output page {case['page']}"
        h = page.read_text(encoding="utf-8")
        m = re.search(r'<nav[^>]*aria-label="Documentation"[^>]*>.*?</nav>', h, re.S)
        if not m: return "no <nav aria-label=\"Documentation\"> found"
        p = _Anchors(); p.feed(m.group(0)); p.close()
        texts = [t for _, t in p.items]
        pos = []
        for lab in case["labels"]:
            if lab not in texts: return f"label {lab!r} not in sidebar (have {texts[:12]}...)"
            pos.append(texts.index(lab))
        if pos != sorted(pos): return f"sidebar order wrong: expected {case['labels']}, got order of first occurrences {sorted(case['labels'], key=lambda l: texts.index(l))}"
        return None
    if t == "search_index":
        import json as _json
        idx = out / "assets" / "search-index.js"
        if not idx.exists():
            idx = out / "assets" / "search-index-meta.js"
        if not idx.exists(): return "no search index emitted"
        raw = idx.read_text(encoding="utf-8")
        payload = raw[raw.index("=") + 1:].rstrip().rstrip(";")
        data = _json.loads(payload)
        strings = []
        def walk(x):
            if isinstance(x, str): strings.append(x)
            elif isinstance(x, dict): [walk(v) for v in x.values()]
            elif isinstance(x, (list, tuple)): [walk(v) for v in x]
        walk(data)
        blob = "\n".join(strings)
        for sub in case.get("contains", []):
            if sub not in blob: return f"search index lacks {sub!r}"
        for sub in case.get("not_contains", []):
            if sub in blob: return f"search index unexpectedly contains {sub!r}"
        return None
    if t == "files":
        for f in case.get("exists", []):
            if not (out / f).exists(): return f"missing output file {f}"
        for f in case.get("absent", []):
            if (out / f).exists(): return f"unexpected output file {f}"
        return None
    if t == "sitemap":
        sm = out / "sitemap.xml"
        if not sm.exists(): return "missing sitemap.xml"
        locs = [e.text for e in ET.parse(sm).getroot().iter() if e.tag.endswith("loc")]
        if not all(l.startswith(case["base"]) for l in locs): return "sitemap has loc outside base"
        for s in case.get("must_include", []):
            if not any(l.endswith(s) for l in locs): return f"sitemap lacks {s}"
        for s in case.get("must_exclude", []):
            if any(l.endswith(s) for l in locs): return f"sitemap should not list {s}"
        return None
    return f"unknown case type {t}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("fixture"); ap.add_argument("--features"); ap.add_argument("--only", nargs="*"); ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()
    fx = Path(a.fixture); man = json.loads((fx / "expected.json").read_text(encoding="utf-8"))
    implemented = None
    if a.features:
        implemented = {l.strip() for l in Path(a.features).read_text().splitlines() if l.strip() and not l.startswith("#")}
    counts = {"PASS": 0, "FAIL": 0, "SKIP": 0, "WARN": 0}
    for g in man["groups"]:
        with tempfile.TemporaryDirectory() as tmp:
            docs = Path(tmp) / "docs"; out = Path(tmp) / "out"
            shutil.copytree(fx / man["docs"], docs)
            (docs / "md2site.config.json").write_text(json.dumps(g["config"]), encoding="utf-8")
            b = run(["build", str(docs), "--out", str(out), "--quiet"])
            c = run(["check", str(docs), "--json"])
            try: diags = json.loads(c.stdout)["diagnostics"]
            except Exception: diags = []
            for case in g["cases"]:
                cid = case.get("id") or f"{case['type']}:{case.get('page', '')}:{case.get('text', '')}"
                feat = case.get("feature")
                if (implemented is not None and feat not in implemented) or (a.only and feat not in a.only):
                    status, msg = "SKIP", f"feature {feat!r} not implemented"
                else:
                    try: msg = eval_case(case, docs, out, diags)
                    except Exception as e: msg = f"runner error: {type(e).__name__}: {e}"
                    status = "PASS" if msg is None else ("WARN" if case.get("tier") == "could" else "FAIL")
                counts[status] += 1
                if a.verbose or status in ("FAIL", "WARN"):
                    print(f"[{status}] {fx.name}/{g['id']}/{cid}" + (f" -> {msg}" if msg else ""))
    print(f"\n{fx.name}: " + ", ".join(f"{k}={v}" for k, v in counts.items()))
    return 1 if counts["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
