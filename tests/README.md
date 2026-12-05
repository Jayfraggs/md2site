# md2site Test Suite

## Fixture Trees

- `tests/fixtures/site_full/`: canonical valid repository tree exercising every link syntax row in PRD §6.3 (relative/root-relative `.md` links, `#fragment` anchors, directory `index.md` and `README.md`, wikilinks, doc assets, repo source links with `#L42` / `#L42-L50` / `:42`, external images, alerts, task lists, footnotes, tables, Pygments/Mermaid fences, hidden/draft pages, spaces/unicode filenames, UTF-8 BOM, CRLF). Must produce **0 diagnostics** on `md2site check`.
- `tests/fixtures/site_broken/`: minimal tree seeded with one instance of every diagnostic code `MD2S001`–`MD2S010` at known line numbers.

## Golden Tests (`tests/golden/`)

`tests/test_golden_and_determinism.py` compares the rendered article-body HTML of 6 representative `site_full` pages against snapshots under `tests/golden/`.

To update golden snapshots after an intentional markup change:

```bash
pytest --update-golden tests/test_golden_and_determinism.py
```

Inspect `git diff tests/golden/` before committing.

## Adding a Diagnostic Test Case

1. Add or update a broken reference in `tests/fixtures/site_broken/docs/`.
2. Assert the exact `code`, `file`, `line`, and `suggestion` in `tests/test_site_crawl.py::test_site_broken_check_emits_all_seeded_diagnostics`.
3. If testing a subtle resolver edge case in isolation, add a parametrized case in `tests/test_links_and_diagnostics.py`.

## Running Tests & Coverage

```bash
pytest -q --cov=md2site --cov-report=term-missing
```
