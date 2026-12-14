"""Build-time SVG chart parser, layout, and accessible renderer."""

from __future__ import annotations

import csv
import hashlib
import html
import io
import json
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from markdown_it.token import Token

from md2site.chartmath import (
    compute_nice_ticks,
    fmt_coord,
    format_number,
    parse_decimal,
    plan_category_labels,
)
from md2site.diagnostics import MD2S021, MD2S024

MAX_INFO_BYTES = 2048
MAX_SERIES = 12
CHART_TYPES = frozenset({"bar", "hbar", "line", "sparkline"})
CHART_FORMATS = frozenset({"int", "float", "percent"})
_KNOWN_KEYS = frozenset(
    {
        "type",
        "stacked",
        "title",
        "caption",
        "x",
        "y",
        "unit",
        "format",
        "decimals",
        "ymin",
        "ymax",
        "height",
    }
)
_DASH_PATTERNS = ("", "6 3", "2 3", "8 3 2 3", "10 4", "4 2 2 2")


@dataclass(frozen=True)
class ChartSpec:
    """Parsed chart fence configuration."""

    chart_type: str = "bar"
    stacked: bool = False
    title: str = ""
    caption: str = ""
    x_col: str = ""
    y_cols: tuple[str, ...] = ()
    unit: str = ""
    fmt: str | None = None
    decimals: int | None = None
    ymin: Decimal | None = None
    ymax: Decimal | None = None
    height: int | None = None


@dataclass(frozen=True)
class ChartSeries:
    """One named numeric series."""

    name: str
    values: tuple[Decimal | None, ...]


@dataclass(frozen=True)
class ChartData:
    """Validated tabular data for a chart."""

    x_header: str
    categories: tuple[str, ...]
    series: tuple[ChartSeries, ...]


def parse_chart_info(
    info: str,
) -> tuple[ChartSpec | None, list[tuple[str, str, str]], str | None]:
    """Parse a ``chart`` fence info string in bounded O(N) time.

    Returns ``(spec, info_diags, error_message)`` where ``info_diags`` is a
    list of ``(code, message, target)`` tuples for unknown keys.
    """
    if len(info.encode("utf-8")) > MAX_INFO_BYTES:
        return None, [], f"Chart info string exceeds {MAX_INFO_BYTES} bytes"

    n = len(info)
    i = 0
    while i < n and info[i].isspace():
        i += 1
    # Consume leading "chart" keyword
    start_kw = i
    while i < n and not info[i].isspace():
        i += 1
    if info[start_kw:i].lower() != "chart":
        return None, [], "Not a chart fence"

    kv: dict[str, str] = {}
    info_diags: list[tuple[str, str, str]] = []

    while i < n:
        while i < n and info[i].isspace():
            i += 1
        if i >= n:
            break

        k_start = i
        while i < n and info[i] not in ("=", " ", "\t", "\r", "\n"):
            i += 1
        key = info[k_start:i]
        if not key or i >= n or info[i] != "=":
            return None, info_diags, f"Invalid chart attribute near {key!r}"
        i += 1  # skip '='

        if i >= n:
            val = ""
        elif info[i] in ('"', "'"):
            quote = info[i]
            i += 1
            buf: list[str] = []
            closed = False
            while i < n:
                ch = info[i]
                if ch == "\\" and i + 1 < n and info[i + 1] in (quote, "\\"):
                    buf.append(info[i + 1])
                    i += 2
                    continue
                if ch == quote:
                    i += 1
                    closed = True
                    break
                buf.append(ch)
                i += 1
            if not closed:
                return None, info_diags, f"Unclosed quote for chart key {key!r}"
            val = "".join(buf)
        else:
            v_start = i
            while i < n and not info[i].isspace():
                i += 1
            val = info[v_start:i]

        key_low = key.lower()
        if key_low not in _KNOWN_KEYS:
            info_diags.append((MD2S021, f"Unknown chart key {key!r} ignored", key))
            continue
        kv[key_low] = val

    chart_type = kv.get("type", "bar").strip().lower()
    if chart_type not in CHART_TYPES:
        return None, info_diags, f"Unknown chart type {chart_type!r}"

    stacked_raw = kv.get("stacked", "false").strip().lower()
    if stacked_raw not in ("true", "false"):
        return None, info_diags, f"Invalid stacked value {stacked_raw!r}"
    stacked = stacked_raw == "true"

    fmt_raw = kv.get("format")
    fmt: str | None = None
    if fmt_raw is not None:
        fmt = fmt_raw.strip().lower()
        if fmt not in CHART_FORMATS:
            return None, info_diags, f"Invalid chart format {fmt_raw!r}"

    decimals: int | None = None
    if "decimals" in kv:
        try:
            decimals = int(kv["decimals"].strip())
        except ValueError:
            return None, info_diags, f"Invalid decimals {kv['decimals']!r}"
        if decimals < 0 or decimals > 10:
            return None, info_diags, f"decimals must be between 0 and 10 (got {decimals})"

    ymin: Decimal | None = None
    if "ymin" in kv:
        try:
            ymin = parse_decimal(kv["ymin"])
        except ValueError as exc:
            return None, info_diags, f"Invalid ymin: {exc}"

    ymax: Decimal | None = None
    if "ymax" in kv:
        try:
            ymax = parse_decimal(kv["ymax"])
        except ValueError as exc:
            return None, info_diags, f"Invalid ymax: {exc}"

    if ymin is not None and ymax is not None and ymin >= ymax:
        return None, info_diags, "ymin must be less than ymax"

    height: int | None = None
    if "height" in kv:
        try:
            height = int(kv["height"].strip())
        except ValueError:
            return None, info_diags, f"Invalid height {kv['height']!r}"
        if height < 120 or height > 800:
            return None, info_diags, f"height must be between 120 and 800 (got {height})"

    y_raw = kv.get("y", "").strip()
    y_cols = tuple(part.strip() for part in y_raw.split(",") if part.strip()) if y_raw else ()

    spec = ChartSpec(
        chart_type=chart_type,
        stacked=stacked,
        title=kv.get("title", ""),
        caption=kv.get("caption", ""),
        x_col=kv.get("x", "").strip(),
        y_cols=y_cols,
        unit=kv.get("unit", ""),
        fmt=fmt,
        decimals=decimals,
        ymin=ymin,
        ymax=ymax,
        height=height,
    )
    return spec, info_diags, None


