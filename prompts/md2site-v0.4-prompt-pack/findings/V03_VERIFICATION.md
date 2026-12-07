# v0.3.0 independent verification (and what it found)

**Method.** I did not trust the agent's audit; I re-measured. `pip install` of repo `main` (HEAD `e035344`, reports `md2site 0.3.0`) into a clean venv on the same Linux sandbox I used for the v0.2 probe, so numbers are like-for-like with `findings/PREPACK_FINDINGS.md` of the v0.3 pack. Then I ran the v0.3 regression manifests, four *new* real-world corpora, and targeted probes. **Not re-run by me:** the agent's full stress profile and Hypothesis nightly (I rely on its report), the browser/GUI checks (nobody has run them yet — that is v0.4 Prompt 30), Windows/macOS.

## 1. The v0.3 headline claims hold
| Case | v0.2.0 (my sandbox) | v0.3.0 (my sandbox) | Agent's audit machine (2 vCPU) |
|---|---:|---:|---:|
| 1,000 pages | 4.27 s | **0.80 s** | 2.39 s |
| 2,000 pages | 16.3 s | **1.44 s** | 4.21 s |
| 4,000 pages | 67 s | **2.75 s** | 7.89 s |
| 8,000 pages | timeout > 75 s | **5.69 s** | 15.81 s |
| avg page HTML @ 4,000 / 8,000 pages | 465 KB / — | **18.4 / 18.5 KB** | 19.2 KB |
| 10k links (5k broken) over 3k files | timeout > 75 s | **3.21 s** | 9.34 s |
| 10k ambiguous wikilinks × 300 | 27.9 s | **0.55 s** | 1.93 s |
| 5 MB unclosed front matter | 5.47 s / 339 MB | **0.06 s / 38 MB** | 0.43 s |
| `![[x` ×30k / `[` ×200k / `[[` ×50k | 3.07 / 1.95 / 1.00 s | **0.34 / 0.58 / 0.33 s** | 1.09 / 1.96 / 1.18 s |

Complexity is now linear (2,000 → 4,000 → 8,000 pages: 1.44 → 2.75 → 5.69 s). No crash or traceback in any probe. `md2site build docs --strict` passes. All four GitHub workflows (`ci`, `stress`, `release`, `pages`) show *passing* on their badges; PyPI has `md2site-cli 0.3.0`.

**Fixture manifests:** `vitepress_links` 29/29 and `mkdocs_syntax` 28/28 pass against the shipped wheel (including the COULD-tier `code_group`).

Small regressions to note (not blocking): 5 MB single-line page 0.13 → 0.41 s; 20k duplicate headings 0.48 → 0.56 s.

