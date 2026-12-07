"""Generate ``llms.txt``, ``llms-full.txt``, and stripped clean Markdown page copies."""

from __future__ import annotations

import os
import posixpath
from dataclasses import dataclass
from pathlib import PurePosixPath
from urllib.parse import quote, unquote

from md2site.config import Config
from md2site.frontmatter import split_front_matter
from md2site.links import SiteIndex, build_index, classify, resolve_relative
from md2site.model import NavNode, Page, Site
from md2site.paths import quote_posix_path
from md2site.site_files import extract_meta_description
from md2site.wikilinks import resolve_wikilink_embed, resolve_wikilink_page


@dataclass(frozen=True)
class LlmsOutputs:
    """Generated ``llms.txt``, optional ``llms-full.txt``, and per-page ``.md`` copies."""

    llms_txt: str
    llms_full_txt: str | None
    md_copies: tuple[tuple[PurePosixPath, str], ...]


_NOT_FOUND_OUT_REL = PurePosixPath("404.html")


def is_llms_eligible(page: Page) -> bool:
    """Return True if ``page`` should be included in ``llms.txt`` and ``llms-full.txt``."""
    if page.draft or page.hidden:
        return False
    if page.meta.get("llms") is False:
        return False
    return page.out_rel != _NOT_FOUND_OUT_REL


def _collect_eligible_sections(site: Site) -> list[tuple[str, list[Page]]]:
    """Return ``[(section_title, [pages...])]`` strictly in sidebar nav order."""
    root_pages: list[Page] = []
    sections: list[tuple[str, list[Page]]] = []
    seen_rels: set[PurePosixPath] = set()

    def _collect_subtree(nodes: list[NavNode], out: list[Page]) -> None:
        for node in nodes:
            if node.page is not None and node.page.rel not in seen_rels:
                if is_llms_eligible(node.page):
                    out.append(node.page)
                seen_rels.add(node.page.rel)
            if node.children:
                _collect_subtree(node.children, out)

    for top in site.nav:
        if top.is_dir:
            sec_pages: list[Page] = []
            if top.page is not None and top.page.rel not in seen_rels:
                if is_llms_eligible(top.page):
                    sec_pages.append(top.page)
                seen_rels.add(top.page.rel)
            if top.children:
                _collect_subtree(top.children, sec_pages)
            if sec_pages:
                sections.append((top.label, sec_pages))
        else:
            if top.page is not None and top.page.rel not in seen_rels:
                if is_llms_eligible(top.page):
                    root_pages.append(top.page)
                seen_rels.add(top.page.rel)

    unlisted: list[Page] = []
    for page in site.pages:
        if page.rel not in seen_rels and is_llms_eligible(page):
            unlisted.append(page)
            seen_rels.add(page.rel)
    if unlisted:
        root_pages.extend(unlisted)

    result: list[tuple[str, list[Page]]] = []
    if root_pages:
        result.append(("Docs", root_pages))
    result.extend(sections)
    return result


def _md_copy_rel(page: Page) -> PurePosixPath:
    s = page.out_rel.as_posix()
    if s.endswith(".html"):
        return PurePosixPath(s[:-5] + ".md")
    return page.out_rel.with_suffix(".md")


def _md_copy_rel_str(out_rel_str: str) -> str:
    if out_rel_str.endswith(".html"):
        return out_rel_str[:-5] + ".md"
    return PurePosixPath(out_rel_str).with_suffix(".md").as_posix()


def _llms_url(config: Config, rel: PurePosixPath) -> str:
    quoted = quote_posix_path(rel)
    if config.site_url:
        return f"{config.site_url}{quoted}"
    return quoted


def _llms_url_str(config: Config, rel_str: str) -> str:
    quoted = quote_posix_path(rel_str)
    if config.site_url:
        return f"{config.site_url}{quoted}"
    return quoted


