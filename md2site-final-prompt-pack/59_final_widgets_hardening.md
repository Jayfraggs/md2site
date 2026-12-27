# Prompt 59 — Sandboxed widgets, part 2: attack it, lint it, document it

**Goal:** assume the widget author is hostile and prove the cage holds — on **three engines** — then add the author-facing help (lint hints, a template, recipes) that makes widgets pleasant to write safely.
**Depends on:** 58. **Read first:** `AGENTS.md`, `00_FINAL_CONTEXT.md`, `PRD_final_delta.md` §5 (Widgets), §9, §10.2; `docs/threat-model.md`; `tests/stress/test_browser_smoke.py`.
**Modules you own:** `tests/browser/test_widget_isolation.py` (new), `tests/stress/` (widget cases), `widgets.py` (lint), `static/js/widgets.js`/`widget-sdk.js` (fixes only), `templates_pack/` (`widget-page`), `skill/RECIPES.md`, `docs/widgets.md`, `docs/threat-model.md`, `SECURITY.md` (new or extended).
**Time box:** ~3.5 h.

## Tasks
1. **Canary infrastructure.** A throwaway local HTTP server (127.0.0.1, random port) that **records every request** (any method/path/headers); a local WebSocket/TCP echo listener; the test harness asserts at the end of each attack page that the canaries saw **zero** connections and that the **host page's DOM, storage, cookies and URL are unchanged** (snapshot before/after).
2. **Adversarial isolation suite (≥ 60 attempts, each its own parametrized case, run on Chromium, Firefox, WebKit).** Widget bodies that try, from inside the frame:
   - *Parent/top access:* `parent.document`, `window.top.location`, `parent.postMessage` with forged privileged types, `frameElement`, `window.name` tricks, `document.referrer`/`document.domain` writes, DOM clobbering of `window.parent`.
   - *Storage/identity:* `localStorage`, `sessionStorage`, `indexedDB`, `caches`, `document.cookie`, `navigator.storage`, Service Worker registration, `BroadcastChannel` to other tabs, `SharedWorker`.
   - *Network/exfiltration:* `fetch`, `XMLHttpRequest`, `WebSocket`, `EventSource`, `navigator.sendBeacon`, `new Image().src`, `<link rel=prefetch|preload|stylesheet>`, `<img>`/`<video>`/`<audio>` `src`, CSS `url()`/`@import`/`@font-face`, `<iframe src>`, `<object>/<embed>`, `import("http://…")`, WebRTC `RTCPeerConnection`, DNS prefetch hints, `<meta http-equiv=refresh>`, `window.open`, `location.href`/`assign`/`replace`, form submit (with and without `permissions=forms` — still blocked by `form-action 'none'`), `<base href>`, `<a ping>`, `<a download>`.
   - *Powerful features:* camera/microphone/geolocation/clipboard-read/clipboard-write/fullscreen/payment/USB requests (denied by `allow`), `navigator.share`, `Notification`.
   - *Protocol abuse:* forged envelopes (wrong version, wrong/foreign widget id, unknown type, missing fields, extra fields, `__proto__`/`constructor` keys, 100-deep nesting, 10 MB strings, non-JSON, `NaN`/`Infinity`), a flood (1,000 and 100,000 messages), `setState` and `export` size bombs, filename injection (`../../x`, NUL, 10 KB, Unicode control chars), mime spoofing (`text/html`, `image/svg+xml`), `resize` to `Infinity`/negative/1e9, rapid `resize` loops, `announce` with HTML, a **second widget** on the page forging the first widget's id, a widget replaying a stale `init`.
   - *Resource abuse:* infinite loop, memory allocation loop, huge DOM — assert the **host page stays responsive** (no host long task > 100 ms; the Reload control works) and document that the frame itself can burn CPU (threat model residual risk).
   For each: assert the attack **failed or was ignored**, a violation was counted where applicable, no canary hit, no host mutation, no uncaught host errors, and (for floods) the bridge disabled itself with the visible notice.
3. **Fix what breaks.** Every failure is a P0: fix in `widgets.js`/`widget-sdk.js`/builder with a regression case; list all findings in the report, even fixed ones. Re-verify the threat model's "residual risks" table; update it with what you learned.
4. **State store hardening.** Parse stored JSON into null-prototype objects with depth/size caps; ignore unknown keys; namespacing prevents cross-widget/page reads; corrupted or oversized stored state is discarded with a notice; test private-mode/quota failures.
5. **Lint hints (`MD2S030`, `info`).** At build time scan widget source (bounded tokenizer, not a JS parser) and emit hints for: `localStorage`/`sessionStorage`/`indexedDB`/`document.cookie` ("use `md2site.setState`"), `fetch(`/`XMLHttpRequest`/`WebSocket`/`new Image` and any `http(s)://` URL in `src`/`href`/CSS `url()` ("blocked by the widget CSP; also `MD2S023`"), `<form>` without `permissions=forms`, `window.open`/`location`/`alert`/`confirm`/`prompt` ("not available in the sandbox"), `<script src=`, `<link>`, `<base>`, whole-document tags. Hints never block building and respect baselines/suppressions (Prompts 34 of v0.4).
6. **Template and recipes.** `md2site new widget-page PATH` (if v0.5 `new` exists; otherwise ship the template file and document it) producing a page with a working widget skeleton (slider + output + export + state), accessibility comments, the do/don't list. Add a **"widgets vs artifacts"** decision table and a widget recipe to `skill/RECIPES.md` (when to use a widget, the SDK cheat-sheet, "never ask for network/storage", how to export results). Update `docs/agents.md`.
7. **Docs & security policy.** `docs/widgets.md` gets the full author guide + "what can go wrong" + the protocol reference + experimental notice; `docs/threat-model.md` final; add/extend root `SECURITY.md` (how to report vulnerabilities privately, supported versions, the widget residual-risk summary, what counts as a security bug in md2site).
8. **Stress & budgets.** Stress cases: `widgets_20_page` (HTML size ≤ 3 MB at the 128 KB cap per widget, build within calibrated budget, **headroom ≥ 20 %**), `widget_flood_100k` (host long-task assertion in the browser suite), `widget_srcdoc_build_1000` (≤ 5 ms each). Hypothesis: the bridge validator (executed through `page.evaluate`) never throws and never accepts a message that violates the schema, for ≥ 2,000 generated envelopes per run.
9. **Nightly CI.** Add the isolation suite to the nightly browser matrix (three engines), uploading traces on failure; the PR (Chromium-only) job runs a fast subset (≥ 15 cases).

## Acceptance criteria
- [ ] ≥ 60 isolation cases pass on **Chromium, Firefox and WebKit**; canary servers saw zero requests; host never mutated (evidence: pasted run summaries + artifact names).
- [ ] Every finding fixed with a regression test; threat-model residual-risk table updated and honest.
- [ ] Lint hints work and are suppressible; template + recipes shipped; `SECURITY.md` present.
- [ ] Budgets met with headroom; bridge validator fuzz green.
- [ ] `ruff` + tests + stress quick + browser green; `md2site build docs --strict` clean.

## Out of scope
Making widgets "more powerful" (storage, network, popups), CPU/memory sandboxing beyond what browsers provide, a widget gallery/marketplace.

## Commit / handoff
`test(widgets): adversarial isolation suite`, `fix(widgets): <each finding>`, `feat(widgets): lint hints`, `feat(agent): widget template and recipes`, `docs: security policy` → push → report (full attack list with outcomes per engine, findings and fixes, residual-risk verdicts).
