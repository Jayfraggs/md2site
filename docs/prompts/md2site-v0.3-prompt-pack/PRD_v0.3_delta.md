# md2site — PRD delta for v0.3 (builds on PRD v1.2 + v0.2)

Authoritative for v0.3 work. Items tagged **MUST / SHOULD / COULD**. "v0.2" = current `main`.

## 1. Goals (in priority order)
1. **Correctness on real-world docs** — resolve the link styles VitePress/Docusaurus/MkDocs users actually write, so warnings mean real problems (v0.2 on `vuejs/docs`: 754 warnings, mostly false positives).
2. **Scale and safety** — remove quadratic behaviour; never crash/hang on hostile input; prove it with a stress suite.
3. **Authoring parity** — the Markdown extensions people expect (math, admonitions, tabs, autolinks, code-block titles, custom ids).
4. **Publishing polish** — page metadata, `404.html`, `sitemap.xml`, `robots.txt`.
5. **Agent leverage** — `llms.txt`, `explain`, patch suggestions, link graph.

## 2. Principles added to PRD v1.2 §4
7. **Bounded cost.** Build time and memory scale ~linearly with content; per-page HTML size is bounded independent of total site size (windowed navigation).
8. **Hostile input is normal input.** No tracebacks, hangs, or unbounded memory from any Markdown, front matter, filename, or link.
9. **Progressive enhancement.** Tabs, math, expandable navigation, lightbox and backlinks degrade to readable static content without JS and work from `file://`.

## 3. Configuration additions (all optional; defaults shown)
| Key | Default | Meaning |
|---|---|---|
| `link_style` | `"auto"` | `auto`: also resolve extensionless and `.html` links to pages; `strict`: only explicit `.md` (v0.2 behaviour) |
| `nav_mode` | `"auto"` | `full`: whole tree on every page (v0.2); `windowed`: ancestors + siblings + lazy-expandable rest; `auto`: `full` up to `nav_window_threshold` pages |
| `nav_window_threshold` | `150` | pages above which `auto` switches to `windowed` |
| `linkify` | `true` | autolink bare `http(s)://`, `www.`, and emails |
| `inline_extras` | `true` | `==mark==`, `~sub~`, `^sup^` |
| `emoji` | `true` | `:shortcode:` → emoji from a built-in table |
| `toc_marker` | `true` | `[TOC]` (and `[[toc]]` when no page resolves it) → inline contents |
| `toc_depth` | `[2, 3]` | heading levels for inline TOC |
| `math` | `{"enabled": true, "max_length": 4000}` | TeX in `$…$`, `$$…$$`, `\(…\)`, `\[…\]`, ```` ```math ```` |
| `site_url` | `""` | absolute base (e.g. `https://docs.example.com/proj/`); enables canonical, OG urls, sitemap, robots, full-chrome 404 |
| `lang` | `"en"` | `<html lang>`; per-page front-matter `lang` overrides; RTL languages add `dir="rtl"` |
| `favicon` | `""` | emoji (inline SVG data URI) or path to an image (copied) |
| `description` | `""` | site-level fallback description |
| `social_image` | `""` | default OG/Twitter image (path or URL) |
| `nojekyll` | `true` | emit `.nojekyll` |
| `llms` | `{"enabled": true, "full": "auto", "max_full_bytes": 2000000}` | `llms.txt` / `llms-full.txt` |
| `backlinks` | `true` | "Linked from" panel |
| `edit_url` | `""` | template, e.g. `https://github.com/o/r/edit/main/{path}`; derived from `remote_repo_url` + `remote_branch` when empty |
| `git_dates` | `false` | "Last updated" from git history; feeds sitemap `lastmod` |
| `tags` | `true` | tag index pages from front-matter `tags` |
| `lightbox` | `true` | click-to-zoom images (`<dialog>`) |
| `search.shard_threshold_bytes` | `400000` | above this, split the search index into meta + lazy body shards |
| `max_diagnostics_shown` | `200` | human report truncation per code (JSON always complete) |

