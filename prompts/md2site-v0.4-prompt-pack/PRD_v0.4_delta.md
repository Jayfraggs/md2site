# md2site — PRD delta for v0.4 (builds on PRD v1.2 + v0.2 + v0.3)

Authoritative for v0.4 work. Tiers: **MUST / SHOULD / COULD**. "v0.3" = shipped `main` at `0.3.0`.

## 1. Goals (priority order)
1. **Trust the warnings, and don't mis-link silently** — fix the verified link/anchor bugs (B1–B4) and add the controls real repos need to adopt md2site incrementally (aliases, URL prefixes, link maps, suppressions, baselines).
2. **Meet real docs where they are** — front matter as people write it, attribute lists, MDX-lite, include directives, imported navigation (mdBook/MkDocs/Docsify), Obsidian vaults.
3. **Prove it in real browsers** — run the browser suite in CI, add automated accessibility checks.
4. **Scale to the extremes and keep headroom** — paginate giant flat directories, restore ≥ 20 % budget headroom, add warm incremental builds and optional parallelism.
5. **Better reading and publishing** — search quality, external link checking, single-file bundle, dated collections + Atom feed, extension points, HTML sanitization.

## 2. Principles added
10. **No silent behaviour.** Anything skipped, ignored, dropped, or rewritten is reported (`info` level suffices) or documented as a non-goal.
11. **Adoptable in one afternoon.** `md2site doctor` and per-corpus recommended config must turn "754 warnings" into a short list of settings to apply, not a rewrite of the docs.
12. **Evidence over opinion.** Every claim of speed, correctness or accessibility is backed by a test that runs in CI.

