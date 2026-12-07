# Prompt 39 — External link checking (`check --external`)

**Goal:** verify `http(s)` links without compromising the offline-first promise: opt-in, cached, polite, safe, and fully testable without the internet.
**Depends on:** 34 (`info` level, suppressions/baselines), 33 (`link_ignore` precedence). **Read first:** `AGENTS.md`, `00_V04_CONTEXT.md`, `PRD_v0.4_delta.md` §3 (`external_check`), §4 (`MD2S018`), §7; `patches.py` (suggest-patch).
**Modules you own:** new `extcheck.py`, `cli.py`, `diagnostics_catalog.py`, `patches.py` (301 fixes), `skill/SKILL.md`.
**Time box:** ~3 h.

## Tasks
1. **Scope:** `md2site check --external [--refresh] [--allow-private] [--only-changed REF]` (the last is COULD). Without `--external`, behaviour and exit codes are unchanged and **no network is ever touched**. Collect every distinct external `http(s)` URL (fragment stripped) from the link table with all `(file, line)` occurrences; skip `link_map` results marked internal, `external_check.ignore` patterns (globs/regex, documented), `localhost`/loopback/private/link-local/CGNAT ranges and `.local`/`.internal` hosts **unless** `--allow-private` (SSRF safety; tests use it with `127.0.0.1`).
2. **Transport (stdlib only):** `urllib.request`/`http.client` through a `ThreadPoolExecutor` (default concurrency 8, **max 2 in flight per host**, 100 ms politeness gap per host), timeout 10 s (connect+read), `HEAD` first, fall back to `GET` (reading ≤ 4 KB, then close) on 405/403/501/400 or connection reset, ≤ 5 redirects with **re-checking each hop against the SSRF rules**, 1 retry with jittered backoff on timeouts/5xx/connection errors, honour `Retry-After` on 429 (cap 30 s, then give up as unverifiable). TLS verification always on (no `--insecure`); respect `SSL_CERT_FILE`/proxy env. No cookies, no credentials: strip `user:pass@` from URLs before the request and from every log/diagnostic. Custom `User-Agent: md2site-linkcheck/<version> (+<repo url>)`. Never follow `file:`/`ftp:` redirects.
3. **Classification → diagnostics:**
   - 2xx → ok; 3xx permanent (301/308) → `info` `MD2S018` with `suggestion` = final URL (https upgrades included); 302/303/307 → ok (note final URL at `-v`);
   - 404/410 → `warning` `MD2S018` ("not found"); other 4xx → `warning`, except **401/403/429 → `info`** ("unverifiable") because they usually mean bot blocking;
   - 5xx, timeout, DNS failure, TLS failure, redirect loop (> 5), connection refused → `warning` (after the retry).
   One diagnostic per `(file, line, url)`; all occurrences listed; message contains status and, for redirects, the destination.
4. **Cache:** `<output_dir>/.md2site-cache/external.json` (sorted, byte-stable, atomic, hash-trailed): per URL `{status, final_url, checked_at, outcome, retry_after}` with TTL `ttl_hours` (168). `--refresh` ignores TTL. **Stale-if-error:** a previously-ok URL that now times out is reported as `info` ("transient, last ok N days ago") rather than a warning unless it fails twice across runs ≥ 1 h apart. The cache file is created only when `--external` runs.
5. **Patches:** extend `--suggest-patch`/`fix` so permanent-redirect (301/308) suggestions become patches **only** when the destination is on the same registrable domain *or* an `http→https` upgrade of the same host/path; others are suggestions only.
6. **Exit codes & baselines:** `MD2S018` warnings count toward `--strict`/exit 1 like any warning; baselines and `ignore` entries apply; `info` never does. Human output groups by host, shows progress on stderr only when attached to a TTY, and ends with "N ok, M redirected, K broken, U unverifiable (cached C)". `--json` adds `external: {checked, cached, duration_ms}` (additive).
7. **Config:** `external_check: {timeout, concurrency, retries, ttl_hours, ignore, per_host}` validated; sane maxima (concurrency ≤ 32, timeout ≤ 120).
8. **Docs:** `docs/checking-links.md` (workflow, caching, privacy: what is sent — URL and UA only —, CI recipe with cache restore, ignoring flaky hosts), `docs/cli.md`, `docs/configuration.md`, `docs/diagnostics.md` (regenerated), `CHANGELOG.md`.

## Tests (no real internet)
- A local test server (`http.server` in a thread, plus a TLS variant with a throwaway self-signed cert generated with stdlib-only means or checked-in test cert) providing: 200, 204, 301→200, 302 chains, redirect loop, redirect to a private IP, 404, 410, 401, 403, 429 + `Retry-After`, 500, 503→200 on retry, slow header, slow body, huge body (verify ≤ 4 KB read), `HEAD` unsupported (405) with GET OK, connection reset, wrong content-length, TLS error, DNS failure (`*.invalid`).
- Assertions per outcome (level, message, suggestion), politeness (max 2 concurrent per host measured by the server), SSRF blocks (loopback without flag → skipped with `info`; redirect into private space blocked), credential stripping (secret never appears in output/cache), cache TTL/refresh/stale-if-error with an injected clock, deterministic cache bytes, concurrent runs, interrupt (Ctrl-C) leaves a valid cache.
- Budget: 500 links against the local server ≤ 30 s (stress `ext_500`); 10,000 duplicate URLs checked once.
- Hypothesis: URL extraction + normalisation property (same URL with different fragments → one request; escaping in diagnostics).
- CLI/integration: `check` without the flag never opens a socket (patch `socket.socket` to raise) — **this test is mandatory**.

## Acceptance criteria
- [ ] Without `--external`, zero network access (test proves it); with it, the full outcome matrix passes against the local server.
- [ ] No credentials or private-address requests leak; SSRF tests green.
- [ ] 301 fixes appear in `--suggest-patch` only under the safe rules; `fix --write` demo transcript in the report.
- [ ] 500-link budget met with ≥ 20 % headroom (calibrated).
- [ ] `ruff` + tests + stress quick + browser green; `md2site build docs --strict` clean.

## Out of scope
Checking `#fragment` existence on remote pages, JavaScript-rendered pages, link rot archiving, rate-limit negotiation beyond `Retry-After`.

## Commit / handoff
`feat(check): external link checker`, `test(check): local server outcome matrix`, `feat(agent): redirect patches` → push → report (transcripts, matrix results, budget numbers).
