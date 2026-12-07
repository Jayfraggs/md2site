"""Golden article-body HTML tests and build determinism/idempotence tests."""

from __future__ import annotations

import difflib
import hashlib
import random
import shutil
from pathlib import Path, PurePosixPath

import pytest

from md2site.build import run_pipeline
from md2site.config import load_config
from md2site.links import resolve_site
from md2site.markdown import make_engine, parse, render
from md2site.model import Site
from md2site.nav import build_nav
from md2site.scanner import scan

_FIXTURES_FULL = Path(__file__).resolve().parent / "fixtures" / "site_full"
_GOLDEN_DIR = Path(__file__).resolve().parent / "golden"

_GOLDEN_CASES: list[tuple[str, str]] = [
    ("index.md", "index.html"),
    ("01_guide/index.md", "01_guide_index.html"),
    ("01_guide/01_setup.md", "01_guide_01_setup.html"),
    ("01_guide/02_wikilinks.md", "01_guide_02_wikilinks.html"),
    ("02_legacy/README.md", "02_legacy_index.html"),
    ("02_legacy/café guide.md", "02_legacy_cafe_guide.html"),
]


def _render_site_bodies(repo_copy: Path) -> dict[str, str]:
    cfg = load_config(repo_copy / "docs")
    pages, diags = scan(cfg)
    eng = make_engine(cfg)
    for page in pages:
        text = page.src.read_bytes().decode("utf-8-sig", errors="replace")
        parse(page, text, eng)
    site = Site(
        config=cfg,
        pages=pages,
        nav=build_nav(pages),
        by_rel={p.rel: p for p in pages},
        assets=[],
        diagnostics=diags,
    )
    resolve_site(site)
    return {p.rel.as_posix(): render(p, eng).replace("\r\n", "\n") for p in site.pages}


@pytest.mark.parametrize(("rel_md", "golden_name"), _GOLDEN_CASES)
def test_golden_article_bodies(
    rel_md: str,
    golden_name: str,
    tmp_path: Path,
    update_golden: bool,
) -> None:
    repo_copy = tmp_path / "site_full"
    shutil.copytree(_FIXTURES_FULL, repo_copy)
    bodies = _render_site_bodies(repo_copy)
    actual = bodies[rel_md]

    golden_path = _GOLDEN_DIR / golden_name
    if update_golden:
        _GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
        golden_path.write_text(actual, encoding="utf-8")
        return

    assert golden_path.is_file(), (
        f"Missing golden file {golden_path}; run pytest --update-golden to generate."
    )
    expected = golden_path.read_text(encoding="utf-8").replace("\r\n", "\n")
    if actual != expected:
        diff = "".join(
            difflib.unified_diff(
                expected.splitlines(keepends=True),
                actual.splitlines(keepends=True),
                fromfile=f"golden/{golden_name}",
                tofile=f"actual/{rel_md}",
            )
        )
        pytest.fail(f"Golden mismatch for {rel_md}:\n{diff}")


def _tree_hashes(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".md2site-cache" not in p.relative_to(root).parts
    }


def test_determinism_twice_and_shuffled_creation_order(tmp_path: Path) -> None:
    # 1. Build twice + resolve twice
    repo_a = tmp_path / "repo_a"
    shutil.copytree(_FIXTURES_FULL, repo_a)
    cfg_a = load_config(repo_a / "docs")
    res1 = run_pipeline(cfg_a, write=True)
    hashes1 = _tree_hashes(cfg_a.output_dir)

    res2 = run_pipeline(cfg_a, write=True)
    assert res2.written_files == []
    hashes2 = _tree_hashes(cfg_a.output_dir)
    assert hashes1 == hashes2

    diags_before = list(res1.site.diagnostics)
    resolve_site(res1.site)
    assert res1.site.diagnostics == diags_before

    # 2. Recreate docs in shuffled order -> byte-identical output
    repo_b = tmp_path / "repo_b"
    repo_b.mkdir()
    src_files = [p for p in _FIXTURES_FULL.rglob("*") if p.is_file()]
    rng = random.Random(42)
    rng.shuffle(src_files)
    for src_file in src_files:
        rel = src_file.relative_to(_FIXTURES_FULL)
        dest = repo_b / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(src_file.read_bytes())

    cfg_b = load_config(repo_b / "docs")
    run_pipeline(cfg_b, write=True)
    assert _tree_hashes(cfg_b.output_dir) == hashes1
    assert PurePosixPath("index.html").as_posix() in hashes1
