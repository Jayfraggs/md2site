# Non-Goals

These items are intentionally **not planned** for `md2site`:

- **Slide-deck mode** — outside static docs site scope; use dedicated presentation tools.
- **Annotation / feedback overlay** — requires backend state and conflicts with offline `file://` design.
- **Quiz and reply-assembler blocks** — interactive assessment workflows belong outside a docs compiler.
- **Arbitrary plugin system** — increases API surface and weakens deterministic/offline guarantees.
- **Full MDX / JSX evaluation** — bounded `<Tabs>` MDX-lite is supported, but executing arbitrary JS/JSX at build time is rejected.
- **Versioned docs / i18n routing** — multi-version/multi-locale routing adds substantial complexity; run separate builds instead.
- **Code execution ("run this snippet")** — conflicts with security and zero-network principles.
- **Widget network access or widget-to-widget state sharing** — violates the opaque-origin sandbox threat model.
- **Visual theme editor** — edit `theme.*` in `md2site.config.json` or `custom.css`, verified by `design-system` contrast linting.
- **Runtime network fetches or CDNs** — zero runtime network is a hard principle (`file://`-safe, vendored JS, system fonts).
