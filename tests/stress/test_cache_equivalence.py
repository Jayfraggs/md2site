"""Stateful Hypothesis equivalence tests comparing warm builds against cold --no-cache."""

from __future__ import annotations

import json
import os
import shutil
import struct
import tempfile
import zlib
from dataclasses import replace
from pathlib import Path

import pytest

hypothesis = pytest.importorskip("hypothesis")
from hypothesis import HealthCheck, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402
from hypothesis.stateful import RuleBasedStateMachine, initialize, precondition, rule  # noqa: E402

from md2site.build import run_pipeline  # noqa: E402
from md2site.config import load_config  # noqa: E402
from tests.stress.harness import tree_hash  # noqa: E402

pytestmark = [pytest.mark.stress]

REGRESSIONS_DIR = Path(__file__).resolve().parent / "regressions" / "cache"


def _make_png(width: int, height: int) -> bytes:
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    ihdr_crc = zlib.crc32(b"IHDR" + ihdr_data) & 0xFFFFFFFF
    ihdr = struct.pack(">I", 13) + b"IHDR" + ihdr_data + struct.pack(">I", ihdr_crc)
    iend_crc = zlib.crc32(b"IEND") & 0xFFFFFFFF
    iend = struct.pack(">I", 0) + b"IEND" + struct.pack(">I", iend_crc)
    return b"\x89PNG\r\n\x1a\n" + ihdr + iend


class _PageModel:
    def __init__(
        self,
        *,
        title: str,
        heading: str,
        body: str,
        target: str,
        draft: bool = False,
        hidden: bool = False,
        alias: str | None = None,
        tag: str | None = None,
        use_include: bool = False,
    ) -> None:
        self.title = title
        self.heading = heading
        self.body = body
        self.target = target
        self.draft = draft
        self.hidden = hidden
        self.alias = alias
        self.tag = tag
        self.use_include = use_include

    def render_md(self) -> str:
        fm: list[str] = ["---", f"title: {self.title}"]
        if self.draft:
            fm.append("draft: true")
        if self.hidden:
            fm.append("hidden: true")
        if self.alias:
            fm.append(f"aliases:\n  - {self.alias}")
        if self.tag:
            fm.append(f"tags: [{self.tag}]")
        fm.append("---")
        inc = "\n{{#include inc.txt}}\n" if self.use_include else ""
        return (
            "\n".join(fm)
            + f"\n\n# {self.title}\n\n{self.body}\n\n"
            + f"## {self.heading}\n\n"
            + f"Link [to]({self.target}) and [[Alpha]].\n"
            + "![Pic](pic.png)\n"
            + inc
        )


def _diag_sigs(diags: list) -> list[tuple[str, str, str, int | None, str, str | None]]:
    return [(d.level, d.code, d.file, d.line, d.message, d.target) for d in diags]


