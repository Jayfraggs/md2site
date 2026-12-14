"""Generated ``::: gallery`` directory/tag/status card grids."""

from __future__ import annotations

import html
import unicodedata
from dataclasses import dataclass
from pathlib import PurePosixPath

from md2site.diagnostics import MD2S007, MD2S021, MD2S025
from md2site.model import Diagnostic, Page, Site
from md2site.paths import rel_url
from md2site.slug import _base_slug as slugify

MAX_GALLERY_CARDS = 500
MAX_GALLERIES_PER_PAGE = 20
_VALID_GROUPS = frozenset({"tag", "folder", "status", "none"})
_VALID_SORTS = frozenset({"order", "title", "date", "path"})
_VALID_GROUP_SORTS = frozenset({"name", "count"})
_STATUS_BADGE_MAP = {
    "draft": "neutral",
    "review": "info",
    "in-review": "info",
    "accepted": "success",
    "approved": "success",
    "shipped": "success",
    "done": "success",
    "wip": "warning",
    "in-progress": "warning",
    "blocked": "danger",
    "rejected": "danger",
    "deprecated": "danger",
    "cancelled": "danger",
}


@dataclass(frozen=True)
class GallerySpec:
    """Parsed ``::: gallery`` parameters."""

    from_dir: str = "."
    group: str = "tag"
    sort: str = "order"
    group_sort: str = "name"
    limit: int | None = None
    cols: int | None = None


def parse_gallery_params(
    raw: str,
    *,
    default_group: str = "tag",
) -> tuple[GallerySpec, list[tuple[str, str, str]]]:
    """Parse ``::: gallery`` key=value arguments in bounded O(N) time."""
    n = len(raw)
    i = 0
    kv: dict[str, str] = {}
    diags: list[tuple[str, str, str]] = []
    known = frozenset({"from", "group", "sort", "limit", "cols", "group-sort"})

    while i < n:
        while i < n and raw[i].isspace():
            i += 1
        if i >= n:
            break
        k_start = i
        while i < n and raw[i] not in ("=", " ", "\t", "\r", "\n"):
            i += 1
        key = raw[k_start:i]
        if not key or i >= n or raw[i] != "=":
            diags.append((MD2S025, f"Invalid gallery parameter near {key!r}", key or "gallery"))
            while i < n and not raw[i].isspace():
                i += 1
            continue
        i += 1
        if i < n and raw[i] in ('"', "'"):
            quote = raw[i]
            i += 1
            buf: list[str] = []
            while i < n and raw[i] != quote:
                buf.append(raw[i])
                i += 1
            if i < n and raw[i] == quote:
                i += 1
            val = "".join(buf)
        else:
            v_start = i
            while i < n and not raw[i].isspace():
                i += 1
            val = raw[v_start:i]

        k_low = key.lower()
        if k_low not in known:
            diags.append((MD2S025, f"Unknown gallery parameter {key!r}", key))
            continue
        if k_low in kv:
            diags.append((MD2S025, f"Duplicate gallery parameter {key!r}", key))
        kv[k_low] = val

    group = kv.get("group", default_group).strip().lower()
    if group not in _VALID_GROUPS:
        diags.append((MD2S025, f"Invalid gallery group={group!r}", "group"))
        group = default_group

    sort = kv.get("sort", "order").strip().lower()
    if sort not in _VALID_SORTS:
        diags.append((MD2S025, f"Invalid gallery sort={sort!r}", "sort"))
        sort = "order"

    group_sort = kv.get("group-sort", "name").strip().lower()
    if group_sort not in _VALID_GROUP_SORTS:
        diags.append((MD2S025, f"Invalid gallery group-sort={group_sort!r}", "group-sort"))
        group_sort = "name"

    limit: int | None = None
    if "limit" in kv:
        try:
            lim_v = int(kv["limit"].strip())
            if lim_v >= 1:
                limit = lim_v
            else:
                diags.append((MD2S025, f"Invalid gallery limit={kv['limit']!r}", "limit"))
        except ValueError:
            diags.append((MD2S025, f"Invalid gallery limit={kv['limit']!r}", "limit"))

    cols: int | None = None
    if "cols" in kv:
        try:
            c_v = int(kv["cols"].strip())
            if 1 <= c_v <= 12:
                cols = c_v
            else:
                diags.append((MD2S025, f"Invalid gallery cols={kv['cols']!r}", "cols"))
        except ValueError:
            diags.append((MD2S025, f"Invalid gallery cols={kv['cols']!r}", "cols"))

    return (
        GallerySpec(
            from_dir=kv.get("from", "."),
            group=group,
            sort=sort,
            group_sort=group_sort,
            limit=limit,
            cols=cols,
        ),
        diags,
    )


