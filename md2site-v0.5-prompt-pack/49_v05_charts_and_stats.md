# Prompt 49 — Charts, sparklines and metric cards (build-time SVG)

**Goal:** status reports and explainers need numbers that *look* like numbers. Add a `chart` fence (CSV/JSON → inline SVG at build time, no JS) and a `stats` card row — accessible, themeable, deterministic.
**Depends on:** 45 (tokens, contrast harness). **Read first:** `AGENTS.md`, `00_V05_CONTEXT.md`, `PRD_v0.5_delta.md` §3 (`charts`), §4 (`MD2S024`), §5 (charts, stats), §7; fixtures `charts`.
**Modules you own:** new `ext_charts.py` (parse → layout → SVG), new `chartmath.py` (ticks, scales, formatting), `markdown.py` (fence + container registration), `static/css/md2site.css` (chart section), `components.py` entries.
**Time box:** ~3.5 h.

## Tasks
1. **Info string.** ```` ```chart type=bar title="…" x=week y=p95 caption="…" ```` — `key=value`, values bare or quoted (`"…"`/`'…'`, `\"` escape), unknown keys ignored with `MD2S021` info. Keys: `type` (`bar`, `line`, `sparkline` MUST; `hbar`, `stacked=true` SHOULD), `title`, `caption`, `x` (category column), `y` (comma-separated series columns; default = all non-`x` columns), `unit` (suffix text), `format` (`int`|`float`|`percent`), `decimals`, `ymin`, `ymax`, `height` (px, 120–800). Hand-written parser; cap info string at 2 KB.
2. **Body.** CSV via `csv.reader` (first row = header; delimiter `,` only; BOM/CRLF tolerant) **or** a JSON array of objects (body starting with `[`). Values: finite decimals with `.` as separator (`1234.5`, `-3`, `1e3` accepted; thousands separators and locale forms rejected as errors); empty cell = gap (line breaks, bar omitted). Limits: ≤ `charts.max_points` (5,000) points per chart, ≤ 12 series, ≤ `charts.max_per_page` (200) charts per page (extras stay plain code blocks with one `info`). Any error ⇒ `<div class="chart-error">` with a one-line message **followed by the original fence rendered as a normal code block**, and `MD2S024` at the fence's opening line. Never raise.
3. **Layout (`chartmath.py`, pure and deterministic).** Fixed `viewBox="0 0 640 320"` (sparkline `0 0 160 40`), responsive via CSS width. "Nice" tick algorithm (1/2/5 × 10^k) with 3–7 ticks; bar charts start at 0 unless `ymin`; negative values supported; category labels skip/rotate by a deterministic collision rule; axis labels use the chosen `format`/`unit`. **Number formatting is fixed-decimal and locale-free** (use `Decimal` quantization; never `repr` floats; no scientific notation in output; `-0` normalised to `0`).
4. **Markup (PRD §5).** `<figure class="chart chart-bar" data-chart-type="bar">` → `<svg viewBox=… role="img" aria-labelledby="TID DID"><title id="TID">TITLE</title><desc id="DID">GENERATED SUMMARY</desc>…</svg>` → optional `<figcaption>CAPTION</figcaption>` (no attributes) → `<details class="chart-data"><summary>Data table</summary><table>…</table></details>`. Bars `<rect class="chart-bar-rect" data-series="N" …>`, lines `<path class="chart-line-path" data-series="N" …>` (+ point markers `<circle class="chart-point" …>`), sparkline `class="chart chart-sparkline"` with the same structure minus axes. Ids derive from a hash of (page path, chart index). The generated `<desc>` states chart type, number of points, min/max with their categories and (for single series) the overall trend ("5 points; minimum 184 at W5; maximum 210 at W1; decreasing"). Every title/label/cell is HTML/XML-escaped; SVG is **well-formed XML** (tests parse it with `ElementTree`).
5. **Colour and accessibility.** Series colours come from `--chart-1…8` CSS variables in `fill`/`stroke` presentation attributes (`fill="var(--chart-1)"`), so themes and dark mode work; **series are also distinguished without colour**: line series use distinct dash patterns and marker shapes, grouped bars use distinct hatch patterns when more than one series (defined once in `<defs>` per figure with ids from the hash). Text uses the site font via CSS classes (`chart-axis-label`…), never inline `font-family`. Provide native hover tooltips by adding a `<title>` child to each bar/point (SHOULD; must not break the manifest's `<title>` regex — the chart title element comes first). Print: charts print in monochrome-safe patterns; `forced-colors`: use `CanvasText`/`Highlight`.
6. **`::: stats`** per PRD §5: bullet list items; `**value**` + label on the first line; delta after the first line break; trailing `{ .good|.bad|.neutral }` ⇒ `data-trend`. Does **not** compute deltas. Misuse (no list / item without bold value) ⇒ `MD2S025`. Cards wrap responsively; trend uses a text arrow supplied by the author plus a visually-hidden "improving/worsening" text derived from `data-trend` so meaning isn't colour-only.
7. **Search:** chart title, caption and the data table text are indexed; SVG internals are not.
8. **Sanitizer interplay:** chart markup is generated, trusted, never passed through the sanitizer; tests prove it survives `html_policy: sanitize` unchanged.
9. **Docs:** `docs/charts.md` (syntax reference, every key, data format, limits, accessibility behaviour, examples for a status report), `docs/markdown-extensions.md`, `docs/theming.md` (`--chart-N`), `docs/components.md` (generated), `CHANGELOG.md`.

## Tests
- Manifest `charts`: all cases pass (bar, line, sparkline counts, escaping, error handling with the exact `MD2S024` line, stats) → register `charts`, `stats`.
- `chartmath` unit tests: tick algorithm table (≥ 40 ranges incl. negatives, tiny/huge magnitudes, equal min/max, single point, all zeros), formatting (rounding half-even vs half-up decision documented, `-0`, large numbers), label collision logic, determinism across runs/platforms (golden SVG snapshots for ≥ 8 charts; **no float repr differences** — compare bytes).
- Parser tests: info-string quoting/escapes, CSV edge cases (quoted commas, embedded newlines, BOM, ragged rows ⇒ error, duplicate headers ⇒ error), JSON bodies (nested ⇒ error), limits boundaries (5,000/5,001 points, 12/13 series, 200/201 charts).
- **Validity:** every produced SVG parses as XML; no `NaN`/`inf`/`None` strings; viewBox constant; ids unique per page (Hypothesis over random configs).
- **Contrast** tests for `--chart-1…8` (≥ 3:1 vs both backgrounds, pairwise distinguishability by pattern/dash/marker); axe in both themes (browser suite) on a page with all chart types and stats.
- **Zero cost:** pages without `chart`/`stats` byte-identical.
- **Linearity/stress:** register the info-string and CSV parsers in `test_redos.py`; stress cases `chart_5000_points` (≤ 200 ms), `charts_200_page` (≤ 3 s), `csv_50mb_rejected_fast`; Hypothesis strategies gain chart fences; escaping property for titles, captions, categories, units.

## Acceptance criteria
- [ ] `charts` manifest passes; features registered.
- [ ] Deterministic output (goldens byte-stable across two runs and across Linux/macOS/Windows CI).
- [ ] Charts understandable without colour, with a data-table alternative, in light/dark/forced-colors/print.
- [ ] Budgets met with ≥ 20 % headroom; CSS growth reported against the 14 KB cap.
- [ ] `ruff` + tests + stress quick + browser green; `md2site build docs --strict` clean.

## Out of scope
Interactivity (zoom/pan/legend toggles), pie/donut/scatter/heatmap (note in `docs/TODO.md`), time-axis scaling, external data sources, Mermaid charts.

## Commit / handoff
`feat(charts): parser and layout`, `feat(charts): svg rendering and accessibility`, `feat(components): stats cards` → push → report (golden list, contrast results, timings).
