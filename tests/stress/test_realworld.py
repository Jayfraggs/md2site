"""Real-world OSS documentation corpora regression ratchets (Prompt 21 Task 4)."""

from __future__ import annotations

import json
import os
import posixpath
import re
import subprocess
import sys
import tomllib
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import pytest

from tests.stress.harness import _run_subprocess, is_bad

pytestmark = pytest.mark.realworld

CORPORA_PATH = Path(__file__).resolve().parent / "corpora.toml"

_ATTR_LIST_RE = re.compile(r"\{[#.][A-Za-z0-9_-]+\}")
_ATTR_LIST_EXT_RE = re.compile(r"\{\s*(?:[.#][A-Za-z0-9_-]+|:\s*[^}\n]+)")
_MATH_BLOCK_RE = re.compile(r"\$\$[^$\n]+\$\$")
_MATH_INLINE_RE = re.compile(r"(?<![\\$])\$(?!\s)[^$\n]{1,120}(?<!\s)(?<!\\)\$")
_EXTERNAL_SCHEMES = ("http://", "https://", "mailto:", "tel:", "javascript:", "data:", "//")
_SKIP_DIRS = frozenset({".git", "node_modules", ".venv", "__pycache__"})
_DOC_LIKE_SKIP_EXTS = frozenset({".mdx", ".rst", ".adoc", ".txt"})
_LEAK_KEYS = (
    "admonition",
    "tab",
    "container",
    "attr_list",
    "toc",
    "mdbook_directive",
    "liquid_tag",
    "hugo_shortcode",
    "mdx_import",
    "jsx_tabs",
    "attr_list_ext",
)


def _cache_root() -> Path:
    override = os.environ.get("MD2SITE_STRESS_CACHE_DIR")
    if override:
        return Path(override)
    return Path.home() / ".cache" / "md2site-stress"


def _load_corpora() -> dict[str, dict[str, Any]]:
    data = tomllib.loads(CORPORA_PATH.read_text(encoding="utf-8"))
    return dict(data.get("corpus", {}))


def _format_toml_value(val: Any) -> str:
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return repr(val)
    if isinstance(val, str):
        return json.dumps(val)
    if isinstance(val, list):
        return "[" + ", ".join(_format_toml_value(v) for v in val) + "]"
    if isinstance(val, dict):
        pairs = ", ".join(
            f"{json.dumps(str(k))} = {_format_toml_value(v)}" for k, v in sorted(val.items())
        )
        return "{" + pairs + "}"
    return json.dumps(val)


def _save_corpora(corpora: dict[str, dict[str, Any]]) -> None:
    lines: list[str] = [
        "# Pinned real-world documentation corpora for regression ratchets.",
        "# Run `pytest -m realworld --update-baseline` ONLY after intentionally fixing",
        "# parser/linker behavior; baselines must never be raised to make a PR pass.",
        "",
    ]
    for name in sorted(corpora):
        entry = corpora[name]
        lines.append(f"[corpus.{name}]")
        lines.append(f'repo = "{entry["repo"]}"')
        lines.append(f'sha = "{entry["sha"]}"')
        lines.append(f'docs_subdir = "{entry["docs_subdir"]}"')
        lines.append(f'link_style = "{entry["link_style"]}"')
        lines.append(f"max_build_s = {float(entry['max_build_s']):.1f}")
        lines.append(f"max_rss_mb = {float(entry['max_rss_mb']):.1f}")
        lines.append("")
        cfg = entry.get("config", {})
        lines.append(f"[corpus.{name}.config]")
        for ck in sorted(cfg):
            lines.append(f"{ck} = {_format_toml_value(cfg[ck])}")
        lines.append("")
        base = entry["baseline"]
        lines.append(f"[corpus.{name}.baseline]")
        for k in ("pages", "errors", "warnings", "MD2S001", "MD2S002", "MD2S004", "MD2S005"):
            lines.append(f"{k} = {int(base[k])}")
        lines.append(f"unrendered_math_pct = {float(base['unrendered_math_pct']):.2f}")
        lines.append("")
        leaks = base["syntax_leaks"]
        lines.append(f"[corpus.{name}.baseline.syntax_leaks]")
        for k in _LEAK_KEYS:
            lines.append(f"{k} = {int(leaks.get(k, 0))}")
        lines.append("")
        skipped_ext = base.get("skipped_ext", {})
        lines.append(f"[corpus.{name}.baseline.skipped_ext]")
        for ext in sorted(skipped_ext):
            lines.append(f'"{ext}" = {int(skipped_ext[ext])}')
        lines.append("")
    CORPORA_PATH.write_text("\n".join(lines), encoding="utf-8")


