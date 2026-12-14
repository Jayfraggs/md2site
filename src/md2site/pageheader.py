"""Page header metadata box, source file chips, prompt panel, and staleness checks."""

from __future__ import annotations

import html
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from md2site.config import Config
from md2site.diagnostics import MD2S002, MD2S007, MD2S009, MD2S010, MD2S021, MD2S026
from md2site.model import AssetCopy, Diagnostic, Page
from md2site.paths import quote_posix_path, rel_url

_STATUS_VARIANTS: dict[str, str] = {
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

_LINE_RANGE_RE = re.compile(r"^(.+?):(\d+)(?:-(\d+))?$")
_ISO_DATE_PREFIX_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}(?::\d{2})?.*)?)?$")


@dataclass(frozen=True, slots=True)
class FileChip:
    """Resolved source file chip ready for HTML rendering."""

    label: str
    href: str | None
    remote_href: str | None = None
    missing: bool = False


def status_badge_variant(status: str) -> str:
    """Map a front-matter ``status`` string onto a badge variant name."""
    return _STATUS_VARIANTS.get(status.strip().lower(), "neutral")


def parse_iso_date(value: Any) -> tuple[date | None, str, str]:
    """Parse an ISO date or datetime into ``(date_obj, datetime_attr, display_text)``."""
    if isinstance(value, datetime):
        d = value.date()
        iso = value.isoformat()
        return d, iso, d.isoformat()
    if isinstance(value, date):
        iso = value.isoformat()
        return value, iso, iso
    if not isinstance(value, str):
        text = str(value).strip()
        return None, text, text

    raw = value.strip()
    m = _ISO_DATE_PREFIX_RE.match(raw)
    if not m:
        return None, raw, raw
    date_part = m.group(1)
    try:
        parsed_d = date.fromisoformat(date_part)
    except ValueError:
        return None, raw, raw
    return parsed_d, raw, raw


def resolve_build_date(config: Config) -> date | None:
    """Resolve deterministic build date from ``config.build_date`` or ``SOURCE_DATE_EPOCH``."""
    if config.build_date:
        d, _, _ = parse_iso_date(config.build_date)
        return d
    epoch_raw = os.environ.get("SOURCE_DATE_EPOCH", "").strip()
    if epoch_raw:
        try:
            ts = int(epoch_raw)
        except ValueError:
            return None
        return datetime.fromtimestamp(ts, tz=UTC).date()
    return None


def find_frontmatter_list_lines(raw_text: str, keys: tuple[str, ...]) -> list[int]:
    """Return 1-based file line numbers for list items under ``keys`` in front matter."""
    lines = raw_text.splitlines()
    if not lines:
        return []
    delim = lines[0].strip()
    if delim not in ("---", "+++"):
        return []

    end_idx = -1
    for i in range(1, len(lines)):
        if lines[i].strip() == delim:
            end_idx = i
            break
    if end_idx == -1:
        return []

    target_prefixes = tuple(f"{k}:" for k in keys)
    target_toml = tuple(f"{k} =" for k in keys)
    in_key = False
    key_indent = 0
    found_lines: list[int] = []

    for idx in range(1, end_idx):
        raw_ln = lines[idx]
        stripped = raw_ln.lstrip(" \t")
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw_ln) - len(stripped)

        if in_key:
            if indent <= key_indent and not stripped.startswith("-"):
                in_key = False
            elif stripped.startswith("- ") or stripped == "-":
                found_lines.append(idx + 1)
                continue
            elif delim == "+++":
                if stripped.startswith("]"):
                    in_key = False
                else:
                    found_lines.append(idx + 1)
                continue

        if stripped.startswith(target_prefixes) or (
            delim == "+++" and stripped.startswith(target_toml)
        ):
            in_key = True
            key_indent = indent
            after = stripped.split(":", 1)[1] if ":" in stripped else stripped.split("=", 1)[1]
            after_s = after.strip()
            if after_s.startswith("[") and after_s.endswith("]"):
                inner = after_s[1:-1].strip()
                if inner:
                    count = len(inner.split(","))
                    found_lines.extend([idx + 1] * count)
                in_key = False

    return found_lines


def _split_entry_line_range(entry: str) -> tuple[str, int | None, int | None]:
    m = _LINE_RANGE_RE.match(entry.strip())
    if not m:
        return entry.strip(), None, None
    path_part = m.group(1)
    start_ln = int(m.group(2))
    end_ln = int(m.group(3)) if m.group(3) else None
    return path_part, start_ln, end_ln


