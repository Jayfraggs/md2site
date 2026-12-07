---
title: Checking External Links
order: 9.5
---

# Checking External Links

`md2site check --external` verifies the `http(s)` links in your Markdown. It is **opt-in**: without `--external`, `check`, `build`, and `watch` never open a network connection.

```bash
md2site check docs --external            # check, using the cache
md2site check docs --external --refresh  # ignore cached results
md2site check docs --external --json     # adds an "external" block
md2site fix docs --external --write      # apply safe permanent-redirect fixes
```

## What is checked

Every distinct URL (credentials and `#fragment` removed) from Markdown links, images, and autolinks, after `link_map` rewriting. Each URL is requested once, however many pages use it; one `MD2S018` diagnostic is reported per `(file, line, url)`.

Skipped: URLs matching `external_check.ignore` or `link_ignore`, and (unless `--allow-private`) `localhost`, loopback, private, link-local, carrier-grade NAT, reserved addresses, and `.local` / `.internal` host names. Skipped private URLs produce an `info` diagnostic.

## Outcomes

| Result | Level | Notes |
|---|---|---|
| 2xx, or 302/303/307 redirect to a 2xx | ok | Final URL shown with `-v` |
| 301/308 permanent redirect | `info` | `suggestion` is the final URL |
| 404 / 410 | `warning` | "not found" |
| other 4xx, 5xx, timeout, DNS/TLS failure, refused, redirect loop (> 5) | `warning` | After the configured retries |
| 401 / 403 / 429 | `info` | Unverifiable: usually bot blocking |
| redirect into a private address, or to a non-http(s) scheme | `warning` | Blocked |

`warning` results count towards `--strict` and exit code 1; `info` never does. Baselines, inline suppressions, and `ignore` entries work as for any other code.

## Fixing redirects

`md2site check --external --suggest-patch` and `md2site fix --external` turn 301/308 results into patches **only** when the destination is on the same registrable domain, or is an `http` to `https` upgrade of the same host and path. Cross-domain redirects stay suggestions. `#fragment`s are preserved.

## Caching

Results are stored in `<output_dir>/.md2site-cache/external.json` (sorted, byte-stable, written atomically, hash-trailed). The file is created only when `--external` runs. Entries older than `external_check.ttl_hours` (default 168) are re-checked; `--refresh` ignores the TTL. Transient failures (timeouts, 5xx, DNS, TLS, connection errors) are never served from the cache.

**Stale-if-error:** a URL that was ok before and now fails transiently is reported as `info` ("transient, last ok N days ago") unless it fails again in a run at least one hour after the first failure. An interrupted run (Ctrl-C) saves what it has finished.

## Politeness and safety

- At most `external_check.per_host` (default 2) requests in flight per host, with a 100 ms gap between request starts; `concurrency` (default 8) total.
- `HEAD` first, falling back to `GET` (reading at most 4 KB) on 400/403/405/501 or a connection reset.
- Retries with jittered backoff; `Retry-After` on 429 is honoured up to 30 s.
- TLS verification is always on (`SSL_CERT_FILE` and proxy environment variables are respected). There is no `--insecure`.
- Redirects are followed manually, at most 5, and **every hop** is re-checked against the private-address rules. `file:` and `ftp:` redirects are refused.
- No cookies and no credentials: `user:pass@` is stripped before any request, cache write, or output.

### Privacy: what is sent

Only the request line (method, path, query), the `Host` header, and `User-Agent: md2site-linkcheck/<version> (+https://github.com/Jayfraggs/md2site)`. The fragment is never sent.

## CI recipe

```yaml
- uses: actions/cache@v4
  with:
    path: _site/.md2site-cache/external.json
    key: md2site-external-${{ github.run_id }}
    restore-keys: md2site-external-
- run: md2site check docs --external --strict
```

Add flaky hosts to `external_check.ignore` (see [Configuration](./configuration.md)), or baseline them with `--update-baseline`.
