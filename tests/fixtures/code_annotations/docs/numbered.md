# Annotations

```js
const config = { // (1)
  retries: 3, // (2)!
  timeout: 30, // plain comment (3)
};
```

1. Config object.
2. Retry count with **bold** and `code`.
3. Timeout in seconds.

A block with `(1)` in a comment but no list stays literal:

```js
const x = 1; // see (1) for details
```