def _build_remote_source_url(
    config: Config,
    repo_rel: PurePosixPath,
    start_ln: int | None,
    end_ln: int | None,
) -> str | None:
    if not config.remote_repo_url:
        return None
    base = config.remote_repo_url.rstrip("/")
    branch = config.remote_branch or "main"
    url = f"{base}/blob/{branch}/{quote_posix_path(repo_rel)}"
    if start_ln is not None:
        url += f"#L{start_ln}"
        if end_ln is not None and end_ln != start_ln:
            url += f"-L{end_ln}"
    return url


def resolve_file_chip(
    entry: str,
    *,
    page: Page,
    config: Config,
    line_no: int | None,
    diagnostics: list[Diagnostic],
    assets_out: list[AssetCopy] | None = None,
    seen_assets: set[PurePosixPath] | None = None,
    repo_root_resolved: Path | None = None,
) -> FileChip:
    """Resolve a ``path[:line[-line]]`` entry into a ``FileChip`` with diagnostics."""
    raw_path, start_ln, end_ln = _split_entry_line_range(entry)
    norm_path = raw_path.replace("\\", "/").strip()
    page_rel_str = page.rel.as_posix()

    if not norm_path or norm_path.startswith("/") or (len(norm_path) >= 2 and norm_path[1] == ":"):
        diagnostics.append(
            Diagnostic(
                level="warning",
                code=MD2S007,
                file=page_rel_str,
                line=line_no,
                message=f"Source path {entry!r} escapes repository root",
                target=entry,
            )
        )
        return FileChip(label=entry, href=None, missing=True)

    root_res = repo_root_resolved or config.repo_root.resolve()
    docs_res = config.docs_dir.resolve()

    cand_repo = (root_res / norm_path).resolve()
    try:
        cand_repo.relative_to(root_res)
    except ValueError:
        diagnostics.append(
            Diagnostic(
                level="warning",
                code=MD2S007,
                file=page_rel_str,
                line=line_no,
                message=f"Source path {entry!r} escapes repository root",
                target=entry,
            )
        )
        return FileChip(label=entry, href=None, missing=True)

    target_file: Path | None = None
    in_docs = False
    if cand_repo.is_file():
        target_file = cand_repo
        try:
            cand_repo.relative_to(docs_res)
            in_docs = True
        except ValueError:
            in_docs = False
    elif docs_res != root_res:
        cand_docs = (docs_res / norm_path).resolve()
        try:
            cand_docs.relative_to(root_res)
        except ValueError:
            diagnostics.append(
                Diagnostic(
                    level="warning",
                    code=MD2S007,
                    file=page_rel_str,
                    line=line_no,
                    message=f"Source path {entry!r} escapes repository root",
                    target=entry,
                )
            )
            return FileChip(label=entry, href=None, missing=True)
        if cand_docs.is_file():
            target_file = cand_docs
            try:
                cand_docs.relative_to(docs_res)
                in_docs = True
            except ValueError:
                in_docs = False

    if target_file is None:
        diagnostics.append(
            Diagnostic(
                level="warning",
                code=MD2S002,
                file=page_rel_str,
                line=line_no,
                message=f"Missing source file referenced in header: {raw_path}",
                target=raw_path,
            )
        )
        return FileChip(label=entry, href=None, missing=True)

    repo_rel = PurePosixPath(target_file.relative_to(root_res).as_posix())
    if in_docs:
        docs_rel = PurePosixPath(target_file.relative_to(docs_res).as_posix())
        if assets_out is not None and (seen_assets is None or docs_rel not in seen_assets):
            assets_out.append(AssetCopy(src=target_file, dest_rel=docs_rel))
            if seen_assets is not None:
                seen_assets.add(docs_rel)
        rel_href = rel_url(page.out_rel, docs_rel)
    else:
        out_parent = (config.output_dir.resolve() / page.out_rel).parent
        try:
            rel_str = Path(os.path.relpath(target_file, out_parent)).as_posix()
            rel_href = quote_posix_path(PurePosixPath(rel_str))
        except ValueError:
            rel_href = target_file.as_uri()

    remote_href = _build_remote_source_url(config, repo_rel, start_ln, end_ln)
    editor_href = f"{config.editor_scheme}://file/{target_file.as_posix()}"
    if start_ln is not None:
        editor_href += f":{start_ln}"

    mode = config.source_link_mode
    if mode == "editor":
        return FileChip(label=entry, href=editor_href, remote_href=remote_href)
    if mode == "remote":
        if remote_href is None:
            diagnostics.append(
                Diagnostic(
                    level="warning",
                    code=MD2S010,
                    file=page_rel_str,
                    line=line_no,
                    message="source_link_mode is 'remote' but remote_repo_url is empty",
                    target=entry,
                )
            )
            return FileChip(label=entry, href=rel_href)
        return FileChip(label=entry, href=remote_href)
    if mode == "auto":
        return FileChip(label=entry, href=rel_href, remote_href=remote_href)
    # "relative": path only, never a #L fragment
    return FileChip(label=entry, href=rel_href)


