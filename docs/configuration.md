---
title: Configuration
order: 3
---

# Configuration

`md2site` looks for `md2site.config.json` in the target directory (without walking upward). If none exists, it runs with built-in defaults via [`load_config`](../src/md2site/config.py). Paths in the config file are resolved relative to the config file's directory.

## Full Default Schema

```json
{
  "site_title": "Project Documentation",
  "docs_dir": ".",
  "output_dir": "_site",
  "repo_root": "auto",
  "exclude": [],
  "source_link_mode": "relative",
  "remote_repo_url": "",
  "remote_branch": "main",
  "editor_scheme": "vscode",
  "autolink_code_paths": false,
  "wikilinks": true,
  "allow_html": true,
  "mermaid": true,
  "nav": null,
  "search": { "enabled": true, "body_chars": 6000 },
  "theme": {
    "default_mode": "system",
    "accent_color": "#7c3aed",
    "accent_color_dark": "#a78bfa",
    "code_theme_light": "default",
    "code_theme_dark": "github-dark",
    "light": { "bg_primary": "#ffffff", "bg_sidebar": "#f8fafc", "text_primary": "#0f172a" },
    "dark":  { "bg_primary": "#0b0f19", "bg_sidebar": "#111827", "text_primary": "#f1f5f9" },
    "font_sans": "system-ui, -apple-system, sans-serif",
    "font_mono": "'JetBrains Mono', 'Fira Code', monospace"
  }
}
```

## Key Reference

- `repo_root`: `"auto"` walks upward from the config directory to the nearest ancestor containing `.git` (falling back to the config directory).
- `exclude`: Glob patterns matched against POSIX paths relative to `docs_dir` (e.g. `["prompts/**", "*.tmp.md"]`). Dot-directories, `.git`, `node_modules`, `.venv`, `__pycache__`, and `output_dir` are always excluded.
- `source_link_mode`: One of `relative`, `editor`, `remote`, or `auto`. See [Link Resolution](./link-resolution.md#source-file-link-modes).
- `autolink_code_paths`: When `true`, inline code spans like `` `src/server.py:42` `` automatically link if the file exists under `repo_root`.
- `nav`: Optional sidebar ordering override (`null` by default for automatic directory order). Entries can be page paths (`"index.md"`), trailing-slash folder names (`"guide/"`) for automatic subfolder expansion, or section objects (`{"label": "Reference", "page": "cli.md", "children": [...]}`). Pages omitted from explicit `nav` are still built and searchable. Missing nav targets emit an `MD2S001` warning.

Unknown keys emit a warning; invalid types or enum values exit with code `2`.
