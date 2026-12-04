# Architecture & Project Decisions

Format: `YYYY-MM-DD · decision · why`

- 2026-12-04 · Keep existing Apache-2.0 `LICENSE` instead of replacing with MIT (`pyproject.toml` sets `license = { file = "LICENSE" }` and Apache Software License classifier) · Repo initial commit `7f3f2fb` already included Apache License 2.0; Prompt 01 requires keeping existing `LICENSE` and recording conflicts here.
- 2026-12-04 · Switch `LICENSE` and `pyproject.toml` classifier to MIT (© 2026 Jayfraggs) · Explicit user instruction supersedes initial Apache-2.0 file.
- 2026-12-04 · Store unknown config key warnings on `Config.warnings` · Keeps `load_config(path_or_dir) -> Config` simple while returning warnings without module-level state or printing.
- 2026-12-04 · Emit `MD2S009` warning when invalid UTF-8 bytes are replaced during scan · Keeps diagnostics within PRD §6.4 code set while surfacing encoding issues alongside malformed front matter.
- 2026-12-04 · Place non-hidden root `index.md`/`README.md` first in `build_nav()` · Ensures sidebar navigation and `flatten()` prev/next ordering start from the site home page.