def render_file_chips_html(chips: Sequence[FileChip]) -> str:
    """Render ``<ul class="file-chips">...</ul>`` for resolved ``FileChip`` items."""
    items: list[str] = ['<ul class="file-chips">']
    for chip in chips:
        label_esc = html.escape(chip.label)
        if chip.missing or chip.href is None:
            items.append(f'<li><span class="file-chip" data-missing="true">{label_esc}</span></li>')
        else:
            href_esc = html.escape(chip.href, quote=True)
            remote_attr = (
                f' data-remote="{html.escape(chip.remote_href, quote=True)}"'
                if chip.remote_href
                else ""
            )
            items.append(
                f'<li><a class="file-chip" href="{href_esc}"{remote_attr}>{label_esc}</a></li>'
            )
    items.append("</ul>")
    return "".join(items)


def _truncate_prompt_bytes(prompt_text: str, max_bytes: int) -> tuple[str, bool]:
    raw_bytes = prompt_text.encode("utf-8")
    if max_bytes <= 0 or len(raw_bytes) <= max_bytes:
        return prompt_text, False
    cut = raw_bytes[:max_bytes].decode("utf-8", errors="ignore")
    last_nl = cut.rfind("\n")
    if last_nl > 0:
        cut = cut[:last_nl]
    return cut.rstrip("\n") + "\n(truncated)", True


def _render_pr_dd(pr_val: Any, config: Config) -> str:
    raw = str(pr_val).strip()
    if not raw:
        return ""
    if raw.startswith(("https://", "http://")):
        esc = html.escape(raw, quote=True)
        return f'<a href="{esc}" target="_blank" rel="noopener">{html.escape(raw)}</a>'
    num_str = raw.lstrip("#")
    if num_str.isdigit() and config.remote_repo_url:
        href = f"{config.remote_repo_url.rstrip('/')}/pull/{num_str}"
        return (
            f'<a href="{html.escape(href, quote=True)}" target="_blank" rel="noopener">'
            f"#{html.escape(num_str)}</a>"
        )
    return html.escape(raw)