def _ensure_corpus(name: str, spec: dict[str, Any]) -> Path:
    repo = str(spec["repo"])
    sha = str(spec["sha"])
    docs_subdir = str(spec["docs_subdir"])
    cache_dir = _cache_root() / f"{name}-{sha[:8]}"
    docs_dir = cache_dir / docs_subdir

    if docs_dir.is_dir():
        head_proc = subprocess.run(
            ["git", "-C", str(cache_dir), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if head_proc.returncode == 0 and head_proc.stdout.strip() == sha:
            return docs_dir

    cache_dir.parent.mkdir(parents=True, exist_ok=True)
    if cache_dir.exists() and not (cache_dir / ".git").exists():
        # Clean partial/corrupt dir
        import shutil

        shutil.rmtree(cache_dir, ignore_errors=True)

    try:
        if not (cache_dir / ".git").exists():
            cache_dir.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                ["git", "-C", str(cache_dir), "init", "-q"],
                check=True,
                capture_output=True,
                text=True,
                timeout=30,
            )
            subprocess.run(
                ["git", "-C", str(cache_dir), "remote", "add", "origin", repo],
                check=True,
                capture_output=True,
                text=True,
                timeout=30,
            )
        subprocess.run(
            ["git", "-C", str(cache_dir), "fetch", "--depth", "1", "origin", sha],
            check=True,
            capture_output=True,
            text=True,
            timeout=120,
        )
        subprocess.run(
            ["git", "-C", str(cache_dir), "checkout", "--detach", "FETCH_HEAD"],
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        pytest.skip(f"Offline or unable to fetch real-world corpus {name} ({sha[:8]}): {exc}")

    if not docs_dir.is_dir():
        pytest.fail(f"Fetched corpus {name} missing docs_subdir {docs_subdir!r}")
    return docs_dir


class _HtmlAuditParser(HTMLParser):
    """Collect non-broken links and article prose/headings outside pre/code tags."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[str] = []
        self.article_chunks: list[str] = []
        self.heading_texts: list[str] = []
        self.jsx_tabs_count = 0
        self._in_article = 0
        self._skip_depth = 0
        self._in_heading = False
        self._heading_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = dict(attrs)
        if t == "article":
            self._in_article += 1
        if t in {"pre", "code", "script", "style", "svg", "textarea"}:
            self._skip_depth += 1
        if self._in_article > 0 and self._skip_depth == 0 and t == "tabs":
            self.jsx_tabs_count += 1
        if (
            self._in_article > 0
            and self._skip_depth == 0
            and t
            in {
                "h1",
                "h2",
                "h3",
                "h4",
                "h5",
                "h6",
            }
        ):
            self._in_heading = True
            self._heading_buf.clear()
        if t == "a":
            cls = (attr_map.get("class") or "").split()
            href = attr_map.get("href")
            if href and "broken-link" not in cls and not attr_map.get("data-scheme"):
                self.links.append(href)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if self._in_heading and t in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.heading_texts.append("".join(self._heading_buf))
            self._in_heading = False
        if t in {"pre", "code", "script", "style", "svg", "textarea"} and self._skip_depth > 0:
            self._skip_depth -= 1
        if t == "article" and self._in_article > 0:
            self._in_article -= 1

    def handle_data(self, data: str) -> None:
        if self._in_article > 0 and self._skip_depth == 0:
            self.article_chunks.append(data)
            if self._in_heading:
                self._heading_buf.append(data)


def _count_skipped_ext(docs_dir: Path) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for _root, dirs, files in os.walk(docs_dir):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
        for fname in sorted(files):
            ext = Path(fname).suffix.lower()
            if ext in _DOC_LIKE_SKIP_EXTS:
                counts[ext] += 1
    return dict(sorted(counts.items()))


def _audit_built_site(
    out_dir: Path,
    *,
    repo_root: Path | None = None,
    link_ignore: tuple[str, ...] = (),
) -> tuple[list[str], dict[str, int], float]:
    from md2site.globs import compile_glob

    ignore_matchers = tuple(compile_glob(pat.lstrip("/")) for pat in link_ignore if pat)
    broken_claimed: list[str] = []
    leaks: dict[str, int] = {k: 0 for k in _LEAK_KEYS}
    html_files = sorted(out_dir.rglob("*.html"))
    math_pages = 0
    resolved_repo_root = repo_root.resolve() if repo_root is not None else None

    for html_file in html_files:
        rel_dir = html_file.relative_to(out_dir).parent.as_posix()
        parser = _HtmlAuditParser()
        parser.feed(html_file.read_text(encoding="utf-8", errors="replace"))
        parser.close()

        for href in parser.links:
            low = href.lower()
            if href.startswith("#") or low.startswith(_EXTERNAL_SCHEMES):
                continue
            target_part = unquote(href.split("#", 1)[0].split("?", 1)[0])
            if not target_part:
                continue
            if target_part.startswith("/") or target_part.lstrip().startswith("{{"):
                # Raw HTML <a href="/..."> or <a href="{{ ... }}"> is untouched; skip.
                continue
            base_dir = "" if rel_dir == "." else rel_dir
            resolved = posixpath.normpath(posixpath.join(base_dir, target_part))
            if any(m.match(target_part) or m.match(resolved) for m in ignore_matchers):
                continue
            if resolved.startswith("..") or not (out_dir / resolved).exists():
                if resolved_repo_root is not None:
                    repo_target = (html_file.parent / target_part).resolve()
                    try:
                        repo_target.relative_to(resolved_repo_root)
                        if repo_target.is_file():
                            continue
                    except ValueError:
                        pass
                broken_claimed.append(
                    f"{html_file.relative_to(out_dir)}: {href!r} -> {resolved!r} missing"
                )

        article_text = "".join(parser.article_chunks)
        for line in article_text.splitlines():
            s = line.lstrip()
            if s.startswith(("!!! ", "??? ", "???+ ")):
                leaks["admonition"] += 1
            if s.startswith('=== "'):
                leaks["tab"] += 1
            if s.startswith("::: "):
                leaks["container"] += 1
            if s.strip().lower() == "[toc]":
                leaks["toc"] += 1
            if "{{#" in line:
                leaks["mdbook_directive"] += 1
            if "{%" in line:
                leaks["liquid_tag"] += 1
            if "{{<" in line:
                leaks["hugo_shortcode"] += 1
            if s.startswith("import "):
                leaks["mdx_import"] += 1
        leaks["jsx_tabs"] += parser.jsx_tabs_count + article_text.count("<Tabs")
        leaks["attr_list_ext"] += len(_ATTR_LIST_EXT_RE.findall(article_text))
        for heading in parser.heading_texts:
            if _ATTR_LIST_RE.search(heading):
                leaks["attr_list"] += 1
        if _MATH_BLOCK_RE.search(article_text) or _MATH_INLINE_RE.search(article_text):
            math_pages += 1

    unrendered_math_pct = (100.0 * math_pages / len(html_files)) if html_files else 0.0
    return broken_claimed, leaks, round(unrendered_math_pct, 2)


def check_ratchet(actual: dict[str, Any], baseline: dict[str, Any]) -> list[str]:
    """Return list of regression failure descriptions comparing actual against baseline."""
    failures: list[str] = []
    if int(baseline.get("pages", 0)) <= 0 and not baseline.get("skipped_ext"):
        return ["Baseline not initialized (pages == 0). Run with --update-baseline first."]
    min_pages = int(int(baseline["pages"]) * 0.99)
    if int(actual["pages"]) < min_pages:
        failures.append(f"pages dropped: {actual['pages']} < {min_pages}")
    for key in ("errors", "warnings", "MD2S001", "MD2S002", "MD2S004", "MD2S005"):
        if int(actual[key]) > int(baseline[key]):
            failures.append(f"{key} regressed: {actual[key]} > baseline {baseline[key]}")
    if float(actual["unrendered_math_pct"]) > float(baseline["unrendered_math_pct"]) + 0.01:
        failures.append(
            f"unrendered_math_pct regressed: {actual['unrendered_math_pct']:.2f}% > "
            f"baseline {float(baseline['unrendered_math_pct']):.2f}%"
        )
    base_leaks = baseline.get("syntax_leaks", {})
    act_leaks = actual.get("syntax_leaks", {})
    for leak_key in _LEAK_KEYS:
        if int(act_leaks.get(leak_key, 0)) > int(base_leaks.get(leak_key, 0)):
            failures.append(
                f"syntax_leaks.{leak_key} regressed: {act_leaks[leak_key]} > "
                f"baseline {base_leaks[leak_key]}"
            )
    base_skip = baseline.get("skipped_ext", {})
    act_skip = actual.get("skipped_ext", {})
    for ext in sorted(set(base_skip) | set(act_skip)):
        if int(act_skip.get(ext, 0)) > int(base_skip.get(ext, 0)):
            failures.append(
                f"skipped_ext[{ext!r}] regressed: {act_skip.get(ext, 0)} > "
                f"baseline {base_skip.get(ext, 0)}"
            )
    return failures


@pytest.mark.parametrize("corpus_name", sorted(_load_corpora()))
def test_realworld_corpus_ratchet(
    corpus_name: str,
    tmp_path: Path,
    request: pytest.FixtureRequest,
    stress_time_factor: float,
) -> None:
    corpora = _load_corpora()
    spec = corpora[corpus_name]
    docs_dir = _ensure_corpus(corpus_name, spec)

    out_dir = tmp_path / f"{corpus_name}_site"
    cfg_path = tmp_path / "md2site.config.json"
    cfg_payload: dict[str, Any] = {
        "site_title": f"Realworld {corpus_name}",
        "docs_dir": str(docs_dir),
        "repo_root": str(_cache_root() / f"{corpus_name}-{spec['sha'][:8]}"),
        "output_dir": str(out_dir),
        "link_style": spec["link_style"],
    }
    for ck, cv in spec.get("config", {}).items():
        cfg_payload[ck] = cv
    cfg_path.write_text(json.dumps(cfg_payload), encoding="utf-8")

    check_cmd = [
        sys.executable,
        "-m",
        "md2site",
        "check",
        str(docs_dir),
        "--config",
        str(cfg_path),
        "--json",
    ]
    chk_measure, chk_stdout, _ = _run_subprocess(
        check_cmd, timeout=max(60.0, float(spec["max_build_s"]) * 3.0 * stress_time_factor)
    )
    chk_bad = is_bad(chk_measure, allowed_rcs=(0, 1))
    assert chk_bad is None, f"{corpus_name} check failed: {chk_bad}"
    chk_data = json.loads(chk_stdout)

    build_cmd = [
        sys.executable,
        "-m",
        "md2site",
        "build",
        str(docs_dir),
        "--config",
        str(cfg_path),
        "--out",
        str(out_dir),
        "--quiet",
    ]
    bld_measure, _, _ = _run_subprocess(
        build_cmd,
        out_dir=out_dir,
        timeout=max(60.0, float(spec["max_build_s"]) * 3.0 * stress_time_factor),
    )
    bld_bad = is_bad(bld_measure, allowed_rcs=(0, 1))
    assert bld_bad is None, f"{corpus_name} build failed: {bld_bad}"

    assert bld_measure.secs <= float(spec["max_build_s"]) * stress_time_factor, (
        f"{corpus_name} build time {bld_measure.secs:.2f}s exceeded budget "
        f"{float(spec['max_build_s']) * stress_time_factor:.2f}s"
    )
    if bld_measure.peak_rss_mb > 0:
        assert bld_measure.peak_rss_mb <= float(spec["max_rss_mb"]), (
            f"{corpus_name} RSS {bld_measure.peak_rss_mb:.1f} MB exceeded {spec['max_rss_mb']} MB"
        )

    raw_ignore = spec.get("config", {}).get("link_ignore", ())
    broken_claimed, leaks, math_pct = _audit_built_site(
        out_dir,
        repo_root=_cache_root() / f"{corpus_name}-{spec['sha'][:8]}",
        link_ignore=tuple(str(x) for x in raw_ignore),
    )
    assert not broken_claimed, (
        f"{corpus_name} site crawler found {len(broken_claimed)} broken claimed-resolved links; "
        f"sample: {broken_claimed[:5]}"
    )

    code_counts = Counter(d["code"] for d in chk_data.get("diagnostics", []))
    actual = {
        "pages": int(chk_data["summary"]["pages"]),
        "errors": int(chk_data["summary"]["errors"]),
        "warnings": int(chk_data["summary"]["warnings"]),
        "MD2S001": int(code_counts.get("MD2S001", 0)),
        "MD2S002": int(code_counts.get("MD2S002", 0)),
        "MD2S004": int(code_counts.get("MD2S004", 0)),
        "MD2S005": int(code_counts.get("MD2S005", 0)),
        "unrendered_math_pct": math_pct,
        "syntax_leaks": leaks,
        "skipped_ext": _count_skipped_ext(docs_dir),
    }

    if request.config.getoption("--update-baseline"):
        corpora = _load_corpora()
        corpora[corpus_name]["baseline"] = actual
        _save_corpora(corpora)
        return

    failures = check_ratchet(actual, spec["baseline"])
    assert not failures, f"{corpus_name} real-world ratchet regression:\n  - " + "\n  - ".join(
        failures
    )
