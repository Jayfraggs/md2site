"""Unit and property tests for site/page SEO metadata, favicon, lang/dir, and image attrs."""

from __future__ import annotations

import json
import struct
from html.parser import HTMLParser
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from md2site.build import run_pipeline
from md2site.cli import main
from md2site.config import ConfigError, is_valid_lang_tag, load_config
from md2site.site_files import (
    RTL_LANG_SUBTAGS,
    read_image_dimensions,
    truncate_description,
)

# 1x1 transparent PNG (67 bytes)
_PNG_1X1 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\rIDATx\xdac`\x00\x00\x00"
    b"\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
)


class _HeadAndImgParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.html_attrs: dict[str, str | None] = {}
        self.metas: list[dict[str, str | None]] = []
        self.links: list[dict[str, str | None]] = []
        self.imgs: list[dict[str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        d = dict(attrs)
        if tag == "html":
            self.html_attrs = d
        elif tag == "meta":
            self.metas.append(d)
        elif tag == "link":
            self.links.append(d)
        elif tag == "img":
            self.imgs.append(d)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)


def _write_cfg(tmp_path: Path, docs: Path, **extra: object) -> Path:
    payload = {"docs_dir": str(docs), "output_dir": str(tmp_path / "_site"), **extra}
    cfg_path = tmp_path / "md2site.config.json"
    cfg_path.write_text(json.dumps(payload), encoding="utf-8")
    return cfg_path


def test_site_url_normalization_and_validation(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Home\n", encoding="utf-8")

    cfg_path = _write_cfg(tmp_path, docs, site_url="https://docs.example.com/proj")
    cfg = load_config(docs, config_file=cfg_path)
    assert cfg.site_url == "https://docs.example.com/proj/"

    _write_cfg(tmp_path, docs, site_url="docs.example.com")
    with pytest.raises(ConfigError, match="http://"):
        load_config(docs, config_file=cfg_path)

    exit_code = main(["build", str(docs), "--config", str(cfg_path)])
    assert exit_code == 2


def test_lang_validation_and_rtl_dir(tmp_path: Path) -> None:
    assert is_valid_lang_tag("en")
    assert is_valid_lang_tag("en-US")
    assert is_valid_lang_tag("pt-BR")
    assert not is_valid_lang_tag("")
    assert not is_valid_lang_tag("123")
    assert not is_valid_lang_tag("en_US")

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Home\n", encoding="utf-8")
    for code in sorted(RTL_LANG_SUBTAGS):
        (docs / f"{code}.md").write_text(
            f"---\nlang: {code}\n---\n\n# Page {code}\n",
            encoding="utf-8",
        )
    (docs / "ltr.md").write_text("---\nlang: fr-FR\n---\n\n# Bonjour\n", encoding="utf-8")

    cfg_path = _write_cfg(tmp_path, docs, lang="en-US")
    cfg = load_config(docs, config_file=cfg_path)
    res = run_pipeline(cfg)
    assert not [d for d in res.diagnostics if d.level == "error"]

    idx_html = (cfg.output_dir / "index.html").read_text(encoding="utf-8")
    p = _HeadAndImgParser()
    p.feed(idx_html)
    assert p.html_attrs.get("lang") == "en-US"
    assert "dir" not in p.html_attrs

    for code in sorted(RTL_LANG_SUBTAGS):
        page_html = (cfg.output_dir / f"{code}.html").read_text(encoding="utf-8")
        pr = _HeadAndImgParser()
        pr.feed(page_html)
        assert pr.html_attrs.get("lang") == code
        assert pr.html_attrs.get("dir") == "rtl"

    ltr_html = (cfg.output_dir / "ltr.html").read_text(encoding="utf-8")
    pl = _HeadAndImgParser()
    pl.feed(ltr_html)
    assert pl.html_attrs.get("lang") == "fr-FR"
    assert "dir" not in pl.html_attrs

    _write_cfg(tmp_path, docs, lang="bad_lang!")
    with pytest.raises(ConfigError, match="lang"):
        load_config(docs, config_file=cfg_path)


def test_description_priority_and_word_boundary_truncation(tmp_path: Path) -> None:
    long_text = " ".join(["documentation"] * 20)
    truncated = truncate_description(long_text, 160)
    assert len(truncated) <= 160
    assert truncated.endswith("…")
    assert not truncated[:-1].endswith(" ")

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "fm.md").write_text(
        "---\ndescription: Explicit front matter summary.\n---\n\n# Title\n\nBody paragraph.\n",
        encoding="utf-8",
    )
    (docs / "body.md").write_text(
        "# Title\n\n"
        "[TOC]\n\n"
        "> [!NOTE]\n> Callout before first paragraph.\n\n"
        "First real `inline code` paragraph.\n\n"
        "Second paragraph.\n",
        encoding="utf-8",
    )
    (docs / "fallback.md").write_text("# Heading Only\n\n## Sub\n", encoding="utf-8")

    cfg_path = _write_cfg(tmp_path, docs, description="Site wide fallback description.")
    cfg = load_config(docs, config_file=cfg_path)
    run_pipeline(cfg)

    def _desc(name: str) -> str:
        parser = _HeadAndImgParser()
        parser.feed((cfg.output_dir / name).read_text(encoding="utf-8"))
        for m in parser.metas:
            if m.get("name") == "description":
                return m.get("content") or ""
        return ""

    assert _desc("fm.html") == "Explicit front matter summary."
    assert _desc("body.html") == "First real inline code paragraph."
    assert _desc("fallback.html") == "Site wide fallback description."


def test_favicon_variants_and_missing_diagnostic(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Home\n", encoding="utf-8")
    (docs / "icon.png").write_bytes(_PNG_1X1)
    (docs / "icon.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"></svg>',
        encoding="utf-8",
    )
    (docs / "icon.ico").write_bytes(b"\x00\x00\x01\x00")

    # 1. Emoji + ZWJ sequence
    for emoji_val in ("🧪", "👨‍💻"):
        cfg_file = _write_cfg(tmp_path, docs, favicon=emoji_val)
        cfg = load_config(docs, config_file=cfg_file)
        run_pipeline(cfg)
        p = _HeadAndImgParser()
        p.feed((cfg.output_dir / "index.html").read_text(encoding="utf-8"))
        icons = [ln for ln in p.links if ln.get("rel") == "icon"]
        assert len(icons) == 1
        assert (icons[0].get("href") or "").startswith("data:image/svg+xml,")

    # 2. Local image files copied to assets/ with MIME type
    for filename, mime in (
        ("icon.png", "image/png"),
        ("icon.svg", "image/svg+xml"),
        ("icon.ico", "image/x-icon"),
    ):
        cfg_file = _write_cfg(tmp_path, docs, favicon=filename)
        cfg = load_config(docs, config_file=cfg_file)
        res = run_pipeline(cfg)
        assert not res.diagnostics
        assert (cfg.output_dir / "assets" / filename).is_file()
        p = _HeadAndImgParser()
        p.feed((cfg.output_dir / "index.html").read_text(encoding="utf-8"))
        icons = [ln for ln in p.links if ln.get("rel") == "icon"]
        assert icons[0].get("href") == f"./assets/{filename}"
        assert icons[0].get("type") == mime

    # 3. Missing local favicon -> MD2S002 warning, omitted from head
    cfg_file = _write_cfg(tmp_path, docs, favicon="missing/logo.png")
    cfg = load_config(docs, config_file=cfg_file)
    res = run_pipeline(cfg)
    assert any(d.code == "MD2S002" and d.level == "warning" for d in res.diagnostics)
    p = _HeadAndImgParser()
    p.feed((cfg.output_dir / "index.html").read_text(encoding="utf-8"))
    assert not [ln for ln in p.links if ln.get("rel") == "icon"]

    # 4. External URL passes through; unset omits icon link
    cfg_file = _write_cfg(tmp_path, docs, favicon="https://cdn.example.com/icon.png")
    cfg = load_config(docs, config_file=cfg_file)
    run_pipeline(cfg)
    p = _HeadAndImgParser()
    p.feed((cfg.output_dir / "index.html").read_text(encoding="utf-8"))
    assert [ln for ln in p.links if ln.get("rel") == "icon"][0].get(
        "href"
    ) == "https://cdn.example.com/icon.png"

    cfg_file = _write_cfg(tmp_path, docs)
    cfg = load_config(docs, config_file=cfg_file)
    run_pipeline(cfg)
    p = _HeadAndImgParser()
    p.feed((cfg.output_dir / "index.html").read_text(encoding="utf-8"))
    assert not [ln for ln in p.links if ln.get("rel") == "icon"]


def test_canonical_og_twitter_noindex_and_empty_site_url(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    (docs / "guide").mkdir(parents=True)
    (docs / "og.png").write_bytes(_PNG_1X1)
    (docs / "index.md").write_text("# Home\n\nHome summary.\n", encoding="utf-8")
    (docs / "guide" / "secret.md").write_text(
        "---\nnoindex: true\nimage: ../og.png\n---\n\n# Secret\n\nHidden page.\n",
        encoding="utf-8",
    )

    # Without site_url -> zero canonical/og:url/og:image http(s) URLs in head
    cfg = load_config(docs)
    run_pipeline(cfg)
    p_no = _HeadAndImgParser()
    p_no.feed((cfg.output_dir / "guide" / "secret.html").read_text(encoding="utf-8"))
    assert not [ln for ln in p_no.links if ln.get("rel") == "canonical"]
    for m in p_no.metas:
        if (m.get("property") or "").startswith("og:"):
            assert not (m.get("content") or "").startswith(("http://", "https://"))
        if m.get("name") == "robots":
            assert m.get("content") == "noindex"

    # With site_url -> canonical, og:url, og:image, twitter:card, generator
    cfg_path = _write_cfg(tmp_path, docs, site_url="https://x.dev/proj", social_image="og.png")
    cfg = load_config(docs, config_file=cfg_path)
    run_pipeline(cfg)

    p_idx = _HeadAndImgParser()
    p_idx.feed((cfg.output_dir / "index.html").read_text(encoding="utf-8"))
    canon = [ln for ln in p_idx.links if ln.get("rel") == "canonical"]
    assert canon[0].get("href") == "https://x.dev/proj/index.html"
    props = {m.get("property"): m.get("content") for m in p_idx.metas if m.get("property")}
    names = {m.get("name"): m.get("content") for m in p_idx.metas if m.get("name")}
    assert props["og:type"] == "website"
    assert props["og:url"] == "https://x.dev/proj/index.html"
    assert props["og:image"] == "https://x.dev/proj/og.png"
    assert names["twitter:card"] == "summary_large_image"
    assert (names["generator"] or "").startswith("md2site ")

    p_sec = _HeadAndImgParser()
    p_sec.feed((cfg.output_dir / "guide" / "secret.html").read_text(encoding="utf-8"))
    canon_s = [ln for ln in p_sec.links if ln.get("rel") == "canonical"]
    assert canon_s[0].get("href") == "https://x.dev/proj/guide/secret.html"
    props_s = {m.get("property"): m.get("content") for m in p_sec.metas if m.get("property")}
    assert props_s["og:type"] == "article"
    assert props_s["og:url"] == "https://x.dev/proj/guide/secret.html"
    assert props_s["og:image"] == "https://x.dev/proj/og.png"


def test_image_lazy_async_and_header_dimensions(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.png").write_bytes(_PNG_1X1)
    (docs / "b.gif").write_bytes(b"GIF89a" + struct.pack("<HH", 120, 80) + b"\x00\x00\x00\x00")
    (docs / "c.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="64px" height="32"></svg>',
        encoding="utf-8",
    )
    (docs / "index.md").write_text(
        "# Images\n\n"
        "![first](a.png)\n\n"
        "![second](b.gif)\n\n"
        "![third](c.svg)\n\n"
        '<img src="a.png" data-eager alt="eager">\n',
        encoding="utf-8",
    )

    cfg = load_config(docs)
    run_pipeline(cfg)
    out = (cfg.output_dir / "index.html").read_text(encoding="utf-8")
    p = _HeadAndImgParser()
    p.feed(out)
    md_imgs = [im for im in p.imgs if im.get("alt") in {"first", "second", "third", "eager"}]
    assert len(md_imgs) == 4

    assert md_imgs[0].get("width") == "1" and md_imgs[0].get("height") == "1"
    assert "loading" not in md_imgs[0]

    assert md_imgs[1].get("width") == "120" and md_imgs[1].get("height") == "80"
    assert md_imgs[1].get("loading") == "lazy"
    assert md_imgs[1].get("decoding") == "async"

    assert md_imgs[2].get("width") == "64" and md_imgs[2].get("height") == "32"
    assert md_imgs[2].get("loading") == "lazy"
    assert md_imgs[2].get("decoding") == "async"

    assert "loading" not in md_imgs[3]


def test_read_image_dimensions_formats(tmp_path: Path) -> None:
    png = tmp_path / "t.png"
    png.write_bytes(_PNG_1X1)
    assert read_image_dimensions(png) == (1, 1)

    gif = tmp_path / "t.gif"
    gif.write_bytes(b"GIF87a" + struct.pack("<HH", 200, 150) + b"\x00\x00")
    assert read_image_dimensions(gif) == (200, 150)

    jpg = tmp_path / "t.jpg"
    jpg.write_bytes(
        b"\xff\xd8\xff\xc0" + struct.pack(">HBHHB", 11, 8, 240, 320, 3) + b"\x01\x11\x00"
    )
    assert read_image_dimensions(jpg) == (320, 240)

    vp8x = tmp_path / "t_vp8x.webp"
    vp8x.write_bytes(
        b"RIFF"
        + struct.pack("<I", 22)
        + b"WEBPVP8X"
        + struct.pack("<I", 10)
        + b"\x00\x00\x00\x00"
        + (639).to_bytes(3, "little")
        + (479).to_bytes(3, "little")
    )
    assert read_image_dimensions(vp8x) == (640, 480)

    vp8l = tmp_path / "t_vp8l.webp"
    bits = ((479) << 14) | 639
    vp8l.write_bytes(
        b"RIFF\x00\x00\x00\x00WEBPVP8L\x00\x00\x00\x00\x2f" + struct.pack("<I", bits) + b"\x00" * 8
    )
    assert read_image_dimensions(vp8l) == (640, 480)

    vp8 = tmp_path / "t_vp8.webp"
    vp8.write_bytes(
        b"RIFF\x00\x00\x00\x00WEBPVP8 \x00\x00\x00\x00\x00\x00\x00\x9d\x01\x2a"
        + struct.pack("<HH", 800, 600)
    )
    assert read_image_dimensions(vp8) == (800, 600)

    svg = tmp_path / "t.svg"
    svg.write_text('<svg width="48" height="24"></svg>', encoding="utf-8")
    assert read_image_dimensions(svg) == (48, 24)


@given(
    title=st.text(
        alphabet=st.characters(
            blacklist_categories=("Cs", "Cc"),
            blacklist_characters=("\x00",),
        )
        | st.sampled_from(['"', "'", "<", ">", "&", "\n"]),
        min_size=1,
        max_size=40,
    ),
    desc=st.text(
        alphabet=st.characters(
            blacklist_categories=("Cs", "Cc"),
            blacklist_characters=("\x00",),
        )
        | st.sampled_from(['"', "'", "<", ">", "&", "\n"]),
        min_size=0,
        max_size=80,
    ),
)
@settings(max_examples=30, deadline=None)
def test_hypothesis_metadata_attribute_escaping(tmp_path_factory, title: str, desc: str) -> None:
    tmp = tmp_path_factory.mktemp("hyp_meta")
    docs = tmp / "docs"
    docs.mkdir()
    safe_title = title.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    safe_desc = desc.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    fm_lines = ["---", f'title: "{safe_title}"']
    if desc:
        fm_lines.append(f'description: "{safe_desc}"')
    fm_lines.append("---")
    (docs / "index.md").write_text(
        "\n".join(fm_lines) + "\n\n# Fallback Heading\n\nBody text.\n",
        encoding="utf-8",
    )
    cfg_file = _write_cfg(tmp, docs, site_url="https://example.com/")
    cfg = load_config(docs, config_file=cfg_file)
    run_pipeline(cfg)

    rendered = (cfg.output_dir / "index.html").read_text(encoding="utf-8")
    p = _HeadAndImgParser()
    p.feed(rendered)
    og_titles = [m for m in p.metas if m.get("property") == "og:title"]
    assert len(og_titles) == 1
    assert len([ln for ln in p.links if ln.get("rel") == "canonical"]) == 1
