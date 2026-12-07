"""Session-cached fixture sites built once for Playwright browser and a11y tests."""

from __future__ import annotations

import dataclasses
import shutil
from dataclasses import dataclass
from pathlib import Path

from md2site.build import run_pipeline
from md2site.config import Config, SearchConfig, load_config

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DOCS_DIR = _REPO_ROOT / "docs"
_MKDOCS_FIXTURE_DOCS = _REPO_ROOT / "tests" / "fixtures" / "mkdocs_syntax" / "docs"


@dataclass(frozen=True)
class BrowserSites:
    """Output directories for all session-cached test sites."""

    docs_out: Path
    mkdocs_out: Path
    sharded_out: Path
    windowed_out: Path
    math_out: Path
    rich_out: Path
    nav_import_out: Path


def _write_file(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build_sharded_site(root: Path) -> Path:
    docs = root / "sharded_src" / "docs"
    out = root / "sharded_out"
    docs.mkdir(parents=True, exist_ok=True)

    topics = [
        ("networking", "sockets", "Packet inspection and TLS handshake diagnostics"),
        ("storage", "btree", "Page cache eviction and write-ahead logging internals"),
        ("scheduler", "worksteal", "Fiber queue balancing across multi-core workers"),
        ("compiler", "ssa", "Dominator tree construction and dead code elimination"),
        ("security", "sandbox", "Capability tokens and seccomp syscall filtering"),
    ]
    filler = (
        "Static documentation compilation preserves deterministic relative URLs over file:// "
        "without external network requests, ES modules, or dynamic fetch calls. "
    ) * 4

    lines_links = [f"- [Topic Page {i:04d}](page_{i:04d}.md)" for i in range(0, 1000, 100)]
    _write_file(
        docs / "index.md",
        "# Sharded Search Hub\n\n"
        "Search landing hub covering **AlphaZuluBeacon** baseline indexing.\n\n"
        "## Quick Links\n\n" + "\n".join(lines_links) + "\n\n" + filler,
    )

    # Plant distinct tokens across 1,000 pages (~650 KB body -> >= 3 search-body-N.js shards).
    for i in range(1, 1000):
        t_slug, h_slug, h_desc = topics[i % len(topics)]
        special_heading = ""
        special_body = ""
        tags_line = f"tags: [{t_slug}]"
        if i == 50:
            special_body = "Unique shard zero needle **ShardZeroCobaltToken**. "
            tags_line = f"tags: [{t_slug}, shard-zero]"
        elif i == 420:
            special_body = "Unique shard one needle **ShardOneAmberSignal**. "
            tags_line = f"tags: [{t_slug}, shard-one]"
        elif i == 880:
            special_body = "Unique shard two needle **ShardTwoEmeraldMarker**. "
            special_heading = "\n### Emerald SubAnchor\n\nAnchored details.\n"
            tags_line = f"tags: [{t_slug}, shard-two, emerald]"
        elif i == 250:
            special_body = "Exact tiebreak token `quantum` vs quantized physics. "

        _write_file(
            docs / f"page_{i:04d}.md",
            f"---\ntitle: Page {i:04d} {t_slug.title()}\n{tags_line}\n---\n\n"
            f"# Page {i:04d} {t_slug.title()}\n\n"
            f"## {h_slug.title()} Guide {i:04d}\n\n"
            f"{h_desc}. {special_body}{filler}\n"
            f"{special_heading}",
        )

    cfg = Config(
        site_title="Sharded Search Site",
        docs_dir=docs,
        output_dir=out,
        repo_root=root / "sharded_src",
        search=SearchConfig(
            enabled=True,
            body_chars=700,
            max_index_bytes=0,
            shard_threshold_bytes=200_000,
        ),
    )
    res = run_pipeline(cfg, write=True)
    assert not any(d.level == "error" for d in res.diagnostics)
    meta_js = out / "assets" / "search-index-meta.js"
    shards = sorted((out / "assets").glob("search-body-*.js"))
    assert meta_js.exists(), "Expected sharded search-index-meta.js to be emitted"
    assert len(shards) >= 2, f"Expected >= 2 search body shards, found {len(shards)}"
    return out


def _build_windowed_site(root: Path) -> Path:
    docs = root / "windowed_src" / "docs"
    out = root / "windowed_out"
    docs.mkdir(parents=True, exist_ok=True)

    _write_file(
        docs / "index.md",
        "# Windowed Navigation Root\n\n"
        "See [Alpha Leaf](alpha/sub/leaf.md), [Beta Hub](beta/index.md), "
        "and [Flat Section](flat300/p000.md).\n",
    )

    # Active and collapsed nested branches (~110 pages total)
    _write_file(docs / "alpha" / "index.md", "# Alpha Section\n\n[Sub](sub/leaf.md)\n")
    _write_file(
        docs / "alpha" / "sub" / "leaf.md",
        "# Alpha Deep Leaf\n\nTesting lazy loading of collapsed sibling branches.\n",
    )
    _write_file(docs / "beta" / "index.md", "# Beta Section\n\n[Beta Leaf](deep/entry.md)\n")
    _write_file(
        docs / "beta" / "deep" / "entry.md",
        "# Beta Deep Entry\n\nReached after expanding Beta in nav-tree.js.\n",
    )
    for k in range(106):
        _write_file(
            docs / "gamma" / f"g_{k:03d}.md",
            f"# Gamma {k:03d}\n\nBranch page {k:03d}.\n",
        )

    # One flat 300-page directory WITHOUT index.md so synthetic index + "... more" link render.
    for j in range(300):
        _write_file(
            docs / "flat300" / f"p{j:03d}.md",
            f"# Flat Page {j:03d}\n\nEntry {j:03d} in flat 300-page folder.\n",
        )

    cfg = Config(
        site_title="Windowed Nav Site",
        docs_dir=docs,
        output_dir=out,
        repo_root=root / "windowed_src",
        nav_mode="windowed",
        nav_window_threshold=150,
        nav_sibling_limit=50,
    )
    res = run_pipeline(cfg, write=True)
    assert not any(d.level == "error" for d in res.diagnostics)
    assert (out / "assets" / "nav-data.js").exists()
    assert (out / "flat300" / "index.html").exists()
    return out


def _build_math_site(root: Path) -> Path:
    docs = root / "math_src" / "docs"
    out = root / "math_out"
    docs.mkdir(parents=True, exist_ok=True)

    wide_sum = " + ".join(f"x_{{{i}}}^{{2}}" for i in range(1, 70))
    _write_file(
        docs / "index.md",
        "# Mathematical Expressions\n\n"
        "Inline formula $E = mc^2$ appears mid-sentence with normal text baseline alignment, "
        "followed by $\\alpha_k + \\beta_k = \\gamma_k$ inline.\n\n"
        "Centred display formula:\n\n"
        "$$\n\\nabla \\cdot \\mathbf{E} = \\frac{\\rho}{\\varepsilon_0}\n$$\n\n"
        "Wide scrollable display formula:\n\n"
        f"$$\nS_N = {wide_sum}\n$$\n\n"
        "See [Plain Page](plain.md).\n",
    )
    _write_file(docs / "plain.md", "# Plain Page\n\nNo math on this page.\n")

    cfg = Config(
        site_title="Math Corpus Site",
        docs_dir=docs,
        output_dir=out,
        repo_root=root / "math_src",
    )
    res = run_pipeline(cfg, write=True)
    assert not any(d.level == "error" for d in res.diagnostics)
    return out


def _build_rich_site(root: Path) -> Path:
    docs = root / "rich_src" / "docs"
    out = root / "rich_out"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "assets").mkdir()

    _write_file(
        docs / "assets" / "diagram.svg",
        '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="160">'
        '<rect width="320" height="160" fill="#7c3aed"/>'
        '<text x="20" y="90" fill="#ffffff" font-size="20">System Diagram</text></svg>\n',
    )
    _write_file(
        docs / "assets" / "badge.svg",
        '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="32">'
        '<rect width="80" height="32" fill="#0ea5e9"/></svg>\n',
    )

    _write_file(
        docs / "index.md",
        "---\ntitle: Rich UI Showcase\ntags: [ui, browser]\n---\n\n"
        "# Rich UI Showcase\n\n"
        "Welcome to [Other Page](other.md) and [Deep Nested](deep/nested/page.md).\n\n"
        "## Callouts\n\n"
        "> [!NOTE]\n> Informational note.\n\n"
        "> [!TIP]\n> Helpful tip.\n\n"
        "> [!IMPORTANT]\n> Important detail.\n\n"
        "> [!WARNING]\n> Careful warning.\n\n"
        "> [!CAUTION]\n> Critical caution.\n\n"
        "## Synchronized Tabs\n\n"
        '=== "Linux"\n    Linux setup steps A.\n\n'
        '=== "macOS"\n    macOS setup steps A.\n\n'
        '=== "Windows"\n    Windows setup steps A.\n\n'
        "Intermediate paragraph.\n\n"
        '=== "Linux"\n    Linux verify command B.\n\n'
        '=== "macOS"\n    macOS verify command B.\n\n'
        '=== "Windows"\n    Windows verify command B.\n\n'
        "## Code With Line Numbers\n\n"
        '```python linenums="1" hl_lines="2" title="hello.py"\n'
        "def greet(name: str) -> str:\n"
        '    return f"Hello, {name}!"\n'
        'print(greet("world"))\n'
        "```\n\n"
        "## Images & Lightbox\n\n"
        "![Architecture diagram alt text](assets/diagram.svg)\n\n"
        "[![Linked badge image](assets/badge.svg)](other.md)\n\n"
        '<img src="assets/badge.svg" alt="Disabled lightbox" class="no-lightbox">\n\n'
        "## Mermaid Diagram\n\n"
        "```mermaid\nflowchart LR\n  Source[Markdown] --> Build[HTML]\n  Build --> Offline[file://]\n```\n",
    )
    _write_file(
        docs / "other.md",
        "---\ntitle: Other Referenced Page\ntags: [ui]\n---\n\n"
        "# Other Referenced Page\n\n"
        "Links back to [Rich UI Showcase](index.md).\n",
    )
    _write_file(
        docs / "deep" / "nested" / "page.md",
        "# Deep Nested Page\n\n"
        "![Deep image](../../assets/diagram.svg)\n\n"
        "Back [Home](../../index.md).\n",
    )
    _write_file(
        docs.parent / "snippets" / "greet.rs",
        'fn main() {\n    println!("Included from snippet");\n}\n',
    )
    _write_file(
        docs / "mdx_guide.mdx",
        "---\n"
        "title: MDX Guide\n"
        "---\n\n"
        "import Tabs from '@theme/Tabs';\n"
        "import TabItem from '@theme/TabItem';\n\n"
        "# MDX Guide\n\n"
        "<Badge text='v2' />\n\n"
        "<Tabs>\n"
        '  <TabItem value="npm" label="npm">\n\n'
        "  ```bash\n"
        "  npm install md2site\n"
        "  ```\n\n"
        "  </TabItem>\n"
        '  <TabItem value="yarn" label="yarn">\n\n'
        "  ```bash\n"
        "  yarn add md2site\n"
        "  ```\n\n"
        "  </TabItem>\n"
        "</Tabs>\n\n"
        "```rust\n"
        "{{#include ../snippets/greet.rs}}\n"
        "```\n",
    )

    cfg = Config(
        site_title="Rich UI Site",
        site_url="https://rich.example.com/",
        docs_dir=docs,
        output_dir=out,
        repo_root=root / "rich_src",
        backlinks=True,
        lightbox=True,
    )
    res = run_pipeline(cfg, write=True)
    assert not any(d.level == "error" for d in res.diagnostics)
    return out


