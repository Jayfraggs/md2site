"""URL alias table builder and collision detector for permalink, slug, url, aliases."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

from md2site.diagnostics import MD2S009, MD2S019
from md2site.model import Diagnostic, NavNode, Page

ALIAS_META_KEYS: tuple[str, ...] = ("permalink", "url", "slug", "aliases", "redirect_from")


@dataclass(frozen=True)
class RedirectEntry:
    """Single redirect stub mapping an alias output path to its canonical ``Page``."""

    stub_out_rel: PurePosixPath
    target_page: Page
    source_path: str


@dataclass(frozen=True)
class AliasTable:
    """Deterministic alias lookup tables and resolved redirect stubs."""

    exact: dict[str, Page]
    lower: dict[str, Page]
    redirects: tuple[RedirectEntry, ...]

    def lookup(
        self,
        doc_rel_str: str,
        *,
        ends_with_slash: bool,
    ) -> tuple[Page | None, str | None]:
        """Resolve ``doc_rel_str`` against exact then lowercase alias keys.

        Returns ``(page, case_mismatch_canonical_or_None)``.
        """
        if not self.exact and not self.lower:
            return None, None
        candidates: list[str] = []
        if doc_rel_str == ".":
            candidates.extend(["", "index.html", "index"])
        elif ends_with_slash:
            candidates.extend([f"{doc_rel_str}/", doc_rel_str, f"{doc_rel_str}/index.html"])
        else:
            candidates.append(doc_rel_str)

        for key in candidates:
            hit = self.exact.get(key)
            if hit is not None:
                return hit, None

        for key in candidates:
            hit_ci = self.lower.get(key.lower())
            if hit_ci is not None:
                return hit_ci, hit_ci.rel.as_posix()

        return None, None


def _split_url_to_path(raw: str) -> str:
    s = raw.strip().replace("\\", "/")
    if not s:
        return ""
    if s.startswith("//") or "://" in s:
        colon_idx = s.find("://")
        if s.startswith("//") or (
            colon_idx > 0
            and s[:colon_idx].replace("+", "").replace("-", "").replace(".", "").isalnum()
        ):
            s = urlsplit(s).path or ""
    q_idx = s.find("?")
    h_idx = s.find("#")
    cut = -1
    if q_idx != -1 and h_idx != -1:
        cut = min(q_idx, h_idx)
    elif q_idx != -1:
        cut = q_idx
    elif h_idx != -1:
        cut = h_idx
    if cut != -1:
        s = s[:cut]
    if "%" in s:
        s = unquote(s)
    while "//" in s:
        s = s.replace("//", "/")
    return s.strip()


def normalize_alias_key(raw: str, *, url_prefix: str = "") -> str:
    """Normalize a raw alias/permalink/URL into a canonical site key (never starting with ``/``).

    Idempotent: calling twice produces the exact same key.
    """
    s = _split_url_to_path(raw)
    if not s:
        return ""
    if url_prefix and s.startswith("/"):
        if s == url_prefix:
            s = ""
        elif s.startswith(f"{url_prefix}/"):
            s = s[len(url_prefix) :]
    parts: list[str] = []
    for seg in s.split("/"):
        seg = seg.strip()
        if not seg or seg == ".":
            continue
        if seg == "..":
            if parts:
                parts.pop()
            continue
        parts.append(seg)
    return "/".join(parts)


def parse_alias_declaration(
    raw: str, *, url_prefix: str = ""
) -> tuple[str, PurePosixPath, tuple[str, ...]] | None:
    """Convert raw alias string into ``(canonical_key, stub_out_rel, lookup_variants)``."""
    s = _split_url_to_path(raw)
    if not s:
        return None
    if url_prefix and s.startswith("/"):
        if s == url_prefix:
            s = "/"
        elif s.startswith(f"{url_prefix}/"):
            s = s[len(url_prefix) :] or "/"

    had_trailing_slash = s.endswith("/")
    parts: list[str] = []
    for seg in s.split("/"):
        if not seg or seg == ".":
            continue
        if seg == "..":
            if parts:
                parts.pop()
            continue
        parts.append(seg)
    key = "/".join(parts)

    if not key:
        return "", PurePosixPath("index.html"), ("", "index.html", "index")

    low_key = key.lower()
    if low_key.endswith(".htm"):
        key = f"{key[:-4]}.html"
        low_key = key.lower()

    if low_key.endswith(".html"):
        if low_key == "index.html":
            return "", PurePosixPath("index.html"), ("", "index.html", "index")
        if low_key.endswith("/index.html"):
            stem = key[: -len("/index.html")]
            variants = (
                key,
                stem,
                f"{stem}/",
                f"{stem}/index",
                f"{stem}.html",
            )
            return key, PurePosixPath(key), variants
        stem = key[:-5]
        variants = (key, stem, f"{stem}/", f"{stem}/index.html", f"{stem}/index")
        return key, PurePosixPath(key), variants

    # Extensionless or trailing-slash directory alias -> <key>/index.html
    stub_rel = PurePosixPath(f"{key}/index.html")
    variants = (key, f"{key}/", f"{key}/index.html", f"{key}/index", f"{key}.html")
    if had_trailing_slash:
        variants = (f"{key}/", key, f"{key}/index.html", f"{key}/index", f"{key}.html")
    return key, stub_rel, variants


def _nav_order_pages(pages: Sequence[Page], nav: Sequence[NavNode]) -> list[Page]:
    """Order pages by visible navigation sequence first, then remaining pages sorted by rel."""
    ordered: list[Page] = []
    seen: set[PurePosixPath] = set()

    def _walk(nodes: Iterable[NavNode]) -> None:
        for node in nodes:
            if node.page is not None and node.page.rel not in seen:
                seen.add(node.page.rel)
                ordered.append(node.page)
            if node.children:
                _walk(node.children)

    _walk(nav)
    for page in sorted(pages, key=lambda p: p.rel.as_posix()):
        if page.rel not in seen:
            seen.add(page.rel)
            ordered.append(page)
    return ordered


def _extract_page_alias_strings(page: Page, diagnostics: list[Diagnostic]) -> list[tuple[str, str]]:
    """Collect ``(key_name, raw_alias_value)`` pairs from front matter."""
    found: list[tuple[str, str]] = []
    rel_str = page.rel.as_posix()
    for fm_key in ALIAS_META_KEYS:
        if fm_key not in page.meta or page.meta[fm_key] is None:
            continue
        raw_val = page.meta[fm_key]
        if isinstance(raw_val, str):
            val = raw_val.strip()
            if val:
                found.append((fm_key, val))
        elif isinstance(raw_val, list):
            for item in raw_val:
                if isinstance(item, str):
                    val = item.strip()
                    if val:
                        found.append((fm_key, val))
                elif item is not None:
                    diagnostics.append(
                        Diagnostic(
                            level="warning",
                            code=MD2S009,
                            file=rel_str,
                            line=1,
                            message=f"Invalid front matter '{fm_key}' entry: expected string",
                        )
                    )
        else:
            diagnostics.append(
                Diagnostic(
                    level="warning",
                    code=MD2S009,
                    file=rel_str,
                    line=1,
                    message=(
                        f"Invalid front matter '{fm_key}': "
                        f"expected string or list, got {type(raw_val).__name__}"
                    ),
                )
            )
    return found


def build_alias_table(
    pages: Sequence[Page],
    nav: Sequence[NavNode],
    *,
    url_prefix: str = "",
    diagnostics: list[Diagnostic] | None = None,
) -> AliasTable:
    """Build deterministic alias and redirect tables, resolving collisions by nav order."""
    diags = diagnostics if diagnostics is not None else []
    if not any(
        fm_key in page.meta and page.meta[fm_key] is not None
        for page in pages
        for fm_key in ALIAS_META_KEYS
    ):
        return AliasTable(exact={}, lower={}, redirects=())
    ordered_pages = _nav_order_pages(pages, nav)

    real_out_owners: dict[str, Page] = {}
    real_key_owners: dict[str, Page] = {}
    for page in sorted(pages, key=lambda p: p.rel.as_posix()):
        rel_str = page.rel.as_posix()
        out_str = page.out_rel.as_posix()
        real_out_owners[out_str] = page
        real_key_owners.setdefault(rel_str, page)
        real_key_owners.setdefault(out_str, page)
        stem = page.rel.with_suffix("").as_posix()
        real_key_owners.setdefault(stem, page)
        real_key_owners.setdefault(f"{stem}.html", page)
        if page.out_rel.name == "index.html":
            parent = "" if out_str == "index.html" else page.out_rel.parent.as_posix()
            if parent:
                for pkey in (parent, f"{parent}/", f"{parent}/index.html", f"{parent}.html"):
                    real_key_owners.setdefault(pkey, page)
            else:
                for rkey in ("", "index.html", "index"):
                    real_key_owners.setdefault(rkey, page)

    exact_map: dict[str, Page] = {}
    lower_map: dict[str, Page] = {}
    alias_owners: dict[str, Page] = {}
    stub_owners: dict[str, Page] = {}
    redirects: list[RedirectEntry] = []

    for page in ordered_pages:
        page_rel_str = page.rel.as_posix()
        page_out_str = page.out_rel.as_posix()
        for fm_key, raw_alias in _extract_page_alias_strings(page, diags):
            if (
                fm_key == "aliases"
                and any(ch.isspace() for ch in raw_alias)
                and "/" not in raw_alias
                and "://" not in raw_alias
                and not raw_alias.lower().endswith((".html", ".htm"))
            ):
                # Obsidian-style phrase alias (e.g. "Install Alias") for [[wikilinks]] only.
                continue
            parsed = parse_alias_declaration(raw_alias, url_prefix=url_prefix)
            if parsed is None:
                continue
            canon_key, stub_rel, variants = parsed
            stub_str = stub_rel.as_posix()
            is_self_path = stub_str == page_out_str

            # Check collision against another real page's output path or canonical keys
            real_out_owner = real_out_owners.get(stub_str)
            if real_out_owner is not None and real_out_owner is not page:
                diags.append(
                    Diagnostic(
                        level="warning",
                        code=MD2S019,
                        file=page_rel_str,
                        line=1,
                        message=(
                            f"Alias '{raw_alias}' ({fm_key}) shadows existing page "
                            f"'{real_out_owner.rel.as_posix()}' (keeping real page)"
                        ),
                        target=stub_str,
                    )
                )
                continue

            if not is_self_path:
                primary_key = variants[0]
                shadow_owner = real_key_owners.get(primary_key)
                if shadow_owner is None and canon_key:
                    shadow_owner = real_key_owners.get(canon_key)
                if shadow_owner is not None and shadow_owner is not page:
                    diags.append(
                        Diagnostic(
                            level="warning",
                            code=MD2S019,
                            file=page_rel_str,
                            line=1,
                            message=(
                                f"Alias '{raw_alias}' ({fm_key}) collides with real page "
                                f"'{shadow_owner.rel.as_posix()}' (keeping real page)"
                            ),
                            target=canon_key or "/",
                        )
                    )
                    continue

            # Check collision against an earlier alias owner
            prev_alias_owner = stub_owners.get(stub_str)
            if prev_alias_owner is None:
                for v in variants:
                    owner = alias_owners.get(v)
                    if owner is not None:
                        prev_alias_owner = owner
                        break

            if prev_alias_owner is not None:
                if prev_alias_owner is not page:
                    diags.append(
                        Diagnostic(
                            level="warning",
                            code=MD2S019,
                            file=page_rel_str,
                            line=1,
                            message=(
                                f"Alias '{raw_alias}' ({fm_key}) collides with alias on "
                                f"'{prev_alias_owner.rel.as_posix()}' (first in nav order wins)"
                            ),
                            target=stub_str,
                        )
                    )
                continue

            # Claim alias variants and register redirect stub if target != page.out_rel
            for v in variants:
                exact_map.setdefault(v, page)
                lower_map.setdefault(v.lower(), page)
                alias_owners.setdefault(v, page)
            stub_owners[stub_str] = page

            if not is_self_path:
                source_path = (
                    f"/{canon_key}/"
                    if (canon_key and not canon_key.endswith(".html"))
                    else f"/{canon_key}"
                )
                if canon_key == "":
                    source_path = "/"
                redirects.append(
                    RedirectEntry(
                        stub_out_rel=stub_rel,
                        target_page=page,
                        source_path=source_path,
                    )
                )

    redirects.sort(key=lambda r: r.stub_out_rel.as_posix())
    return AliasTable(
        exact=exact_map,
        lower=lower_map,
        redirects=tuple(redirects),
    )