def _parse_json_rows(body: str) -> tuple[list[str], list[list[str]]]:
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON chart data: {exc.msg}") from exc
    if not isinstance(parsed, list) or not parsed:
        raise ValueError("JSON chart data must be a non-empty array of objects")

    headers: list[str] = []
    seen: set[str] = set()
    obj_rows: list[dict[str, Any]] = []
    for item in parsed:
        if not isinstance(item, dict):
            raise ValueError("JSON chart array elements must be objects")
        for k, v in item.items():
            if not isinstance(k, str) or not k.strip():
                raise ValueError("JSON chart object keys must be non-empty strings")
            if isinstance(v, (dict, list, bool)):
                raise ValueError(f"Nested or boolean value in JSON column {k!r} is not supported")
            if k not in seen:
                seen.add(k)
                headers.append(k)
        obj_rows.append(item)

    rows: list[list[str]] = []
    for obj in obj_rows:
        row: list[str] = []
        for h in headers:
            val = obj.get(h)
            row.append("" if val is None else str(val))
        rows.append(row)
    return headers, rows


def _parse_csv_rows(body: str, *, max_rows: int = 5000) -> tuple[list[str], list[list[str]]]:
    trimmed = body.rstrip("\r\n")
    if not trimmed:
        raise ValueError("Empty CSV chart data")
    reader = csv.reader(io.StringIO(trimmed, newline=""), delimiter=",")
    try:
        raw_header = next(reader)
    except StopIteration as exc:
        raise ValueError(
            "CSV chart data must include a header row and at least one data row"
        ) from exc
    headers = [h.strip() for h in raw_header]
    if not headers or any(not h for h in headers):
        raise ValueError("CSV chart header contains an empty column name")
    if len(set(headers)) != len(headers):
        raise ValueError("CSV chart header contains duplicate column names")
    ncols = len(headers)
    rows: list[list[str]] = []
    for row_idx, row in enumerate(reader, start=2):
        if len(row) != ncols:
            raise ValueError(f"Ragged CSV row {row_idx}: expected {ncols} columns, got {len(row)}")
        rows.append(row)
        if len(rows) > max_rows:
            raise ValueError(f"Chart exceeds maximum of {max_rows} rows")
    if not rows:
        raise ValueError("CSV chart data must include a header row and at least one data row")
    return headers, rows


def parse_chart_data(body: str, spec: ChartSpec, *, max_points: int = 5000) -> ChartData:
    """Parse CSV or JSON chart body and validate column and point limits."""
    cleaned = body.lstrip("\ufeff")
    if not cleaned.strip():
        raise ValueError("Chart body is empty")

    if cleaned.lstrip().startswith("["):
        headers, rows = _parse_json_rows(cleaned)
    else:
        headers, rows = _parse_csv_rows(cleaned, max_rows=max_points)

    header_idx = {h: idx for idx, h in enumerate(headers)}

    if spec.x_col:
        if spec.x_col not in header_idx:
            raise ValueError(f"Unknown x column {spec.x_col!r}")
        x_name = spec.x_col
    else:
        x_name = ""

    if spec.y_cols:
        for col in spec.y_cols:
            if col not in header_idx:
                raise ValueError(f"Unknown y column {col!r}")
        y_cols = spec.y_cols
    else:
        y_cols = tuple(h for h in headers if h != x_name)

    if not y_cols:
        raise ValueError("Chart has no numeric y columns")
    if len(y_cols) > MAX_SERIES:
        raise ValueError(f"Chart has {len(y_cols)} series (maximum is {MAX_SERIES})")

    if not x_name:
        non_y = [h for h in headers if h not in y_cols]
        if non_y:
            x_name = non_y[0]

    total_points = len(rows) * len(y_cols)
    if total_points > max_points:
        raise ValueError(f"Chart has {total_points} points (maximum is {max_points})")

    if x_name:
        xi = header_idx[x_name]
        categories = tuple(row[xi].strip() for row in rows)
        x_header = x_name
    else:
        categories = tuple(str(i + 1) for i in range(len(rows)))
        x_header = "index"

    series_list: list[ChartSeries] = []
    has_any_value = False
    for col in y_cols:
        yi = header_idx[col]
        vals: list[Decimal | None] = []
        for row in rows:
            cell = row[yi].strip()
            if cell == "":
                vals.append(None)
            else:
                vals.append(parse_decimal(cell))
                has_any_value = True
        series_list.append(ChartSeries(name=col, values=tuple(vals)))

    if not has_any_value:
        raise ValueError("Chart contains no numeric values")

    return ChartData(x_header=x_header, categories=categories, series=tuple(series_list))


