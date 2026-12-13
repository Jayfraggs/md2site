---
title: Overview
order: 0
---

# md2site

<div class="hero-banner">
  <div class="hero-pill">v0.4.0 · Offline-first · Zero Node.js</div>
  <p class="hero-lead">
    Compile any folder of Markdown into a fast, <code>file://</code>-ready HTML documentation site — while validating every link, anchor, wikilink, and asset reference at build time.
  </p>
  <div class="hero-actions">
    <a class="btn-primary" href="./quickstart.html">Get Started →</a>
    <a class="btn-secondary" href="./cli.html">CLI Reference</a>
    <a class="btn-secondary" href="https://github.com/Jayfraggs/md2site">GitHub</a>
  </div>
  <code class="hero-cmd">$ uvx --from md2site-cli md2site build docs</code>
</div>

## Why md2site

<div class="feature-grid">
  <div class="feature-card">
    <h3>Works straight from disk</h3>
    <p>Zero <code>fetch()</code> calls, zero ES modules, zero <code>&lt;base&gt;</code> tags, and zero runtime network requests. Open <code>_site/index.html</code> via <code>file://</code> or deploy anywhere.</p>
  </div>
  <div class="feature-card">
    <h3>Dead-link protection</h3>
    <p>Checks relative <code>.md</code> links, clean URLs, <code>[[Wikilinks]]</code>, <code>#anchors</code>, case mismatches (<code>MD2S006</code>), and repo source files — plus opt-in <code>check --external</code>.</p>
  </div>
  <div class="feature-card">
    <h3>Rich authoring parity</h3>
    <p>Supports GitHub alerts, MkDocs <code>!!!</code> admonitions, VitePress <code>:::</code> containers, tabs, KaTeX math, Mermaid, <code>&#123;&#123;#include&#125;&#125;</code>, MDX-lite, and Obsidian vaults.</p>
  </div>
  <div class="feature-card">
    <h3>Instant offline search</h3>
    <p>Press <code>Ctrl/Cmd+K</code> or <code>/</code> for fuzzy typo tolerance, stemming, CJK bigrams, and query operators — auto-sharded above 400 KB.</p>
  </div>
  <div class="feature-card">
    <h3>Built for AI agents</h3>
    <p><code>check --json --suggest-patch</code> returns structured diffs, <code>md2site fix --write</code> repairs links atomically, and every build emits <code>llms.txt</code>.</p>
  </div>
  <div class="feature-card">
    <h3>Hardened &amp; extensible</h3>
    <p>Opt-in allowlist HTML sanitization (<code>html_policy: "sanitize"</code>), SHA-256 <code>csp: true</code>, custom CSS/HTML slots, and <code>StrictUndefined</code> template overrides.</p>
  </div>
</div>

## How It Works

<div class="overview-frame">

![Hand-drawn overview of md2site pipeline from docs/ Markdown to live HTML](./assets/md2site-overview.jpg)

</div>

<div class="pipeline-steps">
  <div class="pipeline-step">
    <strong>1. docs/ — Raw Markdown</strong>
    <span>Keep ordinary <code>.md</code> files, images, and diagrams in Git with any folder depth. Zero framework lock-in.</span>
  </div>
  <div class="pipeline-step">
    <strong>2. md2site build — Transform</strong>
    <span>Two-pass deterministic pipeline (scan → parse → index → resolve → render → emit) with warm incremental caching.</span>
  </div>
  <div class="pipeline-step">
    <strong>3. _site/ — Live HTML</strong>
    <span>Themed reading UI with light/dark toggle, Pygments highlighting, Mermaid, KaTeX, and offline search.</span>
  </div>
</div>

## Quickstart in 30 Seconds

```bash
pipx install md2site-cli
md2site init docs
md2site build docs
md2site watch docs --open
```

> [!TIP]
> Migrating an existing MkDocs, mdBook, Docsify, or Docusaurus tree? Run `md2site doctor docs` to get tailored config recommendations and generate a baseline with `md2site check docs --update-baseline`.

## Explore the Documentation

<div class="doc-directory-grid">
  <div class="doc-group">
    <h3>Getting Started</h3>
    <ul>
      <li><a href="./quickstart.md">Quickstart</a> — init, build, check, and watch</li>
      <li><a href="./adopting.md">Adopting md2site</a> — <code>doctor</code>, baselines, and suppressions</li>
      <li><a href="./cli.md">CLI Reference</a> — every subcommand and flag</li>
      <li><a href="./configuration.md">Configuration</a> — full JSON schema reference</li>
    </ul>
  </div>
  <div class="doc-group">
    <h3>Authoring &amp; Links</h3>
    <ul>
      <li><a href="./frontmatter.md">Front Matter</a> — YAML subset, TOML, and <code>[yaml]</code></li>
      <li><a href="./markdown-extensions.md">Markdown Extensions</a> — admonitions, tabs, math, attrs</li>
      <li><a href="./link-resolution.md">Link Resolution</a> — clean URLs, wikilinks, aliases</li>
      <li><a href="./obsidian.md">Obsidian Vaults</a> — transclusions, block IDs, tags</li>
    </ul>
  </div>
  <div class="doc-group">
    <h3>Customization &amp; Security</h3>
    <ul>
      <li><a href="./theming.md">Theming &amp; Reader UI</a> — CSS tokens and dark mode</li>
      <li><a href="./search-and-mermaid.md">Search &amp; Mermaid</a> — query language and diagrams</li>
      <li><a href="./publishing.md">Publishing</a> — GitHub Pages, SEO, redirects</li>
      <li><a href="./security.md">Security &amp; Sanitization</a> — <code>html_policy</code> and CSP</li>
    </ul>
  </div>
  <div class="doc-group">
    <h3>Agents &amp; Internals</h3>
    <ul>
      <li><a href="./agents.md">AI Agent Integration</a> — <code>SKILL.md</code>, hooks, <code>llms.txt</code></li>
      <li><a href="./architecture.md">Architecture</a> — pipeline and <a href="../src/md2site/build.py"><code>build.py</code></a></li>
      <li><a href="./diagnostics.md">Diagnostics Reference</a> — <code>MD2S001</code>–<code>MD2S022</code></li>
      <li><a href="./AUDIT-0.4.md">v0.4.0 Final Audit</a> — benchmarks and verification</li>
    </ul>
  </div>
</div>
