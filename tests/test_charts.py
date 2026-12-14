"""Unit, integration, validity, and determinism tests for Prompt 49 (charts & stats)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path

import pytest

from md2site.build import run_pipeline
from md2site.chartmath import (
    compute_nice_ticks,
    format_number,
    parse_decimal,
    plan_category_labels,
)
from md2site.cli import main
from md2site.config import load_config
from md2site.diagnostics import MD2S021, MD2S025
from md2site.ext_charts import (
    parse_chart_data,
    parse_chart_info,
    render_chart_figure,
)

TICK_RANGES = [
    (Decimal(0), Decimal(0)),
    (Decimal(1), Decimal(1)),
    (Decimal(-5), Decimal(-5)),
    (Decimal(0), Decimal(1)),
    (Decimal(0), Decimal(5)),
    (Decimal(0), Decimal(10)),
    (Decimal(0), Decimal(100)),
    (Decimal(0), Decimal(210)),
    (Decimal(184), Decimal(210)),
    (Decimal(-10), Decimal(10)),
    (Decimal(-100), Decimal(-10)),
    (Decimal(-50), Decimal(0)),
    (Decimal("0.001"), Decimal("0.009")),
    (Decimal("0.000001"), Decimal("0.000007")),
    (Decimal("1e9"), Decimal("5e9")),
    (Decimal("1e12"), Decimal("9e12")),
    (Decimal("-1e6"), Decimal("2e6")),
    (Decimal("1.23"), Decimal("4.56")),
    (Decimal("-3.14"), Decimal("2.71")),
    (Decimal(2), Decimal(12)),
    (Decimal(3), Decimal(8)),
    (Decimal(0), Decimal("0.25")),
    (Decimal("0.1"), Decimal("0.9")),
    (Decimal("99.5"), Decimal("100.5")),
    (Decimal(1000), Decimal(1005)),
    (Decimal(-1000), Decimal(1000)),
    (Decimal("0.0001"), Decimal("0.0002")),
    (Decimal(7), Decimal(77)),
    (Decimal(13), Decimal(89)),
    (Decimal(0), Decimal(1000000)),
    (Decimal(-99), Decimal(-1)),
    (Decimal("-0.5"), Decimal("0.5")),
    (Decimal("-0.01"), Decimal("0.02")),
    (Decimal(42), Decimal(43)),
    (Decimal(500), Decimal(500)),
    (Decimal(-500), Decimal(-500)),
    (Decimal(0), Decimal(3)),
    (Decimal(0), Decimal(7)),
    (Decimal(0), Decimal(19)),
    (Decimal(0), Decimal(49)),
    (Decimal(0), Decimal(99)),
]


@pytest.mark.parametrize(("vmin", "vmax"), TICK_RANGES)
def test_compute_nice_ticks_table(vmin: Decimal, vmax: Decimal) -> None:
    scale = compute_nice_ticks(vmin, vmax, include_zero=False)
    assert 3 <= len(scale.ticks) <= 7
    assert scale.lo <= vmin
    assert scale.hi >= vmax
    assert scale.ticks[0] == scale.lo
    assert scale.ticks[-1] == scale.hi


def test_format_number_variants() -> None:
    assert format_number(Decimal("-0.0")) == "0"
    assert format_number(Decimal("12.345"), fmt="int") == "12"
    assert format_number(Decimal("12.5"), fmt="int") == "13"
    assert format_number(Decimal("1.5"), fmt="float") == "1.50"
    assert format_number(Decimal("0.256"), fmt="percent", decimals=1) == "25.6%"
    assert format_number(Decimal("1e3")) == "1000"
    assert format_number(Decimal("184"), unit=" ms") == "184 ms"


def test_parse_decimal_rejects_locale_and_non_finite() -> None:
    assert parse_decimal("1234.5") == Decimal("1234.5")
    assert parse_decimal("1e3") == Decimal("1000")
    assert parse_decimal("-0") == Decimal(0)
    for bad in ("1,234.5", "1_000", "NaN", "Infinity", "-inf", "abc", "$10", ""):
        with pytest.raises(ValueError):
            parse_decimal(bad)


def test_label_collision_layout() -> None:
    short = plan_category_labels(["A", "B", "C"], Decimal(500))
    assert short.step == 1
    assert short.rotate_deg == 0

    many = plan_category_labels([f"Item-{i}" for i in range(60)], Decimal(500))
    assert many.step > 1


def test_info_string_parser_and_escapes() -> None:
    spec, diags, err = parse_chart_info(
        r'chart type=line title="A \"quoted\" title" x=day y=a,b unit="ms" unknown=1'
    )
    assert err is None
    assert spec is not None
    assert spec.chart_type == "line"
    assert spec.title == 'A "quoted" title'
    assert spec.y_cols == ("a", "b")
    assert len(diags) == 1 and diags[0][0] == MD2S021

    _, _, over_err = parse_chart_info("chart " + "x=a " * 600)
    assert over_err is not None


def test_csv_and_json_edge_cases_and_limits() -> None:
    spec, _, _ = parse_chart_info("chart type=bar x=k y=v")
    assert spec is not None

    # BOM + CRLF + quoted comma + gap
    data = parse_chart_data('\ufeffk,v\r\n"a,1",10\r\nb,\r\nc,20\r\n', spec)
    assert data.categories == ("a,1", "b", "c")
    assert data.series[0].values == (Decimal(10), None, Decimal(20))

    # JSON array of objects
    jdata = parse_chart_data('[{"k":"x","v":4},{"k":"y","v":9}]', spec)
    assert jdata.categories == ("x", "y")
    assert jdata.series[0].values == (Decimal(4), Decimal(9))

    # Ragged CSV -> error
    with pytest.raises(ValueError, match="Ragged"):
        parse_chart_data("k,v\na,1,2\n", spec)

    # Duplicate headers -> error
    with pytest.raises(ValueError, match="duplicate"):
        parse_chart_data("k,k\na,1\n", spec)

    # Nested JSON -> error
    with pytest.raises(ValueError, match="Nested"):
        parse_chart_data('[{"k":"a","v":{"nested":1}}]', spec)

    # Point limit boundary: 5000 ok, 5001 error
    ok_csv = "k,v\n" + "\n".join(f"p{i},{i}" for i in range(5000))
    assert len(parse_chart_data(ok_csv, spec, max_points=5000).categories) == 5000
    bad_csv = "k,v\n" + "\n".join(f"p{i},{i}" for i in range(5001))
    with pytest.raises(ValueError, match="maximum"):
        parse_chart_data(bad_csv, spec, max_points=5000)

    # Series limit boundary: 12 ok, 13 error
    spec_auto, _, _ = parse_chart_info("chart type=bar x=k")
    assert spec_auto is not None
    cols_12 = ",".join(f"s{i}" for i in range(12))
    vals_12 = ",".join("1" for _ in range(12))
    assert len(parse_chart_data(f"k,{cols_12}\na,{vals_12}\n", spec_auto).series) == 12
    cols_13 = ",".join(f"s{i}" for i in range(13))
    vals_13 = ",".join("1" for _ in range(13))
    with pytest.raises(ValueError, match="series"):
        parse_chart_data(f"k,{cols_13}\na,{vals_13}\n", spec_auto)


@pytest.mark.parametrize(
    "info",
    [
        'chart type=bar title="Bar" x=k y=v',
        'chart type=hbar title="HBar" x=k y=v',
        'chart type=bar stacked=true title="Stacked" x=k y=a,b',
        'chart type=line title="Line" x=k y=a,b',
        'chart type=sparkline title="Spark" y=v',
    ],
)
def test_rendered_svg_is_valid_xml_and_deterministic(info: str) -> None:
    spec, _, err = parse_chart_info(info)
    assert err is None and spec is not None
    if "a,b" in info:
        body = "k,a,b\nW1,10,20\nW2,15,25\nW3,-5,12\n"
    elif "x=k" in info:
        body = "k,v\nW1,10\nW2,25\nW3,15\n"
    else:
        body = "v\n3\n5\n4\n8\n"
    data = parse_chart_data(body, spec)
    out1 = render_chart_figure(spec, data, page_rel="p.md", chart_idx=0)
    out2 = render_chart_figure(spec, data, page_rel="p.md", chart_idx=0)
    assert out1 == out2
    assert "NaN" not in out1 and "inf" not in out1 and "None" not in out1

    svg_start = out1.index("<svg")
    svg_end = out1.index("</svg>") + len("</svg>")
    root = ET.fromstring(out1[svg_start:svg_end])
    assert root.tag.endswith("svg")
    assert "viewBox" in root.attrib


def test_charts_sanitize_search_and_page_limit(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    many_charts = "\n".join(
        f'```chart type=sparkline title="C{i}" y=v\nv\n1\n2\n```' for i in range(201)
    )
    (docs / "index.md").write_text(
        "# Home\n\n"
        '```chart type=bar title="Latency" caption="CapText" x=w y=ms\n'
        "w,ms\nW1,42\n```\n\n"
        "::: stats\nNot a list\n:::\n",
        encoding="utf-8",
    )
    (docs / "many.md").write_text("# Many\n\n" + many_charts, encoding="utf-8")
    (docs / "md2site.config.json").write_text('{"html_policy": "sanitize"}\n', encoding="utf-8")

    out = tmp_path / "_site"
    rc = main(["build", str(docs), "--out", str(out), "--quiet"])
    assert rc == 0

    idx_html = (out / "index.html").read_text(encoding="utf-8")
    assert 'class="chart chart-bar"' in idx_html
    assert "<svg" in idx_html
    assert 'class="component-fallback"' in idx_html

    res = run_pipeline(load_config(docs), write=False)
    codes = {d.code for d in res.diagnostics}
    assert MD2S025 in codes
    assert MD2S021 in codes

    idx_page = next(p for p in res.site.pages if str(p.rel) == "index.md")
    assert "Latency" in idx_page.text
    assert "CapText" in idx_page.text
    assert "chart-bar-rect" not in idx_page.text
