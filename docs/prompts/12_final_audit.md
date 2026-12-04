# Prompt 12 — Final audit (before you announce)

**Goal:** prove the build matches the PRD, break it on purpose, fix what matters, and give a clear **GO / NO-GO**.
**Depends on:** 11. **Read first:** `AGENTS.md`, `PRD_v1.2.md` (all), `docs/decisions.md`, `docs/TODO.md`.
**Time box:** ~90 min. You are a skeptical reviewer, not the author — assume claims are false until you see evidence.

## Tasks
1. **Traceability matrix → `docs/AUDIT.md`.** One row per requirement in PRD §5–§10 and per success criterion in §12: requirement · status (`done` / `partial` / `missing` / `deviated`) · **evidence** (test name, command + trimmed output, or file:line). No row may say "done" without evidence you executed in this session.
2. **Verify the six success criteria literally** (PRD §12) with commands, in a **fresh clone** and a **fresh venv** installed from the built **wheel** (not editable): zero-config build time; crawler on fixtures; `check --json` on `site_broken`; `watch` edit→reload (script it with a tiny HTTP client + SSE read); forbidden-pattern scan; list what still needs a human browser pass.
3. **Adversarial pass — try to break it** and record each result (pass / bug found / fixed):
   - empty docs dir; docs dir with only non-Markdown files; one 5 MB Markdown file; 1,000 tiny files (check time and memory);
   - filenames with spaces, `#`, `?`, `%`, unicode, emoji, very long names, leading dots; two files differing only by case;
   - symlink loops and symlinked docs dir; unreadable file (permissions); binary file named `.md`; CRLF/BOM/mixed line endings; front matter that is malformed, empty, or unclosed;
   - links: `[x]()`, `[x](#)`, `[x](<>)`, `javascript:` and `data:` URLs (must **not** be rewritten into something executable and should be left inert), `file:///` URLs, links with query strings, `..` escaping `repo_root`;
   - wikilinks: empty `[[]]`, `[[|label]]`, nested brackets, inside tables/lists/headings;
   - raw HTML: `<script>` in Markdown with `allow_html` true and false (confirm the documented behaviour and that nothing from front matter or filenames is injected unescaped into templates);
   - `output_dir` set to the docs dir, the repo root, `/`, or a parent directory (**must refuse**, never delete user files);
   - running two builds concurrently; interrupting a build midway (no half-written files left behind in a way that breaks `file://`);
   - port already in use for `watch`; path traversal attempts against the dev server.
4. **Fix** every P0 (data loss, wrong/unsafe link output, crash on valid input) and P1 (principle violation, misleading diagnostics) found, each with a regression test and a focused commit. Log P2s in `docs/TODO.md` and the audit.
5. **Repo hygiene check:** no `_site/`, `.venv/`, or build output committed; `.gitignore` sane; LICENSE and `THIRD_PARTY_LICENSES.md` present; no secrets or absolute personal paths in tracked files (`git grep -nE '/Users/|/home/|C:\\\\Users'`); version/CHANGELOG/tag consistent; README claims match `--help`.
6. **Decision review:** read `docs/decisions.md`; flag any decision that contradicts the Principles.

## Deliverable
`docs/AUDIT.md` (matrix + adversarial log + remaining risks) and a final message with:
- **GO / NO-GO** for announcing v0.1.0, with the top 3 risks if GO and the blockers if NO-GO;
- exact commands the owner should run for a 5-minute smoke test;
- a ranked list of the next 5 improvements for v0.2 (from `docs/TODO.md` and the audit).

## Out of scope
New features. Refactors that aren't needed for a fix.

## Commit / handoff
`docs: final audit` (+ any `fix:` commits) → push → final report.
