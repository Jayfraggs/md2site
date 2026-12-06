# Prompt 20 — Stress suite, part 1: harness, budgets, scaling, hostile inputs, chaos

**Goal:** a repeatable stress-test suite that *measures* build time, peak memory and output size, enforces budgets, and tries to break md2site with hostile input and filesystem chaos. This prompt builds the harness and the first half of the catalog; Prompt 21 adds fuzzing, server/watch stress, real-world corpora, browser smoke and CI.
**Depends on:** 19. **Read first:** `AGENTS.md`, `00_V03_CONTEXT.md`, `PRD_v0.3_delta.md` §2 (principles 7–8), §7 (budgets); `findings/PREPACK_FINDINGS.md` (all) and the seed scripts in `findings/`.
**Modules you own:** everything under `tests/stress/`, `pyproject.toml` (extras + pytest config), `docs/` stub for stress testing.
**Time box:** ~3 h.

## Design rules
- **Opt-in, isolated.** Stress tests carry `@pytest.mark.stress` and are excluded from the default `pytest` run (`addopts = -m "not stress and not realworld and not browser"`). Default `pytest` time must not grow by more than ~2 s.
- **Every build runs in a subprocess** (`python -m md2site …`): isolates memory, enforces timeouts, survives crashes.
- **Never write outside tmp dirs.** Corpora are generated deterministically (seeded) into session-scoped temp dirs; nothing generated is committed.
- **Budgets are data**, not code: `tests/stress/budgets.toml`. A budget breach fails the test; a *known issue* is an explicit **strict xfail** so fixing it later flips the test and forces removal of the marker.
- Profiles via `--stress-profile quick|full` (default `quick`). `quick`: sizes up to 1,000 pages, < 3 min total. `full`: up to 8,000 pages, ≤ 30 min.

## Tasks
1. **Packaging:** add extras `stress = ["hypothesis", "pytest-timeout", "psutil"]` (dev-only; record in `docs/decisions.md`). Register markers `stress`, `realworld`, `browser`. Add `--stress-profile` and `--update-baseline` options in `tests/stress/conftest.py`. Honor env `STRESS_TIME_FACTOR` (float, default 1.0; CI uses 2.0) when applying budgets.
2. **`harness.py`:** `run_build(docs, *, args=(), timeout=120, env=None) -> Measure` where `Measure` = `{rc, secs, peak_rss_mb, out_bytes, out_files, stderr_tail, traceback: bool, timed_out: bool}`.
   - Peak RSS: poll the child (and its children) with `psutil` every ~20 ms; fall back to `resource.getrusage(RUSAGE_CHILDREN)` on POSIX if `psutil` is unavailable.
   - A run is **bad** if it times out, if `rc` is not 0/1 (2 is allowed only for deliberate usage/config-error cases), or if stderr contains `Traceback (most recent call last)` — *even when rc is 0*.
   - `run_check(docs, …)` for `check --json`; `tree_hash(out)` (sorted relpaths + sha256) used by chaos/determinism tests.