class WarmCacheEquivalenceMachine(RuleBasedStateMachine):
    """Drive random site edits and verify warm build == fresh cold --no-cache at every step."""

    def __init__(self) -> None:
        super().__init__()
        self._tmp = Path(tempfile.mkdtemp(prefix="md2site_eq_"))
        self.docs = self._tmp / "docs"
        self.warm_out = self._tmp / "warm_site"
        self.cold_out = self._tmp / "cold_site"
        self.pages: dict[str, _PageModel] = {}
        self.nav_mode = "auto"
        self.backlinks = True
        self.site_title = "Equivalence Docs"
        self._step = 0

    def teardown(self) -> None:
        shutil.rmtree(self._tmp, ignore_errors=True)
        super().teardown()

    def _write_config(self) -> None:
        (self.docs / "md2site.config.json").write_text(
            json.dumps(
                {
                    "site_title": self.site_title,
                    "output_dir": str(self.warm_out),
                    "nav_mode": self.nav_mode,
                    "nav_window_threshold": 4,
                    "backlinks": self.backlinks,
                }
            ),
            encoding="utf-8",
        )

    def _sync_and_verify(self) -> None:
        self._step += 1
        self._write_config()
        warm_res = run_pipeline(load_config(self.docs), write=True, use_cache=True)

        if self.cold_out.exists():
            shutil.rmtree(self.cold_out)
        cold_cfg = replace(load_config(self.docs), output_dir=self.cold_out)
        cold_res = run_pipeline(cold_cfg, write=True, use_cache=False)

        wh = tree_hash(self.warm_out)
        ch = tree_hash(self.cold_out)
        wd = _diag_sigs(warm_res.diagnostics)
        cd = _diag_sigs(cold_res.diagnostics)
        if wh != ch or wd != cd:
            REGRESSIONS_DIR.mkdir(parents=True, exist_ok=True)
            snap_file = REGRESSIONS_DIR / f"mismatch_step_{self._step}.json"
            snap_file.write_text(
                json.dumps(
                    {
                        "step": self._step,
                        "warm_hash": wh,
                        "cold_hash": ch,
                        "warm_diags": wd,
                        "cold_diags": cd,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        assert wh == ch, f"Warm tree_hash drifted from cold at step {self._step}"
        assert wd == cd, f"Warm diagnostics drifted from cold at step {self._step}"

    @initialize()
    def init_site(self) -> None:
        self.docs.mkdir(parents=True, exist_ok=True)
        (self.docs / "pic.png").write_bytes(_make_png(8, 8))
        (self.docs / "inc.txt").write_text("Include v1\n", encoding="utf-8")
        self.pages = {
            "index.md": _PageModel(
                title="Home",
                heading="Overview",
                body="Root page body.",
                target="sub/beta.md#part-b",
                use_include=True,
            ),
            "alpha.md": _PageModel(
                title="Alpha",
                heading="Part A",
                body="Alpha initial.",
                target="index.md",
                tag="core",
            ),
            "sub/beta.md": _PageModel(
                title="Beta",
                heading="Part B",
                body="Beta initial.",
                target="../alpha.md",
                alias="old-beta",
            ),
        }
        for rel, model in self.pages.items():
            target = self.docs / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(model.render_md(), encoding="utf-8")
        self._sync_and_verify()

    @rule(
        key_idx=st.integers(min_value=0, max_value=10),
        num=st.integers(min_value=1, max_value=999),
    )
    def edit_body(self, key_idx: int, num: int) -> None:
        keys = sorted(self.pages)
        rel = keys[key_idx % len(keys)]
        self.pages[rel].body = f"Edited body text token {num}."
        (self.docs / rel).write_text(self.pages[rel].render_md(), encoding="utf-8")
        self._sync_and_verify()

    @rule(
        key_idx=st.integers(min_value=0, max_value=10),
        num=st.integers(min_value=1, max_value=999),
        heading=st.sampled_from(["Overview", "Part B", "Custom Sec", "Guide"]),
    )
    def edit_title_and_heading(self, key_idx: int, num: int, heading: str) -> None:
        keys = sorted(self.pages)
        rel = keys[key_idx % len(keys)]
        if rel == "index.md":
            self.pages[rel].heading = heading
        else:
            self.pages[rel].title = f"Title {num}"
            self.pages[rel].heading = heading
        (self.docs / rel).write_text(self.pages[rel].render_md(), encoding="utf-8")
        self._sync_and_verify()

    @rule(
        key_idx=st.integers(min_value=0, max_value=10),
        flag=st.sampled_from(["draft", "hidden", "alias", "tag", "include"]),
        toggle=st.booleans(),
        tok=st.integers(min_value=1, max_value=50),
    )
    def edit_frontmatter(self, key_idx: int, flag: str, toggle: bool, tok: int) -> None:
        keys = sorted(self.pages)
        rel = keys[key_idx % len(keys)]
        if rel == "index.md" and flag in ("draft", "hidden"):
            return
        pm = self.pages[rel]
        if flag == "draft":
            pm.draft = toggle
        elif flag == "hidden":
            pm.hidden = toggle
        elif flag == "alias":
            pm.alias = f"al-{tok}" if toggle else None
        elif flag == "tag":
            pm.tag = f"tag-{tok % 3}" if toggle else None
        elif flag == "include":
            pm.use_include = toggle
        (self.docs / rel).write_text(pm.render_md(), encoding="utf-8")
        self._sync_and_verify()

    @rule(
        num=st.integers(min_value=1, max_value=9),
        in_sub=st.booleans(),
    )
    def add_or_update_page(self, num: int, in_sub: bool) -> None:
        rel = f"sub/extra{num}.md" if in_sub else f"extra{num}.md"
        target = "../alpha.md" if in_sub else "alpha.md"
        self.pages[rel] = _PageModel(
            title=f"Extra {num}",
            heading="Section",
            body=f"Added {num}.",
            target=target,
        )
        p = self.docs / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(self.pages[rel].render_md(), encoding="utf-8")
        self._sync_and_verify()

    @precondition(lambda self: any(k not in ("index.md", "alpha.md") for k in self.pages))
    @rule(key_idx=st.integers(min_value=0, max_value=10))
    def remove_page(self, key_idx: int) -> None:
        removable = sorted(k for k in self.pages if k not in ("index.md", "alpha.md"))
        rel = removable[key_idx % len(removable)]
        del self.pages[rel]
        p = self.docs / rel
        if p.exists():
            p.unlink()
        self._sync_and_verify()

    @rule(val=st.integers(min_value=1, max_value=200))
    def modify_include_and_image(self, val: int) -> None:
        (self.docs / "inc.txt").write_text(f"Include updated {val}\n", encoding="utf-8")
        dim = (val % 32) + 2
        (self.docs / "pic.png").write_bytes(_make_png(dim, dim + 1))
        self._sync_and_verify()

    @rule(
        nav_mode=st.sampled_from(["auto", "windowed", "full"]),
        backlinks=st.booleans(),
        title_num=st.integers(min_value=1, max_value=20),
    )
    def toggle_config(self, nav_mode: str, backlinks: bool, title_num: int) -> None:
        self.nav_mode = nav_mode
        self.backlinks = backlinks
        self.site_title = f"Eq Docs {title_num}"
        self._sync_and_verify()

    @rule(key_idx=st.integers(min_value=0, max_value=10))
    def touch_without_edit(self, key_idx: int) -> None:
        keys = sorted(self.pages)
        rel = keys[key_idx % len(keys)]
        p = self.docs / rel
        if p.exists():
            now_ns = os.stat(p).st_mtime_ns + 2_000_000_000
            os.utime(p, ns=(now_ns, now_ns))
        self._sync_and_verify()


def test_warm_cache_stateful_equivalence() -> None:
    """Verify warm builds stay byte-identical to cold --no-cache across random edit sequences."""
    profile = os.environ.get("MD2SITE_STRESS_PROFILE", "quick")
    max_ex = 150 if profile == "full" else 50
    TestCase = WarmCacheEquivalenceMachine.TestCase
    TestCase.settings = settings(
        max_examples=max_ex,
        stateful_step_count=6,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow],
    )
    TestCase().runTest()
