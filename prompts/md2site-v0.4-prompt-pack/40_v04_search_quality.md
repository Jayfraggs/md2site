# Prompt 40 — Search quality: phrases, filters, fuzzy, stemming, CJK, relevance suite

**Goal:** make the offline search *good*, and prove it with a relevance suite instead of vibes. Today it is prefix-AND token matching with title ≫ heading ≫ body weights.
**Depends on:** 30 (browser suite), 32–36 (tags/aliases/front matter), 37 (shards stay progressive). **Read first:** `AGENTS.md`, `00_V04_CONTEXT.md`, `PRD_v0.4_delta.md` §3 (`search.fuzzy`, `search.stemming`), §7 (latency); `search.py`, `static/js/search.js`, `tests/search_ref.py` (Prompt 30).
**Modules you own:** `search.py`, `static/js/search.js`, `static/js/search-core.js` (new, pure functions), `tests/search_ref.py`, `tests/search_relevance/`.
**Time box:** ~3.5 h.

## Tasks
1. **Index additions (payload growth ≤ 10 %):** tags, aliases, front-matter `keywords`, heading **hierarchy path** (`Page › Section › Sub`) per heading hit, per-heading anchor ids, and the link-graph **in-degree** (quantised to 0–7) for a small ranking boost. Sharded layout unchanged: meta shard (titles/URLs/headings/tags/aliases/in-degree) first, bodies progressive.
2. **Query language (all optional, all documented):** `"exact phrase"` (adjacency in body/headings/titles), `-word` negation, field filters `tag:x`, `title:x`, `in:section/path` (path prefix), `lang:`-free. Unknown `field:` stays a normal token. Unbalanced quotes degrade to plain tokens. Max query length 200 chars, max 8 tokens used (rest ignored with a visible hint).
3. **Normalisation & tokenization (`search-core.js`, pure and shared with the reference):** Unicode NFKD + diacritic folding, lowercase, split on non-letters/digits; **CJK**: tokenize Han/Hiragana/Katakana/Hangul runs into overlapping **bigrams** (single characters indexed as unigrams) both at build time (Python) and query time (JS); both implementations must emit identical tokens for a shared test-vector file `tests/search_relevance/tokenizer_vectors.json` (≥ 100 vectors incl. emoji, ZWJ, combining marks, full-width forms, mixed scripts).
4. **Matching:** prefix match as today; **light stemming** (`search.stemming`, English only, conservative: plural `s/es/ies`, `ing`, `ed`, `er` stripped when the stem stays ≥ 4 chars; never applied to CJK or tokens containing digits); **fuzzy** (`search.fuzzy`): Damerau–Levenshtein ≤ 1 for tokens ≥ 4 chars and ≤ 2 for ≥ 8 chars, evaluated **only against the vocabulary of titles/headings/tags/aliases** (a precomputed sorted token list with a first-two-character bucket index), never against body text, so latency stays bounded; fuzzy matches rank below exact/prefix matches by a fixed penalty.
5. **Ranking (documented, deterministic):** exact title > title prefix > heading exact > heading prefix > tag/alias exact > body phrase > body words, + in-degree boost (≤ 5 %), shorter path tie-break, then path alphabetical. Group results per page (≤ 3 section hits under one page); show `Page › Section` context, tags as chips, result count, and "Did you mean …?" (best fuzzy vocabulary suggestion) on zero results.
6. **Performance (browser, Prompt 30 harness):** at 4,000 pages with all shards loaded: median query latency ≤ 30 ms, p95 ≤ 80 ms; first meta results ≤ 150 ms after open on a warm cache; `search.js + search-core.js` ≤ 20 KB combined. No main-thread block > 50 ms during background shard loading (use chunked work).
7. **Relevance suite (`tests/search_relevance/queries.json`):** ≥ 80 queries over the repo's own `docs/` plus `tests/fixtures/mkdocs_syntax` and a small CJK fixture (`tests/fixtures/cjk/`: ≥ 12 short Chinese/Japanese/Korean pages incl. the mkdocs-material "Chinese search" style queries). Categories: exact title, heading-only terms, tag/alias, phrase, negation, filters, typos (1 and 2 edits), plurals/-ing forms, diacritics, CJK words, multi-word AND, misleading body-only matches. Each entry `{query, expect_top3: [paths], must_not_include?: [paths]}`. **Curate by hand**: generate candidates from headings, then review every expectation; record the rationale for any query you decide to drop. Metrics reported: top-1 / top-3 hit rate, MRR; thresholds: top-3 ≥ 95 %, top-1 ≥ 85 %, MRR ≥ 0.9 — ratchet upward only.
8. **Reference scorer parity:** `tests/search_ref.py` implements tokenization, matching, ranking in Python; Python tests compare it to the suite; the **browser test** loads the real JS, runs every query, and asserts identical top-3 to the reference (list differences if any, and decide which side is right).
9. **Accessibility/UX:** results list roles unchanged; announce result count via `aria-live`; `/` opens search (not while typing in inputs); recent queries are **not** stored (privacy; document it).
10. **Docs:** `docs/search-and-mermaid.md` (query language, ranking, CJK, limits, privacy), `docs/configuration.md`, `CHANGELOG.md`.

## Tests
- Unit/ref: tokenizer vectors (Python + browser), stemming table (≥ 60 words incl. exceptions), Damerau–Levenshtein table, ranking order tests, query parser edge cases (quotes, minus signs in words like `e-mail`, `C++`, filters with spaces), CJK bigram generation at build time vs query time.
- Relevance suite thresholds; ratchet file `tests/search_relevance/baseline.json` (metrics only go up).
- Browser: latency budgets at 4,000 pages, progressive shard loading with a query typed mid-load (results update as shards arrive), keyboard flow, no-results "Did you mean".
- Index size: assert ≤ 10 % growth vs v0.3 on the repo docs and on `scale_1000`; deterministic bytes.
- **Hostile/linearity:** register the query parser and tokenizer in `test_redos.py` (200-char limit makes queries safe; test 10 MB *indexed* bodies of pump characters; `"` ×1M; CJK 5 MB runs; combining-mark floods); Hypothesis: tokenizer never raises, is idempotent on its own output, and Python/JS vectors agree; escaping property for highlighted snippets (DOM-built, never `innerHTML`).

## Acceptance criteria
- [ ] Relevance thresholds met and committed as the ratchet; browser parity test green (3 engines nightly).
- [ ] Latency and payload budgets met (numbers in report).
- [ ] CJK queries find CJK pages; typos and plurals work; filters/phrases/negation documented and tested.
- [ ] No regression for sites with search disabled or without JS (search simply absent).
- [ ] `ruff` + tests + stress quick + browser green; `md2site build docs --strict` clean.

## Out of scope
Semantic/embedding search, server-side search, per-language stemmers other than English, synonyms files (note as a candidate in `docs/TODO.md`).

## Commit / handoff
`feat(search): richer index and query language`, `feat(search): fuzzy, stemming, cjk`, `test(search): relevance suite and parity` → push → report (relevance metrics, latency numbers, payload delta, decisions on dropped queries).
