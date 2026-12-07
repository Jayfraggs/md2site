"""Unit tests for warm build cache (Prompt 38), md2site clean, and --jobs."""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
import zlib
from dataclasses import replace
from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.cli import main
from md2site.config import ConfigError, load_config, parse_jobs_value
from md2site.diagnostics import MD2S004, MD2S005, MD2S016
from tests.stress.harness import tree_hash


def _make_png(width: int, height: int) -> bytes:
    """Build minimal valid PNG bytes encoding ``width`` x ``height`` in IHDR."""
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    ihdr_crc = zlib.crc32(b"IHDR" + ihdr_data) & 0xFFFFFFFF
    ihdr = struct.pack(">I", 13) + b"IHDR" + ihdr_data + struct.pack(">I", ihdr_crc)
    iend_crc = zlib.crc32(b"IEND") & 0xFFFFFFFF
    iend = struct.pack(">I", 0) + b"IEND" + struct.pack(">I", iend_crc)
    return b"\x89PNG\r\n\x1a\n" + ihdr + iend


def _diag_sigs(diags: list) -> list[tuple[str, str, str, int | None, str, str | None]]:
    return [(d.level, d.code, d.file, d.line, d.message, d.target) for d in diags]


def _cold_tree_hash(docs: Path, out: Path, *, drafts: bool = False) -> tuple[str, list]:
    cfg = replace(load_config(docs), output_dir=out.resolve())
    res = run_pipeline(cfg, drafts=drafts, write=True, use_cache=False)
    return tree_hash(out), _diag_sigs(res.diagnostics)