def normalize_gallery_dir(raw_from: str) -> tuple[str, bool]:
    """Normalize ``from=`` path and detect ``..`` or root-escape attempts."""
    s = raw_from.strip().replace("\\", "/")
    if s.startswith("/"):
        return s, True
    while s.startswith("./"):
        s = s[2:]
    s = s.strip("/")
    parts = [p for p in s.split("/") if p and p != "."]
    if any(p == ".." for p in parts):
        return s, True
    return "/".join(parts), False


def _card_description(page: Page) -> str:
    desc = str(page.meta.get("description") or "").strip()
    if not desc:
        desc = str(page.meta.get("_artifact_first_p") or "").strip()
    if not desc and page.text:
        desc = page.text.strip()
    if len(desc) > 160:
        desc = desc[:157].rstrip() + "..."
    return desc


def _sort_pages(pages: list[Page], sort_key: str) -> list[Page]:
    if sort_key == "title":
        return sorted(pages, key=lambda p: (p.title.casefold(), p.rel.as_posix()))
    if sort_key == "date":
        return sorted(
            pages,
            key=lambda p: (
                str(p.meta.get("date") or ""),
                p.title.casefold(),
                p.rel.as_posix(),
            ),
            reverse=True,
        )
    if sort_key == "path":
        return sorted(pages, key=lambda p: p.rel.as_posix())
    # Default: order (None last), then title, then path
    return sorted(
        pages,
        key=lambda p: (p.order is None, p.order or 0.0, p.title.casefold(), p.rel.as_posix()),
    )


def _render_card_html(gallery_page: Page, item: Page) -> str:
    href = rel_url(gallery_page.out_rel, item.out_rel)
    title = html.escape(item.title)
    desc = html.escape(_card_description(item))

    meta_parts: list[str] = []
    status = str(item.meta.get("status") or "").strip()
    if status:
        variant = _STATUS_BADGE_MAP.get(status.lower(), "neutral")
        meta_parts.append(f'<span class="badge badge-{variant}">{html.escape(status)}</span>')
    date_val = str(item.meta.get("date") or "").strip()
    if date_val:
        meta_parts.append(
            f'<time class="card-date" datetime="{html.escape(date_val, quote=True)}">'
            f"{html.escape(date_val)}</time>"
        )
    if item.tags:
        chips = "".join(f'<span class="card-tag">{html.escape(t)}</span>' for t in item.tags[:3])
        meta_parts.append(f'<span class="card-tags">{chips}</span>')

    meta_html = f'<span class="card-meta">{"".join(meta_parts)}</span>' if meta_parts else ""
    desc_html = f'<span class="card-desc">{desc}</span>' if desc else ""
    return (
        f'<a class="card" href="{html.escape(href, quote=True)}">'
        f'<span class="card-title">{title}</span>{desc_html}{meta_html}</a>\n'
    )


