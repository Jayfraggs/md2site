# Third-Party Licenses

`md2site-cli` bundles the following third-party browser asset so generated sites work offline and via `file://` without CDN requests.

## Mermaid

- **Package:** `mermaid`
- **Version:** `12.3.0` (published 2026-11-03)
- **Bundled file:** `src/md2site/static/vendor/mermaid.min.js`
- **Source URL:** `https://registry.npmjs.org/mermaid/-/mermaid-12.3.0.tgz` (`package/dist/mermaid.min.js`)
- **SHA-256:** `336df803d87a38b70a01e736e666c8f7601d2ce42f5e47c8fafe5d721074b9a3`
- **License:** MIT

```text
The MIT License (MIT)

Copyright (c) 2014 - 2022 Knut Sveidqvist

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## KaTeX

- **Package:** `katex`
- **Version:** `0.19.1` (published 2026-10-23)
- **Bundled file:** `src/md2site/static/vendor/katex.min.js` (273,081 bytes)
- **Bundled file SHA-256:** `fa140498b8cfc8302cbe5e7cb1bdbc1f952bc38b3fa258ede09e73edbf9a74bc`
- **Source URL:** `https://registry.npmjs.org/katex/-/katex-0.19.1.tgz` (`package/dist/katex.min.js`, tarball SHA-256 `24da5a599eb2fcede2e270b99a6ff48bca816beecc95feeb84e8cccbd1bb34fd`)
- **License:** MIT

```text
The MIT License (MIT)

Copyright (c) 2013-2020 Khan Academy and other contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Test-Only Vendored Assets (Not Included in Wheel)

The repository test suite includes the following asset under `tests/vendor/` strictly for automated offline accessibility auditing (`pytest -m browser`). It is not shipped inside built `md2site-cli` wheels or generated documentation sites.

### axe-core

- **Package:** `axe-core`
- **Version:** `4.14.1`
- **Test file:** `tests/vendor/axe.min.js` (`653,780` bytes)
- **License:** Mozilla Public License 2.0 (MPL-2.0) — Copyright (c) 2015–2026 Deque Systems, Inc. (`https://mozilla.org/MPL/2.0/`)