def _rewrite_dest_for_llms(
    raw_dest: str,
    *,
    is_image: bool,
    source_page: Page,
    index: SiteIndex,
    config: Config,
    eligible_out_rels: set[PurePosixPath],
) -> str:
    """Rewrite a Markdown link or image destination to its output ``.md`` copy or asset path."""
    kind = classify(raw_dest)
    if kind in ("external", "external_scheme", "mailto_tel", "anchor", "empty", "scheme_ignored"):
        return raw_dest

    page_copy_str = source_page.out_rel.as_posix().removesuffix(".html") + ".md"
    slash_idx = page_copy_str.rfind("/")
    copy_dir = "." if slash_idx == -1 else page_copy_str[:slash_idx]

    res = resolve_relative(
        source_page,
        raw_dest,
        docs_dir=index.docs_dir,
        repo_root=index.repo_root,
        pages_by_rel=index.pages_by_rel,
        exists=index.exists,
        is_dir=index.is_dir,
        case_lookup=index.case_lookup,
        link_style=config.link_style,
        tables=index.clean_tables,
        include_broken_target=False,
    )
    if res.kind == "page" and res.page is not None and not is_image:
        if res.page.out_rel in eligible_out_rels:
            target_str = res.page.out_rel.as_posix().removesuffix(".html") + ".md"
        else:
            target_str = res.page.out_rel.as_posix()
        rel_str = target_str if copy_dir == "." else posixpath.relpath(target_str, start=copy_dir)
        quoted = (
            quote_posix_path(PurePosixPath(rel_str))
            if ("/" in rel_str and not rel_str.isascii())
            else rel_str
        )
        url = quoted
        if res.query:
            url += f"?{res.query}"
        if res.fragment:
            url += f"#{quote(unquote(res.fragment), safe='')}"
        return url

    if res.kind == "doc_asset" and res.target is not None:
        dest_rel = PurePosixPath(os.path.relpath(res.target, index.docs_dir).replace("\\", "/"))
        rel_str = posixpath.relpath(dest_rel.as_posix(), start=copy_dir)
        url = rel_str
        if res.query:
            url += f"?{res.query}"
        if res.fragment:
            url += f"#{quote(unquote(res.fragment), safe='')}"
        return url

    return raw_dest