3. **`budgets.toml`:** one table per case id: `max_secs`, `max_rss_mb`, `max_out_mb` (any subset), optional `known_issue = "22"` (Prompt number that fixes it). Seed it from `PRD_v0.3_delta.md §7` and the measured values in `PREPACK_FINDINGS.md`. A `check_budget(measure, key)` helper formats a precise failure message (measured vs budget, and the case's generator parameters).
4. **`corpus.py`** — deterministic generators (all take `seed`): `scale_tree(n, dirs=50)` (tiny pages with code block + cross-link, as in the probe), `flat_tree(n)` (one directory), `deep_tree(depth)`, `link_storm(files, links, broken_ratio)`, `ambiguous_wikilinks(candidates, links)`, `asset_heavy(n)`, `big_page(kind, bytes)`, `mixed_site(n)` (prose, tables, code, mermaid, wikilinks, clean links, front matter variants, ~5 % broken links — **extend this as features land**). Cache by `(generator, params, seed)` hash for the session.
5. **Scaling tests (`test_scaling.py`):** sizes `[250, 500, 1000, 2000]` (`full` adds `4000, 8000`). For each size record time, peak RSS, output bytes, and **average page HTML bytes**. Assert: log-log slope of time ≤ 1.35, of output bytes ≤ 1.2, of RSS ≤ 1.2, and the absolute budgets per size. Also run a **flat directory of 2,000 pages** (nav fan-out worst case) and a **depth-40 chain**. With 0.2.0 the quadratic ones must be recorded as `known_issue = "22"` strict xfails.
6. **Hostile-input catalog (`adversarial.py`, `test_adversarial_inputs.py`):** one page (or small tree) per case, each with a budget; **no tracebacks** is always asserted. Include at least:
   - *Nesting/pumps:* blockquote depth 3000; nested list depth 1000; `*a ` ×50k; `` ` `` ×100k; `[` ×200k; `[[` ×50k; `![[x` ×30k; `<` ×100k; `&` and `&#x` ×100k; `~` ×100k; `=` ×100k; `^` ×100k; `$` ×100k; `:` ×100k; `{#` ×50k; `!!!`/`:::`/`===` lines ×50k (new syntaxes: add rows when their prompts land).
   - *Size:* 5 MB single line; 50k-line file; 20k duplicate headings; 10k footnote refs; table 2,000 cols × 200 rows; table 100k rows; 10k-item task list; 50k links in one paragraph; fence with 1M lines; 2 MB mermaid block; 5 MB unclosed HTML comment.
   - *Front matter:* 5 MB unclosed; 100k keys; deeply nested flow lists; BOM + CRLF mixed; NUL bytes in body; invalid UTF-8 bytes (must produce a warning, not a crash).
   - *Link storms:* 10k links (5k broken) over a 3k-file tree; 250k links across 500 pages; 10k links to anchors of one page with 10k headings; 10k ambiguous wikilinks × 300 candidates.
   - *Diagnostics flood:* 100k warnings → `--json` stays valid and complete, human output is bounded (assert terminal output ≤ ~1 MB), memory bounded.
   - *Names:* filenames with `#`, `?`, `%`, spaces, emoji, RTL, leading `-`, 255-byte names; NFC/NFD twin filenames (must yield `MD2S008`, not silent overwrite); Windows-reserved names (`CON.md`, `aux.md`) on Windows only.
7. **Regex linearity (`test_redos.py`):** helper `assert_linearish(fn, make_input, sizes=(10_000, 40_000, 160_000), max_exponent=1.5)`. Enumerate every regex in `src/md2site` (`grep -rnE "re\.(compile|match|search|sub|fullmatch|finditer|findall)"`) and every custom inline/block rule; for each, add at least one adversarial family (long runs of its trigger characters, unclosed delimiters, alternating delimiters, long whitespace runs, long digit runs). Generate the list from the grep in a test that **fails if a new regex appears without a registered adversarial case** (keeps coverage honest).
8. **Chaos (`test_chaos_concurrency.py`):**
   - 3 concurrent builds into the same `--out`, 5 rounds → afterwards `tree_hash` equals a clean single build, no `*.tmp` leftovers, every `.html` ends with `</html>`.
   - SIGKILL a build at random delays (10 trials, seeded) → a following build yields the clean `tree_hash`; no half-written file (POSIX only; skip on Windows).
   - Source files mutated during the build (writer thread appending/truncating), files deleted mid-scan, unreadable directories, docs dir as a symlink, unreadable config, read-only `--out` → each yields **diagnostics or a clean exit 2 with a one-line message, never a traceback**.
9. **Filesystem edges (`test_fs_edges.py`):** symlink loops (dir and file), hardlinks, a directory named `x.md`, `.md` file that is actually a directory symlink, case-colliding names (guard with a case-sensitivity probe so it runs correctly on macOS/Windows/Linux), very deep paths (skip on Windows unless long paths enabled).
10. **Reporting:** a session-end hook writes `stress-report.json` (per case: measure, budget, status) and prints a compact table; `baseline.json` stores the accepted measurements (`--update-baseline` rewrites it, and prints a diff). A separate test fails if any non-xfail case regresses > 25 % in time or > 30 % in RSS vs baseline (ignore deltas < 0.2 s / < 20 MB).
11. **`tests/stress/README.md`:** how to run each profile, how to add a case, how budgets/xfails/baselines work, how to reproduce a failure from its printed seed.

## Acceptance criteria
- [ ] `pytest -m stress --stress-profile quick` completes in < 3 min; default `pytest` is not measurably slower.
- [ ] Against the current code: every non-known-issue case passes; the quadratic scaling, `links10k_tree3k`, `wikilink_ambig`, `fm_unclosed5mb` (and any other case exceeding budget) are **strict xfails** with `known_issue = "22"`; their measured v0.2 values are stored in `baseline.json`.
- [ ] Running the quick profile 3× in a row gives identical pass/xfail results (no flakes). Budgets use `STRESS_TIME_FACTOR` rather than ad-hoc sleeps.
- [ ] The regex-registration test fails when you temporarily add an unregistered regex (verify, then revert).
- [ ] A deliberately injected O(n²) loop in a scratch branch makes the scaling test fail with a message naming the measured slope (verify, then revert; mention in the report).
- [ ] `ruff` + default tests green; no new runtime dependency.

## Out of scope
Fixing the performance problems (Prompt 22). Hypothesis fuzzing, server/watch stress, real-world corpora, browser tests, CI workflow (Prompt 21).

## Commit / handoff
`test(stress): harness, budgets, scaling, adversarial catalog, chaos` → push → report with the measured table (case · time · RSS · budget · status) and the list of strict xfails.