def _build_desc(spec: ChartSpec, data: ChartData) -> str:
    type_names = {
        "bar": "Bar chart",
        "hbar": "Horizontal bar chart",
        "line": "Line chart",
        "sparkline": "Sparkline",
    }
    label = type_names.get(spec.chart_type, "Chart")
    n_pts = len(data.categories)

    min_val: Decimal | None = None
    min_cat = ""
    max_val: Decimal | None = None
    max_cat = ""
    for s in data.series:
        for cat, v in zip(data.categories, s.values, strict=True):
            if v is None:
                continue
            if min_val is None or v < min_val:
                min_val = v
                min_cat = cat
            if max_val is None or v > max_val:
                max_val = v
                max_cat = cat

    parts = [f"{label} with {n_pts} points"]
    if min_val is not None and max_val is not None:
        min_s = format_number(min_val, fmt=spec.fmt, decimals=spec.decimals, unit=spec.unit)
        max_s = format_number(max_val, fmt=spec.fmt, decimals=spec.decimals, unit=spec.unit)
        parts.append(f"minimum {min_s} at {min_cat}")
        parts.append(f"maximum {max_s} at {max_cat}")

    if len(data.series) == 1:
        non_null = [v for v in data.series[0].values if v is not None]
        if len(non_null) >= 2:
            if non_null[-1] > non_null[0]:
                parts.append("increasing")
            elif non_null[-1] < non_null[0]:
                parts.append("decreasing")
            else:
                parts.append("flat")

    return "; ".join(parts) + "."


def _hatch_defs(fig_id: str, count: int) -> str:
    if count <= 1:
        return ""
    patterns: list[str] = []
    # Pattern 0: solid (no hatch needed, or subtle); 1: forward diagonal; 2: backward diagonal;
    # 3: crosshatch; 4: horizontal; 5: vertical; cycle
    for s in range(count):
        pid = f"chart-{fig_id}-pat-{s}"
        kind = s % 6
        if kind == 0:
            body = ""
        elif kind == 1:
            body = (
                '<path d="M0,6 L6,0" stroke="currentColor" '
                'stroke-opacity="0.32" stroke-width="1.4"/>'
            )
        elif kind == 2:
            body = (
                '<path d="M0,0 L6,6" stroke="currentColor" '
                'stroke-opacity="0.32" stroke-width="1.4"/>'
            )
        elif kind == 3:
            body = (
                '<path d="M0,3 L6,3 M3,0 L3,6" stroke="currentColor" '
                'stroke-opacity="0.32" stroke-width="1.2"/>'
            )
        elif kind == 4:
            body = (
                '<path d="M0,3 L6,3" stroke="currentColor" '
                'stroke-opacity="0.32" stroke-width="1.4"/>'
            )
        else:
            body = (
                '<path d="M3,0 L3,6" stroke="currentColor" '
                'stroke-opacity="0.32" stroke-width="1.4"/>'
            )
        patterns.append(
            f'<pattern id="{pid}" width="6" height="6" '
            f'patternUnits="userSpaceOnUse">{body}</pattern>'
        )
    return "<defs>" + "".join(patterns) + "</defs>"


def _render_data_table(spec: ChartSpec, data: ChartData) -> str:
    ths = [f'<th scope="col">{html.escape(data.x_header)}</th>']
    for s in data.series:
        ths.append(f'<th scope="col">{html.escape(s.name)}</th>')
    rows_html: list[str] = []
    for idx, cat in enumerate(data.categories):
        tds = [f"<td>{html.escape(cat)}</td>"]
        for s in data.series:
            v = s.values[idx]
            cell_txt = (
                ""
                if v is None
                else format_number(v, fmt=spec.fmt, decimals=spec.decimals, unit=spec.unit)
            )
            tds.append(f"<td>{html.escape(cell_txt)}</td>")
        rows_html.append("<tr>" + "".join(tds) + "</tr>")
    return (
        '<details class="chart-data"><summary>Data table</summary>'
        "<table><thead><tr>"
        + "".join(ths)
        + "</tr></thead><tbody>"
        + "".join(rows_html)
        + "</tbody></table></details>"
    )


