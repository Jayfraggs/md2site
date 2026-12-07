# Prompt 33 — URL aliases, `url_prefix`, redirects, `link_map`, `link_ignore`

**Goal:** let existing sites with their own URL scheme adopt md2site without rewriting links. Evidence: `jekyll/docs` — 65 of 90 pages declare `permalink:` and 42 of its 65 false `MD2S001` are `/docs/…` site-absolute links; `rust-lang/book` — 33 `MD2S002` are links into *sibling books* (`../std/`, `../reference/`, `../nomicon/`).
**Depends on:** 31, 32. **Read first:** `AGENTS.md`, `00_V04_CONTEXT.md`, `PRD_v0.4_delta.md` §3 (`url_prefix`, `link_map`, `link_ignore`, `redirects`), §4 (`MD2S019`), §5 (redirect stub); `tests/fixtures/jekyll_like`, `tests/fixtures/mdbook_like`.
**Modules you own:** `links.py` (alias table, prefix/map/ignore stages), new `aliases.py`, new `redirects.py`, `site_files.py` (emit), `config.py`, `diagnostics_catalog.py`, `build.py`.
**Time box:** ~3 h.

## Tasks
1. **Alias table (`aliases.py`)** built once per build from front matter: `permalink`, `url`, `slug`, `aliases`, `redirect_from` (string or list; Jekyll `redirect_from` also arrives as a list of paths). Normalise every alias to a canonical **site path** key: strip scheme/host if present, apply `url_prefix` stripping, drop query/fragment, collapse `//`, strip leading `/`, and register the equivalent forms `x`, `x/`, `x/index.html`, `x.html` (a `.html` alias also registers the extensionless form). Docusaurus-style `slug: /cfg` and Jekyll `permalink: /docs/configuration/` follow the same rules. **Collisions** (two pages claim one key, or an alias equals a real page's own path): first page in nav order wins; the rest emit `MD2S019` with both file names.
2. **`url_prefix`:** root-absolute hrefs beginning with the prefix (on a path-segment boundary: `/docs` matches `/docs/x` not `/docsx`) have it stripped, then resolve against aliases and the docs root. Root-absolute links **not** under the prefix keep the v0.3 behaviour (docs-root-relative) and may legitimately warn (fixture: `/other/page`). Validate in `config.py` (must start with `/`, no trailing slash, no `?#`).
3. **Resolution order for a local href** (extends Prompt 19): exact file → `.html` → directory → extensionless probe (v0.3) → **alias table** → broken. An alias hit counts as an ordinary page link (fragment validation, backlinks, graph edges included).
4. **`link_map`:** `{prefix → replacement}`; matched against the raw href as written **and** its docs-relative normalised form; longest prefix wins; result is an external URL: no resolution, no diagnostics, `class="external"` + `rel="noopener"` for http(s). Validate replacements are absolute URLs or site-absolute paths. Example: `"../std/": "https://doc.rust-lang.org/std/"`.
5. **`link_ignore`:** globs (same dialect as `exclude`, linear-time matcher — fix the open `_glob_to_regex` backtracking item from `docs/TODO.md` here if still open) matched against the raw href and its normalised path; matching **local** links keep their href verbatim, get no `broken-link` class and raise no diagnostics. Never applies to external URLs (Prompt 39 has its own ignore list).
6. **Redirect stubs (`redirects`)** for every alias whose output path differs from the page's own: write `<meta http-equiv="refresh" content="0; url=REL">`, `<meta name="robots" content="noindex">`, a visible fallback `<a>`, and `<link rel="canonical">` when `site_url` is set (PRD §5). Output path for `/docs/old/` → `old/index.html`; `/docs/old.html` → `old.html`; extensionless `/docs/old` → `old/index.html`. Stubs are excluded from nav, search, sitemap, llms, graph, tags and backlinks, and registered in the stale-file manifest. Never overwrite a real page's output (`MD2S019`). Optional `redirects.formats: ["netlify"]` also writes `_redirects` (`/old /new 301`, sorted, deterministic). Disable with `redirects.enabled: false`.
7. **Diagnostics catalog:** add `MD2S019` (docs table regenerated; test keeps it in sync).
8. **Corpus configs:** in `tests/stress/corpora.toml` set `jekyll` → `url_prefix = "/docs"` and `rust-book` → `link_map` for `../std/`, `../reference/`, `../nomicon/`, `../unstable-book/` (plus `link_ignore` only where a link is genuinely external to the repo). These are the **recommended settings** shown by `doctor` in Prompt 34.
9. **Docs:** `docs/link-resolution.md` (alias rules, prefix, map, ignore, stub shape), `docs/publishing.md` (migrating from Jekyll/Docusaurus/mdBook with the settings above), `docs/configuration.md`, `CHANGELOG.md`.

## Tests
- Manifest `jekyll_like` and the `link_map`/`link_ignore` cases of `mdbook_like` pass → register `aliases`, `url_prefix`, `redirects`, `link_map`, `link_ignore`.
- Unit table (≥ 40 rows): prefix boundary cases, trailing slash/`index.html`/`.html`/extensionless alias forms, uppercase, percent-encoding, Unicode slugs, aliases with query/fragment, `permalink` without leading slash, absolute URLs in `redirect_from` (host stripped), collisions (alias vs real page, alias vs alias), alias to a hidden/draft page, `link_map` longest-prefix, map to site-absolute path, `link_ignore` globs (`**`, `?`, character classes), interaction order (map before ignore before resolution), stubs for each alias shape, no stub for the page's own path, `_redirects` output.
- Crawler: stubs resolve (their refresh target exists); no stub appears in sitemap/search/llms/graph; deterministic bytes.
- **Linearity/stress:** 50,000 aliases over 5,000 pages; alias storms (10,000 pages claiming one URL → one `MD2S019` per extra page, bounded output); glob pumps (`**/**/**/…`×10k) for `link_ignore`; Hypothesis: alias normalisation idempotent and never produces a key starting with `/`.
- **Real-world:** with the recommended configs, `jekyll` warnings ≤ 5 and `rust-book` `MD2S002` = 0; ratchet diff only decreases.

## Acceptance criteria
- [ ] `jekyll_like` and the relevant `mdbook_like` cases pass; five features registered.
- [ ] `jekyll` ≤ 5 warnings and `rust-book` `MD2S002` = 0 with corpus configs (numbers in report).
- [ ] Stubs excluded everywhere they should be (tests prove each exclusion).
- [ ] Open `_glob_to_regex` TODO closed (or explicitly re-justified).
- [ ] `ruff` + tests + stress quick + browser green; `md2site build docs --strict` clean.

## Out of scope
Server-side redirect rules beyond `_redirects`, wildcard redirects, regex redirects, Jekyll Liquid `{% link %}` tags (detected by Prompt 35, not executed).

## Commit / handoff
`feat(links): aliases, url_prefix, link_map, link_ignore`, `feat(site): redirect stubs and _redirects` → push → report (per-corpus before/after, collision examples).
