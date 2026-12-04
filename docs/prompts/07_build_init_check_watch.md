# Prompt 07 — Build pipeline, `init`, `check`, `watch`

**Goal:** wire everything into the real CLI: `init`, `build`, `check`, `watch` with live reload, structured output, exit codes, and the performance target.
**Depends on:** 02–06. **Read first:** `AGENTS.md`, `PRD_v1.2.md` §5, §6.1, §6.4, §6.8, §8.
**Time box:** ~2.5 h.

## Modules you own
`build.py`, `init_cmd.py`, `cli.py` (fill the stubs), `server.py`, `watcher.py`.

## Tasks
1. **`build.py`:** `run_pipeline(config, *, drafts, write) -> BuildResult` implementing the two-pass pipeline from the master context. `write=False` is `check` (stop after *resolve*, touch nothing on disk). `BuildResult` holds `site`, `diagnostics`, `written_files`, `duration_ms`. Generate a landing page if the root has no index. Reuse one `MarkdownIt` engine and one Jinja environment per run.
2. **`cli.py` behaviour** (flags already declared in Prompt 01):
   - `build`: honours `--config`, `--mode` (overrides `source_link_mode`), `--out`, `--strict`, `--json`, `--quiet`, `--drafts`. Zero-config works. Human report to **stderr** (pages built, files written/skipped, diagnostics grouped by file with codes, total time). With `--json`: **only** the PRD §6.4 JSON on stdout; everything human stays on stderr or is suppressed.
   - `check`: same pipeline without writing; exit `1` if **any** diagnostic, else `0`.
   - Exit codes exactly as PRD §5 (`2` for config/usage/I/O errors such as unreadable docs dir or invalid config, with a one-line actionable message).
   - `--version`, `--help` text is clear and includes one example per command.
3. **`init_cmd.py`:** per PRD §6.1. Write `md2site.config.json` (pretty-printed, stable key order, `"repo_root": "auto"`, full default theme block), `custom.css` stub with a commented example of overriding `--accent`, create the output dir, and **idempotently** append the output dir (path **relative to the git root**, e.g. `docs/_site/`) to the git root's `.gitignore`. Outside a git repo: skip with a notice. Refuse to overwrite existing files without `--force`. (`--with-skill` is implemented in Prompt 08 — leave a clearly marked TODO that fails gracefully until then.)
4. **`server.py`:** `ThreadingHTTPServer` bound to `--host` (default `127.0.0.1`) / `--port` (default 8000; if busy, try the next 20 ports and print the chosen URL). Serve **only** files under the output dir (resolve and reject path traversal, symlink escapes, and encoded `..`). `Cache-Control: no-store`. A `/__md2site/events` **SSE** endpoint pushes `reload` messages. For HTML responses, **inject** a small `<script>` (EventSource → `location.reload()`, auto-reconnect) **at serve time only** — built files on disk must stay clean. Graceful shutdown on Ctrl-C.
5. **`watcher.py`:** `watchdog` Observer on `docs_dir` (and `md2site.config.json`); ignore the output dir, dot-dirs, editor temp files (`*~`, `.#*`, `*.swp`, `4913`); **debounce ≈ 150 ms** and coalesce bursts.
   - On change: re-run the pipeline. **Incremental fast path:** keep the previous `Site`; if only one page's body changed and its title/order/hidden/draft/aliases/headings/outgoing-link targets are unchanged, re-render just that page and regenerate `search-index.js`; otherwise do a full (still fast) rebuild. Config changes, added/removed/renamed files, and template/CSS changes → full rebuild.
   - After each rebuild: reprint diagnostics (compact), then signal the SSE clients. Never crash on a mid-edit syntax problem — report and keep serving the last good output.
   - `--open` opens the browser to the first page (use `webbrowser`).
6. **Performance:** generate 100 pages (~2 KB each, with code blocks, links, a table) in `tests/` and profile with `cProfile`. Target **< 1.5 s cold build** on a typical laptop (warn at 1.5 s, hard-fail the test at 5 s so CI isn't flaky). Typical wins: single engine, lexer cache, no per-page template compilation, avoiding repeated `Path.resolve()`/`stat` calls (cache an `exists` set from the scan), skipping unchanged writes.
7. **Cleanliness:** `_site/` mirrors hierarchy exactly; run emit's stale-file cleanup; never write outside the output dir.

## Tests
- CLI via `main(argv)` in `tmp_path`: zero-config build; `init` then `build`; `.gitignore` handling (inside/outside git, idempotent, nested docs path); `--out`; `--strict` exit codes; `check --json` JSON schema and exit codes; `--json` leaves stdout parseable (capture stdout/stderr separately).
- Server: serve a built tmp site on port 0; path traversal attempts return 403/404; SSE endpoint responds with `text/event-stream`; HTML responses contain the injected snippet while the on-disk files do not.
- Watcher: unit-test the debouncer and ignore rules with synthetic events (no real FS timing dependence); one integration test that edits a file and asserts the output changes (generous timeout, skipped on CI if flaky).
- Determinism: two builds → identical tree hash; second build writes 0 files.

## Acceptance criteria
- [ ] In a fresh folder of Markdown: `md2site init && md2site build` yields a complete themed site in < 5 s, and `md2site build` alone also works.
- [ ] `md2site watch` + editing a `.md` file refreshes the open browser tab within ~1 s.
- [ ] `md2site check --json | python -m json.tool` succeeds and lists seeded broken links with file, line, code, suggestion.
- [ ] 100-page build under the perf target (report the measured number).
- [ ] `ruff` + tests green.

## Out of scope
Skill/hook (08), README (10), CI changes (11).

## Commit / handoff
`feat(cli): build/check/init`, `feat(watch): server, sse reload, incremental rebuild`, `perf: …` → push → report (include the measured cold-build time and one example of `check --json` output).
