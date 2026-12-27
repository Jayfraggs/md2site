# Request path

::: steps

1. **Identify the caller** `code/ratelimit.ts:21`

   The middleware reduces the request to a bucket key.

2. **Look up the bucket** `code/ratelimit.ts:9`

   Redis hash lookup.

3. **Reject when empty**

   Returns 429.

:::