def _render_legend(data: ChartData, plot_left: Decimal, plot_right: Decimal) -> str:
    if len(data.series) <= 1:
        return ""
    parts: list[str] = ['<g class="chart-legend">']
    x_cursor = plot_left
    y_pos = Decimal(14)
    for idx, s in enumerate(data.series):
        c_idx = (idx % 8) + 1
        label = html.escape(s.name)
        parts.append(
            f'<rect x="{fmt_coord(x_cursor)}" y="{fmt_coord(y_pos - Decimal(9))}" '
            f'width="10" height="10" rx="2" fill="var(--chart-{c_idx})"/>'
        )
        parts.append(
            f'<text class="chart-legend-label" x="{fmt_coord(x_cursor + Decimal(14))}" '
            f'y="{fmt_coord(y_pos)}">{label}</text>'
        )
        x_cursor += Decimal(24) + Decimal(len(s.name)) * Decimal("6.5")
        if x_cursor > plot_right - Decimal(60):
            x_cursor = plot_left
            y_pos += Decimal(16)
    parts.append("</g>")
    return "".join(parts)


def _data_bounds(data: ChartData, *, stacked: bool) -> tuple[Decimal, Decimal]:
    if stacked:
        pos_sums: list[Decimal] = []
        neg_sums: list[Decimal] = []
        for idx in range(len(data.categories)):
            p_sum = Decimal(0)
            n_sum = Decimal(0)
            for s in data.series:
                v = s.values[idx]
                if v is not None:
                    if v >= 0:
                        p_sum += v
                    else:
                        n_sum += v
            pos_sums.append(p_sum)
            neg_sums.append(n_sum)
        return min(neg_sums, default=Decimal(0)), max(pos_sums, default=Decimal(0))

    vals = [v for s in data.series for v in s.values if v is not None]
    return min(vals), max(vals)


def _render_sparkline_svg(
    spec: ChartSpec, data: ChartData, tid: str, did: str, title: str, desc: str
) -> str:
    w = Decimal(160)
    h = Decimal(40)
    pad_x = Decimal(4)
    pad_y = Decimal(4)
    plot_w = w - pad_x * 2
    plot_h = h - pad_y * 2

    s = data.series[0]
    vals = [v for v in s.values if v is not None]
    vmin = spec.ymin if spec.ymin is not None else min(vals)
    vmax = spec.ymax if spec.ymax is not None else max(vals)
    if vmin == vmax:
        vmin -= Decimal(1)
        vmax += Decimal(1)

    n = len(data.categories)
    d_parts: list[str] = []
    pen_down = False
    last_xy: tuple[Decimal, Decimal] | None = None
    for idx, v in enumerate(s.values):
        if v is None:
            pen_down = False
            continue
        x = (
            pad_x + (plot_w * Decimal(idx) / Decimal(max(1, n - 1)))
            if n > 1
            else pad_x + plot_w / 2
        )
        y = pad_y + plot_h - ((v - vmin) / (vmax - vmin)) * plot_h
        cmd = "L" if pen_down else "M"
        d_parts.append(f"{cmd}{fmt_coord(x)},{fmt_coord(y)}")
        pen_down = True
        last_xy = (x, y)

    path_el = (
        f'<path class="chart-sparkline-path" data-series="0" stroke="var(--chart-1)" '
        f'stroke-width="2" fill="none" d="{" ".join(d_parts)}"/>'
    )
    dot_el = ""
    if last_xy is not None:
        dot_el = (
            f'<circle class="chart-point" data-series="0" fill="var(--chart-1)" '
            f'cx="{fmt_coord(last_xy[0])}" cy="{fmt_coord(last_xy[1])}" r="2.5"/>'
        )
    return (
        f'<svg viewBox="0 0 160 40" role="img" aria-labelledby="{tid} {did}">'
        f'<title id="{tid}">{html.escape(title)}</title>'
        f'<desc id="{did}">{html.escape(desc)}</desc>'
        f"{path_el}{dot_el}</svg>"
    )


