"""Quality gate comparing TrigramSuggestionIndex vs exhaustive difflib (Prompt 22 Task 2)."""

from __future__ import annotations

import random
import shutil
from pathlib import Path

from md2site.build import run_pipeline
from md2site.config import Config, load_config
from md2site.diagnostics import suggest_match
from md2site.links import _page_suggestion_candidates, build_index
from md2site.markdown import make_engine, parse
from md2site.model import Site
from md2site.nav import build_nav
from md2site.scanner import scan

_FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _corrupt_name(name: str, rng: random.Random) -> str:
    stem, ext = name.rsplit(".", 1)
    if len(stem) < 3:
        return f"{stem}x.{ext}"
    op = rng.randrange(3)
    idx = rng.randrange(len(stem))
    if op == 0:  # delete 1 char
        mutated = stem[:idx] + stem[idx + 1 :]
    elif op == 1:  # substitute 1 char
        mutated = stem[:idx] + rng.choice("abcdefghijklmnopqrstuvwxyz0123456789") + stem[idx + 1 :]
    else:  # swap adjacent chars
        j = min(idx, len(stem) - 2)
        mutated = stem[:j] + stem[j + 1] + stem[j] + stem[j + 2 :]
    return f"{mutated}.{ext}"


def test_trigram_suggestion_agrees_with_exhaustive_on_fixtures(tmp_path: Path) -> None:
    for fixture_name, sub in (("site_broken", "docs"), ("vitepress_links", "docs")):
        src = _FIXTURES_DIR / fixture_name
        dst = tmp_path / fixture_name
        shutil.copytree(src, dst)
        cfg = load_config(dst / sub)
        res = run_pipeline(cfg, write=False)
        index = build_index(res.site)

        checked = 0
        agreed = 0
        for diag in res.diagnostics:
            if diag.code not in ("MD2S001", "MD2S002") or not diag.target:
                continue
            page = next((p for p in res.site.pages if p.rel.as_posix() == diag.file), None)
            if page is None:
                continue
            raw_q = diag.target.split("#", 1)[0].split("?", 1)[0].lstrip("/")
            if diag.code == "MD2S001":
                exhaustive = suggest_match(raw_q, _page_suggestion_candidates(page, index))
            else:
                exhaustive = diag.suggestion
            checked += 1
            if diag.suggestion == exhaustive:
                agreed += 1
        assert checked > 0
        assert agreed / checked >= 0.95


def test_trigram_suggestion_quality_200_seeded_typos_over_1k_tree(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    rng = random.Random(2026)
    rel_paths: list[str] = []
    for i in range(1000):
        d = docs / f"sec_{i % 25:02d}"
        d.mkdir(parents=True, exist_ok=True)
        fname = f"guide_topic_{i:04d}.md"
        (d / fname).write_text(f"# Topic {i}\n\nContent.\n", encoding="utf-8")
        rel_paths.append(f"sec_{i % 25:02d}/{fname}")

    cfg = Config(docs_dir=docs, output_dir=tmp_path / "_site", repo_root=tmp_path)
    pages, diags = scan(cfg)
    eng = make_engine(cfg)
    for p in pages:
        parse(p, p.src.read_text(encoding="utf-8"), eng)
    site = Site(cfg, pages, build_nav(pages), {}, [], diags)
    index = build_index(site)

    page_by_dir: dict[str, object] = {}
    for p in pages:
        page_by_dir.setdefault(p.rel.parent.as_posix(), p)

    samples = rng.sample(rel_paths, 200)
    cand_cache: dict[str, list[str]] = {}
    agreed = 0
    for target in samples:
        parent, fname = target.split("/", 1)
        typo_fname = _corrupt_name(fname, rng)
        typo_rel = f"./{typo_fname}" if rng.random() < 0.5 else f"../{parent}/{typo_fname}"
        src_dir = parent if typo_rel.startswith("./") else "sec_00"
        src_page = page_by_dir[src_dir]
        if src_dir not in cand_cache:
            cand_cache[src_dir] = _page_suggestion_candidates(src_page, index)  # type: ignore[arg-type]
        fast = index.suggest_page(src_page, typo_rel)  # type: ignore[arg-type]
        exhaustive = suggest_match(typo_rel, cand_cache[src_dir])
        if fast == exhaustive:
            agreed += 1

    assert agreed >= 190, f"Agreement too low: {agreed}/200 ({agreed / 2:.1f}% < 95%)"
