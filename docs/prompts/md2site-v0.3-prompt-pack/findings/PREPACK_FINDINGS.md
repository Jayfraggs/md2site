# Pre-pack findings (measured on md2site 0.2.0)

Everything in this file was **measured**, not guessed. Method: `pip install` of repo `main` at `5d380b3` (reports itself as `md2site 0.2.0`) into a clean venv; Python 3.12 on a Linux sandbox. Absolute times are only meaningful relative to each other — re-measure on your machine, and let the stress suite (Prompts 20–21) own the numbers from now on. Seed scripts: `findings/probe_gen.py`, `findings/probe_run_case.py` (reference only).

## 1. Scaling is quadratic in site size (the big one)

Synthetic tree: N tiny pages (each with one code block and one cross-link) in 50 directories.

| Pages | Cold build | Ratio vs half size | Avg page HTML | Total HTML |
|---:|---:|---:|---:|---:|
| 1,000 | 4.27 s | — | 125.6 KB | 128.8 MB |
| 2,000 | 16.31 s | 3.8× | 238.6 KB | 488.9 MB |
| 4,000 | 66.97 s | 4.1× | 464.6 KB | 1,903 MB |
| 8,000 | > 75 s (timeout) | — | — | — |

A linear system would show ratios near 2×. Two compounding causes, confirmed with `cProfile` on the 1,000-page build (16.4 s total at the time of profiling under tracing overhead):

- `render_page` = 13.8 s cumulative; the recursive `partials/nav.html` macro alone = 7.6 s; `_base_context` (per-page nav flags) = 5.4 s.
- **Every page embeds the entire sidebar tree**, so HTML size per page grows linearly with the site and total output grows quadratically (1.9 GB for 4,000 tiny pages).

Small sites (≈ 100 pages) are unaffected, which is why the 100-page perf target passed.

## 2. Hostile / pathological inputs (single page unless noted)

| Case | Result (0.2.0) | Note |
|---|---|---|
| `> ` × 3000 (blockquote depth) | 0.02 s, OK | no recursion crash |
| nested list depth 1000 | 0.10 s, OK | |
| `[` × 200,000 | 1.95 s | slow for one line |
| `[[` × 50,000 (unclosed wikilinks) | 1.00 s | |
| `![[x` × 30,000 (unclosed embeds) | 3.07 s | superlinear suspect |
| `*a ` × 50,000 | 0.32 s | |
| `` ` `` × 100,000 | 0.02 s | |
| 20,000 duplicate `## Same` headings | 0.48 s | slug counters fine |
| single 5 MB line of prose | 0.13 s | |
| 5 MB **unclosed front matter** | **5.47 s, 339 MB RSS** | parser cost + memory |
| 3,000 files + one page with 10,000 links (5,000 broken) | **> 75 s (timeout)** | `difflib` suggestion cost per broken link × all files |
| 300 pages titled `Note` + 10,000 `[[Note]]` (all ambiguous) | **27.9 s** | tie-break recomputed per link; 10k warnings |

No crashes, no tracebacks, no wrong exit codes. The failures are all *time/memory*, not correctness. Diagnostics flood (10k warnings) also floods the terminal.

## 3. Real-world corpora

Pinned so results are reproducible:

| Corpus | Commit | Docs dir | Markdown files |
|---|---|---|---:|
| `vuejs/docs` | `f66b5825d64a722ea6abc6eaae9974aa09c0c109` | `src` | 119 |
| `squidfunk/mkdocs-material` | `bcc3f28764178139b4cee96b9fb0c2ccd9bf2bd2` | `docs` | 85 |

`vuejs/docs` with 0.2.0: **119 pages in 4.4 s, 754 warnings** (577 `MD2S001`, 106 `MD2S005`, 70 `MD2S002`, 1 `MD2S004`). Sampled warnings are false positives: extensionless links (`/guide/quick-start`, `./team`), `.html` links to pages that exist as `.md` (`/guide/scaling-up/tooling.html#…`), and `{#custom-id}` anchors. The tool's own `suggestion` pointed at the right file every time. `search-index.js` = 526 KB.

`mkdocs-material` docs: 39 of 85 files use `!!!`/`???` admonitions and 36 use `=== "Tab"` content tabs — the real-world demand signal for Prompt 24.

## 4. Syntax and site-feature gaps (probe page; all rendered as raw text or absent)

Bare URLs/`www.`/emails (no autolink) · `$…$` / `$$…$$` math · `:emoji:` · `==mark==` · `H~2~O` / `x^2^` · definition lists · MkDocs `!!!`/`???` admonitions · VitePress `:::` containers · `=== "Tab"` content tabs · `[TOC]` · `{#custom-id}` on headings (also triggers false `MD2S005`) · code-fence `title=` / `{1,3-5}` / `showLineNumbers`.
Working: GitHub `[!NOTE]` alerts, footnotes, task lists, `<details>` with Markdown inside, diff highlighting.

Head/site files: no `<meta name="description">`, favicon, Open Graph/Twitter tags, `canonical`; no `404.html`, `sitemap.xml`, `robots.txt`; `<html lang>` hard-coded `en`; images lack `loading="lazy"`.

## 5. Baseline of the regression fixtures against 0.2.0

`python fixtures/run_manifest.py fixtures/vitepress_links` → PASS 12 / FAIL 17. `fixtures/mkdocs_syntax` → almost everything FAILs by design. These manifests are the acceptance tests for Prompts 19 and 22–28.

## 6. What 0.2.0 does well (keep it that way)
No crashes on any hostile input tried · deterministic, atomic writes · build of its own docs: 13 pages in ~0.1–0.3 s, zero warnings · strict `file://` principles intact · the `suggestion` field is already high quality.
