# Charts & Stats

`md2site` renders `chart` code fences into deterministic, accessible inline SVG figures at build time with zero runtime JavaScript, alongside `::: stats` metric cards for status reports and explainers.

## Chart Fence Syntax

````markdown
```chart type=bar title="API p95 latency (ms)" x=week y=p95 caption="Lower is better"
week,p95
W1,210
W2,198
W3,184
```
````

### Info-String Keys

| Key | Values | Default | Notes |
|---|---|---|---|
| `type` | `bar`, `hbar`, `line`, `sparkline` | `bar` | Chart geometry |
| `stacked` | `true`, `false` | `false` | Stack series in `bar` / `hbar` |
| `title` | string | `""` | Rendered as SVG `<title>` |
| `caption` | string | `""` | Rendered as `<figcaption>` |
| `x` | column name | first non-`y` col | Category axis column |
| `y` | comma-separated columns | all non-`x` cols | Up to 12 series |
| `unit` | string | `""` | Suffix for tick and table values |
| `format` | `int`, `float`, `percent` | auto | Fixed-decimal formatting |
| `decimals` | `0`–`10` | format default | Explicit decimal places |
| `ymin`, `ymax` | finite decimal | auto | Explicit axis bounds |
| `height` | `120`–`800` | `320` (`40` sparkline) | SVG `viewBox` height |

Unknown keys are ignored with an `MD2S021` info diagnostic.

## Data Formats & Limits

- **CSV:** comma-delimited, UTF-8 BOM and CRLF tolerant, first row is header. Empty cells represent gaps (omitted bar or broken line).
- **JSON:** array of flat objects (`[{"week": "W1", "p95": 210}, ...]`). Nested objects/arrays and booleans are rejected.
- **Numbers:** finite decimals with `.` separator (`1234.5`, `-3`, `1e3`). Thousands separators and locale commas are rejected.
- **Limits (`md2site.yml`):** `charts.max_points` (default `5000`), `charts.max_per_page` (default `200`), max `12` series, info string max `2048` bytes.
- **Errors:** emit `<div class="chart-error" role="alert">` followed by the original fence as a code block and `MD2S024` at the fence line.

## Accessibility & Search

- Every chart emits `<svg role="img" aria-labelledby="...">` with `<title>` and a generated summary `<desc>`, plus a `<details class="chart-data">` table fallback.
- Series use `--chart-1`…`--chart-8` CSS variables plus non-colour encodings (hatch patterns for multi-series bars; distinct `stroke-dasharray` patterns for lines) and `@media print` / `forced-colors` rules.
- Search indexes the chart title, caption, and data table text — never SVG internals.

## Metric Cards (`::: stats`)

```markdown
::: stats

- **184 ms** API p95 latency
  ↓ 12% wk/wk { .good }
- **3** Open incidents
  ↑ 1 { .bad }

:::
```

Trailing `{ .good }`, `{ .bad }`, or `{ .neutral }` sets `data-trend` and appends visually hidden `(improving)` / `(worsening)` text. Misuse emits `MD2S025`.