def _render_bar_svg(
    spec: ChartSpec,
    data: ChartData,
    fig_id: str,
    tid: str,
    did: str,
    title: str,
    desc: str,
) -> str:
    w = Decimal(640)
    h = Decimal(spec.height if spec.height is not None else 320)
    left = Decimal(64)
    right = w - Decimal(20)
    top = Decimal(36) if len(data.series) > 1 else Decimal(20)
    bottom = h - Decimal(52)
    plot_w = right - left
    plot_h = bottom - top

    vmin, vmax = _data_bounds(data, stacked=spec.stacked)
    scale = compute_nice_ticks(vmin, vmax, include_zero=True, ymin=spec.ymin, ymax=spec.ymax)
    span = scale.hi - scale.lo

    def y_of(val: Decimal) -> Decimal:
        return bottom - ((val - scale.lo) / span) * plot_h

    zero_y = y_of(max(scale.lo, min(scale.hi, Decimal(0))))

    grid_parts: list[str] = []
    for t in scale.ticks:
        ty = y_of(t)
        lbl = html.escape(format_number(t, fmt=spec.fmt, decimals=spec.decimals, unit=spec.unit))
        grid_parts.append(
            f'<line class="chart-grid" x1="{fmt_coord(left)}" y1="{fmt_coord(ty)}" '
            f'x2="{fmt_coord(right)}" y2="{fmt_coord(ty)}"/>'
        )
        grid_parts.append(
            f'<text class="chart-axis-label" x="{fmt_coord(left - Decimal(8))}" '
            f'y="{fmt_coord(ty + Decimal(4))}" text-anchor="end">{lbl}</text>'
        )

    n_cats = len(data.categories)
    n_series = len(data.series)
    slot_w = plot_w / Decimal(max(1, n_cats))
    group_pad = slot_w * Decimal("0.18")
    group_w = max(Decimal(4), slot_w - group_pad * 2)

    bars_parts: list[str] = []
    for c_idx_cat, cat in enumerate(data.categories):
        gx = left + slot_w * Decimal(c_idx_cat) + group_pad
        pos_base = Decimal(0)
        neg_base = Decimal(0)
        for s_idx, s in enumerate(data.series):
            val = s.values[c_idx_cat]
            if val is None:
                continue
            color_num = (s_idx % 8) + 1
            if spec.stacked:
                bx = gx
                bw = group_w
                if val >= 0:
                    y_top = y_of(pos_base + val)
                    y_bot = y_of(pos_base)
                    pos_base += val
                else:
                    y_top = y_of(neg_base)
                    y_bot = y_of(neg_base + val)
                    neg_base += val
                by = min(y_top, y_bot)
                bh = max(Decimal(1), abs(y_bot - y_top))
            else:
                bw = max(Decimal(2), group_w / Decimal(n_series))
                bx = gx + bw * Decimal(s_idx)
                vy = y_of(val)
                by = min(vy, zero_y)
                bh = max(Decimal(1), abs(zero_y - vy))

            val_str = format_number(val, fmt=spec.fmt, decimals=spec.decimals, unit=spec.unit)
            tip = html.escape(
                f"{cat} ({s.name}): {val_str}" if n_series > 1 else f"{cat}: {val_str}"
            )
            bars_parts.append(
                f'<rect class="chart-bar-rect" data-series="{s_idx}" '
                f'fill="var(--chart-{color_num})" x="{fmt_coord(bx)}" y="{fmt_coord(by)}" '
                f'width="{fmt_coord(bw)}" height="{fmt_coord(bh)}">'
                f"<title>{tip}</title></rect>"
            )
            if n_series > 1 and (s_idx % 6) != 0:
                bars_parts.append(
                    f'<rect class="chart-bar-hatch" fill="url(#chart-{fig_id}-pat-{s_idx})" '
                    f'x="{fmt_coord(bx)}" y="{fmt_coord(by)}" '
                    f'width="{fmt_coord(bw)}" height="{fmt_coord(bh)}" pointer-events="none"/>'
                )

    layout = plan_category_labels(data.categories, plot_w)
    x_labels: list[str] = []
    for idx, cat in enumerate(data.categories):
        if idx % layout.step != 0:
            continue
        cx = left + slot_w * Decimal(idx) + slot_w / 2
        cy = bottom + Decimal(16)
        esc_cat = html.escape(cat)
        if layout.rotate_deg:
            rot = f"rotate({layout.rotate_deg} {fmt_coord(cx)} {fmt_coord(cy)})"
            x_labels.append(
                f'<text class="chart-axis-label" x="{fmt_coord(cx)}" y="{fmt_coord(cy)}" '
                f'text-anchor="end" transform="{rot}">'
                f"{esc_cat}</text>"
            )
        else:
            x_labels.append(
                f'<text class="chart-axis-label" x="{fmt_coord(cx)}" y="{fmt_coord(cy)}" '
                f'text-anchor="middle">{esc_cat}</text>'
            )

    axis_line = (
        f'<line class="chart-axis" x1="{fmt_coord(left)}" y1="{fmt_coord(zero_y)}" '
        f'x2="{fmt_coord(right)}" y2="{fmt_coord(zero_y)}"/>'
        f'<line class="chart-axis" x1="{fmt_coord(left)}" y1="{fmt_coord(top)}" '
        f'x2="{fmt_coord(left)}" y2="{fmt_coord(bottom)}"/>'
    )

    return (
        f'<svg viewBox="0 0 640 {int(h)}" role="img" aria-labelledby="{tid} {did}">'
        f'<title id="{tid}">{html.escape(title)}</title>'
        f'<desc id="{did}">{html.escape(desc)}</desc>'
        f"{_hatch_defs(fig_id, n_series)}"
        f"{_render_legend(data, left, right)}"
        f"{''.join(grid_parts)}{axis_line}{''.join(bars_parts)}{''.join(x_labels)}"
        f"</svg>"
    )