## 2. Weak spots in the v0.3 release process
- **Budgets have almost no headroom on the machine they were calibrated on:** `scale_1000` 4.4 %, `scale_2000` 6.4 %, `scale_4000` 7.2 %, `scale_8000` 7.0 %, `links10k_tree3k` 6.6 %, `diag_flood_100k` 5.1 % (audit §2.2). Three pump budgets were relaxed from my 0.5 s targets to 2–3 s (documented in `docs/decisions.md`). On my faster sandbox the same cases pass with 3–4× margin, so a noisy shared CI runner is the flake risk the audit itself names. → Prompt 37 (calibrated budgets).
- **Sdist is 9.1 MB** because a 7.4 MB `.mp4` lives in `docs/assets/` and ships; history already contains it. → Prompt 44 (exclude from sdist; move to a release asset; **no history rewrite without Jay**).
- **Commit `ab92fb3`'s message is mangled:** `feat(math): parse $, 151976, \(…` — the shell expanded `$$` to a process id. → new standing rule in `00_V04_CONTEXT.md` (commit via `git commit -F`).
- **Browser suite has never run** (audit risk #3). Search sharding, `<dialog>` lightbox, tabs keyboard, KaTeX MathML layout, windowed-nav JS are verified only by unit/HTTP checks. → Prompt 30.

## 3. New real-world corpora (pinned)
| Corpus | Commit | Docs dir | Result with 0.3.0 |
|---|---|---|---|
| `rust-lang/book` (mdBook) | `c976903459e37407cfa6964530ea3469957b3549` | `src` | 112 pages, **47 warnings**: 33 `MD2S002` (22 `../std/`, 7 `../reference/`, 3 `../nomicon/`, 1 `../unstable-book/` — links into *sibling books*), 14 `MD2S005` (genuinely stale anchors in the book, e.g. `#following-the-pointer-to-the-value-with-the-dereference-operator` vs heading "Following the Reference to the Value"). `SUMMARY.md` is built as an ordinary page and **does not drive navigation**. **707 `{{#…}}` directives in 72 files (554 `rustdoc_include`, 153 `include`) render as literal text.** |
| `facebook/docusaurus` | `1223ca77b185b984d6e92a8caf9fa6794adba545` | `website/docs` | **0 pages, no diagnostic.** All 89 files are `.mdx`; md2site only scans `.md`/`.markdown` and says nothing. 62 files `import` components, 16 use `<Tabs>`. |
| `jekyll/jekyll` | `97c3bdc822df9d5bea4c269b29a28de5a5e29d70` | `docs/_docs` | 90 pages, **66 warnings**: 65 `MD2S001` — **42 are `/docs/…` site-absolute links** (65 of 90 pages declare `permalink:`; some use `redirect_from`) — plus `irc://irc.libera.chat/#jekyll` flagged as a missing directory. 361 Liquid `{%` lines in 39 files render raw. |
| `0xAX/linux-insides` | `54421385086f75081f6af353e3b46cb3896aca24` | `.` | 83 pages, 1 warning: link to `../.github/workflows/check-links.yaml` flagged missing though the file exists (dot-directories are excluded from the scan *and* from existence checks). |
| `squidfunk/mkdocs-material` (from v0.3) | `bcc3f28764178139b4cee96b9fb0c2ccd9bf2bd2` | `docs` | 85 pages, 104 warnings: 86 `MD2S005` (`#config.*`/`#meta.*` anchors produced by a MkDocs build hook — not fixable statically), 13 `MD2S009` (**all** from `description: >` folded scalars), 5 `MD2S001` (`?q=…` search links). **87 attribute-list lines (`{ .class }`, `{ #id }`) in 25 files** are unsupported. |

## 4. Reproducible bugs (each has a regression case in `fixtures/`)
| # | Bug | Repro (v0.3.0) | Fixture feature |
|---|---|---|---|
| B1 | Any URI scheme other than http/https/mailto/tel is treated as a local path → false `MD2S001/002` | `[x](irc://h/#c)`, `ftp://`, `ssh://`, `slack://`, `sms:` | `link_schemes` |
| B2 | **Query-only link on a non-index page silently points at the directory index** (`?q=term` on `page.md` → `./index.html?q=term`; no diagnostic) | `[x](?q=term)` | `query_only_links` |
| B3 | Link to a real file inside an excluded directory (`.github/ci.yml`) → `MD2S002` | `[x](.github/ci.yml)` | `link_hidden_dirs` |
| B4 | Anchors from raw HTML (`<a id>`, `<a name>`, `<h2 id>`, `<span id>`) and footnotes (`#fn1`) are not recognized → false `MD2S005`, although the ids exist in the output | `[x](page.md#html-anchor)` | `html_anchors` |
| B5 | `.mdx` files are silently ignored (no page, no notice) | docusaurus `website/docs` | `mdx` |
| B6 | Attribute lists unsupported; text leaks into headings and ids become `heading-attr-list-style--attr-style-some-class` | `### H { #attr-style .some-class }` | `attr_lists` |
| B7 | Front matter: `>`/`|` block scalars, comments, multi-line lists/flow, nested maps → `MD2S009`; TOML `+++` unsupported | mkdocs-material blog posts | `frontmatter_yaml`, `frontmatter_toml` |
| B8 | Obsidian: `![[Note]]` transclusion, `![[Note#^block]]`, `^block` ids, `%%comments%%` (leak), `#tags`, foldable callouts (`[!note]-`) unsupported | probe | `obsidian` |

## 5. Syntax-usage evidence
mkdocs-material attr lists 87 lines / 25 files · rust-book include directives 707 / 72 files · jekyll Liquid 361 lines / 39 files · docusaurus `<Tabs>` 16 files, `import` 62 files.

## 6. Verified-but-not-bugs (don't "fix")
Stale anchors in the Rust book are real broken links in that book. `#config.*` anchors in mkdocs-material come from a build hook and cannot be validated statically (use the suppression/baseline feature, Prompt 34).
