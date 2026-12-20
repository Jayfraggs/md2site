# Release Candidate Soak Checklist

Use this checklist during the **one-week soak** on the release candidate (`1.0.0rc1` or `0.6.0rc1`, pending Jay's version choice).

## Install the RC in a Clean Environment

```bash
pipx install --pip-args="--pre" md2site-cli==<RC_VERSION>
# or
uvx --from "md2site-cli==<RC_VERSION>" md2site --version
```

## Real-World Soak (3 Documentation Sets)

1. **Personal docs set** — run `md2site build <dir> --strict`, open `_site/index.html` directly from `file://`.
2. **Code-heavy docs set** — verify `[!code ...]` markers, numbered `(1)` notes, popover toggle, and copy-to-clipboard (confirms removed lines & markers are excluded).
3. **Large docs set** — run `md2site doctor <dir>` and `md2site check <dir> --external` (if desired); confirm speed and output cleanliness.

## Manual `file://` Walkthrough (Chromium + Firefox)

- [ ] **Annotated code:** all 6 marker kinds render cleanly in light and dark mode; numbered notes expand/collapse; copy excludes `remove` lines and markers.
- [ ] **Interactive Mermaid:** clicking a `click` link navigates properly; node notes panel opens on click/Enter; theme toggle preserves interactivity.
- [ ] **Design-system page:** swatches show hex text + contrast table in both themes; `assets/design-tokens.json` and `.css` download links work; print preview is legible.
- [ ] **Sandboxed widget:** slider updates output; `export` enables Copy & Download; Reset clears state; reload restores persisted state (`state=true`).
- [ ] **Zero-cost / offline:** DevTools Network tab shows zero external requests on `file://`.

## Reporting an Issue Found During Soak

```markdown
- Version: <RC_VERSION>
- OS / Browser:
- Command / page snippet:
- Expected vs actual:
- Console / diagnostic output:
```

When soak is complete with no blockers, approve the final tag (`1.0.0` or `0.6.0`).
