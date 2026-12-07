"""Tests for config suppressions (ignore), inline suppressions, and line-independent baselines."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

try:
    import hypothesis
    from hypothesis import strategies as st

    _HAS_HYPOTHESIS = True
except ImportError:  # pragma: no cover
    _HAS_HYPOTHESIS = False

from md2site.cli import main
from md2site.config import Config, IgnoreRuleConfig
from md2site.diagnostics import MD2S001, MD2S002, MD2S005, MD2S022
from md2site.model import Diagnostic, NavNode, Page, Site
from md2site.suppress import apply_suppressions
from tests.test_patches_and_fix import _validate_against_schema

_SCHEMA_PATH = (
    Path(__file__).resolve().parent.parent / "docs" / "schema" / "check-output.schema.json"
)


def _write_tree(
    tmp_path: Path, files: dict[str, str], config: dict[str, object] | None = None
) -> Path:
    docs = tmp_path / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    for rel, content in files.items():
        target = docs / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    if config is not None:
        (docs / "md2site.config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    return docs


def test_config_ignore_globs_missing_reason_and_unused_rules(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    docs = _write_tree(
        tmp_path,
        {
            "index.md": "# Home\n\n[Plugin](plugins/alpha.md)\n",
            "plugins/alpha.md": (
                "# Alpha\n\n"
                "- [A](#config.alpha)\n"
                "- [B](#config.beta)\n"
                "- [RealMissing](#real-miss)\n"
            ),
        },
        config={
            "ignore": [
                {
                    "code": "MD2S005",
                    "file": "plugins/**",
                    "target": "#config.*",
                    "reason": "generated at build time",
                },
                {
                    "code": "MD2S001",
                    "file": "docs/**",
                    "reason": "",
                },
            ]
        },
    )
    rc = main(["check", str(docs), "--json"])
    assert rc == 1  # #real-miss AND missing reason warning remain actionable
    payload = json.loads(capsys.readouterr().out)
    schema = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
    _validate_against_schema(payload, schema)

    diags = payload["diagnostics"]
    # Suppressed items remain in JSON with suppressed=True and level="info"
    suppressed = [d for d in diags if d.get("suppressed") is True]
    assert sorted(d["target"] for d in suppressed) == ["#config.alpha", "#config.beta"]
    assert all(d["level"] == "info" for d in suppressed)

    # Missing reason emits MD2S022 warning; unused rule emits MD2S022 info
    meta_diags = [d for d in diags if d["code"] == MD2S022]
    assert any(d["level"] == "warning" and "reason" in d["message"] for d in meta_diags)
    assert any(d["level"] == "info" and "Unused ignore rule" in d["message"] for d in meta_diags)


def test_inline_suppressions_matrix_and_code_immunity(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    docs = _write_tree(
        tmp_path,
        {
            "index.md": "# Home\n\n[FileIgnore](file_suppressed.md) [Inline](cases.md)\n",
            "file_suppressed.md": (
                "---\n"
                "title: File Suppressed\n"
                "---\n"
                "<!-- md2site-ignore-file MD2S005 -->\n"
                "\n"
                "# First Heading\n\n"
                "[Missing 1](#nope-a)\n\n"
                "[Missing 2](#nope-b)\n"
            ),
            "cases.md": (
                "---\n"
                "title: Inline Cases\n"
                "---\n"
                "# Cases\n\n"
                "<!-- md2site-ignore MD2S002 -->\n"
                "![Suppressed](missing-a.png)\n\n"
                "![Active](missing-b.png)\n\n"
                "<!-- md2site-ignore-start MD2S001 MD2S005 -->\n"
                "[Region A](missing-1.md)\n"
                "[Region B](#missing-id)\n"
                "<!-- md2site-ignore-end -->\n\n"
                "```markdown\n"
                "<!-- md2site-ignore MD2S002 -->\n"
                "```\n"
                "![FenceImmune](missing-c.png)\n\n"
                "`<!-- md2site-ignore MD2S002 -->` ![SpanImmune](missing-d.png)\n"
            ),
            "bad_meta.md": (
                "# Heading\n\n"
                "<!-- md2site-ignore-file MD2S001 -->\n"
                "<!-- md2site-ignore-end -->\n"
                "<!-- md2site-ignore-start * -->\n"
            ),
        },
    )
    rc = main(["check", str(docs), "--json"])
    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    schema = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
    _validate_against_schema(payload, schema)

    by_file: dict[str, list[dict[str, object]]] = {}
    for d in payload["diagnostics"]:
        by_file.setdefault(str(d["file"]), []).append(d)

    # file_suppressed.md: both #nope-a and #nope-b suppressed -> zero warnings
    fs_diags = by_file["file_suppressed.md"]
    assert all(d["level"] == "info" and d.get("suppressed") is True for d in fs_diags)

    # cases.md: missing-a.png, missing-1.md, #missing-id suppressed;
    # missing-b.png, missing-c.png (fence immune), missing-d.png (span immune) stay warnings!
    cases_warn_targets = {d["target"] for d in by_file["cases.md"] if d["level"] == "warning"}
    assert cases_warn_targets == {"missing-b.png", "missing-c.png", "missing-d.png"}
    cases_sup_targets = {d["target"] for d in by_file["cases.md"] if d.get("suppressed") is True}
    assert cases_sup_targets == {"missing-a.png", "missing-1.md", "#missing-id"}

    # bad_meta.md: after heading -file, unmatched -end, unclosed -start -> 3 MD2S022 info
    meta_msgs = [d["message"] for d in by_file["bad_meta.md"] if d["code"] == MD2S022]
    assert len(meta_msgs) == 3
    assert all(d["level"] == "info" for d in by_file["bad_meta.md"] if d["code"] == MD2S022)


def test_baseline_roundtrip_count_line_shift_rename_and_security(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    docs = repo / "docs"
    docs.mkdir(parents=True)
    (docs / "index.md").write_text("# Home\n\n[Bad](#miss-1)\n", encoding="utf-8")
    (docs / "multi.md").write_text(
        "# Multi\n\n- [1](nope.md)\n- [2](nope.md)\n- [3](nope.md)\n",
        encoding="utf-8",
    )

    bl_file = repo / "md2site-baseline.json"
    rc_upd = main(["check", str(docs), "--update-baseline", str(bl_file)])
    assert rc_upd == 0
    capsys.readouterr()
    raw1 = bl_file.read_bytes()
    bl_json = json.loads(raw1.decode("utf-8"))
    assert bl_json["version"] == 1
    assert all("line" not in e for e in bl_json["entries"])
    # Determinism check on repeated write
    main(["check", str(docs), "--update-baseline", str(bl_file)])
    capsys.readouterr()
    assert bl_file.read_bytes() == raw1

    # Line-shift immunity: insert 100 lines above warning in index.md -> still baselined, exit 0
    filler = "\n".join(f"Paragraph {i}" for i in range(100))
    (docs / "index.md").write_text(f"# Home\n\n{filler}\n\n[Bad](#miss-1)\n", encoding="utf-8")
    rc_bl = main(["check", str(docs), "--baseline", str(bl_file)])
    assert rc_bl == 0
    cap_bl = capsys.readouterr()
    assert "0 new, 4 baselined" in cap_bl.err

    # build --strict also honours --baseline cleanly
    rc_bld = main(["build", str(docs), "--strict", "--baseline", str(bl_file)])
    assert rc_bld == 0
    assert "0 new, 4 baselined" in capsys.readouterr().err

    # Count-aware: adding a 4th identical broken link makes check exit 1 ("1 new, 4 baselined")
    (docs / "multi.md").write_text(
        "# Multi\n\n- [1](nope.md)\n- [2](nope.md)\n- [3](nope.md)\n- [4](nope.md)\n",
        encoding="utf-8",
    )
    rc_extra = main(["check", str(docs), "--baseline", str(bl_file)])
    assert rc_extra == 1
    assert "1 new, 4 baselined" in capsys.readouterr().err

    # Rename file: old.md baselined -> renamed.md triggers new warning + stale MD2S022 info
    (docs / "multi.md").rename(docs / "renamed.md")
    rc_ren = main(["check", str(docs), "--baseline", str(bl_file), "--json"])
    assert rc_ren == 1
    ren_payload = json.loads(capsys.readouterr().out)
    assert any(
        d["code"] == MD2S022 and "Stale baseline entry" in d["message"]
        for d in ren_payload["diagnostics"]
    )
    assert any(
        d["file"] == "renamed.md" and not d.get("baselined") for d in ren_payload["diagnostics"]
    )

    # Security guard: refuse writing baseline outside repository root
    outside = tmp_path / "outside.json"
    rc_out = main(["check", str(docs), "--update-baseline", str(outside)])
    assert rc_out == 2
    assert "outside repository root" in capsys.readouterr().err


def test_10k_ignore_rules_linear_time(tmp_path: Path) -> None:
    rules = tuple(
        IgnoreRuleConfig(
            code=MD2S001,
            file=f"sec_{i:04d}/**",
            target="missing.md",
            reason="bulk migration",
        )
        for i in range(10_000)
    )
    cfg = Config(docs_dir=tmp_path, output_dir=tmp_path / "_site", repo_root=tmp_path, ignore=rules)
    site = Site(
        config=cfg,
        pages=[],
        nav=[NavNode("x", None, [], False)],
        by_rel={},
        assets=[],
        diagnostics=[],
    )
    diags = [
        Diagnostic(
            level="warning",
            code=MD2S001,
            file=f"sec_{i:04d}/page.md",
            line=3,
            message="Link target not found: missing.md",
            target="missing.md",
        )
        for i in range(10_000)
    ]
    t0 = time.perf_counter()
    res = apply_suppressions(site, diags, cfg)
    elapsed = time.perf_counter() - t0
    assert len(res) == 10_000
    assert all(d.level == "info" and d.suppressed for d in res)
    assert elapsed < 2.0, f"10k ignore matching took {elapsed:.2f}s (expected linear < 2.0s)"


if _HAS_HYPOTHESIS:

    @hypothesis.given(
        unused_rules=st.lists(
            st.tuples(
                st.sampled_from([MD2S001, MD2S002, MD2S005]),
                st.from_regex(r"never_match_[a-z0-9]{1,8}/[a-z]{1,6}\.md", fullmatch=True),
            ),
            min_size=0,
            max_size=6,
        ),
        comment_text=st.text(
            alphabet="abcdefghijklmnopqrstuvwxyz0123456789 _-*MD2S",
            min_size=0,
            max_size=40,
        ),
    )
    def test_hypothesis_suppression_never_drops_or_changes_unmatched_exit_code(
        unused_rules: list[tuple[str, str]],
        comment_text: str,
    ) -> None:
        safe_comment = comment_text.replace("--", "")
        rules = tuple(
            IgnoreRuleConfig(code=c, file=fp, reason="hypothesis") for c, fp in unused_rules
        )
        cfg_plain = Config()
        cfg_rules = Config(ignore=rules)
        src_page = Page(
            src=Path("a.md"),
            rel=Path("a.md"),  # type: ignore[arg-type]
            out_rel=Path("a.html"),  # type: ignore[arg-type]
            title="A",
            order=None,
            hidden=False,
            draft=False,
            aliases=(),
            tags=(),
            meta={},
        )
        base_diags = [
            Diagnostic(
                level="warning", code=MD2S001, file="a.md", line=4, message="broken", target="x.md"
            ),
            Diagnostic(
                level="warning", code=MD2S005, file="a.md", line=8, message="anchor", target="#h"
            ),
        ]
        if safe_comment and "md2site-ignore" not in safe_comment:
            _ = f"<!-- {safe_comment} -->"

        site_plain = Site(
            config=cfg_plain, pages=[src_page], nav=[], by_rel={}, assets=[], diagnostics=[]
        )
        site_rules = Site(
            config=cfg_rules, pages=[src_page], nav=[], by_rel={}, assets=[], diagnostics=[]
        )

        out_plain = apply_suppressions(site_plain, base_diags, cfg_plain)
        out_rules = apply_suppressions(site_rules, base_diags, cfg_rules)

        # Suppressions never drop items or alter exit codes when nothing matched
        assert len(out_rules) >= len(base_diags)
        plain_actionable = sum(1 for d in out_plain if d.level in ("error", "warning"))
        rules_actionable = sum(1 for d in out_rules if d.level in ("error", "warning"))
        assert plain_actionable == rules_actionable