def _setup_rich_site(docs: Path) -> None:
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "custom.css").write_text(":root { --x: 1; }\n", encoding="utf-8")
    (docs / "assets").mkdir()
    (docs / "assets" / "pic.png").write_bytes(_make_png(10, 20))
    (docs / "snippets").mkdir()
    (docs / "snippets" / "part.txt").write_text(
        "Included line A\nIncluded line B\n", encoding="utf-8"
    )
    (docs / "index.md").write_text(
        "# Home\n\n"
        "Welcome. See [Guide](guide.md#install), [[Target Page]], "
        "![Pic](assets/pic.png).\n\n"
        "{{#include snippets/part.txt}}\n",
        encoding="utf-8",
    )
    (docs / "guide.md").write_text(
        "# Guide\n\n"
        "Lead paragraph.\n\n"
        "## Install\n\n"
        "Steps for [Home](index.md) and [[Target Page]].\n",
        encoding="utf-8",
    )
    (docs / "target.md").write_text(
        "---\n"
        "title: Target Page\n"
        "aliases:\n"
        "  - legacy-target\n"
        "---\n\n"
        "# Target Page\n\n"
        "Body on target referencing [Guide](guide.md).\n",
        encoding="utf-8",
    )
    (docs / "extra.md").write_text(
        "---\ntitle: Extra Page\ntags: [alpha]\n---\n\n# Extra Page\n\nStandalone page.\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    "mutation",
    [
        "body_edit",
        "title_change",
        "heading_rename",
        "add_page",
        "delete_page",
        "alias_added",
        "draft_toggled",
        "hidden_toggled",
        "nav_mode_toggled",
        "image_modified",
        "include_modified",
        "include_created",
    ],
)
def test_cache_invalidation_factors_match_cold_build(tmp_path: Path, mutation: str) -> None:
    docs = tmp_path / "docs"
    _setup_rich_site(docs)
    if mutation == "include_created":
        (docs / "snippets" / "part.txt").unlink()

    cfg = load_config(docs)
    r1 = run_pipeline(cfg, write=True)
    assert r1.cache_parsed_count == 4
    assert r1.cache_rendered_count == 4
    assert (cfg.output_dir / ".md2site-cache" / "header.json").is_file()
    assert (cfg.output_dir / ".md2site-cache" / "index.bin").is_file()

    # Second warm run with zero mutations: 100% reuse
    r_noop = run_pipeline(cfg, write=True)
    assert r_noop.cache_parsed_count == 0
    assert r_noop.cache_rendered_count == 0
    assert r_noop.cache_reused_count == 4

    # Apply the parameterized invalidation mutation
    if mutation == "body_edit":
        (docs / "extra.md").write_text(
            "---\ntitle: Extra Page\ntags: [alpha]\n---\n\n# Extra Page\n\nUpdated body text.\n",
            encoding="utf-8",
        )
    elif mutation == "title_change":
        (docs / "target.md").write_text(
            "---\ntitle: Renamed Target\naliases:\n  - legacy-target\n---\n\n"
            "# Renamed Target\n\nBody on target referencing [Guide](guide.md).\n",
            encoding="utf-8",
        )
    elif mutation == "heading_rename":
        (docs / "guide.md").write_text(
            "# Guide\n\nLead paragraph.\n\n## Setup\n\n"
            "Steps for [Home](index.md) and [[Target Page]].\n",
            encoding="utf-8",
        )
    elif mutation == "add_page":
        (docs / "new_page.md").write_text(
            "# New Page\n\nLinks back to [Target Page](target.md).\n",
            encoding="utf-8",
        )
    elif mutation == "delete_page":
        (docs / "target.md").unlink()
    elif mutation == "alias_added":
        (docs / "guide.md").write_text(
            (docs / "guide.md")
            .read_text(encoding="utf-8")
            .replace("# Guide", "---\npermalink: /custom-guide.html\n---\n\n# Guide"),
            encoding="utf-8",
        )
    elif mutation == "draft_toggled":
        (docs / "target.md").write_text(
            "---\ntitle: Target Page\ndraft: true\n---\n\n# Target Page\n\nDrafted.\n",
            encoding="utf-8",
        )
    elif mutation == "hidden_toggled":
        (docs / "extra.md").write_text(
            "---\ntitle: Extra Page\nhidden: true\ntags: [alpha]\n---\n\n# Extra Page\n\nHidden.\n",
            encoding="utf-8",
        )
    elif mutation == "nav_mode_toggled":
        (docs / "md2site.config.json").write_text(
            json.dumps({"nav_mode": "windowed"}), encoding="utf-8"
        )
    elif mutation == "image_modified":
        (docs / "assets" / "pic.png").write_bytes(_make_png(64, 32))
    elif mutation == "include_modified":
        (docs / "snippets" / "part.txt").write_text("Included line CHANGED\n", encoding="utf-8")
    elif mutation == "include_created":
        (docs / "snippets" / "part.txt").write_text("Newly created snippet\n", encoding="utf-8")

    cfg_warm = load_config(docs)
    r_warm = run_pipeline(cfg_warm, write=True)

    # Assertions specific to key invalidation effects
    if mutation == "body_edit":
        assert r_warm.cache_parsed_count == 1
        assert r_warm.cache_rendered_count == 1
        assert r_warm.cache_reused_count == 3
    elif mutation == "title_change":
        assert "Renamed Target" in (cfg_warm.output_dir / "index.html").read_text(encoding="utf-8")
    elif mutation == "heading_rename":
        assert any(d.code == MD2S005 and d.file == "index.md" for d in r_warm.diagnostics)
    elif mutation == "delete_page":
        assert any(d.code == MD2S004 and d.file == "guide.md" for d in r_warm.diagnostics)
    elif mutation == "image_modified":
        html = (cfg_warm.output_dir / "index.html").read_text(encoding="utf-8")
        assert 'width="64"' in html and 'height="32"' in html
    elif mutation in ("include_modified", "include_created"):
        assert (docs / "snippets" / "part.txt").read_text(encoding="utf-8").strip() in (
            cfg_warm.output_dir / "index.html"
        ).read_text(encoding="utf-8")

    warm_hash = tree_hash(cfg_warm.output_dir)
    cold_out = tmp_path / "cold_site"
    cold_hash, cold_diags = _cold_tree_hash(docs, cold_out)
    assert warm_hash == cold_hash
    assert _diag_sigs(r_warm.diagnostics) == cold_diags