def _render_hbar_svg(
    spec: ChartSpec,
    data: ChartData,
    fig_id: str,
    tid: str,
    did: str,
    title: str,
    desc: str,
) -> str:
    w = Decimal(640)
    h = Decimal(spec.height if spec.height is not None else 320)
    left = Decimal(110)
    right = w - Decimal(24)
    top = Decimal(36) if len(data.series) > 1 else Decimal(20)
    bottom = h - Decimal(36)
    plot_w = right - left
    plot_h = bottom - top

    vmin, vmax = _data_bounds(data, stacked=spec.stacked)
    scale = compute_nice_ticks(vmin, vmax, include_zero=True, ymin=spec.ymin, ymax=spec.ymax)
    span = scale.hi - scale.lo

    def x_of(val: Decimal) -> Decimal:
        return left + ((val - scale.lo) / span) * plot_w

    zero_x = x_of(max(scale.lo, min(scale.hi, Decimal(0))))

    grid_parts: list[str] = []
    for t in scale.ticks:
        tx = x_of(t)
        lbl = html.escape(format_number(t, fmt=spec.fmt, decimals=spec.decimals, unit=spec.unit))
        grid_parts.append(
            f'<line class="chart-grid" x1="{fmt_coord(tx)}" y1="{fmt_coord(top)}" '
            f'x2="{fmt_coord(tx)}" y2="{fmt_coord(bottom)}"/>'
        )
        grid_parts.append(
            f'<text class="chart-axis-label" x="{fmt_coord(tx)}" '
            f'y="{fmt_coord(bottom + Decimal(16))}" text-anchor="middle">{lbl}</text>'
        )

    n_cats = len(data.categories)
    n_series = len(data.series)
    slot_h = plot_h / Decimal(max(1, n_cats))
    group_pad = slot_h * Decimal("0.18")
    group_h = max(Decimal(4), slot_h - group_pad * 2)

    bars_parts: list[str] = []
    y_labels: list[str] = []
    for c_idx_cat, cat in enumerate(data.categories):
        gy = top + slot_h * Decimal(c_idx_cat) + group_pad
        cy = top + slot_h * Decimal(c_idx_cat) + slot_h / 2 + Decimal(4)
        y_labels.append(
            f'<text class="chart-axis-label" x="{fmt_coord(left - Decimal(8))}" '
            f'y="{fmt_coord(cy)}" text-anchor="end">{html.escape(cat)}</text>'
        )
        pos_base = Decimal(0)
        neg_base = Decimal(0)
        for s_idx, s in enumerate(data.series):
            val = s.values[c_idx_cat]
            if val is None:
                continue
            color_num = (s_idx % 8) + 1
            if spec.stacked:
                by = gy
                bh = group_h
                if val >= 0:
                    x_left = x_of(pos_base)
                    x_right = x_of(pos_base + val)
                    pos_base += val
                else:
                    x_left = x_of(neg_base + val)
                    x_right = x_of(neg_base)
                    neg_base += val
                bx = min(x_left, x_right)
                bw = max(Decimal(1), abs(x_right - x_left))
            else:
                bh = max(Decimal(2), group_h / Decimal(n_series))
                by = gy + bh * Decimal(s_idx)
                vx = x_of(val)
                bx = min(vx, zero_x)
                bw = max(Decimal(1), abs(vx - zero_x))

            val_str = format_number(val, fmt=spec.fmt, decimals=spec.decimals, unit=spec.unit)
            tip = html.escape(
                f"{cat} ({s.name}): {val_str}" if n_series > 1 else f"{cat}: {val_str}"
            )
            bars_parts.append(
                f'<rect class="chart-bar-rect" data-series="{s_idx}" '
                f'fill="var(--chart-{color_num})" x="{fmt_coord(bx)}" y="{fmt_coord(by)}" '
                f'width="{fmt_coord(bw)}" height="{fmt_coord(bh)}">'
                f"<title>{tip}</title></rect>"
            )
            if n_series > 1 and (s_idx % 6) != 0:
                bars_parts.append(
                    f'<rect class="chart-bar-hatch" fill="url(#chart-{fig_id}-pat-{s_idx})" '
                    f'x="{fmt_coord(bx)}" y="{fmt_coord(by)}" '
                    f'width="{fmt_coord(bw)}" height="{fmt_coord(bh)}" pointer-events="none"/>'
                )

    axis_line = (
        f'<line class="chart-axis" x1="{fmt_coord(zero_x)}" y1="{fmt_coord(top)}" '
        f'x2="{fmt_coord(zero_x)}" y2="{fmt_coord(bottom)}"/>'
        f'<line class="chart-axis" x1="{fmt_coord(left)}" y1="{fmt_coord(bottom)}" '
        f'x2="{fmt_coord(right)}" y2="{fmt_coord(bottom)}"/>'
    )

    return (
        f'<svg viewBox="0 0 640 {int(h)}" role="img" aria-labelledby="{tid} {did}">'
        f'<title id="{tid}">{html.escape(title)}</title>'
        f'<desc id="{did}">{html.escape(desc)}</desc>'
        f"{_hatch_defs(fig_id, n_series)}"
        f"{_render_legend(data, left, right)}"
        f"{''.join(grid_parts)}{axis_line}{''.join(bars_parts)}{''.join(y_labels)}"
        f"</svg>"
    )


