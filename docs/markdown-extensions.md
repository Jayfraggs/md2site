---
title: Markdown Extensions
order: 5
---

# Markdown Extensions

`md2site` builds on CommonMark with tables, task lists, footnotes, GitHub strikethrough (`<del>`), and built-in authoring extensions implemented with linear-time rules in [`ext_inline.py`](../src/md2site/ext_inline.py) and [`markdown.py`](../src/md2site/markdown.py).

## Bare-URL & Email Autolinks (`linkify`)

Enabled by default (`"linkify": true`). Plain `http://`, `https://`, `www.`, and email addresses outside code spans, fences, existing links, images, and raw HTML are converted to links:

```markdown
Visit https://example.com/docs?v=1 or www.example.org/guide or reach team@example.com.
```

- `www.` links emit `https://` URLs.
- Trailing punctuation (`?!.,:*_~'"`) and unbalanced trailing `)` are excluded automatically.
- Candidates longer than 2,000 characters stay literal text to keep parsing strictly bounded.

## Highlight, Subscript, & Superscript (`inline_extras`)

Enabled by default (`"inline_extras": true`):

```markdown
==highlighted== · H~2~O · x^2^ · ~~removed~~
```

- `==mark==` renders `<mark>mark</mark>` (whitespace immediately inside `== ==` stays literal).
- `~sub~` renders `<sub>sub</sub>` and `^sup^` renders `<sup>sup</sup>` without unescaped interior whitespace (`2 ~ 3 ~ x` stays literal).
- Escape any delimiter with a backslash (`\==`, `\~`, `\^`); `~~strike~~` renders `<del>strike</del>`.

## Emoji Shortcodes (`emoji`)

Enabled by default (`"emoji": true`). Built-in shortcodes (defined in [`emoji_data.py`](../src/md2site/emoji_data.py)) such as `:tada:`, `:rocket:`, `:warning:`, `:bulb:`, `:white_check_mark:`, `:fire:`, and `:+1:` render as Unicode emoji. Unknown shortcodes like `:not_an_emoji:` and inline/fenced code remain untouched.

## Definition Lists

Standard multi-definition lists render semantic `<dl>`, `<dt>`, and `<dd>` elements:

```markdown
Term
:   First definition.
:   Second definition with ==highlight==.
```

## Custom Heading IDs (`{#custom-id}`)

Append `{#custom-id}` at the end of any ATX or setext heading to override its anchor ID:

```markdown
## Installation Steps {#install}
```

- Allowed ID characters: Unicode letters/digits plus `_`, `-`, `:`, `.`.
- Explicit IDs are reserved before automatic slugs are generated so later headings with identical text (`## Installation Steps`) receive non-colliding slugs (`#installation-steps-1`).
- Repeating the same explicit `{#id}` on a single page emits warning `MD2S013` (first heading keeps the ID; later duplicates get automatic slugs).
- Escape with `\{#id}` to keep the marker literal.

## Inline Table of Contents (`[TOC]`)

Enabled by default (`"toc_marker": true`, `"toc_depth": [2, 3]`):

```markdown
[TOC]
```

A standalone paragraph containing `[TOC]` (case-insensitive) renders `<nav class="toc-inline" aria-label="Table of contents">` populated from headings whose level is in `toc_depth`, honoring explicit `{#id}` anchors. If `wikilinks` is enabled and no page named `toc` exists, standalone `[[toc]]` also expands into an inline TOC without emitting `MD2S004`.

## Code-Fence Metadata & Line Highlighting

Fenced code blocks support optional metadata on the info string:

````markdown
```python title="app.py" {1,3-4} showLineNumbers
def greet(name: str) -> str:
    msg = f"Hello, {name}"
    return msg
```
````

Supported attributes (unknown `key=value` tokens are ignored):

- **Language & attached highlight ranges:** `python` or `python{1,3}` sets `data-lang="python"`.
- **Title:** `title="app.py"` or `title='app.py'` adds `<div class="code-title">app.py</div>`.
- **Line highlights:** `{2,4-6}` or `hl_lines="2 4-6"` wraps matching lines in `<span class="hll">`. Out-of-bounds ranges are clamped to the block's actual line count.
- **Line numbers:** `showLineNumbers` enables line numbers (`data-line-numbers="true"`); `linenums="10"` sets the starting number (`data-line-start="10"`). Line numbers are rendered non-selectable and excluded when copying code.
- **Budget fallback:** Fences exceeding `max_highlight_bytes` fall back to plain `<pre><code>` while still honoring `title`, `hl_lines`, and line numbers.
