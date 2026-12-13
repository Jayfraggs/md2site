"""Build the search-index corpora used by the relevance suite."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from md2site.build import run_pipeline
from md2site.config import Config, SearchConfig
from md2site.search import build_index

ROOT = Path(__file__).resolve().parent.parent.parent
CORPUS_DOCS = {
    "docs": ROOT / "docs",
    "mkdocs_syntax": ROOT / "tests" / "fixtures" / "mkdocs_syntax" / "docs",
    "cjk": ROOT / "tests" / "fixtures" / "cjk" / "docs",
}


def build_corpus(name: str, tmp: Path) -> list[dict[str, Any]]:
    docs = CORPUS_DOCS[name]
    cfg = Config(
        docs_dir=docs,
        output_dir=tmp / f"_site_{name}",
        repo_root=ROOT,
        search=SearchConfig(enabled=True),
    )
    result = run_pipeline(cfg, write=False)
    return build_index(result.site)