def _render_line_svg(
    spec: ChartSpec,
    data: ChartData,
    tid: str,
    did: str,
    title: str,
    desc: str,
) -> str:
    w = Decimal(640)
    h = Decimal(spec.height if spec.height is not None else 320)
    left = Decimal(64)
    right = w - Decimal(20)
    top = Decimal(36) if len(data.series) > 1 else Decimal(20)
    bottom = h - Decimal(52)
    plot_w = right - left
    plot_h = bottom - top

    vmin, vmax = _data_bounds(data, stacked=False)
    scale = compute_nice_ticks(vmin, vmax, include_zero=False, ymin=spec.ymin, ymax=spec.ymax)
    span = scale.hi - scale.lo

    def y_of(val: Decimal) -> Decimal:
        return bottom - ((val - scale.lo) / span) * plot_h

    grid_parts: list[str] = []
    for t in scale.ticks:
        ty = y_of(t)
        lbl = html.escape(format_number(t, fmt=spec.fmt, decimals=spec.decimals, unit=spec.unit))
        grid_parts.append(
            f'<line class="chart-grid" x1="{fmt_coord(left)}" y1="{fmt_coord(ty)}" '
            f'x2="{fmt_coord(right)}" y2="{fmt_coord(ty)}"/>'
        )
        grid_parts.append(
            f'<text class="chart-axis-label" x="{fmt_coord(left - Decimal(8))}" '
            f'y="{fmt_coord(ty + Decimal(4))}" text-anchor="end">{lbl}</text>'
        )

    n_cats = len(data.categories)
    n_series = len(data.series)
    series_parts: list[str] = []
    for s_idx, s in enumerate(data.series):
        color_num = (s_idx % 8) + 1
        dash = _DASH_PATTERNS[s_idx % len(_DASH_PATTERNS)]
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        d_parts: list[str] = []
        points_parts: list[str] = []
        pen_down = False
        for c_idx_cat, (cat, val) in enumerate(zip(data.categories, s.values, strict=True)):
            if val is None:
                pen_down = False
                continue
            cx = (
                left + (plot_w * Decimal(c_idx_cat) / Decimal(max(1, n_cats - 1)))
                if n_cats > 1
                else left + plot_w / 2
            )
            cy = y_of(val)
            cmd = "L" if pen_down else "M"
            d_parts.append(f"{cmd}{fmt_coord(cx)},{fmt_coord(cy)}")
            pen_down = True
            val_str = format_number(val, fmt=spec.fmt, decimals=spec.decimals, unit=spec.unit)
            tip = html.escape(
                f"{cat} ({s.name}): {val_str}" if n_series > 1 else f"{cat}: {val_str}"
            )
            points_parts.append(
                f'<circle class="chart-point" data-series="{s_idx}" '
                f'fill="var(--chart-{color_num})" '
                f'cx="{fmt_coord(cx)}" cy="{fmt_coord(cy)}" r="3.5">'
                f"<title>{tip}</title></circle>"
            )
        series_parts.append(
            f'<path class="chart-line-path" data-series="{s_idx}" '
            f'stroke="var(--chart-{color_num})" stroke-width="2.5" fill="none"{dash_attr} '
            f'd="{" ".join(d_parts)}"/>'
        )
        series_parts.extend(points_parts)

    layout = plan_category_labels(data.categories, plot_w)
    x_labels: list[str] = []
    for idx, cat in enumerate(data.categories):
        if idx % layout.step != 0:
            continue
        cx = (
            left + (plot_w * Decimal(idx) / Decimal(max(1, n_cats - 1)))
            if n_cats > 1
            else left + plot_w / 2
        )
        cy = bottom + Decimal(16)
        esc_cat = html.escape(cat)
        if layout.rotate_deg:
            rot = f"rotate({layout.rotate_deg} {fmt_coord(cx)} {fmt_coord(cy)})"
            x_labels.append(
                f'<text class="chart-axis-label" x="{fmt_coord(cx)}" y="{fmt_coord(cy)}" '
                f'text-anchor="end" transform="{rot}">'
                f"{esc_cat}</text>"
            )
        else:
            x_labels.append(
                f'<text class="chart-axis-label" x="{fmt_coord(cx)}" y="{fmt_coord(cy)}" '
                f'text-anchor="middle">{esc_cat}</text>'
            )

    axis_line = (
        f'<line class="chart-axis" x1="{fmt_coord(left)}" y1="{fmt_coord(bottom)}" '
        f'x2="{fmt_coord(right)}" y2="{fmt_coord(bottom)}"/>'
        f'<line class="chart-axis" x1="{fmt_coord(left)}" y1="{fmt_coord(top)}" '
        f'x2="{fmt_coord(left)}" y2="{fmt_coord(bottom)}"/>'
    )

    return (
        f'<svg viewBox="0 0 640 {int(h)}" role="img" aria-labelledby="{tid} {did}">'
        f'<title id="{tid}">{html.escape(title)}</title>'
        f'<desc id="{did}">{html.escape(desc)}</desc>'
        f"{_render_legend(data, left, right)}"
        f"{''.join(grid_parts)}{axis_line}{''.join(series_parts)}{''.join(x_labels)}"
        f"</svg>"
    )