def test_cache_header_mismatches_force_clean_rebuild(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    _setup_rich_site(docs)
    cfg = load_config(docs)
    run_pipeline(cfg, write=True)

    # 1. custom.css edit -> template/custom_css mismatch -> clean re-render
    (docs / "custom.css").write_text(":root { --x: 2; }\n", encoding="utf-8")
    r_css = run_pipeline(load_config(docs), write=True)
    assert not any(d.code == MD2S016 and d.file == ".md2site-cache" for d in r_css.diagnostics)
    assert r_css.cache_rendered_count == 4

    # 2. Fake md2site_version / config_hash mismatch inside valid header.json
    hdr_path = cfg.output_dir / ".md2site-cache" / "header.json"
    hdr = json.loads(hdr_path.read_text(encoding="utf-8"))
    from md2site.cache import _canonical_json_bytes, sha256_bytes

    hdr["payload"]["md2site_version"] = "0.0.0-mismatch"
    hdr["sha256"] = sha256_bytes(_canonical_json_bytes(hdr["payload"]))
    hdr_path.write_text(json.dumps(hdr), encoding="utf-8")
    r_ver = run_pipeline(load_config(docs), write=True)
    assert not any(d.code == MD2S016 and d.file == ".md2site-cache" for d in r_ver.diagnostics)
    assert r_ver.cache_parsed_count == 4

    # 3. Relocated output_dir (--out elsewhere) -> cold build cleanly matches
    out2 = tmp_path / "relocated_out"
    r_reloc = run_pipeline(replace(load_config(docs), output_dir=out2), write=True)
    assert r_reloc.cache_parsed_count == 4
    assert tree_hash(out2) == tree_hash(cfg.output_dir)


@pytest.mark.parametrize(
    "corrupt_mode",
    [
        "truncated_header",
        "garbled_header",
        "checksum_header",
        "bad_magic_index",
        "bad_checksum_index",
        "bad_zlib_index",
        "missing_index",
    ],
)
def test_cache_corruption_injection_emits_md2s016_and_rebuilds(
    tmp_path: Path, corrupt_mode: str
) -> None:
    docs = tmp_path / "docs"
    _setup_rich_site(docs)
    cfg = load_config(docs)
    run_pipeline(cfg, write=True)

    cdir = cfg.output_dir / ".md2site-cache"
    hdr = cdir / "header.json"
    idx = cdir / "index.bin"

    if corrupt_mode == "truncated_header":
        hdr.write_bytes(hdr.read_bytes()[:20])
    elif corrupt_mode == "garbled_header":
        hdr.write_text("{not valid json", encoding="utf-8")
    elif corrupt_mode == "checksum_header":
        obj = json.loads(hdr.read_text(encoding="utf-8"))
        obj["payload"]["site_title"] = "Tampered"
        hdr.write_text(json.dumps(obj), encoding="utf-8")
    elif corrupt_mode == "bad_magic_index":
        raw = idx.read_bytes()
        idx.write_bytes(b"BAD!_01" + raw[7:])
    elif corrupt_mode == "bad_checksum_index":
        raw = bytearray(idx.read_bytes())
        raw[-1] ^= 0xFF
        idx.write_bytes(bytes(raw))
    elif corrupt_mode == "bad_zlib_index":
        raw = idx.read_bytes()
        magic = raw[:7]
        bad_body = magic + b"not-valid-zlib-data"
        import hashlib

        idx.write_bytes(bad_body + hashlib.sha256(bad_body).digest())
    elif corrupt_mode == "missing_index":
        idx.unlink()

    res = run_pipeline(load_config(docs), write=True)
    assert any(d.code == MD2S016 and d.file == ".md2site-cache" for d in res.diagnostics)
    assert res.cache_parsed_count == 4

    # Subsequent warm run should now be clean again
    res2 = run_pipeline(load_config(docs), write=True)
    assert not any(d.code == MD2S016 and d.file == ".md2site-cache" for d in res2.diagnostics)
    assert res2.cache_reused_count == 4

    cold_out = tmp_path / "cold"
    cold_hash, _ = _cold_tree_hash(docs, cold_out)
    assert tree_hash(cfg.output_dir) == cold_hash


def test_stat_shortcut_touch_same_size_and_racy_mtime(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    p = docs / "page.md"
    p.write_text("# Alpha\n\nExact text 1111.\n", encoding="utf-8")
    cfg = load_config(docs)
    run_pipeline(cfg, write=True)

    # 1. Touch without content edit (mtime_ns >= header_mtime_ns -> SHA match, 0 rebuilt)
    future_ns = os.stat(p).st_mtime_ns + 5_000_000_000
    os.utime(p, ns=(future_ns, future_ns))
    r_touch = run_pipeline(cfg, write=True)
    assert r_touch.cache_parsed_count == 0
    assert r_touch.cache_rendered_count == 0
    assert r_touch.cache_reused_count == 1

    # 2. Same-size content edit at mtime >= header_mtime_ns
    hdr_mtime_ns = os.stat(cfg.output_dir / ".md2site-cache" / "header.json").st_mtime_ns
    new_text = "# Alpha\n\nExact text 2222.\n"
    assert len(new_text) == len("# Alpha\n\nExact text 1111.\n")
    p.write_text(new_text, encoding="utf-8")
    os.utime(p, ns=(hdr_mtime_ns + 1_000_000, hdr_mtime_ns + 1_000_000))
    r_same = run_pipeline(cfg, write=True)
    assert r_same.cache_parsed_count == 1
    assert r_same.cache_rendered_count == 1
    assert "Exact text 2222." in (cfg.output_dir / "page.html").read_text(encoding="utf-8")


def test_cli_no_cache_verbose_and_clean(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = tmp_path / "repo"
    docs = repo / "docs"
    _setup_rich_site(docs)

    # --no-cache writes nothing to .md2site-cache
    rc = main(["build", str(docs), "--no-cache"])
    assert rc == 0
    capsys.readouterr()
    assert not (docs / "_site" / ".md2site-cache").exists()

    # First cached build with -v
    rc1 = main(["build", str(docs), "-v"])
    assert rc1 == 0
    err1 = capsys.readouterr().err
    assert "4 pages re-rendered, 0 reused, 4 parsed" in err1

    # Warm no-op build with -v
    rc2 = main(["build", str(docs), "-v"])
    assert rc2 == 0
    err2 = capsys.readouterr().err
    assert "0 pages re-rendered, 4 reused, 0 parsed" in err2

    # Unrelated file inside _site stays untouched by md2site clean
    unrelated = docs / "_site" / "custom-keep.txt"
    unrelated.write_text("keep me", encoding="utf-8")
    rc_clean = main(["clean", str(docs)])
    assert rc_clean == 0
    err_clean = capsys.readouterr().err
    assert "Cleaned" in err_clean
    assert "warm cache" in err_clean
    assert unrelated.is_file()
    assert not (docs / "_site" / ".md2site-manifest.json").exists()
    assert not (docs / "_site" / ".md2site-cache").exists()

    # Refuse clean when --out equals docs_dir or repo_root
    rc_bad_docs = main(["clean", str(docs), "--out", str(docs)])
    assert rc_bad_docs == 2
    capsys.readouterr()
    rc_bad_repo = main(["clean", str(docs), "--out", str(repo)])
    assert rc_bad_repo == 2
    capsys.readouterr()


def test_concurrent_two_process_cache_builds(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    _setup_rich_site(docs)
    for i in range(40):
        (docs / f"p{i:02d}.md").write_text(
            f"# Page {i}\n\nLink to [Home](index.md) and [[Target Page]].\n",
            encoding="utf-8",
        )

    cmd = [sys.executable, "-m", "md2site", "build", str(docs), "--quiet"]
    p1 = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    p2 = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out1, err1 = p1.communicate(timeout=30)
    out2, err2 = p2.communicate(timeout=30)
    assert p1.returncode == 0, err1.decode("utf-8", errors="replace")
    assert p2.returncode == 0, err2.decode("utf-8", errors="replace")

    cold_out = tmp_path / "cold"
    cold_hash, _ = _cold_tree_hash(docs, cold_out)
    assert tree_hash(docs / "_site") == cold_hash


def test_jobs_validation_and_parallel_equivalence_over_250_pages(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        parse_jobs_value(0)
    with pytest.raises(ConfigError):
        parse_jobs_value("not-int")
    assert parse_jobs_value("auto") >= 1
    assert main(["build", str(tmp_path), "--jobs", "0"]) == 2

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "snippets").mkdir()
    (docs / "snippets" / "inc.md").write_text("Snippet body.\n", encoding="utf-8")
    (docs / "index.md").write_text(
        "# Docs Home\n\n{{#include snippets/inc.md}}\n\nSee [p0](g0/p0.md).\n",
        encoding="utf-8",
    )
    for g in range(5):
        gdir = docs / f"g{g}"
        gdir.mkdir()
        for j in range(52):
            idx = g * 52 + j
            nxt = (idx + 1) % 260
            ng = nxt // 52
            np_idx = nxt % 52
            broken = "\nBroken [bad](../missing.md).\n" if idx % 37 == 0 else ""
            math_blk = "\n$$E = mc^2$$\n" if idx % 15 == 0 else ""
            (gdir / f"p{np_idx if False else j}.md").write_text(
                f"---\ntags: [t{idx % 4}]\n---\n\n"
                f"# Title {idx}\n\n"
                f"Body {idx} linking [next](../g{ng}/p{np_idx}.md#sec-{nxt}) "
                f"and [[Title {nxt}]].\n\n"
                f"## Sec {idx}\n\n"
                f"!!! note\n    Callout {idx}.\n"
                f"{math_blk}{broken}",
                encoding="utf-8",
            )

    out1 = tmp_path / "out_j1"
    out2 = tmp_path / "out_j2"
    out_auto = tmp_path / "out_auto"

    base_cfg = load_config(docs)
    r1 = run_pipeline(replace(base_cfg, output_dir=out1, jobs=1), write=True)
    r2 = run_pipeline(replace(base_cfg, output_dir=out2, jobs=2), write=True)
    r_auto = run_pipeline(
        replace(base_cfg, output_dir=out_auto, jobs=parse_jobs_value("auto")),
        write=True,
    )

    h1 = tree_hash(out1)
    assert h1 == tree_hash(out2)
    assert h1 == tree_hash(out_auto)
    assert _diag_sigs(r1.diagnostics) == _diag_sigs(r2.diagnostics)
    assert _diag_sigs(r1.diagnostics) == _diag_sigs(r_auto.diagnostics)

    # Trigger Stage B warm parallel resolve+render (> 200 misses under jobs=2)
    for j in range(210):
        g = j // 52
        k = j % 52
        pf = docs / f"g{g}" / f"p{k}.md"
        pf.write_text(pf.read_text(encoding="utf-8") + f"\nEdited warm {j}.\n", encoding="utf-8")

    r_warm_j1 = run_pipeline(replace(base_cfg, output_dir=out1, jobs=1), write=True)
    r_warm_j2 = run_pipeline(replace(base_cfg, output_dir=out2, jobs=2), write=True)
    assert tree_hash(out1) == tree_hash(out2)
    assert _diag_sigs(r_warm_j1.diagnostics) == _diag_sigs(r_warm_j2.diagnostics)
    out_cold = tmp_path / "out_cold"
    assert main(["build", str(docs), "--out", str(out_cold), "--no-cache", "--quiet"]) == 0
    assert tree_hash(out2) == tree_hash(out_cold)