def build_page_header_html(
    page: Page,
    config: Config,
    *,
    diagnostics: list[Diagnostic],
    copy_markdown_enabled: bool,
    assets_out: list[AssetCopy] | None = None,
    seen_assets: set[PurePosixPath] | None = None,
    build_date: date | None = None,
    missing_build_date_warned: list[bool] | None = None,
    repo_root_resolved: Path | None = None,
    raw_text: str | None = None,
) -> str:
    """Build provenance header HTML (copy button, meta box, prompt panel) for ``page``."""
    meta = page.meta
    page_rel_str = page.rel.as_posix()
    rows: list[tuple[str, str]] = []

    status_val = meta.get("status")
    stale_badge = False

    gen_at_val = meta.get("generated_at")
    stale_after_val = meta.get("stale_after")
    if gen_at_val is not None and stale_after_val is not None:
        if build_date is None:
            if missing_build_date_warned is not None and not missing_build_date_warned[0]:
                missing_build_date_warned[0] = True
                diagnostics.append(
                    Diagnostic(
                        level="info",
                        code=MD2S026,
                        file=page_rel_str,
                        line=1,
                        message=(
                            "Staleness checks skipped: no build_date config "
                            "or SOURCE_DATE_EPOCH set"
                        ),
                    )
                )
        else:
            gen_d, _, _ = parse_iso_date(gen_at_val)
            try:
                days = float(stale_after_val)
            except (TypeError, ValueError):
                days = -1.0
            if gen_d is not None and days >= 0 and (build_date - gen_d).days > days:
                stale_badge = True
                diagnostics.append(
                    Diagnostic(
                        level="info",
                        code=MD2S026,
                        file=page_rel_str,
                        line=1,
                        message=(
                            f"Page is stale (generated_at {gen_d.isoformat()} + "
                            f"{int(days)}d < build_date {build_date.isoformat()})"
                        ),
                    )
                )

    if isinstance(status_val, str) and status_val.strip():
        st_clean = status_val.strip()
        variant = status_badge_variant(st_clean)
        badge_html = f'<span class="badge badge-{variant}">{html.escape(st_clean)}</span>'
        if stale_badge:
            badge_html += ' <span class="badge badge-warning">stale</span>'
        rows.append(("Status", badge_html))
    elif stale_badge:
        rows.append(("Status", '<span class="badge badge-warning">stale</span>'))

    owner_val = meta.get("owner") if meta.get("owner") is not None else meta.get("author")
    if isinstance(owner_val, str) and owner_val.strip():
        rows.append(("Owner", html.escape(owner_val.strip())))

    for key, label in (("date", "Date"), ("updated", "Updated")):
        val = meta.get(key)
        if val is not None and str(val).strip():
            d_obj, dt_attr, disp = parse_iso_date(val)
            if d_obj is not None:
                rows.append(
                    (
                        label,
                        f'<time datetime="{html.escape(dt_attr, quote=True)}">'
                        f"{html.escape(disp)}</time>",
                    )
                )
            else:
                diagnostics.append(
                    Diagnostic(
                        level="info",
                        code=MD2S009,
                        file=page_rel_str,
                        line=1,
                        message=f"Non-ISO {key} value {disp!r}; rendered as plain text",
                        target=disp,
                    )
                )
                rows.append((label, html.escape(disp)))

    branch_val = meta.get("branch")
    if isinstance(branch_val, str) and branch_val.strip():
        rows.append(("Branch", f"<code>{html.escape(branch_val.strip())}</code>"))

    commit_val = meta.get("commit")
    if isinstance(commit_val, str) and commit_val.strip():
        full_c = commit_val.strip()
        short_c = full_c[:12]
        rows.append(
            (
                "Commit",
                f'<code title="{html.escape(full_c, quote=True)}">{html.escape(short_c)}</code>',
            )
        )

    pr_val = meta.get("pr")
    if pr_val is not None and str(pr_val).strip():
        pr_html = _render_pr_dd(pr_val, config)
        if pr_html:
            rows.append(("PR", pr_html))

    gen_by = meta.get("generated_by")
    if isinstance(gen_by, str) and gen_by.strip():
        rows.append(("Generated by", html.escape(gen_by.strip())))

    if gen_at_val is not None and str(gen_at_val).strip():
        d_obj, dt_attr, disp = parse_iso_date(gen_at_val)
        if d_obj is not None:
            rows.append(
                (
                    "Generated at",
                    f'<time datetime="{html.escape(dt_attr, quote=True)}">'
                    f"{html.escape(disp)}</time>",
                )
            )
        else:
            rows.append(("Generated at", html.escape(disp)))

    sources_raw = meta.get("sources") if meta.get("sources") is not None else meta.get("files_read")
    if isinstance(sources_raw, (list, tuple)) and sources_raw:
        line_nums: list[int] = []
        if raw_text is not None:
            line_nums = find_frontmatter_list_lines(raw_text, ("sources", "files_read"))
        elif page.src.is_file():
            try:
                line_nums = find_frontmatter_list_lines(
                    page.src.read_text(encoding="utf-8"), ("sources", "files_read")
                )
            except OSError:
                line_nums = []
        chips: list[FileChip] = []
        for idx_s, item in enumerate(sources_raw):
            entry = str(item).strip()
            if not entry:
                continue
            ln = line_nums[idx_s] if idx_s < len(line_nums) else 1
            chips.append(
                resolve_file_chip(
                    entry,
                    page=page,
                    config=config,
                    line_no=ln,
                    diagnostics=diagnostics,
                    assets_out=assets_out,
                    seen_assets=seen_assets,
                    repo_root_resolved=repo_root_resolved,
                )
            )
        if chips:
            rows.append(("Files read", render_file_chips_html(chips)))

    parts: list[str] = []
    if copy_markdown_enabled:
        page.needs.add("components-js")
        md_key_esc = html.escape(page.out_rel.as_posix(), quote=True)
        parts.append(
            f'<button class="copy-markdown" type="button" data-md-key="{md_key_esc}" hidden>'
            "Copy as Markdown</button>"
        )

    if rows:
        dl_items = "".join(f"<dt>{html.escape(k)}</dt><dd>{v}</dd>" for k, v in rows)
        parts.append(f'<div class="page-meta-box"><dl class="page-meta">{dl_items}</dl></div>')

    prompt_val = meta.get("prompt")
    if isinstance(prompt_val, str) and prompt_val.strip():
        page.needs.add("components-js")
        prompt_text, truncated = _truncate_prompt_bytes(
            prompt_val.rstrip("\n"), config.prompt_max_bytes
        )
        if truncated:
            diagnostics.append(
                Diagnostic(
                    level="info",
                    code=MD2S021,
                    file=page_rel_str,
                    line=1,
                    message=f"Front-matter prompt truncated to {config.prompt_max_bytes} bytes",
                    target="prompt",
                )
            )
        open_attr = " open" if bool(meta.get("prompt_open", False)) else ""
        parts.append(
            f'<details class="prompt-panel"{open_attr}>'
            "<summary>The prompt</summary>"
            f'<pre class="prompt-text">{html.escape(prompt_text)}</pre>'
            '<button class="copy-prompt" type="button" hidden>Copy prompt</button>'
            "</details>"
        )

    if not parts:
        return ""
    if (
        copy_markdown_enabled
        and not rows
        and not (isinstance(prompt_val, str) and prompt_val.strip())
    ):
        return parts[0]
    return "\n".join(parts)