def _rewrite_line_links(
    line: str,
    *,
    source_page: Page,
    index: SiteIndex,
    config: Config,
    eligible_out_rels: set[PurePosixPath],
    dest_cache: dict[tuple[bool, str], str],
    copy_dir: str | None = None,
) -> str:
    """Single-pass O(N) linear scanner rewriting links and wikilinks outside code spans."""
    if "](" not in line and "[[" not in line:
        return line

    n = len(line)
    out: list[str] = []
    i = 0
    if copy_dir is None:
        page_copy_rel = _md_copy_rel(source_page)
        copy_dir = (
            "." if page_copy_rel.parent == PurePosixPath(".") else page_copy_rel.parent.as_posix()
        )
    last_open_br = -1
    no_more_wiki = False
    no_more_paren = False
    no_backtick_ticks: set[int] = set()

    while i < n:
        ch = line[i]
        if ch == "\\":
            out.append(line[i : i + 2])
            i += 2
            continue

        # Skip inline code spans untouched (O(N) bounded on unmatched backticks)
        if ch == "`":
            ticks = 0
            while i + ticks < n and line[i + ticks] == "`":
                ticks += 1
            if ticks not in no_backtick_ticks:
                closer = line.find("`" * ticks, i + ticks)
                if closer != -1:
                    out.append(line[i : closer + ticks])
                    i = closer + ticks
                    continue
                no_backtick_ticks.add(ticks)
            out.append(line[i : i + ticks])
            i += ticks
            continue

        # Wikilink [[...]] or embed ![[...]]
        if ch == "[" and i + 1 < n and line[i + 1] == "[" and not no_more_wiki:
            is_embed = i > 0 and line[i - 1] == "!"
            end_wiki = line.find("]]", i + 2)
            if end_wiki == -1:
                no_more_wiki = True
            else:
                inner = line[i + 2 : end_wiki]
                target_raw, _, alias = inner.partition("|")
                target_path_part, _, frag_part = target_raw.strip().partition("#")
                if not is_embed:
                    w_page, _, _ = resolve_wikilink_page(
                        source_page, target_path_part, index.wikilinks
                    )
                    if w_page is not None:
                        dest_rel = (
                            _md_copy_rel(w_page)
                            if w_page.out_rel in eligible_out_rels
                            else w_page.out_rel
                        )
                        rel_href = posixpath.relpath(dest_rel.as_posix(), start=copy_dir)
                        if frag_part:
                            rel_href += f"#{quote(frag_part.strip(), safe='')}"
                        label = alias.strip() if alias.strip() else w_page.title
                        out.append(f"[{label}]({rel_href})")
                        i = end_wiki + 2
                        continue
                else:
                    asset_rel, _, _ = resolve_wikilink_embed(
                        source_page,
                        target_path_part,
                        index.docs_non_md_files,
                        embed_index=index.embed_index,
                    )
                    if asset_rel is not None:
                        rel_href = posixpath.relpath(asset_rel.as_posix(), start=copy_dir)
                        alt = alias.strip() if alias.strip() else asset_rel.name
                        out.append(f"[{alt}]({rel_href})")
                        i = end_wiki + 2
                        continue

        if ch == "[":
            last_open_br = i

        # Standard [text](dest) or ![alt](dest)
        if ch == "]" and i + 1 < n and line[i + 1] == "(" and not no_more_paren:
            is_image = last_open_br > 0 and line[last_open_br - 1] == "!"
            close_paren = line.find(")", i + 2)
            if close_paren == -1:
                no_more_paren = True
            else:
                raw_inner = line[i + 2 : close_paren]
                stripped = raw_inner.strip()
                if stripped.startswith("<") and ">" in stripped:
                    gt = stripped.find(">")
                    dest_part = stripped[1:gt]
                    tail_part = stripped[gt + 1 :]
                    wrapped = True
                else:
                    parts = stripped.split(None, 1)
                    dest_part = parts[0] if parts else ""
                    tail_part = f" {parts[1]}" if len(parts) > 1 else ""
                    wrapped = False

                cache_key = (is_image, dest_part)
                rewritten_dest = dest_cache.get(cache_key)
                if rewritten_dest is None:
                    rewritten_dest = _rewrite_dest_for_llms(
                        dest_part,
                        is_image=is_image,
                        source_page=source_page,
                        index=index,
                        config=config,
                        eligible_out_rels=eligible_out_rels,
                    )
                    dest_cache[cache_key] = rewritten_dest
                formatted_dest = f"<{rewritten_dest}>" if wrapped else rewritten_dest
                out.append(f"]({formatted_dest}{tail_part})")
                i = close_paren + 1
                continue

        out.append(ch)
        i += 1

    return "".join(out)


def rewrite_markdown_for_llms(
    body: str,
    *,
    page: Page,
    index: SiteIndex,
    config: Config,
    eligible_out_rels: set[PurePosixPath],
) -> str:
    """Rewrite internal links inside stripped Markdown ``body`` to point at ``.md`` copies."""
    if "](" not in body and "[[" not in body:
        return body

    lines = body.splitlines(keepends=True)
    out: list[str] = []
    fence_char: str | None = None
    fence_len = 0
    dest_cache: dict[tuple[bool, str], str] = {}
    page_copy_rel = _md_copy_rel(page)
    copy_dir = (
        "." if page_copy_rel.parent == PurePosixPath(".") else page_copy_rel.parent.as_posix()
    )

    for raw_line in lines:
        stripped = raw_line.lstrip(" ")
        indent = len(raw_line) - len(stripped)
        if fence_char is None:
            if indent <= 3 and stripped.startswith(("```", "~~~")):
                ch = stripped[0]
                run = 0
                while run < len(stripped) and stripped[run] == ch:
                    run += 1
                if not (ch == "`" and "`" in stripped[run:]):
                    fence_char = ch
                    fence_len = run
                    out.append(raw_line)
                    continue
        else:
            out.append(raw_line)
            if indent <= 3 and stripped.startswith(fence_char):
                run = 0
                while run < len(stripped) and stripped[run] == fence_char:
                    run += 1
                if run >= fence_len and stripped[run:].strip() == "":
                    fence_char = None
                    fence_len = 0
            continue

        if "](" not in raw_line and "[[" not in raw_line:
            out.append(raw_line)
            continue

        out.append(
            _rewrite_line_links(
                raw_line,
                source_page=page,
                index=index,
                config=config,
                eligible_out_rels=eligible_out_rels,
                dest_cache=dest_cache,
                copy_dir=copy_dir,
            )
        )

    return "".join(out)


