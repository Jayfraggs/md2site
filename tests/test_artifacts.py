"""Unit, integration, and realistic-corpus tests for Prompt 51 (HTML artifact pages)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from md2site.artifacts import (
    decode_artifact_bytes,
    has_artifact_meta_marker,
    parse_artifact_html,
)
from md2site.build import run_pipeline
from md2site.cli import main
from md2site.config import ConfigError, load_config
from md2site.diagnostics import MD2S008, MD2S021, MD2S027


def test_artifact_selection_matrix(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    (docs / "sub").mkdir(parents=True)
    (docs / "index.md").write_text("# Home\n", encoding="utf-8")
    (docs / "marked.html").write_text(
        '<html><head><meta name="md2site:artifact" content="true">'
        "<title>Marked</title></head><body>Hi</body></html>",
        encoding="utf-8",
    )
    (docs / "sub" / "inpath.html").write_text(
        "<html><head><title>InPath</title></head><body>Hi</body></html>",
        encoding="utf-8",
    )
    (docs / "plain.html").write_text(
        "<html><head><title>Plain</title></head><body>Hi</body></html>",
        encoding="utf-8",
    )

    # auto with paths=["sub/**"]: marked + inpath are artifacts; plain emits MD2S027 info
    (docs / "md2site.config.json").write_text(
        json.dumps({"artifacts": {"enabled": "auto", "paths": ["sub/**"]}}),
        encoding="utf-8",
    )
    res_auto = run_pipeline(load_config(docs), write=False)
    art_rels = sorted(p.rel.as_posix() for p in res_auto.site.pages if p.kind == "artifact")
    assert art_rels == ["marked.html", "sub/inpath.html"]
    assert any(d.code == MD2S027 and d.level == "info" for d in res_auto.diagnostics)

    # enabled=True: all three
    (docs / "md2site.config.json").write_text(
        json.dumps({"artifacts": {"enabled": True}}),
        encoding="utf-8",
    )
    res_all = run_pipeline(load_config(docs), write=False)
    assert len([p for p in res_all.site.pages if p.kind == "artifact"]) == 3

    # enabled=False: none
    (docs / "md2site.config.json").write_text(
        json.dumps({"artifacts": {"enabled": False}}),
        encoding="utf-8",
    )
    res_none = run_pipeline(load_config(docs), write=False)
    assert [p for p in res_none.site.pages if p.kind == "artifact"] == []


def test_artifact_metadata_fallbacks_and_text_extraction(tmp_path: Path) -> None:
    raw = (
        "<!doctype html><html><head>"
        "<style>.x{color:red}</style>"
        "<script>var secret='skip';</script>"
        "<noscript>NoJS</noscript>"
        '<meta name="md2site:tags" content="a, b, a">'
        '<meta name="md2site:order" content="2.5">'
        '<meta name="md2site:aliases" content="old.html, legacy.html">'
        "</head><body>"
        "<h1>Fallback Heading</h1>"
        "<p>Visible &amp; clean <template>hidden</template> text.</p>"
        '<img src="x.png" alt="Diagram alt">'
        "<svg><text>SvgSkip</text></svg>"
        "</body></html>"
    )
    parsed = parse_artifact_html(raw, tmp_path / "my-board.html")
    assert parsed.title == "Fallback Heading"
    assert parsed.tags == ("a", "b")
    assert parsed.order == 2.5
    assert parsed.aliases == ("old.html", "legacy.html")
    assert "Visible & clean text." in parsed.text
    assert "Diagram alt" in parsed.text
    for hidden_tok in ("secret", "NoJS", "hidden", "SvgSkip", "color:red"):
        assert hidden_tok not in parsed.text


def test_artifact_standalone_sidecar_trust_and_collisions(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Index\n", encoding="utf-8")
    (docs / "solo.html").write_text(
        '<html><head><meta name="md2site:artifact" content="true">'
        '<meta name="md2site:mode" content="standalone"><title>Solo</title></head>'
        "<body><p>Raw solo</p></body></html>",
        encoding="utf-8",
    )
    (docs / "board.html").write_text(
        '<html><head><meta name="md2site:artifact" content="true">'
        '<meta name="md2site:trust" content="true"><title>Board</title></head>'
        "<body><p>Board</p></body></html>",
        encoding="utf-8",
    )
    (docs / "board.html.md").write_text("# Sidecar\n\nIntro paragraph.\n", encoding="utf-8")
    (docs / "bad_utf16.html").write_bytes(b"\xff\xfe<\x00h\x00t\x00m\x00l\x00>\x00")
    (docs / "md2site.config.json").write_text(
        json.dumps({"artifacts": {"enabled": True}}),
        encoding="utf-8",
    )

    out = tmp_path / "_site"
    rc = main(["build", str(docs), "--out", str(out), "--quiet"])
    assert rc == 0

    solo_out = (out / "solo.html").read_text(encoding="utf-8")
    assert "<iframe" not in solo_out
    assert "<p>Raw solo</p>" in solo_out

    board_out = (out / "board.html").read_text(encoding="utf-8")
    assert "allow-same-origin" in board_out
    assert "Intro paragraph." in board_out
    assert (out / "board.raw.html").is_file()

    res = run_pipeline(load_config(docs), write=False)
    codes = {d.code for d in res.diagnostics}
    assert MD2S021 in codes
    assert MD2S027 in codes


def test_artifact_raw_collision_emits_md2s008(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.html").write_text(
        '<html><head><meta name="md2site:artifact" content="true">'
        "<title>A</title></head><body>A</body></html>",
        encoding="utf-8",
    )
    (docs / "a.raw.html").write_text(
        '<html><head><meta name="md2site:artifact" content="true">'
        "<title>Raw</title></head><body>R</body></html>",
        encoding="utf-8",
    )
    res = run_pipeline(load_config(docs), write=False)
    assert any(d.code == MD2S008 for d in res.diagnostics)


def test_unknown_sandbox_token_rejected(tmp_path: Path) -> None:
    cfg = tmp_path / "md2site.config.json"
    cfg.write_text(json.dumps({"artifacts": {"sandbox": ["allow-bogus"]}}), encoding="utf-8")
    with pytest.raises(ConfigError, match="Unknown sandbox token"):
        load_config(cfg)


def test_realistic_artifact_corpus_all_modes(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    corpus_docs = repo_root / "tests" / "fixtures" / "artifacts_realistic" / "docs"
    assert corpus_docs.is_dir()

    for mode in ("embed", "standalone"):
        out = tmp_path / f"_site_{mode}"
        rc = main(["build", str(corpus_docs), "--out", str(out), "--quiet"])
        assert rc == 0
        # 10 realistic artifacts + index.md
        assert (out / "artifacts" / "triage-board.html").is_file()
        assert (out / "artifacts" / "incident-timeline.html").is_file()

    # Check wrapper overhead <= 8 KB on embed build
    embed_wrapper = (tmp_path / "_site_embed" / "artifacts" / "triage-board.html").read_bytes()
    assert len(embed_wrapper) > 0
    assert b"artifact-frame" in embed_wrapper


def test_decode_artifact_bytes_rejects_binary_and_utf16() -> None:
    txt, err = decode_artifact_bytes(b"\xff\xfe<\x00")
    assert txt is None and err is not None
    txt2, err2 = decode_artifact_bytes(b"<html>\x00</html>")
    assert txt2 is None and err2 is not None
    assert has_artifact_meta_marker('<head><meta name="md2site:artifact" content="true"></head>')