CLI additions: `--jobs N|auto` (COULD), `md2site explain CODE`, `md2site check --suggest-patch`, `md2site fix [--write]`, `md2site graph [--json|--dot|--orphans]`.

## 4. Diagnostics (existing `MD2S001`–`MD2S011` unchanged)
| Code | Meaning |
|---|---|
| MD2S012 | ambiguous clean link (`foo.md` and `foo/index.md` both exist; `foo.md` wins) |
| MD2S013 | duplicate explicit heading id (`{#id}` used twice on one page) |
| MD2S014 | math expression longer than `math.max_length` (left as literal text) |
| MD2S015 | unterminated container/admonition/tab block (auto-closed at end of document) |

## 5. Markup contracts (fixtures assert these exact shapes)
**Callouts** — GitHub alerts, `!!!`, `???`, `:::` all produce:
```html
<div class="callout callout-{note|tip|important|warning|caution}" role="note" data-callout="{original-type}">
  <p class="callout-title">Title</p>      <!-- omitted when title is "" -->
  …body…
</div>
<details class="callout callout-{kind}" data-callout="{original-type}" [open]>
  <summary class="callout-title">Title</summary> …body… </details>   <!-- ??? / ???+ / ::: details -->
```
Type mapping → CSS kind: `note abstract summary info todo example quote cite` → `note`; `tip hint success check done` → `tip`; `question help faq important` → `important`; `warning attention caution` → `warning`; `failure fail missing danger error bug` → `caution`; unknown → `note`. Default titles are the capitalized original type (`Warning`, `Danger`); `details` has no default title. `class="callout-title"` appears exactly once per titled callout.

**Tabs** (`=== "Label"`; VitePress `::: code-group` with `[label]` fence meta is COULD):
```html
<div class="tabs" data-tabs>
  <div class="tabs-list" role="tablist">
    <button class="tab" role="tab" id="…" aria-controls="…" aria-selected="true" tabindex="0">Linux</button> …
  </div>
  <div class="tab-panel" role="tabpanel" id="…" aria-labelledby="…" data-label="Linux">…</div> …
</div>
```
IDs are deterministic (hash of page path + group index + label). Only the first tab per group has `aria-selected="true"`. Without JS (`.tabs:not([data-ready])`) every panel is visible and shows its `data-label` as a heading.

**Math** — `<span class="math math-inline">TEX</span>` and `<div class="math math-display">TEX</div>`; TeX is HTML-escaped text; the page includes `assets/vendor/katex.min.js` + `assets/math-init.js` **only if it contains math**. Without JS the TeX source is shown in monospace. Delimiter rules are pandoc-style: opening `$` not followed by whitespace; closing `$` not preceded by whitespace and not followed by a digit; `\$` is a literal dollar; code spans/fences untouched.

**Code blocks**:
```html
<div class="code-block" data-lang="python" [data-line-numbers="true"] [data-line-start="N"]>
  <div class="code-title">app.py</div>                    <!-- optional -->
  <div class="highlight"><pre><code>…</code></pre></div>
</div>
```
Fence meta accepted: `title="x"`, `{2,4-6}` and `hl_lines="2 4-6"`, `showLineNumbers`, `linenums="N"`. Each highlighted line is wrapped in an element with the exact attribute `class="hll"`; no other element carries it. Line numbers must not end up in text copied by the Copy button.

**Inline TOC** — `<nav class="toc-inline" aria-label="Table of contents"><ul>…</ul></nav>`.

**Headings** — `# Title {#custom-id}`: marker removed from text, `id="custom-id"`; auto-slugs never collide with explicit ids (explicit ids are reserved first).