def render_chart_figure(
    spec: ChartSpec,
    data: ChartData,
    *,
    page_rel: str,
    chart_idx: int,
) -> str:
    """Render a validated chart to a deterministic ``<figure class="chart ...">``."""
    fig_id = hashlib.sha1(f"{page_rel}\0{chart_idx}".encode()).hexdigest()[:10]
    tid = f"chart-{fig_id}-title"
    did = f"chart-{fig_id}-desc"
    title = spec.title if spec.title else "Chart"
    desc = _build_desc(spec, data)

    if spec.chart_type == "sparkline":
        svg = _render_sparkline_svg(spec, data, tid, did, title, desc)
    elif spec.chart_type == "hbar":
        svg = _render_hbar_svg(spec, data, fig_id, tid, did, title, desc)
    elif spec.chart_type == "line":
        svg = _render_line_svg(spec, data, tid, did, title, desc)
    else:
        svg = _render_bar_svg(spec, data, fig_id, tid, did, title, desc)

    figcaption = f"<figcaption>{html.escape(spec.caption)}</figcaption>" if spec.caption else ""
    table = _render_data_table(spec, data)
    return (
        f'<figure class="chart chart-{spec.chart_type}" data-chart-type="{spec.chart_type}">'
        f"{svg}{figcaption}{table}</figure>\n"
    )


def build_chart_search_text(spec: ChartSpec, data: ChartData) -> str:
    """Extract searchable plain text (title, caption, and table text; never SVG internals)."""
    parts: list[str] = []
    if spec.title:
        parts.append(spec.title)
    if spec.caption:
        parts.append(spec.caption)
    parts.append(data.x_header)
    for s in data.series:
        parts.append(s.name)
    for idx, cat in enumerate(data.categories):
        parts.append(cat)
        for s in data.series:
            v = s.values[idx]
            if v is not None:
                parts.append(format_number(v, fmt=spec.fmt, decimals=spec.decimals, unit=spec.unit))
    return " ".join(" ".join(parts).split())


def transform_chart_tokens(
    tokens: list[Token],
    *,
    page_rel: str,
    max_points: int = 5000,
    max_per_page: int = 200,
    block_diags: list[tuple[int, str, str, str]],
) -> list[Token]:
    """Convert ``chart`` fence tokens into ``chart_block`` or ``chart_error`` tokens."""
    out: list[Token] = []
    chart_idx = 0
    over_limit_reported = False

    for tok in tokens:
        if tok.type != "fence":
            out.append(tok)
            continue

        stripped_info = tok.info.lstrip()
        first_word = stripped_info.split(None, 1)[0].lower() if stripped_info else ""
        if first_word != "chart":
            out.append(tok)
            continue

        line_no = (tok.map[0] + 1) if tok.map else 1
        if chart_idx >= max_per_page:
            if not over_limit_reported:
                block_diags.append(
                    (
                        line_no,
                        MD2S021,
                        f"Page exceeds {max_per_page} charts; extras rendered as code",
                        "chart",
                    )
                )
                over_limit_reported = True
            tok.meta = dict(tok.meta or {})
            tok.meta["chart_over_limit"] = True
            out.append(tok)
            continue

        spec, info_diags, err = parse_chart_info(tok.info)
        for code, msg, target in info_diags:
            block_diags.append((line_no, code, msg, target))

        if err is not None or spec is None:
            err_msg = err or "Invalid chart configuration"
            block_diags.append((line_no, MD2S024, err_msg, "chart"))
            err_tok = Token("chart_error", "div", 0)
            err_tok.block = True
            err_tok.content = (
                f'<div class="chart-error" role="alert">{html.escape(err_msg)}</div>\n'
            )
            err_tok.map = tok.map
            out.append(err_tok)
            tok.meta = dict(tok.meta or {})
            tok.meta["chart_error_fallback"] = True
            out.append(tok)
            chart_idx += 1
            continue

        try:
            data = parse_chart_data(tok.content, spec, max_points=max_points)
        except ValueError as exc:
            err_msg = str(exc)
            block_diags.append((line_no, MD2S024, err_msg, "chart"))
            err_tok = Token("chart_error", "div", 0)
            err_tok.block = True
            err_tok.content = (
                f'<div class="chart-error" role="alert">{html.escape(err_msg)}</div>\n'
            )
            err_tok.map = tok.map
            out.append(err_tok)
            tok.meta = dict(tok.meta or {})
            tok.meta["chart_error_fallback"] = True
            out.append(tok)
            chart_idx += 1
            continue

        fig_html = render_chart_figure(spec, data, page_rel=page_rel, chart_idx=chart_idx)
        chart_tok = Token("chart_block", "figure", 0)
        chart_tok.block = True
        chart_tok.content = fig_html
        chart_tok.map = tok.map
        chart_tok.meta = {"search_text": build_chart_search_text(spec, data)}
        out.append(chart_tok)
        chart_idx += 1

    return out


def register_chart_renderers(md: Any) -> None:
    """Register renderers for ``chart_block`` and ``chart_error`` tokens."""

    def _render_raw(tokens: Sequence[Token], idx: int, options: Any, env: Any) -> str:
        _ = (options, env)
        return str(tokens[idx].content)

    md.renderer.rules["chart_block"] = _render_raw
    md.renderer.rules["chart_error"] = _render_raw
