# The four features in plain language, and what `main` does today

## What they are
**Per-line code annotations** — notes attached to *individual lines* of a code block. Two flavours, both Markdown-native:
1. **Notation markers** in comments: `// [!code ++]` (added line, green), `// [!code --]` (removed, red), `// [!code warning]`, `// [!code error]`, `// [!code focus]` (dim everything else), `// [!code highlight]`. The comment is removed from the rendered code and the line gets a visual treatment. This is what PR-review and "what changed" pages use.
2. **Numbered callouts**: a marker like `// (1)` at the end of a line, then an ordered list under the block explains each number. Click ① and a small note opens next to that line. Without JavaScript the numbered list under the block is simply readable text.

**Mermaid click-through** — in a flowchart you can make a box *do something when clicked*: jump to another docs page (`click A "steps.md#build"`), or show an explanation panel for that box. Mermaid's own click feature is switched off in md2site on purpose (`securityLevel: "strict"`; enabling its callbacks means loosening security). So md2site must implement it itself, safely: parse the `click` lines at build time, resolve/validate the links like any other link, remove the lines from the diagram source, and attach the behaviour after rendering. Details-on-click uses a definition list under the diagram.

**Generated design-system page** — a living style guide built from the site's *actual* theme: colour swatches (light + dark side by side), contrast ratios with pass/fail, the type scale, spacing/radius tokens, and every component rendered in both themes. Plus an export of the tokens (W3C "Design Tokens" JSON and CSS). A bonus: it can warn when a custom theme fails accessibility contrast, and suggest a fixed colour.

**Sandboxed widget API** — a way to put a **small interactive mini-app inside a page** (a slider that tunes a number, a calculator, a toggle board) safely. The widget's code lives in a fenced block, runs inside a locked-down iframe that can't touch the page, can't read your cookies/storage, and can't make network requests. It can only talk to the page through a tiny, validated message protocol: say "I'm ready", "resize me", "remember this state", "stage this result for export" and "announce this to screen readers". The *page* owns the buttons (Copy result / Download / Reset), so the user's click — not the widget — triggers clipboard and download. That's the secure version of the "interactive thing with a Copy-as-Markdown button" pattern from the HTML-effectiveness writeup. (Different from v0.5 HTML artifacts: an artifact is a whole page; a widget is a small piece inside a Markdown page.)

## Prerequisite state (checked on `main`)
`main` is **0.4.0** (tags v0.1.0–v0.4.0). The v0.5 prompts (components, provenance, artifacts, templates) have **not** landed there yet. This pack therefore lists the v0.5 pieces it needs:

| Prompt | Needs from v0.5 |
|---|---|
| 55 code annotations | 45: conditional `components.js` + `window.md2site.copyText`, catalog |
| 56 Mermaid click | 45: conditional JS; v0.4 link resolver/diagnostics (exists) |
| 57 design system | 45 (catalog, tokens, contrast harness extensions), 47–52 components for specimens (specimens for missing components are simply skipped) |
| 58–59 widgets | 45 (conditional JS, `copyText`), v0.4 `html_policy`/CSP/browser suite |
| 60–61 | everything above |
**Run the v0.5 pack first** (at least prompt 45, ideally all). If you skip parts of v0.5, each prompt says what degrades.

## Baseline against `main` (0.4.0) — what each target does today
| Target | Today (verified) |
|---|---|
| `// [!code ++]` and friends | printed as literal comment text inside the code (probe: `[!code` leaked) |
| `// (1)` annotations | printed as literal comment text; the numbered list is an ordinary list |
| Mermaid `click` | inert: `mermaid-init.js` uses `securityLevel: "strict"`; the `click` lines stay in the source, nothing is resolved, validated, or linked |
| Design system | no tokens command, no style-guide page, no contrast linting of custom themes |
| Widgets | a ```` ```widget ```` fence is an ordinary code block; raw `<iframe srcdoc>` passes through under `html_policy: allow` with no sandbox contract, no CSP, no bridge |

## Fixture baseline on 0.4.0 (`python fixtures/run_manifest.py fixtures/<name>`)
`code_annotations` 2/7 · `mermaid_click` 1/6 · `design_system` 1/10 · `widgets` 4/12. The passes are negative checks the old behaviour satisfies (e.g. "security level stays strict", "disabled widget renders as code").
