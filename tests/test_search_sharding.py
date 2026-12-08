"""Tests for search index sharding, meta budget at 1k pages, and 50-query parity."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.config import Config, SearchConfig


def _build_searchable_corpus(root: Path, *, num_pages: int = 120, body_repeat: int = 80) -> Path:
    docs = root / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    for i in range(num_pages):
        section = f"sec_{i % 10:02d}"
        sec_dir = docs / section
        sec_dir.mkdir(parents=True, exist_ok=True)
        fname = f"topic_{i:04d}.md"
        if i == 0:
            sec_dir = docs
            fname = "index.md"
        uniq_kw = f"kwalpha{i:04d}"
        shared_kw = f"cluster{i % 7}"
        body = (
            f"# Topic {i:04d} Title\n\n"
            f"## Overview {uniq_kw}\n\n"
            f"Documentation for component {shared_kw} and symbol {uniq_kw}.\n\n"
            + (
                f"Detailed runtime notes for topic {i:04d} with phrase {shared_kw} beta gamma.\n"
                * body_repeat
            )
        )
        (sec_dir / fname).write_text(body, encoding="utf-8")
    return docs


def test_small_site_below_threshold_stays_monolithic_and_html_clean(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Home\n\nSmall searchable site.\n", encoding="utf-8")
    (docs / "guide.md").write_text("# Guide\n\nShort guide page.\n", encoding="utf-8")

    cfg = Config(
        docs_dir=docs,
        output_dir=tmp_path / "_site",
        repo_root=tmp_path,
        search=SearchConfig(enabled=True, shard_threshold_bytes=400_000),
    )
    res = run_pipeline(cfg, write=True)
    assert not res.diagnostics
    assets = cfg.output_dir / "assets"
    assert (assets / "search-index.js").is_file()
    assert not (assets / "search-index-meta.js").exists()
    assert not (assets / "search-body-0.js").exists()
    index_html = (cfg.output_dir / "index.html").read_text(encoding="utf-8")
    assert 'data-search-enabled="true"' in index_html
    assert "data-search-sharded" not in index_html


def test_sharded_meta_size_under_150kb_at_1000_pages(tmp_path: Path) -> None:
    docs = _build_searchable_corpus(tmp_path, num_pages=1000, body_repeat=12)
    cfg = Config(
        docs_dir=docs,
        output_dir=tmp_path / "_site",
        repo_root=tmp_path,
        search=SearchConfig(enabled=True, shard_threshold_bytes=400_000),
    )
    res = run_pipeline(cfg, write=True)
    assert not res.diagnostics
    assets = cfg.output_dir / "assets"
    meta_file = assets / "search-index-meta.js"
    assert meta_file.is_file()
    assert not (assets / "search-index.js").exists()
    meta_bytes = meta_file.stat().st_size
    assert meta_bytes <= 150 * 1024, f"Meta index is {meta_bytes} bytes (> 150 KB)"
    shards = sorted(assets.glob("search-body-*.js"))
    assert len(shards) >= 2
    for shard in shards[:-1]:
        assert shard.stat().st_size <= 250 * 1024
    index_html = (cfg.output_dir / "index.html").read_text(encoding="utf-8")
    assert 'data-search-sharded="true"' in index_html


def test_max_index_bytes_applies_with_sharding(tmp_path: Path) -> None:
    docs = _build_searchable_corpus(tmp_path, num_pages=60, body_repeat=40)
    cfg = Config(
        docs_dir=docs,
        output_dir=tmp_path / "_site",
        repo_root=tmp_path,
        search=SearchConfig(
            enabled=True,
            max_index_bytes=80_000,
            shard_threshold_bytes=20_000,
        ),
    )
    run_pipeline(cfg, write=True)
    assets = cfg.output_dir / "assets"
    meta_file = assets / "search-index-meta.js"
    shards = sorted(assets.glob("search-body-*.js"))
    assert meta_file.is_file()
    assert shards
    total_payload_bytes = meta_file.stat().st_size + sum(s.stat().st_size for s in shards)
    assert total_payload_bytes <= 95_000


def test_50_query_search_parity_between_monolithic_and_sharded(tmp_path: Path) -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js not available")

    docs = _build_searchable_corpus(tmp_path / "src", num_pages=90, body_repeat=80)
    out_mono = tmp_path / "_site_mono"
    out_shard = tmp_path / "_site_shard"

    cfg_mono = Config(
        docs_dir=docs,
        output_dir=out_mono,
        repo_root=tmp_path,
        search=SearchConfig(enabled=True, shard_threshold_bytes=0),
    )
    cfg_shard = Config(
        docs_dir=docs,
        output_dir=out_shard,
        repo_root=tmp_path,
        search=SearchConfig(enabled=True, shard_threshold_bytes=50_000),
    )
    run_pipeline(cfg_mono, write=True)
    run_pipeline(cfg_shard, write=True)

    assert (out_mono / "assets" / "search-index.js").is_file()
    assert (out_shard / "assets" / "search-index-meta.js").is_file()
    assert len(list((out_shard / "assets").glob("search-body-*.js"))) >= 2

    queries = (
        [f"kwalpha{i:04d}" for i in range(0, 90, 4)]
        + [f"cluster{c}" for c in range(7)]
        + ["Detailed runtime", "Topic 0010", "beta gamma", "Overview", "topic 0042", "component"]
        + [f"runtime notes {k:04d}" for k in range(1, 30, 2)]
    )[:50]
    assert len(queries) == 50

    harness_js = r"""
