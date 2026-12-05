# Prompt 17 — v0.2: Clean `relative` repo-file links when `--out` is outside `repo_root`

**Goal:** handle repo-file links cleanly and predictably in `source_link_mode: "relative"` (and `"auto"`) when `--out` / `output_dir` lives outside `repo_root` — including staging directories like `/tmp/site` and cross-drive Windows paths (`D:\repo` → `C:\temp\_site`).
**Depends on:** 13. **Read first:** `AGENTS.md`, `docs/PRD.md` §4 & §6.3, `src/md2site/links.py`, `src/md2site/diagnostics.py`, `tests/test_cross_platform.py`, `docs/link-resolution.md`.
**Time box:** ~1 h.

## Modules you own
`src/md2site/links.py`, `src/md2site/diagnostics.py`, `docs/link-resolution.md`, `docs/cli.md`, `tests/test_links_and_diagnostics.py`, `tests/test_cross_platform.py`.

## Context
In v0.1.0, `source_link_mode: "relative"` computes `os.path.relpath(target_abs, start=html_dir)`. That works cleanly when `_site/` stays inside `repo_root` (e.g., `docs/_site/`), because `../../../src/app.py` stays portable within the checkout. When a user runs `md2site build docs --out /tmp/preview` (outside `repo_root`), two subtle edge cases arise:
1. On POSIX / same-drive Windows, `os.path.relpath` emits a machine-specific deep climb like `../../../../../home/user/repo/src/app.py` that encodes the absolute host directory structure into the generated HTML (which also breaks determinism across machines and surprises users expecting portable `_site/`).
2. On cross-drive Windows (`D:\repo` vs `C:\temp`), `os.path.relpath` raises `ValueError` and currently silently falls back to `file:///D:/repo/src/app.py` without warning the user.

## Design (follow it)
1. **Explicitly detect external `output_dir` (`_is_within(output_dir.resolve(), repo_root.resolve())`):**
   - When `output_dir` IS inside `repo_root` (the default `docs/_site`): preserve exact existing relative-path behavior unchanged (zero diagnostics, 100% deterministic, works from `file://`).
   - When `output_dir` is **outside** `repo_root` and a page links to a `repo_file` under `source_link_mode in ("relative", "auto")`:
     - **If `remote_repo_url` is configured and mode is `"auto"`:** still set `data-remote` as usual.
     - **Emit a clear diagnostic once per build** (add `MD2S011` in `src/md2site/diagnostics.py`: `output_dir is outside repo_root in relative/auto source_link_mode`, explaining that generated repo-file links depend on host directory layout and suggesting `--mode remote`, `--mode editor`, or keeping `output_dir` inside `repo_root`).
       - Wait: check whether `--strict` tests (such as `tests/test_readme_and_docs.py` which runs `md2site build docs --out tmp_path/docs_site --strict`!) build `docs/` to a temp directory outside `repo_root`!
       - **CRITICAL CHECK:** Inspect `tests/test_readme_and_docs.py` and `docs/architecture.md`! In `test_readme_and_docs.py`, `docs/` links to `../src/md2site/*.py` and builds to `tmp_path / "docs_site"` with `--strict`!
       - Therefore, think carefully and pick the cleanest, non-breaking design (and record it in `docs/decisions.md`):
         - **Option A (copy-free, warning-free for same-mount OR opt-in copy):** When `output_dir` is outside `repo_root` and `source_link_mode == "relative"`, should md2site:
           1. Keep emitting the working relative path on same-mount (`os.path.relpath`) — and on cross-drive Windows fall back cleanly to `remote` URL if `remote_repo_url` is set, else `editor` / `file:///` URI with a structured `MD2S011` warning? **OR**
           2. Offer a config/CLI behavior (e.g., `external_repo_links` or automatically copying linked repo files into `_external/` only if opted in) while ensuring `md2site build docs --out /tmp/out --strict` does not unexpectedly break CI workflows that build `docs/` into `/tmp`?
         - **Recommended contract for this prompt:**
           - On **same mount** when `output_dir` is outside `repo_root`: compute the valid relative URL cleanly (no crash, works from `file://` locally) **AND** avoid leaking `/home/` or `/Users/` when possible — wait: if `output_dir` is `/tmp/out` and repo is `/home/user/repo`, any relative path between them *must* traverse `home/user/repo` unless the file is copied into `_external/` or linked via `remote_repo_url`!
           - So add a clean, explicit strategy:
             - When `output_dir` is outside `repo_root` and `source_link_mode == "relative"`:
               - If `os.path.relpath` succeeds (same drive/mount), emit the relative path cleanly (works from `file://` on that machine) — **and** if a caller wants portable/relocatable builds outside `repo_root` without host path segments, support `source_link_mode: "copy"` OR `--mode remote` / automatic fallback when `os.path.relpath` raises `ValueError` (cross-drive Windows): prefer `format_remote_url(...)` if `remote_repo_url` is configured, else fall back to `file:///` URI and emit a once-per-build `MD2S011` warning (so cross-drive Windows never silently emits unwarned `file:///` links while same-drive temp builds with `--strict` stay green unless cross-drive fallback occurs).
               - Document the exact trade-offs clearly in `docs/link-resolution.md` and `docs/decisions.md`.