## 3. Configuration additions (all optional; defaults shown)
| Key | Default | Meaning |
|---|---|---|
| `url_prefix` | `""` | strip this prefix from site-absolute links (`/docs/x` → `x`) |
| `link_map` | `{}` | href prefix → replacement URL (longest prefix wins); result is external, no diagnostics |
| `link_ignore` | `[]` | globs; matching local links keep their href verbatim and raise no diagnostics |
| `ignore` | `[]` | diagnostic suppressions `{ "code": "MD2S005", "file": "plugins/**", "target": "#config.*" }` |
| `baseline` | `""` | path to a baseline file (`md2site check --baseline`) |
| `redirects` | `{"enabled": true, "formats": ["html"]}` | emit stubs for aliases/`redirect_from`; `"netlify"` also writes `_redirects` |
| `nav_from` | `"auto"` | `auto`/`none`/`summary`/`mkdocs`/`sidebar` or a path; `nav_unlisted`: `append`/`hide` |
| `mdx` | `true` | scan `.mdx` files |
| `includes` | `{"enabled": true, "max_depth": 8, "max_bytes": 1000000, "roots": ["file", "docs", "repo"]}` | `{{#include}}`, `{{#rustdoc_include}}`, `{{#playground}}`, `--8<--` |
| `frontmatter` | `{"parser": "builtin"}` | `builtin` or `auto` (use PyYAML if installed) |
| `attr_lists` | `true` | `{ #id .class key=val }` and `{: … }` |
| `attr_allowlist` | safe set (see Prompt 32) | attributes attr lists may set |
| `obsidian` | `false` | transclusion, block ids, inline tags, comments, foldable callouts |
| `dir_index_page_size` | `200` | entries per synthetic directory index page |
| `cache` | `{"enabled": true, "dir": ".md2site-cache"}` | warm-build cache (inside the output dir) |
| `jobs` | `1` | worker processes (`--jobs N\|auto`) |
| `external_check` | `{"timeout": 10, "concurrency": 8, "retries": 1, "ttl_hours": 168, "ignore": []}` | used by `check --external` only |
| `search` | adds `{"fuzzy": true, "stemming": true}` | search quality |
| `collections` | `[]` | dated collections `{path, title, index, feed}`; `feed`: `{"enabled": false, "limit": 20}` |
| `html_policy` | `"allow"` | `allow` / `escape` / `sanitize` (`allow_html` remains as alias) |
| `head_html`, `body_end_html`, `templates_dir`, `extra_css`, `extra_js` | empty | extension points (opt-in; principles 1–2 are the user's responsibility) |
| `csp` | `false` | emit a Content-Security-Policy `<meta>` (COULD; see Prompt 43) |

CLI additions: `check --external [--refresh]`, `check --baseline FILE | --update-baseline`, `check --verbose`, `doctor [PATH] [--json]`, `bundle [--out FILE]`, `build --jobs N|auto`, `--no-cache`, `clean`.

## 4. Diagnostics (existing `MD2S001`–`MD2S015` unchanged)
| Code | Level | Meaning |
|---|---|---|
| MD2S016 | info | foreign/unsupported syntax detected (Liquid, Hugo shortcodes, JSX, mdBook directives, MDX components, etc.) |
| MD2S017 | warning | include/transclusion failed (missing file, cycle, depth/size/root violation) |
| MD2S018 | warning | external link failed (`check --external`); 301/308 and unverifiable (401/403/429) are `info` |
| MD2S019 | warning | alias/redirect collision (two pages claim one URL, or an alias shadows a real page) |
| MD2S020 | warning | navigation-import entry not found |
| MD2S021 | info | attribute/HTML construct dropped by an allowlist or sanitizer |
| MD2S022 | info | stale suppression/baseline entry (matches nothing any more) |
Level `info` is new (see `00_V04_CONTEXT.md` rule 5).

## 5. Contracts (fixtures assert these shapes)
- **Attribute lists:** `{ #id .a .b key=value key="v" flag }` or `{: … }` directly after a heading, link, image, or at the end of a paragraph/list item (or alone on the next line for blocks). Valid only if every token is `#id`, `.class`, `key=value`, `key="…"`, `key='…'` or a bare key; otherwise the braces stay literal. `.x` → `class`, multiple classes merged, `#id` joins the explicit-id rules (reserved first, `MD2S013` on duplicates). Allowlist default: `id class title lang dir width height loading decoding align target rel data-* aria-*`; **never** `style`, `on*`, `srcdoc`, `href`/`src` overrides; `target="_blank"` adds `rel="noopener"`. Dropped attributes → `MD2S021`.
- **Redirect stub:** `<meta http-equiv="refresh" content="0; url=REL">`, `<meta name="robots" content="noindex">`, visible `<a>`, `<link rel="canonical">` when `site_url` is set; excluded from nav, search, sitemap, llms, graph.
- **Transclusion:** `<div class="transclusion" data-source="Note A.md" [data-target="Section"]>…</div>`; block ids: element gets `id="^blk1"`.
- **MDX component placeholder:** `<div class="mdx-component" data-component="Name">…children as Markdown…</div>` (self-closing inline: `<span class="mdx-component" data-component="Name"></span>`); Docusaurus `<Tabs>/<TabItem value label>` → the tabs contract of PRD v0.3 §5.
- **Imported navigation:** `<nav aria-label="Documentation">` lists labels in the imported order; groups use nav-file labels; unlisted pages follow `nav_unlisted`.
- **Baseline file:** sorted JSON, entries keyed by `(code, file, target-or-message-hash)` — **not** by line number.

## 6. Feature tiers
| Area | MUST | SHOULD | COULD |
|---|---|---|---|
| Browser CI (30) | Chromium suite in CI (sharded search, lightbox, tabs keyboard, KaTeX layout, windowed nav, zero external requests), axe on 6 pages × 2 themes | Firefox + WebKit nightly, traces on failure | screenshot diffs |
| Link hardening (31) | B1–B4 fixed, new corpora + baselines | — | — |
| Attr lists + front matter (32) | block scalars, comments, multi-line lists/flow, nested maps, TOML, attr lists + allowlist | optional PyYAML extra | JSON front matter |
| Aliases/prefix/redirects (33) | `permalink`/`slug`/`redirect_from`/`aliases`, `url_prefix`, `link_map`, `link_ignore`, redirect stubs | `_redirects` (Netlify) | — |
| Suppression/baseline/doctor (34) | `info` level, `ignore`, inline comments, baseline, `doctor` | `doctor --json` | — |
| MDX + includes (35) | `.mdx` scanning + ESM strip + Docusaurus tabs, include directives with caps/cycles, MD2S016 | `--8<--` snippets, anchors in includes | rustdoc hidden-line toggle |
| Nav import (36) | `SUMMARY.md`, `mkdocs.yml` | `_sidebar.md`, `nav_unlisted` | — |
| Flat dirs + headroom (37) | paginated synthetic indexes, root-index cap, headroom ≥ 20 %, calibrated budgets | variance detection | — |
| Warm cache + jobs (38) | warm cache with equivalence proof | `--jobs` | — |
| External links (39) | `check --external` with cache, politeness, SSRF guard | patch for 301 targets | `--only-changed` |
| Search (40) | phrases, filters, tags/aliases, fuzzy, stemming, CJK bigrams, relevance suite | in-degree boost | — |
| Obsidian (41) | transclusion, block ids, inline tags, comments, foldable callouts | embeds of media/PDF | — |
| Publish extras (42) | bundle, collections + Atom feed | pagination reuse | — |
| Extension/security (43) | `html_policy: sanitize` + XSS suite, extension points | — | CSP meta |

Cut order if behind: COULD from the bottom, then 43, 42, 41, 39 SHOULD, 40. **Never cut:** 30, 31, 32, 33, 34, 37, 44.

## 7. Budgets and targets
| Case | v0.3 (audit machine) | v0.4 target |
|---|---:|---:|
| every full-profile stress case | headroom as low as 5 % | **≤ 0.8 × budget** |
| `diag_flood_100k` | 20.9 s (budget 22 s) | ≤ 17 s |
| `links10k_tree3k` | 9.3 s (budget 10 s) | ≤ 8 s |
| `scale_1000` / `scale_8000` | 2.39 s / 15.8 s | ≤ 2.0 s / ≤ 13.5 s |
| flat 10,000-page dir: largest HTML page | 437 KB | ≤ 100 KB |
| warm rebuild, 1,000 pages, 1 body edit | n/a | ≤ 0.4 s (cold-equivalent output) |
| warm no-op build, 8,000 pages | n/a | ≤ 1.5 s |
| `--jobs 4`, 4,000 cold pages | n/a | ≥ 1.6× faster than `--jobs 1` (else don't ship) |
| search query latency, 4,000 pages (browser) | n/a | ≤ 30 ms |
| `check --external`, 500 links vs local server | n/a | ≤ 30 s |
| `doctor` on 4,000 pages | n/a | ≤ 3 s |

## 8. Non-goals (v0.4)
Plugin system · versioned docs · i18n routing · full MDX/JavaScript evaluation · Liquid/Hugo template execution · Sphinx/reST/AsciiDoc · PDF/EPUB generation (the bundle prints via the browser) · server-side search · hosted services.

## 9. Success criteria
1. Fixture manifests `link_edge_cases`, `attr_lists`, `frontmatter`, `jekyll_like`, `mdbook_like`, `mkdocs_nav`, `mdx_like`, `obsidian_vault` all PASS (plus the v0.3 manifests).
2. Real-world ratchets only decrease; with each corpus's recommended `config`: `jekyll` warnings ≤ 5, `rust-book` `MD2S002` = 0 and `{{#` leaks = 0, `docusaurus` pages > 0 with `<Tabs` leaks = 0, `mkdocs-material` `MD2S009` = 0 and attr-list leaks = 0, `linux-insides` warnings = 0.
3. Browser suite (Chromium on every push; Firefox + WebKit nightly) green; axe: zero serious/critical violations.
4. Every full-profile stress case has ≥ 20 % headroom; budgets are calibrated.
5. Warm cache equivalence: random edit sequences produce byte-identical output to cold builds.
6. Zero-silent-behaviour audit: every skipped/dropped construct in the corpora appears as a diagnostic or documented non-goal.
