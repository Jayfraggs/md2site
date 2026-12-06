"""Deterministic, cached synthetic corpus generators for stress and scaling tests."""

from __future__ import annotations

import hashlib
import json
import random
from collections.abc import Callable
from pathlib import Path
from typing import Any


class CorpusCache:
    """Session-scoped generator cache keyed by (name, params, seed) hash."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self._paths: dict[str, Path] = {}

    def get_or_build(
        self,
        name: str,
        params: dict[str, Any],
        seed: int,
        builder: Callable[[Path, random.Random], None],
    ) -> Path:
        payload = json.dumps({"name": name, "params": params, "seed": seed}, sort_keys=True)
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]
        key = f"{name}_{digest}"
        if key in self._paths and self._paths[key].exists():
            return self._paths[key]
        docs = self.root / key / "docs"
        docs.mkdir(parents=True, exist_ok=True)
        rng = random.Random(seed)
        builder(docs, rng)
        self._paths[key] = docs
        return docs


def scale_tree(docs: Path, n: int, *, dirs: int = 50, seed: int = 42) -> None:
    """N tiny pages distributed across ``dirs`` folders with code block and cross-link."""
    _ = seed
    dir_count = max(1, min(dirs, n))
    for i in range(n):
        d = docs / f"d{i % dir_count}"
        d.mkdir(parents=True, exist_ok=True)
        nxt = (i + 1) % n
        text = (
            f"# Page {i}\n\n"
            f"Some text with [link](../d{nxt % dir_count}/p{nxt}.md) and `code`.\n\n"
            f"```python\nx = {i}\n```\n"
        )
        (d / f"p{i}.md").write_text(text, encoding="utf-8")


def flat_tree(docs: Path, n: int, *, seed: int = 42) -> None:
    """N pages in a single flat directory (worst-case nav fan-out)."""
    _ = seed
    (docs / "index.md").write_text("# Flat Root\n\nSee [p0](./p0000.md).\n", encoding="utf-8")
    for i in range(n):
        nxt = (i + 1) % n
        (docs / f"p{i:04d}.md").write_text(
            f"# Page {i}\n\nNext: [p{nxt}](./p{nxt:04d}.md).\n",
            encoding="utf-8",
        )


def deep_tree(docs: Path, depth: int = 40, *, seed: int = 42) -> None:
    """Nested folder chain of depth ``depth``."""
    _ = seed
    (docs / "index.md").write_text("# Root\n\n[Deep](d0/page.md)\n", encoding="utf-8")
    curr = docs
    for lvl in range(depth):
        curr = curr / f"d{lvl}"
        curr.mkdir(parents=True, exist_ok=True)
        if lvl == depth - 1:
            back = "../" * depth + "index.md"
            (curr / "page.md").write_text(f"# Leaf {lvl}\n\n[Top]({back})\n", encoding="utf-8")
        else:
            nxt_name = "page" if lvl + 1 == depth - 1 else "index"
            (curr / "index.md").write_text(
                f"# Level {lvl}\n\n[Down](./d{lvl + 1}/{nxt_name}.md)\n",
                encoding="utf-8",
            )


def link_storm(
    docs: Path,
    files: int,
    links: int,
    *,
    broken_ratio: float = 0.5,
    seed: int = 42,
) -> None:
    """``files`` target pages plus an index with ``links`` references (fraction broken)."""
    rng = random.Random(seed)
    dir_count = max(1, min(30, files))
    for i in range(files):
        d = docs / f"d{i % dir_count}"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"page_{i}.md").write_text(f"# Page {i}\n\ntext\n", encoding="utf-8")

    lines = ["# Home\n"]
    for i in range(links):
        if rng.random() < broken_ratio:
            lines.append(f"- [b{i}](d{i % dir_count}/missing_{i}.md)")
        else:
            tgt = i % files
            lines.append(f"- [a{i}](d{tgt % dir_count}/page_{tgt}.md)")
    (docs / "index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def ambiguous_wikilinks(
    docs: Path,
    *,
    candidates: int = 300,
    links: int = 10_000,
    seed: int = 42,
) -> None:
    """``candidates`` identically named pages plus ``links`` ambiguous ``[[Note]]`` links."""
    _ = seed
    for i in range(candidates):
        d = docs / f"s{i}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "Note.md").write_text("# Note\n", encoding="utf-8")
    (docs / "index.md").write_text("# Home\n\n" + ("[[Note]] " * links) + "\n", encoding="utf-8")


def anchor_storm(
    docs: Path,
    *,
    headings: int = 10_000,
    links: int = 10_000,
    seed: int = 42,
) -> None:
    """10k links pointing to anchors on a page with 10k headings."""
    _ = seed
    target_lines = ["# Target Page\n"] + [f"## Section {i}\n\ntext\n" for i in range(headings)]
    (docs / "target.md").write_text("\n".join(target_lines), encoding="utf-8")
    idx_lines = ["# Home\n"] + [
        f"- [S{i}](./target.md#section-{i % headings})" for i in range(links)
    ]
    (docs / "index.md").write_text("\n".join(idx_lines) + "\n", encoding="utf-8")


def asset_heavy(docs: Path, *, n: int = 100, asset_bytes: int = 65_536, seed: int = 42) -> None:
    """Many binary assets referenced by pages."""
    rng = random.Random(seed)
    assets = docs / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    # Deterministic binary chunk without random noise overhead inside tight loop
    blob = bytes((rng.randrange(256),) * 256) * (asset_bytes // 256)
    lines = ["# Assets\n"]
    for i in range(n):
        fname = f"blob_{i:04d}.bin"
        (assets / fname).write_bytes(blob)
        lines.append(f"- [Blob {i}](assets/{fname})")
    (docs / "index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def big_page(docs: Path, kind: str, byte_size: int, *, seed: int = 42) -> None:
    """Generate a single giant page of a requested pathological shape."""
    _ = seed
    if kind == "oneline":
        chunk = "word " * 100
        reps = max(1, byte_size // len(chunk))
        content = "# One Line\n\n" + (chunk * reps) + "\n"
    elif kind == "fence":
        line = "x = 1234567890  # sample code line\n"
        lines_n = max(1, byte_size // len(line))
        content = "# Huge Fence\n\n```python\n" + (line * lines_n) + "```\n"
    elif kind == "mermaid":
        edge = "  A --> B\n"
        edges_n = max(1, byte_size // len(edge))
        content = "# Huge Mermaid\n\n```mermaid\ngraph TD\n" + (edge * edges_n) + "```\n"
    elif kind == "html_comment":
        content = "# Unclosed Comment\n\n<!-- " + ("comment text " * (byte_size // 13)) + "\n"
    else:
        content = "# Big Page\n\n" + ("paragraph text. " * max(1, byte_size // 16)) + "\n"
    (docs / "index.md").write_text(content, encoding="utf-8")


def mixed_site(docs: Path, n: int, *, seed: int = 42) -> None:
    """Mixed site (prose, tables, code, mermaid, wikilinks, clean links, ~5% broken)."""
    rng = random.Random(seed)
    dirs = max(1, min(20, n))
    (docs / "index.md").write_text("# Mixed Docs\n\n- [Guide](d0/page_0)\n", encoding="utf-8")
    for i in range(n):
        folder = docs / f"d{i % dirs}"
        folder.mkdir(parents=True, exist_ok=True)
        nxt = (i + 1) % n
        broken = "- [Oops](/nonexistent-target)\n" if rng.random() < 0.05 else ""
        if i % 13 == 0:
            fm = (
                f"---\ntitle: {'LongTitle ' * 12}{i}\n"
                f"description: {'Summary word ' * 25}{i}\n"
                f"lang: invalid_tag!\nnoindex: true\ndate: 2026-01-{(i % 28) + 1:02d}\n---\n\n"
            )
        elif i % 11 == 0:
            fm = f"---\ntitle: صفحة {i}\nlang: ar\nupdated: 2026-02-{(i % 28) + 1:02d}\n---\n\n"
        elif i % 3 == 0:
            fm = f"---\ntitle: Mixed Page {i}\norder: {i}\ntags: [stress, sample]\n---\n\n"
        else:
            fm = ""
        mermaid = "```mermaid\ngraph LR\n  A --> B\n```\n\n" if i % 10 == 0 else ""
        toc = "[TOC]\n\n" if i % 5 == 0 else ""
        math_seg = (
            "Inline math $E = mc^2$ and display:\n\n$$\n\\int_0^1 x\\,dx\n$$\n\n"
            if i % 8 == 0
            else ""
        )
        extras = (
            "Feature ==highlight== H~2~O x^2^ :rocket: https://example.com/docs\n\n"
            "Term\n:   Defined entry.\n\n"
            '!!! note "Stress Admonition"\n    Admonition body.\n\n'
            '=== "Python"\n    ```python\n    print(1)\n    ```\n\n'
            '=== "Bash"\n    ```bash\n    echo 1\n    ```\n\n'
            "::: tip Container\nTip content.\n:::\n\n"
            if i % 2 == 0
            else ""
        )
        hub_link = "See [Hub](/d0/page_0).\n\n" if (i > 0 and i % 10 == 0) else ""
        content = (
            f"{fm}# Mixed Page {i} {{#page-{i}}}\n\n"
            f"{toc}"
            f"Cross link [Next](/d{nxt % dirs}/page_{nxt}#page-{nxt}) and [[page_{nxt}]].\n\n"
            f"{hub_link}"
            f"{extras}"
            f"{math_seg}"
            f"{broken}"
            f"| Col A | Col B |\n|---|---|\n| {i} | ok |\n\n"
            f'```python{{1}} title="fn_{i}.py" showLineNumbers\n'
            f"def fn_{i}():\n    return {i}\n```\n\n"
            f"{mermaid}"
        )
        (folder / f"page_{i}.md").write_text(content, encoding="utf-8")