2. **Audit Principle 4 & 5 compliance:**
   - Ensure `_format_relative_fs_url` handles Windows drive roots, spaces, unicode, `?query` (from Prompt 13), and `#L42-L50` cleanly in both relative and fallback paths.
   - Ensure no diagnostic is emitted more than once per build for the same external-output condition.

## Tasks
1. Inspect `tests/test_readme_and_docs.py` and `src/md2site/links.py` to confirm how external `--out` builds interact with `--strict` and `test_site_crawl.py`.
2. Add `MD2S011` to `src/md2site/diagnostics.py` (`CODE_DESCRIPTIONS` + constant) for cross-drive / unreachable `relative` repo-file fallback when `output_dir` is outside `repo_root`.
3. Update `_apply_repo_file_href` and `_format_relative_fs_url` in `src/md2site/links.py`:
   - Preserve exact behavior when `output_dir` is inside `repo_root`.
   - When `os.path.relpath` raises `ValueError` (cross-drive): if `config.remote_repo_url` is non-empty, use `format_remote_url(...)`; otherwise emit `target_abs.resolve().as_uri()` (with `#line_spec` / `#fragment`) and emit `MD2S011` once per build.
   - Verify `auto` mode attaches `data-remote` cleanly in external `--out` builds as well.
4. Document external `--out` behavior and `--mode remote` / `--mode editor` guidance in `docs/link-resolution.md` and `docs/cli.md`, and record the decision in `docs/decisions.md`.
5. Add unit and cross-platform regression tests.

## Tests
- `tests/test_cross_platform.py`:
  - Cross-drive `os.path.relpath` raising `ValueError` with `remote_repo_url` set → falls back cleanly to GitHub blob URL with `#L..`, zero crash, zero `file:///` leak.
  - Cross-drive `os.path.relpath` raising `ValueError` with empty `remote_repo_url` → emits `file:///...#L..` and emits `MD2S011` **once per build** (even with multiple repo links).
- `tests/test_links_and_diagnostics.py`:
  - Same-mount `--out` outside `repo_root` (e.g., `tmp_path / "outside_site"`) with `source_link_mode="relative"` resolves to a valid relative path pointing to the real repo file on disk and passes crawler verification.
  - Same-mount `--out` outside `repo_root` with `source_link_mode="auto"` and `remote_repo_url` sets both `href` and `data-remote`.

## Acceptance criteria
- [ ] Cross-drive external `--out` never crashes and cleanly uses `remote_repo_url` when available or emits a single `MD2S011` warning on `file:///` fallback.
- [ ] Same-mount external `--out` builds (including `md2site build docs --out /tmp/... --strict`) produce working links and pass all tests.
- [ ] `docs/link-resolution.md` and `docs/decisions.md` clearly document the behavior.
- [ ] `ruff check .`, `ruff format --check .`, and `pytest -q` pass.

## Out of scope
Copying source code repositories into `_site/`, adding new CLI flags unless strictly needed, changing default `output_dir`.

## Commit / handoff
`fix(links): handle relative repo-file links cleanly when output_dir is outside repo_root` → push → report.