def _build_nav_import_site(root: Path) -> Path:
    docs = root / "nav_import_src" / "docs"
    out = root / "nav_import_out"
    docs.mkdir(parents=True, exist_ok=True)
    _write_file(
        docs / "mkdocs.yml",
        "site_name: Imported Nav Browser\n"
        "nav:\n"
        "  - First Stop: zebra.md\n"
        "  - Second Stop: alpha.md\n"
        "  - Guide Section:\n"
        "      - Setup Step: guide/setup.md\n"
        "      - Usage Step: guide/usage.md\n",
    )
    _write_file(docs / "zebra.md", "# Zebra First\n\nFirst chapter in imported order.\n")
    _write_file(docs / "alpha.md", "# Alpha Second\n\nSecond chapter in imported order.\n")
    _write_file(docs / "guide" / "setup.md", "# Guide Setup\n\nSetup details.\n")
    _write_file(docs / "guide" / "usage.md", "# Guide Usage\n\nUsage details.\n")
    _write_file(docs / "unlisted_extra.md", "# Unlisted Extra\n\nAppended unlisted doc.\n")

    cfg = Config(
        site_title="Imported Nav Browser",
        docs_dir=docs,
        output_dir=out,
        repo_root=root / "nav_import_src",
        nav_from="mkdocs",
        nav_unlisted="append",
    )
    res = run_pipeline(cfg, write=True)
    assert not any(d.level == "error" for d in res.diagnostics)
    return out


