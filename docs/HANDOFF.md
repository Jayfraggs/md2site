# Handoff Note

`md2site` compiles a folder of Markdown into a static, offline-capable, `file://`-safe HTML documentation site with zero runtime network requests and five bounded runtime dependencies. It is **feature-complete and in maintenance mode**.

## Five Commands That Matter

```bash
.venv/bin/ruff check src tests && .venv/bin/ruff format --check src tests
.venv/bin/pytest -q
.venv/bin/pytest -m stress tests/stress/test_redos.py tests/stress/test_widgets_stress.py -q
.venv/bin/md2site build docs --out /tmp/md2site-docs-check --strict
.venv/bin/python -m build
```

## Where the Risks Are

1. **Sandboxed widgets (experimental):** `srcdoc` CSP inheritance under `csp: true` is disabled by default (`MD2S030`). Never add `allow-same-origin`, `allow-popups`, `allow-top-navigation`, `allow-modals`, or `allow-downloads` to widget iframes.
2. **Vendored JS updates:** Mermaid (`12.3.0`) and KaTeX changes can shift SVG/DOM markup. Follow the ≥ 14-day wait rule and update SHA-256 hashes in `THIRD_PARTY_LICENSES.md`.
3. **Runtime dependency majors:** Keep the five runtime dependencies bounded (`pyproject.toml`) and verify `tests/test_stability_and_contracts.py` on upgrades.

## Playbook for Likely Future Events

- **Browser / Python / dependency break:** reproduce in a fresh venv, apply the minimal compatibility fix, run the five commands above, and update `docs/STATE.md` if limitations change.
- **Security report:** triage privately via `SECURITY.md`, read `docs/threat-model.md`, patch without weakening sandbox/CSP/escaping invariants, add a regression test, and cut a patch release.
- **Feature request:** point to [roadmap.md](roadmap.md) and [non-goals.md](non-goals.md). Decline new syntax, config keys, plugin systems, backend features, or runtime network dependencies by default.

## Key References

- [STATE.md](STATE.md) · [maintaining.md](maintaining.md) · [stability.md](stability.md) · [resuming-with-an-agent.md](resuming-with-an-agent.md) · [threat-model.md](threat-model.md) · [AUDIT-final.md](AUDIT-final.md)