const fs = require("fs");
const path = require("path");
const vm = require("vm");

function runSiteSearch(siteDir, sharded, queries) {
  function makeEl(tag) {
    const attrs = {};
    const listeners = {};
    const cls = new Set();
    const el = {
      tagName: tag.toUpperCase(),
      id: "",
      type: "",
      className: "",
      textContent: "",
      value: "",
      href: "",
      src: "",
      async: false,
      hidden: false,
      disabled: false,
      children: [],
      parentNode: null,
      offsetParent: {},
      classList: {
        add: (c) => cls.add(c),
        remove: (c) => cls.delete(c),
        toggle: (c, f) => (f ? cls.add(c) : cls.delete(c)),
        contains: (c) => cls.has(c),
      },
      setAttribute: (k, v) => { attrs[k] = String(v); },
      getAttribute: (k) => (k in attrs ? attrs[k] : null),
      removeAttribute: (k) => { delete attrs[k]; },
      appendChild: (child) => {
        child.parentNode = el;
        el.children.push(child);
        return child;
      },
      removeChild: (child) => {
        el.children = el.children.filter((c) => c !== child);
        child.parentNode = null;
      },
      get firstChild() { return el.children[0] || null; },
      addEventListener: (ev, fn) => { (listeners[ev] = listeners[ev] || []).push(fn); },
      dispatch: (ev, payload) => { (listeners[ev] || []).forEach((fn) => fn(payload || {})); },
      focus: () => {},
      select: () => {},
      scrollIntoView: () => {},
      querySelectorAll: (sel) => {
        if (sel === '[role="option"]') {
          return el.children.filter((c) => c.getAttribute("role") === "option");
        }
        return [];
      },
    };
    return el;
  }

  const openBtn = makeEl("button");
  openBtn.setAttribute("data-search-enabled", "true");
  if (sharded) openBtn.setAttribute("data-search-sharded", "true");

  const metaRoot = makeEl("meta");
  metaRoot.setAttribute("content", "./");

  const docListeners = {};
  const ctx = {
    window: null,
    document: {
      readyState: "complete",
      body: makeEl("body"),
      head: null,
      activeElement: null,
      createElement: makeEl,
      createDocumentFragment: () => makeEl("frag"),
      createTextNode: (t) => ({ nodeType: 3, textContent: String(t) }),
      getElementById: (id) => (id === "search-open" ? openBtn : null),
      querySelector: (sel) => {
        if (sel === 'meta[name="md2site-root"]') return metaRoot;
        if (sel === "[data-search-enabled]") return openBtn;
        return null;
      },
      addEventListener: (ev, fn) => { (docListeners[ev] = docListeners[ev] || []).push(fn); },
    },
  };
  ctx.document.head = {
    appendChild: (s) => {
      const fpath = path.join(siteDir, s.src);
      const code = fs.readFileSync(fpath, "utf-8");
      vm.runInContext(code, vmCtx);
      if (typeof s.onload === "function") s.onload();
    },
    removeChild: () => {},
  };
  ctx.window = ctx;
  const vmCtx = vm.createContext(ctx);

  const searchJs = fs.readFileSync(path.join(siteDir, "assets/search.js"), "utf-8");
  vm.runInContext(fs.readFileSync(path.join(siteDir, "assets/search-core.js"), "utf-8"), vmCtx);
  vm.runInContext(searchJs, vmCtx);

  openBtn.dispatch("click");
  const backdrop = ctx.document.body.children[0];
  const dialog = backdrop.children[0];
  const bar = dialog.children[1];
  const input = bar.children[1];
  const listEl = dialog.children[3];

  const out = {};
  for (const q of queries) {
    input.value = q;
    input.dispatch("input");
    out[q] = listEl.children.map((li) => li.children[0].href);
  }
  return out;
}

const args = JSON.parse(process.argv[1]);
const mono = runSiteSearch(args.mono, false, args.queries);
const sharded = runSiteSearch(args.shard, true, args.queries);
process.stdout.write(JSON.stringify({ mono, sharded }));
"""

    payload = json.dumps({"mono": str(out_mono), "shard": str(out_shard), "queries": queries})
    proc = subprocess.run(
        [node, "-e", harness_js, payload],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"Node harness failed:\n{proc.stderr}"
    data = json.loads(proc.stdout)
    assert data["mono"] == data["sharded"]
    # Verify non-trivial matches were returned across queries
    non_empty = sum(1 for v in data["mono"].values() if len(v) > 0)
    assert non_empty == len(queries)