def build_all_browser_sites(base_tmp: Path) -> BrowserSites:
    """Build all session-scoped fixture sites once under ``base_tmp``."""
    docs_out = base_tmp / "docs_out"
    docs_cfg = dataclasses.replace(load_config(_DOCS_DIR), output_dir=docs_out)
    docs_res = run_pipeline(docs_cfg, write=True)
    assert not any(d.level == "error" for d in docs_res.diagnostics)

    mkdocs_src = base_tmp / "mkdocs_copy"
    shutil.copytree(_MKDOCS_FIXTURE_DOCS, mkdocs_src / "docs")
    mkdocs_out = base_tmp / "mkdocs_out"
    mkdocs_cfg = Config(
        site_title="MkDocs Syntax Fixture",
        site_url="https://mkdocs-fixture.example.com/",
        docs_dir=mkdocs_src / "docs",
        output_dir=mkdocs_out,
        repo_root=mkdocs_src,
    )
    mkdocs_res = run_pipeline(mkdocs_cfg, write=True)
    assert not any(d.level == "error" for d in mkdocs_res.diagnostics)
    assert (mkdocs_out / "404.html").exists()

    return BrowserSites(
        docs_out=docs_out,
        mkdocs_out=mkdocs_out,
        sharded_out=_build_sharded_site(base_tmp),
        windowed_out=_build_windowed_site(base_tmp),
        math_out=_build_math_site(base_tmp),
        rich_out=_build_rich_site(base_tmp),
        nav_import_out=_build_nav_import_site(base_tmp),
    )
