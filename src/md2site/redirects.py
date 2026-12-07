"""Redirect HTML stub renderer and Netlify _redirects generator."""

from __future__ import annotations

import html
from collections.abc import Sequence

from md2site.aliases import RedirectEntry
from md2site.config import Config
from md2site.paths import rel_url


def render_redirect_stub(entry: RedirectEntry, config: Config) -> str:
    """Render a deterministic ``file://``-friendly meta-refresh HTML redirect stub."""
    target_page = entry.target_page
    rel_target = rel_url(entry.stub_out_rel, target_page.out_rel)
    rel_escaped = html.escape(rel_target, quote=True)
    title_escaped = html.escape(target_page.title)
    lang_escaped = html.escape(config.lang or "en", quote=True)

    canonical_tag = ""
    site_url = config.site_url.strip()
    if site_url:
        canon = f"{site_url}{target_page.out_rel.as_posix()}"
        canonical_tag = f'  <link rel="canonical" href="{html.escape(canon, quote=True)}" />\n'

    return (
        "<!doctype html>\n"
        f'<html lang="{lang_escaped}">\n'
        "<head>\n"
        '  <meta charset="utf-8" />\n'
        '  <meta name="robots" content="noindex" />\n'
        f'  <meta http-equiv="refresh" content="0; url={rel_escaped}" />\n'
        f"{canonical_tag}"
        f"  <title>Redirecting to {title_escaped}</title>\n"
        "</head>\n"
        "<body>\n"
        f'  <p>Redirecting to <a href="{rel_escaped}">{title_escaped}</a>...</p>\n'
        "</body>\n"
        "</html>\n"
    )


def render_netlify_redirects(entries: Sequence[RedirectEntry]) -> str:
    """Render deterministic sorted Netlify ``_redirects`` rules (``/old /new 301``)."""
    lines: list[str] = []
    seen: set[tuple[str, str]] = set()
    for entry in entries:
        src = entry.source_path
        dst = f"/{entry.target_page.out_rel.as_posix()}"
        if src == dst or (src, dst) in seen:
            continue
        seen.add((src, dst))
        lines.append(f"{src} {dst} 301")
    lines.sort()
    return "\n".join(lines) + ("\n" if lines else "")
