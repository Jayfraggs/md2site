"""Unit tests for build-time foreign syntax detection (``src/md2site/foreign.py``)."""

from __future__ import annotations

import json
from pathlib import Path

from md2site.build import run_pipeline
from md2site.config import load_config
from md2site.diagnostics import MD2S016
from md2site.doctor import run_doctor


def _write_site(
    tmp_path: Path,
    files: dict[str, str],
    config: dict[str, object] | None = None,
) -> Path:
    docs = tmp_path / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    for rel, content in files.items():
        p = docs / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    if config is not None:
        (docs / "md2site.config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    return docs


def test_foreign_detectors_emit_one_info_per_page_per_family(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {
            "index.md": "# Home\n",
            "liquid.md": (
                "---\ntitle: Liquid\n---\n\n"
                "{% for x in site.posts %}\n"
                "{{ site.title }}\n"
                "{{ page.url | relative_url }}\n"
                "{% endfor %}\n"
            ),
            "hugo.md": "{{< figure src='a.png' >}}\n{{% notice note %}}\n{{< ref b.md >}}\n",
            "mdbook.md": "{{#include a.rs}}\n{{#rustdoc_include b.rs}}\n",
            "jsx.md": (
                "import Card from '@site/Card';\n\n"
                "<Tabs>\n<TabItem value='a'>A</TabItem>\n</Tabs>\n"
                "<Badge text='new' />\n"
            ),
            "myst.md": "```{note}\nHello\n```\n\nSee {doc}`other` and {ref}`anchor`.\n",
            "docsify.md": (
                "<!-- {docsify-ignore} -->\n"
                "?> Tip line\n"
                "!> Important line\n"
                "{::comment} hidden {::/comment}\n"
            ),
        },
        config={"includes": {"enabled": False}},
    )
    res = run_pipeline(load_config(docs), write=True)
    # Foreign syntax detectors emit ONLY info diagnostics, never warnings/errors
    assert not [d for d in res.diagnostics if d.level != "info"]

    by_file_target = [(d.file, d.target, d.line) for d in res.diagnostics if d.code == MD2S016]
    assert ("liquid.md", "liquid", 5) in by_file_target
    assert sum(1 for d in res.diagnostics if d.file == "liquid.md" and d.code == MD2S016) == 1
    assert ("hugo.md", "hugo_shortcode", 1) in by_file_target
    assert ("mdbook.md", "mdbook_directive", 1) in by_file_target
    assert ("jsx.md", "mdx_jsx", 1) in by_file_target
    assert ("myst.md", "myst_sphinx", 1) in by_file_target
    assert ("docsify.md", "docsify", 1) in by_file_target


def test_foreign_no_false_positives_on_code_prose_placeholders_and_attr_lists(
    tmp_path: Path,
) -> None:
    docs = _write_site(
        tmp_path,
        {
            "index.md": (
                "# Valid Markdown\n\n"
                "## Styled Heading { #custom .lead data-id=42 }\n\n"
                "You can import data from a CSV file or export tables directly.\n\n"
                "Replace <USERNAME> and <YOUR_API_TOKEN> before running.\n\n"
                "Inline examples like `{% raw %}`, `{{< ref >}}`, `<Tabs>`, and `{doc}`.\n\n"
                "```liquid\n{% if site.ok %}{{ page.title }}{% endif %}\n```\n\n"
                "```mdx\nimport Foo from './Foo';\n<Card title='x' />\n```\n\n"
                "{: .table-class }\n"
            ),
        },
    )
    res = run_pipeline(load_config(docs), write=False)
    assert res.diagnostics == []


def test_foreign_syntax_warnings_false_suppresses_build_info_but_keeps_doctor(
    tmp_path: Path,
) -> None:
    docs = _write_site(
        tmp_path,
        {
            "index.md": "# Page\n\n{% assign x = 1 %}\n{{< figure >}}\n",
        },
        config={"foreign_syntax_warnings": False},
    )
    cfg = load_config(docs)
    assert cfg.foreign_syntax_warnings is False

    res = run_pipeline(cfg, write=False)
    assert not [d for d in res.diagnostics if d.code == MD2S016]

    rep = run_doctor(cfg)
    det_ids = {f.id for f in rep.foreign_syntax}
    assert {"liquid", "hugo_shortcode"} <= det_ids


def test_foreign_syntax_inside_include_remaps_line_and_via(tmp_path: Path) -> None:
    docs = _write_site(
        tmp_path,
        {
            "main.md": "# Main\n\n{{#include snippet.txt}}\n",
            "snippet.txt": "Normal line\n{% if user.admin %}Hello{% endif %}\n",
        },
    )
    res = run_pipeline(load_config(docs), write=False)
    infos = [d for d in res.diagnostics if d.code == MD2S016 and d.file == "main.md"]
    assert len(infos) == 1
    assert infos[0].line == 3
    assert "(via snippet.txt:2)" in infos[0].message
