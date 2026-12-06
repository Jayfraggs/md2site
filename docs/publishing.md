# Publishing

`md2site` builds plain static HTML, CSS, JavaScript, and asset files into `docs/_site` (or your configured `output_dir`) with zero server-side dependencies.

## Hosting-ready output files

When you configure `site_url` in `md2site.config.json`:

```json
{
  "site_url": "https://username.github.io/my-repo/"
}
```

`md2site build` automatically emits:

- **`sitemap.xml`** — Valid XML sitemap of all non-draft, indexable (`noindex` omitted) pages, carrying optional `<lastmod>` from each page's `updated` or `date` front matter.
- **`robots.txt`** — Points search crawlers at `<site_url>sitemap.xml` (unless you provide your own `docs/robots.txt`, which is copied verbatim instead).
- **`404.html`** — Full documentation chrome with `<meta name="robots" content="noindex">` and asset/navigation URLs rooted at `site_url` so broken links at any depth load styles and search cleanly. *(Deliberate exception to the no-absolute-URLs `file://` rule: when `site_url` is unset, `404.html` falls back to a minimal self-contained offline page using `./index.html` and inline CSS.)*
- **`.nojekyll`** — Emitted by default (`"nojekyll": true`) so GitHub Pages skips Jekyll processing and serves `.well-known/` and `assets/` untouched.

## Passthrough root files

Any of the following files placed directly inside `docs/` (plus `.well-known/**`) are copied verbatim into the output directory:

`CNAME`, `robots.txt`, `favicon.ico`, `_headers`, `_redirects`, `humans.txt`, `ads.txt`, `.well-known/**`

Removing them from `docs/` also cleans them up from `_site/` on the next incremental build.

## GitHub Pages workflow

Use `--mode remote` (or `auto`) when deploying so links pointing to source files outside `docs/` resolve to your remote repository URL instead of relative filesystem paths:

```yaml
name: Deploy docs

on:
  push:
    branches: [main]
  workflow_dispatch:

permissions:
  contents: read
  pages: write
  id-token: write

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install md2site-cli
      - run: md2site build docs --strict --mode remote
      - uses: actions/upload-pages-artifact@v3
        with:
          path: docs/_site

  deploy:
    needs: build
    runs-on: ubuntu-latest
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    steps:
      - id: deployment
        uses: actions/deploy-pages@v4
```

If deploying to a custom domain, place a `CNAME` file at `docs/CNAME` and set `"site_url"` to `https://your-domain.example/` in `md2site.config.json`.
