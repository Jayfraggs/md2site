"""End-to-end fixture validation, site crawler, and Principle scan tests."""

from __future__ import annotations

import json
import re
import shutil
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

import pytest

from md2site.cli import main

_FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
_SITE_FULL = _FIXTURES_DIR / "site_full"
_SITE_BROKEN = _FIXTURES_DIR / "site_broken"


class _AttrAndIdParser(HTMLParser):
    """Collect all href/src attributes, id attributes, and <head> text."""

    def __init__(self) -> None:
        super().__init__()
        self.refs: list[tuple[str, str]] = []
        self.ids: set[str] = set()
        self.in_head = False
        self.head_refs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "head":
            self.in_head = True
        attr_dict = dict(attrs)
        if "id" in attr_dict and attr_dict["id"]:
            self.ids.add(attr_dict["id"])
        for attr_name in ("href", "src"):
            val = attr_dict.get(attr_name)
            if val is not None:
                self.refs.append((attr_name, val))
                if self.in_head:
                    self.head_refs.append(val)

    def handle_endtag(self, tag: str) -> None:
        if tag == "head":
            self.in_head = False


def test_site_full_check_has_zero_diagnostics(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    copy_root = tmp_path / "site_full"
    shutil.copytree(_SITE_FULL, copy_root)

    rc = main(["check", str(copy_root / "docs"), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["summary"]["pages"] == 7
    assert payload["summary"]["errors"] == 0
    assert payload["summary"]["warnings"] == 0
    assert payload["diagnostics"] == []


def test_site_broken_check_emits_all_seeded_diagnostics(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    copy_root = tmp_path / "site_broken"
    shutil.copytree(_SITE_BROKEN, copy_root)

    rc = main(["check", str(copy_root / "docs"), "--json"])
    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    diags = payload["diagnostics"]
    assert payload["summary"]["pages"] == 7
    assert len(diags) == 10

    by_code = {d["code"]: d for d in diags}
    assert set(by_code) == {f"MD2S{i:03d}" for i in range(1, 11)}

    assert by_code["MD2S001"]["file"] == "index.md"
    assert by_code["MD2S001"]["line"] == 3
    assert by_code["MD2S001"]["suggestion"] == "guide/setup.md"

    assert by_code["MD2S002"]["file"] == "index.md"
    assert by_code["MD2S002"]["line"] == 4
    assert by_code["MD2S002"]["suggestion"] == "assets/logo.png"

    assert by_code["MD2S003"]["file"] == "index.md"
    assert by_code["MD2S003"]["line"] == 5

    assert by_code["MD2S004"]["file"] == "index.md"
    assert by_code["MD2S004"]["line"] == 6

    assert by_code["MD2S005"]["file"] == "index.md"
    assert by_code["MD2S005"]["line"] == 7

    assert by_code["MD2S006"]["file"] == "index.md"
    assert by_code["MD2S006"]["line"] == 8
    assert by_code["MD2S006"]["suggestion"] == "guide/setup.md"

    assert by_code["MD2S007"]["file"] == "index.md"
    assert by_code["MD2S007"]["line"] == 9

    assert by_code["MD2S008"]["file"] == "guide/README.md"
    assert by_code["MD2S008"]["line"] is None

    assert by_code["MD2S009"]["file"] == "bad_fm.md"
    assert by_code["MD2S009"]["line"] == 1

    assert by_code["MD2S010"]["file"] == "index.md"
    assert by_code["MD2S010"]["line"] == 10


@pytest.mark.parametrize("mode", ["relative", "editor", "remote", "auto"])
def test_crawl_site_full_all_modes_and_principles(
    mode: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    copy_root = tmp_path / f"site_{mode}"
    shutil.copytree(_SITE_FULL, copy_root)
    docs_dir = copy_root / "docs"
    out_dir = docs_dir / "_site"

    rc = main(["build", str(docs_dir), "--mode", mode, "--strict"])
    assert rc == 0
    capsys.readouterr()

    html_files = sorted(out_dir.rglob("*.html"))
    assert len(html_files) == 8
    assert (out_dir / "404.html").is_file()
    assert (out_dir / ".nojekyll").is_file()

    # Parse all HTML files first so we can verify cross-page #id fragments.
    parsed_pages: dict[Path, _AttrAndIdParser] = {}
    for html_path in html_files:
        parser = _AttrAndIdParser()
        parser.feed(html_path.read_text(encoding="utf-8"))
        parsed_pages[html_path.resolve()] = parser

    for html_path in html_files:
        content = html_path.read_text(encoding="utf-8")
        parser = parsed_pages[html_path.resolve()]

        # Principle scan on HTML
        assert 'type="module"' not in content
        assert "fetch(" not in content
        assert 'href="/' not in content
        assert 'src="/' not in content
        assert "<base" not in content.lower()
        for head_ref in parser.head_refs:
            assert not head_ref.startswith(("http://", "https://"))
        if mode != "editor":
            assert "/home/" not in content
            assert "/Users/" not in content
            assert not re.search(r"[A-Za-z]:\\", content)

        for _attr_name, ref in parser.refs:
            if not ref or ref.startswith(("http://", "https://", "mailto:", "tel:", "vscode:")):
                continue
            if ref.startswith("#"):
                frag = unquote(ref[1:])
                assert frag in parser.ids, f"Missing local anchor #{frag} in {html_path}"
                continue

            assert not ref.startswith("/"), f"Root-absolute link {ref} in {html_path}"
            pre_frag, _, frag_part = ref.partition("#")
            path_part, _, _query_part = pre_frag.partition("?")
            assert not path_part.endswith("/"), f"Bare directory link {ref} in {html_path}"

            target_fs = (html_path.parent / unquote(path_part)).resolve()
            assert target_fs.is_file(), f"Dead internal target {ref} -> {target_fs} in {html_path}"

            if frag_part and target_fs.suffix.lower() == ".html":
                target_parser = parsed_pages.get(target_fs)
                assert target_parser is not None
                assert unquote(frag_part) in target_parser.ids, (
                    f"Missing cross-page anchor #{frag_part} in {target_fs} from {html_path}"
                )

    # Principle scan on CSS and first-party JS (vendored JS checked for no ESM)
    for asset_file in sorted(out_dir.rglob("*")):
        if not asset_file.is_file():
            continue
        rel = asset_file.relative_to(out_dir).as_posix()
        if rel.startswith("assets/vendor/") and rel.endswith(".js"):
            assert 'type="module"' not in asset_file.read_text(encoding="utf-8", errors="ignore")
            continue
        if asset_file.suffix in (".css", ".js"):
            txt = asset_file.read_text(encoding="utf-8")
            assert 'type="module"' not in txt
            assert "fetch(" not in txt

    # search-index.js exists and parses cleanly
    search_idx_path = out_dir / "assets" / "search-index.js"
    assert search_idx_path.is_file()
    search_raw = search_idx_path.read_text(encoding="utf-8")
    assert search_raw.startswith("window.__MD2SITE_INDEX__=[")
    assert search_raw.endswith("];")
    search_entries = json.loads(
        search_raw.removeprefix("window.__MD2SITE_INDEX__=").removesuffix(";")
    )
    assert len(search_entries) == 7

    # Mermaid vendor present because site_full includes a Mermaid page; KaTeX omitted
    assert (out_dir / "assets" / "vendor" / "mermaid.min.js").is_file()
    assert not (out_dir / "assets" / "vendor" / "katex.min.js").exists()


def test_mermaid_and_katex_vendors_omitted_when_unused(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("# Simple\n\nNo diagrams or math ($5).\n", encoding="utf-8")

    assert main(["build", str(docs)]) == 0
    assert not (docs / "_site" / "assets" / "vendor" / "mermaid.min.js").exists()
    assert not (docs / "_site" / "assets" / "vendor" / "katex.min.js").exists()
    assert not (docs / "_site" / "assets" / "math-init.js").exists()


def test_crawl_local_links_with_query_parameters(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "guide.md").write_text("# Guide\n\n## Install\n", encoding="utf-8")
    (docs / "pic.png").write_bytes(b"PNG")
    (docs / "index.md").write_text(
        "# Home\n\n- [Guide](./guide.md?tab=mac#install)\n- ![Pic](./pic.png?v=2)\n",
        encoding="utf-8",
    )

    rc = main(["build", str(docs), "--strict"])
    capsys.readouterr()
    assert rc == 0

    out_dir = docs / "_site"
    html_text = (out_dir / "index.html").read_text(encoding="utf-8")
    assert 'href="./guide.html?tab=mac#install"' in html_text
    assert 'src="./pic.png?v=2"' in html_text

    parser = _AttrAndIdParser()
    parser.feed(html_text)
    for _attr, ref in parser.refs:
        if not ref or ref.startswith(("#", "http://", "https://", "mailto:", "tel:")):
            continue
        pre_frag, _, _frag = ref.partition("#")
        path_part, _, _query = pre_frag.partition("?")
        assert (out_dir / unquote(path_part)).is_file()