## 6. Feature tiers
| Area | MUST | SHOULD | COULD |
|---|---|---|---|
| Links (P19) | extensionless, `.html`, dotted names, trailing slash, `/` root, ambiguity `MD2S012`, `link_style` | — | — |
| Stress (P20–21) | harness, budgets, adversarial corpus, scaling test, fuzz properties, real-world ratchet | server/watch chaos, CI nightly | browser smoke |
| Scale (P22) | windowed nav, resolver caches, bounded diagnostics output, front-matter fix | search sharding, wikilink/inline-rule linearization | `--jobs` |
| Inline (P23) | bare URLs, custom ids, code-fence meta, `==`/`~`/`^`, deflist | emoji, `[TOC]` | `// [!code]` comment markers |
| Blocks (P24) | `!!!`, `???`, `:::`, tabs, `MD2S015` | tab-selection sync across groups | `::: code-group` |
| Math (P25) | inline + display, vendored KaTeX (MathML output), `MD2S014` | ```` ```math ```` fence | `htmlAndMathml` output |
| Metadata (P26) | description, lang, favicon, OG/Twitter, canonical, 404, sitemap, robots, `.nojekyll`, site-file passthrough | image `loading=lazy` | image width/height from file headers |
| Agent (P27) | `explain`, diagnostics catalog, `llms.txt`, `check --suggest-patch` | `fix --write`, JSON schema file | — |
| Reader (P28) | backlinks, edit link, tags index, contrast test | `git_dates`, `graph` command, lightbox | search section context, `/` shortcut |

Cut order if behind: COULD from the bottom, then P28, then P26's SHOULD, then P27's SHOULD. **Never cut**: P19, P20–22, P23/P24 MUST, the release audit.

## 7. Budgets (targets; the stress suite enforces them, CI uses a 2× factor)
| Case | v0.2.0 measured | v0.3 target |
|---|---:|---:|
| 1,000 simple pages, cold build | 4.27 s | ≤ 1.5 s |
| 2,000 pages | 16.3 s | ≤ 3.0 s |
| 4,000 pages | 67 s | ≤ 6 s |
| 8,000 pages | > 75 s | ≤ 14 s |
| log-log slope of time vs pages (250→2000) | ≈ 2.0 | ≤ 1.35 |
| avg page HTML at 4,000 pages (50 dirs) | 465 KB | ≤ 60 KB |
| total HTML at 4,000 pages | 1.9 GB | ≤ 250 MB |
| 10k links (5k broken) over a 3k-file tree | > 75 s | ≤ 10 s |
| 10k ambiguous wikilinks × 300 candidates | 27.9 s | ≤ 3 s |
| 5 MB unclosed front matter | 5.5 s / 339 MB | ≤ 1.5 s / ≤ 200 MB |
| `![[x` × 30k / `[` × 200k / `[[` × 50k | 3.1 / 2.0 / 1.0 s | ≤ 0.5 s each |
| `vuejs/docs` @ pinned SHA (119 pages) | 4.4 s | ≤ 3.0 s |
| `watch`: single-page edit at 1,000 pages | n/a | ≤ 150 ms |
| search first-open payload at 1,000 pages | n/a | ≤ 150 KB (meta shard) |
Small-site (≤ 150 pages) output must remain byte-identical except where markup contracts above add attributes.

## 8. Non-goals (v0.3)
Plugin system · versioned docs · i18n routing · MDX/Vue/React components (VitePress `<script setup>`, `<ComponentName/>` stay raw HTML) · KaTeX HTML+fonts output · server-side search · built-in deployment · theme marketplace.

## 9. Success criteria
1. `vitepress_links` manifest: all cases PASS; `vuejs/docs` pinned build: `MD2S001` count drops by ≥ 90 % vs 577 and every remaining warning category is explained in `docs/AUDIT-0.3.md`.
2. `mkdocs_syntax` manifest: every MUST/SHOULD case PASS; `mkdocs-material` pinned docs show **zero leaked raw syntax** (`!!! `, `??? `, `=== "`, `::: `) outside code.
3. Stress suite `full` profile green within budgets on Ubuntu; `quick` profile green on Ubuntu/macOS/Windows.
4. Hypothesis properties hold over ≥ 2,000 examples per property (nightly) with zero unexplained failures.
5. No quadratic scaling: slope ≤ 1.35 for time, ≤ 1.2 for output bytes.
6. `md2site build docs --strict` clean; fresh-venv wheel install passes the smoke checks; manual `file://` checklist (extended in Prompt 29) passes in Chromium and Firefox.
