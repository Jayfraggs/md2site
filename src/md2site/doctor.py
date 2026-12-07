"""Read-only repository health diagnostics and evidence-based config recommendations."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from urllib.parse import unquote

from md2site.aliases import ALIAS_META_KEYS, build_alias_table
from md2site.build import run_pipeline
from md2site.config import Config, IgnoreRuleConfig
from md2site.diagnostics import sort_key
from md2site.diagnostics_catalog import MD2S001, MD2S002, MD2S005, MD2S009, MD2S016
from md2site.links import build_clean_tables
from md2site.model import Diagnostic, Page
from md2site.nav import build_nav

_KNOWN_EXTERNAL_MAP_PREFIXES: dict[str, str] = {
    "std": "https://doc.rust-lang.org/std/",
    "reference": "https://doc.rust-lang.org/reference/",
    "nomicon": "https://doc.rust-lang.org/nomicon/",
    "unstable-book": "https://doc.rust-lang.org/unstable-book/",
    "cargo": "https://doc.rust-lang.org/cargo/",
    "rustc": "https://doc.rust-lang.org/rustc/",
}


@dataclass(frozen=True, slots=True)
class ForeignSyntaxDetector:
    """Line-level detector for non-standard or framework-specific Markdown constructs."""

    id: str
    label: str
    detect: Callable[[str], str | None]


_FOREIGN_DETECTORS: list[ForeignSyntaxDetector] = []


def register_foreign_detector(detector: ForeignSyntaxDetector) -> None:
    """Register or replace a foreign-syntax line detector by ``detector.id``."""
    for idx, existing in enumerate(_FOREIGN_DETECTORS):
        if existing.id == detector.id:
            _FOREIGN_DETECTORS[idx] = detector
            return
    _FOREIGN_DETECTORS.append(detector)


def get_foreign_detectors() -> tuple[ForeignSyntaxDetector, ...]:
    """Return registered foreign-syntax detectors in registration order."""
    return tuple(_FOREIGN_DETECTORS)


def _detect_liquid(line: str) -> str | None:
    if "{%" in line:
        return "{%"
    for marker in ("{{ site.", "{{ page.", "{{ layout.", "{{ content", "{{-"):
        if marker in line:
            return marker
    return None


def _detect_hugo(line: str) -> str | None:
    if "{{<" in line:
        return "{{<"
    if "{{%" in line:
        return "{{%"
    return None


def _detect_mdbook(line: str) -> str | None:
    if "{{#" in line:
        return "{{#"
    return None


def _detect_mdx_jsx(line: str) -> str | None:
    stripped = line.lstrip()
    if stripped.startswith(("export default ", "export const ", "export function ")):
        return stripped.split()[0]
    if stripped.startswith("import "):
        rest = stripped[7:].lstrip()
        if rest.startswith(('"', "'", "{", "*")) or ' from "' in stripped or " from '" in stripped:
            return "import"
    if "<Tabs" in line or "<TabItem" in line:
        return "<Tabs>" if "<Tabs" in line else "<TabItem>"
    return None


def _detect_docsify(line: str) -> str | None:
    if "<!-- {docsify-" in line:
        return "<!-- {docsify-"
    stripped = line.lstrip()
    if stripped.startswith(("?> ", "!> ")):
        return stripped[:2]
    return None


def _detect_myst_sphinx(line: str) -> str | None:
    stripped = line.lstrip()
    if stripped.startswith("```{") and "}" in stripped[4:]:
        return "```{"
    for role in ("{doc}`", "{ref}`", "{numref}`", "{term}`", "{func}`", "{class}`", "{mod}`"):
        if role in line:
            return role
    return None


def _register_default_detectors() -> None:
    register_foreign_detector(
        ForeignSyntaxDetector(
            "liquid", "Liquid templates ({% %}, {{ site.|page. }})", _detect_liquid
        )
    )
    register_foreign_detector(
        ForeignSyntaxDetector("hugo_shortcode", "Hugo shortcodes ({{< >}}, {{% %}})", _detect_hugo)
    )
    register_foreign_detector(
        ForeignSyntaxDetector("mdbook_directive", "mdBook directives ({{#...}})", _detect_mdbook)
    )
    register_foreign_detector(
        ForeignSyntaxDetector(
            "mdx_jsx", "MDX ESM imports / JSX components (<Tabs>)", _detect_mdx_jsx
        )
    )
    register_foreign_detector(
        ForeignSyntaxDetector("docsify", "Docsify callouts & hints (?>, !>)", _detect_docsify)
    )
    register_foreign_detector(
        ForeignSyntaxDetector("myst_sphinx", "MyST/Sphinx directives & roles", _detect_myst_sphinx)
    )


_register_default_detectors()


@dataclass(frozen=True, slots=True)
class ForeignSyntaxFinding:
    """Aggregated foreign-syntax count with its first occurrence."""

    id: str
    label: str
    count: int
    first_file: str
    first_line: int
    first_snippet: str


@dataclass(frozen=True, slots=True)
class Recommendation:
    """Single actionable configuration or workflow recommendation from doctor."""

    key: str
    value: object
    reason: str
    expected_resolved: int = 0


@dataclass(frozen=True, slots=True)
class DoctorReport:
    """Complete read-only diagnostic and recommendation report for ``md2site doctor``."""

    docs_dir: str
    pages_built: int
    errors: int
    warnings: int
    infos: int
    skipped_by_ext: dict[str, int]
    largest_pages: tuple[tuple[str, int], ...]
    frontmatter_issues: int
    frontmatter_examples: tuple[dict[str, object], ...]
    alias_pages: int
    foreign_syntax: tuple[ForeignSyntaxFinding, ...]
    diagnostics_by_code: dict[str, dict[str, object]]
    recommended_config: dict[str, object]
    recommendations: tuple[Recommendation, ...]
    warnings_before: int
    warnings_after: int
    warnings_resolved: int
    duration_ms: int

    def to_dict(self) -> dict[str, object]:
        """Serialize report cleanly into the schema-validated dictionary."""
        return {
            "version": 1,
            "summary": {
                "pages_built": self.pages_built,
                "errors": self.errors,
                "warnings": self.warnings,
                "infos": self.infos,
                "frontmatter_issues": self.frontmatter_issues,
                "alias_pages": self.alias_pages,
                "warnings_before": self.warnings_before,
                "warnings_after": self.warnings_after,
                "warnings_resolved": self.warnings_resolved,
                "duration_ms": self.duration_ms,
            },
            "skipped_by_ext": dict(sorted(self.skipped_by_ext.items())),
            "largest_pages": [{"file": rel, "bytes": sz} for rel, sz in self.largest_pages],
            "frontmatter_examples": list(self.frontmatter_examples),
            "foreign_syntax": [
                {
                    "id": f.id,
                    "label": f.label,
                    "count": f.count,
                    "first_example": {
                        "file": f.first_file,
                        "line": f.first_line,
                        "snippet": f.first_snippet,
                    },
                }
                for f in self.foreign_syntax
            ],
            "diagnostics_by_code": self.diagnostics_by_code,
            "recommended_config": self.recommended_config,
            "recommendations": [
                {
                    "key": r.key,
                    "value": r.value,
                    "reason": r.reason,
                    "expected_resolved": r.expected_resolved,
                }
                for r in self.recommendations
            ],
        }


def _strip_inline_code_spans(line: str) -> str:
    """Fast removal of inline backtick spans for reduced false-positive foreign scans."""
    if "`" not in line:
        return line
    out: list[str] = []
    i = 0
    n = len(line)
    while i < n:
        if line[i] != "`":
            j = line.find("`", i)
            if j == -1:
                out.append(line[i:])
                break
            out.append(line[i:j])
            i = j
            continue
        run = 1
        while i + run < n and line[i + run] == "`":
            run += 1
        tick = "`" * run
        close = line.find(tick, i + run)
        if close == -1:
            out.append(line[i:])
            break
        i = close + run
    return "".join(out)


def _scan_foreign_syntax(
    pages: Sequence[Page],
    detectors: Sequence[ForeignSyntaxDetector],
) -> tuple[ForeignSyntaxFinding, ...]:
    """Scan page files once outside fenced code blocks cleanly."""
    if not detectors:
        return ()
    counts: dict[str, int] = {d.id: 0 for d in detectors}
    first_hit: dict[str, tuple[str, int, str]] = {}

    for page in sorted(pages, key=lambda p: p.rel.as_posix()):
        rel_str = page.rel.as_posix()
        try:
            text = page.src.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue

        # Pre-check fast path avoids line splitting when no trigger chars exist in document
        if (
            "{" not in text
            and "<T" not in text
            and "import " not in text
            and "export " not in text
            and "?>" not in text
            and "!>" not in text
        ):
            continue

        in_fence = False
        fence_char = ""
        fence_len = 0
        for line_no, raw_line in enumerate(text.splitlines(), start=1):
            s = raw_line.lstrip()
            if s.startswith(("```", "~~~")):
                ch = s[0]
                cnt = 0
                while cnt < len(s) and s[cnt] == ch:
                    cnt += 1
                if not in_fence:
                    # Allow MyST directive opener ```{...} to be inspected cleanly on entry line
                    if s.startswith("```{") and "}" in s[4:]:
                        for det in detectors:
                            if det.id == "myst_sphinx":
                                hit = det.detect(raw_line)
                                if hit is not None:
                                    counts[det.id] += 1
                                    first_hit.setdefault(
                                        det.id, (rel_str, line_no, raw_line.strip()[:100])
                                    )
                    in_fence = True
                    fence_char = ch
                    fence_len = cnt
                    continue
                if ch == fence_char and cnt >= fence_len and not s[cnt:].strip():
                    in_fence = False
                    fence_char = ""
                    fence_len = 0
                    continue
            if in_fence:
                continue

            cleaned = _strip_inline_code_spans(raw_line)
            for det in detectors:
                if det.detect(cleaned) is not None:
                    counts[det.id] += 1
                    first_hit.setdefault(det.id, (rel_str, line_no, raw_line.strip()[:100]))

    findings: list[ForeignSyntaxFinding] = []
    for det in detectors:
        cnt = counts[det.id]
        if cnt > 0 and det.id in first_hit:
            f_file, f_line, f_snip = first_hit[det.id]
            findings.append(
                ForeignSyntaxFinding(
                    id=det.id,
                    label=det.label,
                    count=cnt,
                    first_file=f_file,
                    first_line=f_line,
                    first_snippet=f_snip,
                )
            )
    return tuple(sorted(findings, key=lambda x: (-x.count, x.id)))


def _find_nav_imports(config: Config) -> list[tuple[str, str]]:
    """Detect SUMMARY.md, mkdocs.yml, or _sidebar.md inside docs/repo roots."""
    found: list[tuple[str, str]] = []
    docs = config.docs_dir
    repo = config.repo_root
    if (docs / "SUMMARY.md").is_file():
        found.append(("summary", "SUMMARY.md"))
    if (docs / "mkdocs.yml").is_file() or repo != docs and (repo / "mkdocs.yml").is_file():
        found.append(("mkdocs", "mkdocs.yml"))
    if (docs / "_sidebar.md").is_file():
        found.append(("sidebar", "_sidebar.md"))
    return found


def _skipped_ext_from_diags(diagnostics: Sequence[Diagnostic]) -> dict[str, int]:
    """Extract skipped doc-like extension tallies from ``MD2S016`` notices."""
    counts: dict[str, int] = {}
    for d in diagnostics:
        if d.code == MD2S016 and d.target:
            parts = d.message.split(None, 1)
            if parts and parts[0].isdigit():
                counts[d.target] = counts.get(d.target, 0) + int(parts[0])
    return dict(sorted(counts.items()))


def _propose_config(
    config: Config,
    pages: Sequence[Page],
    diagnostics: Sequence[Diagnostic],
    skipped_by_ext: dict[str, int],
    alias_pages: int,
) -> tuple[dict[str, object], list[Recommendation], Config]:
    """Infer concrete recommendations from link, anchor, nav-file, and skipped-file evidence."""
    recs: list[Recommendation] = []
    rec_cfg: dict[str, object] = {}

    pages_by_rel = {p.rel: p for p in pages}
    tables = build_clean_tables(pages_by_rel)
    nav = build_nav(pages)
    alias_tbl = build_alias_table(pages, nav, url_prefix=config.url_prefix)

    missing_link_diags = [d for d in diagnostics if d.code in (MD2S001, MD2S002) and d.target]

    # 1. Recommend url_prefix when root-abs broken links match real pages after stripping /<seg>
    proposed_url_prefix = config.url_prefix
    if not config.url_prefix:
        prefix_hits: Counter[str] = Counter()
        for d in missing_link_diags:
            tgt = (d.target or "").strip()
            if not tgt.startswith("/") or tgt.startswith("//"):
                continue
            clean_t = unquote(tgt.split("#", 1)[0].split("?", 1)[0])
            parts = [seg for seg in clean_t.split("/") if seg]
            if len(parts) < 2:
                continue
            seg = parts[0]
            remainder = "/".join(parts[1:])
            rem_no_html = remainder[:-5] if remainder.endswith(".html") else remainder
            rem_no_slash = rem_no_html.rstrip("/")
            candidates = (remainder, rem_no_html, rem_no_slash, f"{rem_no_slash}/")
            if any(
                c in tables.pages_by_str
                or c in tables.by_out_path
                or c in tables.by_clean_file
                or c in tables.dir_index_map
                or c in alias_tbl.exact
                or PurePosixPath(c) in pages_by_rel
                for c in candidates
            ):
                prefix_hits[f"/{seg}"] += 1
        if prefix_hits:
            best_pref, best_hits = sorted(prefix_hits.items(), key=lambda kv: (-kv[1], kv[0]))[0]
            if best_hits >= 2:
                proposed_url_prefix = best_pref
                rec_cfg["url_prefix"] = best_pref
                recs.append(
                    Recommendation(
                        key="url_prefix",
                        value=best_pref,
                        reason=(
                            f"{best_hits} broken links start with '{best_pref}/' "
                            "and resolve once stripped"
                        ),
                        expected_resolved=best_hits,
                    )
                )

    # 2. Recommend link_map for repeated external-relative ../<book>/ missing prefixes
    existing_map_keys = {k for k, _ in config.link_map}
    link_map_candidates: dict[str, tuple[str, int]] = {}
    ext_prefix_counts: Counter[tuple[str, str]] = Counter()
    for d in missing_link_diags:
        tgt = (d.target or "").strip()
        if not tgt.startswith("../"):
            continue
        clean_t = tgt.split("#", 1)[0].split("?", 1)[0]
        parts = [seg for seg in clean_t.split("/") if seg]
        # Match leading '../'<first non-.. dir>'/'
        dotdots = 0
        while dotdots < len(parts) and parts[dotdots] == "..":
            dotdots += 1
        if dotdots >= 1 and dotdots < len(parts):
            book_dir = parts[dotdots]
            prefix = f"../{book_dir}/"
            if prefix not in existing_map_keys and f"../{book_dir}/" in clean_t:
                ext_prefix_counts[(prefix, book_dir)] += 1

    proposed_map_items = list(config.link_map)
    for (prefix, book_dir), cnt in sorted(ext_prefix_counts.items()):
        if cnt >= 2 or book_dir in _KNOWN_EXTERNAL_MAP_PREFIXES:
            dest_url = _KNOWN_EXTERNAL_MAP_PREFIXES.get(
                book_dir, f"https://example.com/{book_dir}/"
            )
            link_map_candidates[prefix] = (dest_url, cnt)
            proposed_map_items.append((prefix, dest_url))
    if link_map_candidates:
        map_dict = {k: v for k, (v, _) in sorted(link_map_candidates.items())}
        total_map_hits = sum(c for _, c in link_map_candidates.values())
        rec_cfg["link_map"] = map_dict
        recs.append(
            Recommendation(
                key="link_map",
                value=map_dict,
                reason=f"{total_map_hits} broken '../' links match sibling external prefixes",
                expected_resolved=total_map_hits,
            )
        )
    proposed_map_items.sort(key=lambda kv: (-len(kv[0]), kv[0]))

    # 3. Recommend nav_from if SUMMARY.md / mkdocs.yml / _sidebar.md is present
    for nav_kind, nav_fname in _find_nav_imports(config):
        rec_cfg.setdefault("nav_from", nav_kind)
        recs.append(
            Recommendation(
                key="nav_from",
                value=nav_kind,
                reason=f"{nav_fname} found in project",
                expected_resolved=0,
            )
        )
        break

    # 4. Note aliases active when pages declare permalink/url/slug/aliases/redirect_from
    if alias_pages > 0:
        recs.append(
            Recommendation(
                key="aliases",
                value="active",
                reason=f"{alias_pages} pages declare permalink/url/slug/aliases/redirect_from",
                expected_resolved=0,
            )
        )

    # 5. Recommend mdx: true if .mdx files were skipped
    mdx_cnt = skipped_by_ext.get(".mdx", 0)
    if mdx_cnt > 0:
        rec_cfg["mdx"] = True
        recs.append(
            Recommendation(
                key="mdx",
                value=True,
                reason=f"{mdx_cnt} .mdx files were skipped",
                expected_resolved=0,
            )
        )

    # 6. Recommend link_ignore for clusters of remaining broken local prefixes (>= 2 hits)
    existing_ignores = set(config.link_ignore)
    ignore_prefix_counts: Counter[str] = Counter()
    for d in missing_link_diags:
        tgt = (d.target or "").strip()
        if proposed_url_prefix and tgt.startswith(f"{proposed_url_prefix}/"):
            continue
        if any(tgt.startswith(mp) for mp in link_map_candidates):
            continue
        clean_t = tgt.split("#", 1)[0].split("?", 1)[0]
        if clean_t.startswith("/") and len(clean_t) > 1:
            top = clean_t.lstrip("/").split("/", 1)[0]
            if top and "/" in clean_t.lstrip("/"):
                ignore_prefix_counts[f"/{top}/**"] += 1
        elif "/" in clean_t and not clean_t.startswith(("./", "../")):
            segs = [s for s in clean_t.split("/") if s]
            if len(segs) >= 2:
                ignore_prefix_counts[f"{segs[0]}/{segs[1]}/**"] += 1

    proposed_link_ignores = [
        pat
        for pat, cnt in sorted(ignore_prefix_counts.items())
        if cnt >= 2 and pat not in existing_ignores
    ]
    if proposed_link_ignores:
        rec_cfg["link_ignore"] = proposed_link_ignores
        hits_sum = sum(ignore_prefix_counts[p] for p in proposed_link_ignores)
        recs.append(
            Recommendation(
                key="link_ignore",
                value=proposed_link_ignores,
                reason=f"{hits_sum} broken links target recurring unbuilt prefixes",
                expected_resolved=hits_sum,
            )
        )

    # 7. Recommend ignore rules for high-volume MD2S005 anchor clusters under one folder
    md2s005_by_dir: dict[str, list[Diagnostic]] = defaultdict(list)
    for d in diagnostics:
        if d.code == MD2S005 and d.level != "info":
            top_dir = d.file.split("/", 1)[0] if "/" in d.file else "."
            if top_dir != ".":
                md2s005_by_dir[top_dir].append(d)

    proposed_ignore_rules: list[IgnoreRuleConfig] = list(config.ignore)
    rec_ignore_dicts: list[dict[str, object]] = []
    for top_dir, items in sorted(md2s005_by_dir.items()):
        if len(items) < 5:
            continue
        glob_file = f"{top_dir}/**"
        # Check if >= 75% share a dotted #prefix.* (e.g. #config.*)
        dot_prefixes = Counter(
            (d.target or "").split(".", 1)[0] + ".*"
            for d in items
            if d.target and "." in d.target and d.target.startswith("#")
        )
        target_pat: str | None = None
        if dot_prefixes:
            top_tgt, top_tgt_cnt = sorted(dot_prefixes.items(), key=lambda kv: (-kv[1], kv[0]))[0]
            if top_tgt_cnt * 4 >= len(items) * 3:
                target_pat = top_tgt
        rule_dict: dict[str, object] = {
            "code": MD2S005,
            "file": glob_file,
            "reason": "generated at build time",
        }
        if target_pat is not None:
            rule_dict["target"] = target_pat
        rec_ignore_dicts.append(rule_dict)
        proposed_ignore_rules.append(
            IgnoreRuleConfig(
                code=MD2S005,
                file=glob_file,
                target=target_pat,
                reason="generated at build time",
            )
        )
        recs.append(
            Recommendation(
                key="ignore",
                value=rule_dict,
                reason=f"{len(items)} broken anchors under '{top_dir}/'",
                expected_resolved=len(items),
            )
        )
    if rec_ignore_dicts:
        rec_cfg["ignore"] = rec_ignore_dicts

    proposed_cfg = replace(
        config,
        url_prefix=proposed_url_prefix,
        link_map=tuple(proposed_map_items),
        link_ignore=(*config.link_ignore, *proposed_link_ignores),
        ignore=tuple(proposed_ignore_rules),
    )
    return rec_cfg, recs, proposed_cfg


def run_doctor(config: Config) -> DoctorReport:
    """Analyze a repository read-only and compute evidence-backed recommendations."""
    import time

    t0 = time.perf_counter()
    res = run_pipeline(config, drafts=False, write=False)
    site = res.site
    diags = res.diagnostics

    skipped_by_ext = _skipped_ext_from_diags(diags)

    # Largest pages (by UTF-8 source byte size)
    sizes: list[tuple[str, int]] = []
    alias_pages = 0
    for page in site.pages:
        try:
            sz = page.src.stat().st_size
        except OSError:
            sz = 0
        sizes.append((page.rel.as_posix(), sz))
        if any(k in page.meta and page.meta[k] is not None for k in ALIAS_META_KEYS):
            alias_pages += 1
    sizes.sort(key=lambda kv: (-kv[1], kv[0]))
    largest_pages = tuple(sizes[:5])

    fm_diags = [d for d in diags if d.code == MD2S009]
    fm_examples = tuple(
        {"file": d.file, "line": d.line, "message": d.message}
        for d in sorted(fm_diags, key=sort_key)[:5]
    )

    foreign_syntax = _scan_foreign_syntax(site.pages, get_foreign_detectors())

    # Aggregate diagnostics by code with top 3 deterministic examples each
    grouped: dict[str, list[Diagnostic]] = defaultdict(list)
    for d in sorted(diags, key=sort_key):
        grouped[d.code].append(d)
    diagnostics_by_code: dict[str, dict[str, object]] = {}
    for code in sorted(grouped):
        items = grouped[code]
        diagnostics_by_code[code] = {
            "count": len(items),
            "level": items[0].level,
            "examples": [
                {
                    "file": item.file,
                    "line": item.line,
                    "message": item.message,
                    "target": item.target,
                }
                for item in items[:3]
            ],
        }

    warnings_before = sum(1 for d in diags if d.level in ("error", "warning"))
    rec_cfg, recs, proposed_cfg = _propose_config(
        config, site.pages, diags, skipped_by_ext, alias_pages
    )

    # Re-check with proposed_cfg in memory ONLY when executable settings actually changed
    if (
        proposed_cfg.url_prefix != config.url_prefix
        or proposed_cfg.link_map != config.link_map
        or proposed_cfg.link_ignore != config.link_ignore
        or proposed_cfg.ignore != config.ignore
    ):
        recheck = run_pipeline(proposed_cfg, drafts=False, write=False)
        warnings_after = sum(1 for d in recheck.diagnostics if d.level in ("error", "warning"))
    else:
        warnings_after = warnings_before

    warnings_resolved = max(0, warnings_before - warnings_after)

    errors_cnt = sum(1 for d in diags if d.level == "error")
    warns_cnt = sum(1 for d in diags if d.level == "warning")
    infos_cnt = sum(1 for d in diags if d.level == "info")
    duration_ms = int((time.perf_counter() - t0) * 1000)

    return DoctorReport(
        docs_dir=config.docs_dir.as_posix(),
        pages_built=len(site.pages),
        errors=errors_cnt,
        warnings=warns_cnt,
        infos=infos_cnt,
        skipped_by_ext=skipped_by_ext,
        largest_pages=largest_pages,
        frontmatter_issues=len(fm_diags),
        frontmatter_examples=fm_examples,
        alias_pages=alias_pages,
        foreign_syntax=foreign_syntax,
        diagnostics_by_code=diagnostics_by_code,
        recommended_config=rec_cfg,
        recommendations=tuple(recs),
        warnings_before=warnings_before,
        warnings_after=warnings_after,
        warnings_resolved=warnings_resolved,
        duration_ms=duration_ms,
    )


def format_doctor_report(report: DoctorReport) -> str:
    """Format a deterministic, human-readable ``md2site doctor`` report."""
    lines: list[str] = [
        f"md2site doctor — {report.pages_built} pages built "
        f"[{report.errors} errors, {report.warnings} warnings, {report.infos} infos] "
        f"({report.duration_ms} ms)",
    ]

    if report.skipped_by_ext:
        skip_parts = ", ".join(
            f"{ext}: {cnt}" for ext, cnt in sorted(report.skipped_by_ext.items())
        )
        lines.append(f"Skipped files: {skip_parts}")
    else:
        lines.append("Skipped files: none")

    if report.largest_pages:
        top_str = ", ".join(f"{rel} ({sz} B)" for rel, sz in report.largest_pages)
        lines.append(f"Largest pages: {top_str}")

    lines.append(f"Front-matter issues ({MD2S009}): {report.frontmatter_issues}")
    if report.frontmatter_examples:
        for ex in report.frontmatter_examples[:3]:
            lines.append(f"  - {ex['file']}:{ex['line']}  {ex['message']}")

    if report.foreign_syntax:
        lines.append("Foreign syntax detected:")
        for fs in report.foreign_syntax:
            lines.append(
                f"  - {fs.id}: {fs.count} lines ({fs.first_file}:{fs.first_line}: "
                f"{fs.first_snippet})"
            )

    if report.diagnostics_by_code:
        lines.append("Diagnostics by code:")
        for code in sorted(report.diagnostics_by_code):
            entry = report.diagnostics_by_code[code]
            lines.append(f"  - {code} ({entry['level']}): {entry['count']}")
            examples = entry["examples"]
            if isinstance(examples, list):
                for ex in examples:
                    loc = f"{ex['file']}:{ex['line']}" if ex.get("line") else str(ex["file"])
                    lines.append(f"      {loc}  {ex['message']}")

    if report.recommendations:
        lines.append("Recommendations:")
        for rec in report.recommendations:
            lines.append(f"  - {rec.key}: {rec.reason}")
    else:
        lines.append("Recommendations: configuration already looks clean.")

    if report.recommended_config:
        lines.append("Suggested md2site.config.json snippet:")
        lines.append(json.dumps(report.recommended_config, indent=2, sort_keys=True))

    lines.append(
        f"Expected to resolve {report.warnings_resolved} warning(s) "
        f"({report.warnings_before} -> {report.warnings_after} remaining)."
    )
    return "\n".join(lines) + "\n"
