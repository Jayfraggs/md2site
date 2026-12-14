# Galleries (`::: gallery`)

`::: gallery` builds a responsive, grouped card grid over Markdown, `.mdx`, and HTML artifact pages in a directory.

## Parameters

```markdown
::: gallery from=artifacts group=tag sort=order cols=3 limit=30
:::
```

| Parameter | Values | Default | Notes |
|---|---|---|---|
| `from` | docs-root-relative dir | `.` | Normalized (`./`, `\`); `..` emits `MD2S007` |
| `group` | `tag`, `folder`, `status`, `none` | `gallery.default_group` (`tag`) | Untagged/unknown items go to `Other` (last) |
| `sort` | `order`, `title`, `date`, `path` | `order` | Item sort within each group |
| `group-sort` | `name`, `count` | `name` | Sort groups alphabetically or by size |
| `limit` | positive integer | `500` | Max cards rendered (hard cap `500`, `MD2S021`) |
| `cols` | `1`–`12` | auto-fit | Sets `data-columns="N"` |

## Exclusions, Graph & Search

- **Excluded:** the gallery page itself, `hidden: true`, `draft: true`, synthetic section indexes, redirect stubs, and tag index pages.
- **Graph & backlinks:** listed pages receive inbound links in the link graph (preventing orphan warnings); backlink panels omit gallery-only edges unless `gallery.backlinks_from_galleries: true` in `md2site.config.json`.
- **Search:** the gallery page indexes group headings and card titles only (not card descriptions).

## Tag Hygiene for Agents

- Prefer 1–3 concise, lowercase tags per artifact (`planning`, `architecture`, `status`).
- `md2site` merges tags that differ only by case or Unicode normalization (`NFC`), displaying the first spelling encountered.
