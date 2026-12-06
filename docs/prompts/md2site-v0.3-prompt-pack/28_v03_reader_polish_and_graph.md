# Prompt 28 — Reader polish and the link graph

**Goal:** the features that make a docs site pleasant to *use* once it is correct and fast: backlinks, edit links, last-updated dates, tags, a link-graph report, image zoom, search polish — plus an automated accessibility contrast check.
**Depends on:** 22 (nav), 26 (`site_url`/sitemap). **Read first:** `AGENTS.md`, `00_V03_CONTEXT.md`, `PRD_v0.3_delta.md` §3 (`backlinks`, `edit_url`, `git_dates`, `tags`, `lightbox`), §6.
**Modules you own:** new `graph.py`, `gitdates.py`, `tags.py`, `render.py`/templates (panels, footer), `static/js/app.js` (lightbox), `static/js/search.js` (polish), `static/css/md2site.css`, `cli.py` (`graph`), `tests/test_theme_contrast.py`.
**Time box:** ~3 h.

## Tasks
1. **Link graph (`graph.py`)** — built during *resolve* from the already-resolved links (page links, wikilinks, clean links; ignore self-links, assets, external). Stored as sorted adjacency lists; O(links). `md2site graph` prints reports: `--orphans` (no inbound links and not an index/top-level nav item), `--dead-ends` (no outbound page links), `--top N` (most-linked), `--json` (nodes/edges), `--dot` (Graphviz). Informational: **no new diagnostics**, exit 0.
2. **Backlinks panel** (`backlinks: true`): "Linked from" list under the TOC (or at the end of the article on narrow screens), sorted by title then path, max 20 with a `<details>` "show all". Exclude synthetic indexes and self. Pages with none show nothing. Deterministic and bounded per page (cap defends against a page linked from 5,000 others — check the HTML-size budget).
3. **Edit this page** (`edit_url`): template with `{path}` (repo-relative POSIX path of the source file); when empty but `remote_repo_url` is set, derive `{remote_repo_url}/edit/{remote_branch}/{path}`. Front matter `edit: false` hides it. Link opens in a new tab with `rel="noopener"`.
4. **Last updated** (`git_dates`, default **off**): a single streaming `git log --format=%x00%cI --name-only` pass over the docs dir (terminate early once every page has a date); fall back silently (no date) outside a git repo or on shallow clones with missing history. Show `<time datetime="…">` in the footer; feed sitemap `<lastmod>` (Prompt 26). Document that output now depends on git history. Budget: ≤ 1.5 s on the repo's own history; must not run when disabled.
5. **Tags** (`tags: true`): front-matter `tags` become chips in the page footer linking to `tags/index.html` (all tags with counts) and `tags/<slug>.html` (pages per tag, nav order). Slugify with the heading slugger; resolve slug collisions (`C++` vs `c`) deterministically with a suffix and `MD2S008`-style note; tag pages are synthetic (excluded from sitemap/llms by default, included in search). No tags anywhere → no `tags/` directory.
6. **Image lightbox** (`lightbox`, SHOULD): click an `<img>` (not inside a link) to open it in a native `<dialog>` with the alt text as caption; Esc/backdrop closes; focus returns to the image; keyboard operable; disabled for `.no-lightbox`. No libraries; ≤ 2 KB JS; works on `file://`; CSS-only graceful degradation (images just stay inline).
7. **Search polish (COULD):** show the section a heading hit belongs to (`Page › Section`), show result count, "/" opens search when focus isn't in an input, highlight tags. Keep payload budgets from Prompt 22.
8. **Anchor UX (COULD):** clicking a heading `#` copies the full URL (`navigator.clipboard` with the `execCommand` fallback) and announces "Link copied" via `aria-live`.
9. **Accessibility/contrast test (`tests/test_theme_contrast.py`):** pure-Python WCAG contrast calculator; assert ≥ 4.5:1 for body text, muted text, links, `.callout-*` title text, code text on code background, and accent-on-background for **both light and dark default tokens**, and for each callout kind. Failing combinations are fixed in the CSS tokens (document changes in `docs/theming.md`).
10. **Docs:** `docs/reading-features.md` (backlinks, tags, edit links, dates, lightbox, graph command), update `docs/cli.md`, `docs/configuration.md`, README features, `CHANGELOG.md`.

## Tests
- Graph: seeded fixture graph with known orphans/dead ends/most-linked; wikilink and clean-link edges counted; `--json`/`--dot` snapshots; deterministic; 5,000-page `mixed_site` graph builds within budget.
- Backlinks: order, cap + "show all", exclusions, no-JS rendering, HTML-size bound when one page has 5,000 inbound links.
- Edit link: derived vs explicit template, Windows paths → POSIX, `edit: false`.
- `git_dates`: temp git repo with known commit dates (use `GIT_COMMITTER_DATE`), outside-repo fallback, shallow clone fallback, disabled → no `git` subprocess (assert by patching), sitemap `lastmod` filled.
- Tags: slugs, collisions, counts, tag pages navigable without JS, absent when unused, sitemap exclusion.
- Lightbox/search/anchors: pure-function tests where possible; browser smoke additions (Prompt 21 suite) for open/close/focus and Esc.
- Contrast tests as above. Escaping property: tag names/edit URLs/dates never break attributes.
- Stress: add `tags`, links-from-many-pages and git-dates-on (small) to the corpora; quick profile green.

## Acceptance criteria
- [ ] `md2site graph --orphans` and `--json` work on the repo's own docs (paste output in the report).
- [ ] Backlinks, edit links, tags render without JavaScript; lightbox works with it.
- [ ] Contrast test passes for light/dark and all callout kinds.
- [ ] Small-site byte-identity: only the documented new footer/panel markup differs (goldens updated and listed).
- [ ] Per-page HTML-size and build-time budgets from Prompt 22 still hold on `scale_4000` with backlinks and tags on.
- [ ] `ruff` + tests + stress quick green; `md2site build docs --strict` clean.

## Out of scope
Comments, analytics, reading-progress bars, per-user state, RSS, versioned docs.

## Commit / handoff
One commit per feature (`feat(graph): link graph and report`, `feat(ui): backlinks panel`, …) → push → report (outputs, goldens changed, budget re-check).