def build_llms_outputs(
    site: Site,
    *,
    raw_bodies: dict[PurePosixPath, str] | None = None,
    index: SiteIndex | None = None,
    cached_rewritten: dict[str, str] | None = None,
    rewritten_out: dict[str, str] | None = None,
) -> LlmsOutputs | None:
    """Build ``llms.txt``, optional ``llms-full.txt``, and stripped ``<page>.md`` copies."""
    config = site.config
    if not config.llms.enabled:
        return None

    sections = _collect_eligible_sections(site)
    eligible_pages = [p for _, sec_pages in sections for p in sec_pages]
    eligible_out_rels = {p.out_rel for p in eligible_pages}

    # 1. Build llms.txt
    summary = " ".join(config.description.split())
    if not summary:
        summary = f"Documentation for {config.site_title}."

    txt_lines: list[str] = [f"# {config.site_title}", "", f"> {summary}"]
    md_url_cache: dict[PurePosixPath, tuple[PurePosixPath, str]] = {}
    for sec_title, sec_pages in sections:
        txt_lines.extend(["", f"## {sec_title}", ""])
        for page in sec_pages:
            md_rel_str = _md_copy_rel_str(page.out_rel.as_posix())
            md_rel = PurePosixPath(md_rel_str)
            url = _llms_url_str(config, md_rel_str)
            md_url_cache[page.rel] = (md_rel, url)
            desc = extract_meta_description(page, "")
            if desc:
                txt_lines.append(f"- [{page.title}]({url}): {desc}")
            else:
                txt_lines.append(f"- [{page.title}]({url})")

    llms_txt = "\n".join(txt_lines).rstrip() + "\n"

    # 2. Build clean stripped & rewritten <page>.md copies + llms-full.txt sections
    md_copies: list[tuple[PurePosixPath, str]] = []
    full_chunks: list[str] = []
    want_full = config.llms.full != "false"
    auto_limit = config.llms.max_full_bytes if config.llms.full == "auto" else None
    full_bytes_est = 0
    full_exceeded = False

    for page in eligible_pages:
        rel_str = page.rel.as_posix()
        if cached_rewritten is not None and rel_str in cached_rewritten:
            rewritten = cached_rewritten[rel_str]
        else:
            if index is None:
                index = build_index(site)
            if raw_bodies is not None and page.rel in raw_bodies:
                body_text = raw_bodies[page.rel]
            else:
                raw_text = page.src.read_bytes().decode("utf-8-sig", errors="replace")
                _, body_text, _, _ = split_front_matter(
                    raw_text, max_bytes=config.max_front_matter_bytes
                )

            rewritten = rewrite_markdown_for_llms(
                body_text,
                page=page,
                index=index,
                config=config,
                eligible_out_rels=eligible_out_rels,
            )
            if rewritten and not rewritten.endswith("\n"):
                rewritten += "\n"
        if rewritten_out is not None:
            rewritten_out[rel_str] = rewritten

        md_rel, url = md_url_cache[page.rel]
        md_copies.append((md_rel, rewritten))

        if want_full and not full_exceeded:
            chunk_body = rewritten.strip()
            chunk = (
                f"# {page.title}\nSource: {url}\n\n{chunk_body}"
                if chunk_body
                else f"# {page.title}\nSource: {url}"
            )
            if auto_limit is not None:
                chunk_len = len(chunk) if chunk.isascii() else len(chunk.encode("utf-8"))
                full_bytes_est += chunk_len + 7
                if full_bytes_est > auto_limit:
                    full_exceeded = True
                    full_chunks.clear()
                    continue
            full_chunks.append(chunk)

    llms_full_txt: str | None = None
    if want_full and not full_exceeded:
        candidate_full = "\n\n---\n\n".join(full_chunks).rstrip() + "\n" if full_chunks else ""
        if config.llms.full == "true" or (
            auto_limit is not None and len(candidate_full.encode("utf-8")) <= auto_limit
        ):
            llms_full_txt = candidate_full

    return LlmsOutputs(
        llms_txt=llms_txt,
        llms_full_txt=llms_full_txt,
        md_copies=tuple(md_copies),
    )