def expand_galleries(site: Site) -> None:
    """Expand all ``gallery_block`` tokens on ``site.pages`` in place."""
    if not any(
        any(t.type == "gallery_block" for t in p.tokens) for p in site.pages if p.kind != "artifact"
    ):
        return

    all_pages = sorted(site.pages, key=lambda p: p.rel.as_posix())
    default_group = site.config.gallery.default_group

    for gallery_page in all_pages:
        if gallery_page.kind == "artifact":
            continue
        gal_tokens = [t for t in gallery_page.tokens if t.type == "gallery_block"]
        if not gal_tokens:
            continue

        page_file = gallery_page.rel.as_posix()
        gal_targets: set[PurePosixPath] = set(gallery_page.meta.get("_graph_targets", ()))
        search_chunks: list[str] = []
        used_ids: set[str] = {h.id for h in gallery_page.headings}
        over_cap_reported = False

        for g_idx, tok in enumerate(gal_tokens):
            line_no = int(tok.meta.get("line", 1))
            raw_params = str(tok.meta.get("params", ""))
            if g_idx >= MAX_GALLERIES_PER_PAGE:
                if not over_cap_reported:
                    site.diagnostics.append(
                        Diagnostic(
                            level="info",
                            code=MD2S021,
                            file=page_file,
                            line=line_no,
                            message=(
                                f"Page exceeds {MAX_GALLERIES_PER_PAGE} galleries; "
                                "extras left as plain text"
                            ),
                            target="gallery",
                        )
                    )
                    over_cap_reported = True
                tok.content = f"<p>gallery {html.escape(raw_params)}</p>\n"
                continue

            spec, p_diags = parse_gallery_params(raw_params, default_group=default_group)
            for code, msg, tgt in p_diags:
                site.diagnostics.append(
                    Diagnostic(
                        level="warning",
                        code=code,
                        file=page_file,
                        line=line_no,
                        message=msg,
                        target=tgt,
                    )
                )

            norm_dir, escapes = normalize_gallery_dir(spec.from_dir)
            if escapes:
                site.diagnostics.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S007,
                        file=page_file,
                        line=line_no,
                        message=f"Gallery from={spec.from_dir!r} escapes docs_dir",
                        target=spec.from_dir,
                    )
                )
                tok.content = (
                    f'<p class="gallery-empty">No pages found in {html.escape(spec.from_dir)}</p>\n'
                )
                continue

            prefix = f"{norm_dir}/" if norm_dir else ""
            candidates: list[Page] = []
            for p in all_pages:
                if p is gallery_page:
                    continue
                if p.hidden or p.draft or p.out_rel in site.synthetic_out_rels:
                    continue
                if p.meta.get("_is_redirect_stub") or p.meta.get("_is_tag_page"):
                    continue
                p_rel_s = p.rel.as_posix()
                if prefix and not p_rel_s.startswith(prefix):
                    continue
                candidates.append(p)

            if not candidates:
                label = norm_dir or "."
                site.diagnostics.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S025,
                        file=page_file,
                        line=line_no,
                        message=f"Gallery found no pages in '{label}'",
                        target=label,
                    )
                )
                tok.content = (
                    f'<p class="gallery-empty">No pages found in {html.escape(label)}</p>\n'
                )
                continue

            sorted_all = _sort_pages(candidates, spec.sort)
            effective_limit = (
                min(spec.limit, MAX_GALLERY_CARDS) if spec.limit else MAX_GALLERY_CARDS
            )
            if len(sorted_all) > MAX_GALLERY_CARDS and (
                spec.limit is None or spec.limit > MAX_GALLERY_CARDS
            ):
                site.diagnostics.append(
                    Diagnostic(
                        level="info",
                        code=MD2S021,
                        file=page_file,
                        line=line_no,
                        message=(
                            f"Gallery truncated from {len(sorted_all)} to {MAX_GALLERY_CARDS} cards"
                        ),
                        target="gallery",
                    )
                )
            selected = sorted_all[:effective_limit]
            for p in selected:
                gal_targets.add(p.rel)

            cols_attr = f' data-columns="{spec.cols}"' if spec.cols else ""

            if spec.group == "none":
                cards_html = "".join(_render_card_html(gallery_page, p) for p in selected)
                for p in selected:
                    search_chunks.append(p.title)
                tok.content = (
                    f'<div class="gallery" data-group-by="none">'
                    f'<div class="cards"{cols_attr}>\n{cards_html}</div></div>\n'
                )
                continue

            # Build groups
            group_labels: dict[str, str] = {}
            group_items: dict[str, list[Page]] = {}
            group_seen_pages: dict[str, set[PurePosixPath]] = {}

            def _add_to_group(
                norm_key: str,
                display_label: str,
                page_obj: Page,
                labels: dict[str, str] = group_labels,
                items: dict[str, list[Page]] = group_items,
                seen: dict[str, set[PurePosixPath]] = group_seen_pages,
            ) -> None:
                if norm_key not in labels:
                    labels[norm_key] = display_label
                    items[norm_key] = []
                    seen[norm_key] = set()
                if page_obj.rel not in seen[norm_key]:
                    seen[norm_key].add(page_obj.rel)
                    items[norm_key].append(page_obj)

            for p in selected:
                if spec.group == "tag":
                    if not p.tags:
                        _add_to_group("__other__", "Other", p)
                    else:
                        for t in p.tags:
                            norm_t = unicodedata.normalize("NFC", t).casefold()
                            _add_to_group(norm_t, t, p)
                elif spec.group == "folder":
                    rel_sub = p.rel.as_posix()[len(prefix) :]
                    if "/" in rel_sub:
                        seg = rel_sub.split("/", 1)[0]
                        _add_to_group(seg.casefold(), seg, p)
                    else:
                        _add_to_group("__other__", "Other", p)
                elif spec.group == "status":
                    st_val = str(p.meta.get("status") or "").strip()
                    if st_val:
                        _add_to_group(st_val.casefold(), st_val, p)
                    else:
                        _add_to_group("__other__", "Other", p)

            if spec.group_sort == "count":
                ordered_keys = sorted(
                    group_items,
                    key=lambda k: (
                        k == "__other__",
                        -len(group_items[k]),
                        group_labels[k].casefold(),
                    ),
                )
            else:
                ordered_keys = sorted(
                    group_items,
                    key=lambda k: (k == "__other__", group_labels[k].casefold()),
                )

            group_ids: dict[str, str] = {}
            for k in ordered_keys:
                base_id = slugify(group_labels[k]) or "group"
                gid = base_id
                suf = 2
                while gid in used_ids:
                    gid = f"{base_id}-{suf}"
                    suf += 1
                used_ids.add(gid)
                group_ids[k] = gid

            nav_html = ""
            if len(ordered_keys) > 1:
                pills = "".join(
                    f'<a href="#{html.escape(group_ids[k], quote=True)}">'
                    f"{html.escape(group_labels[k])} <span>{len(group_items[k])}</span></a>"
                    for k in ordered_keys
                )
                nav_html = f'<nav class="gallery-nav" aria-label="Groups">{pills}</nav>\n'

            sections: list[str] = []
            for k in ordered_keys:
                lbl = group_labels[k]
                gid = group_ids[k]
                items_sorted = _sort_pages(group_items[k], spec.sort)
                search_chunks.append(lbl)
                for p in items_sorted:
                    search_chunks.append(p.title)
                cards_html = "".join(_render_card_html(gallery_page, p) for p in items_sorted)
                sections.append(
                    f'<section class="gallery-group" id="{html.escape(gid, quote=True)}">'
                    f"<h2>{html.escape(lbl)} "
                    f'<span class="gallery-count">{len(items_sorted)}</span></h2>'
                    f'<div class="cards"{cols_attr}>\n{cards_html}</div></section>\n'
                )

            tok.content = (
                f'<div class="gallery" data-group-by="{spec.group}">\n'
                f"{nav_html}{''.join(sections)}</div>\n"
            )

        if gal_targets:
            sorted_gal = sorted(gal_targets, key=lambda p: p.as_posix())
            existing_gt = set(gallery_page.meta.get("_graph_targets", ()))
            gallery_page.meta["_gallery_only_targets"] = [
                t for t in sorted_gal if t not in existing_gt
            ]
            gallery_page.meta["_graph_targets"] = sorted(
                existing_gt | gal_targets, key=lambda p: p.as_posix()
            )
        if search_chunks:
            gal_text = " ".join(search_chunks)
            gallery_page.text = (
                f"{gallery_page.text} {gal_text}".strip() if gallery_page.text else gal_text
            )
