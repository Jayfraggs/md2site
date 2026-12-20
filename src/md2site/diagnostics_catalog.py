"""Single source of truth for all md2site diagnostic codes and generated docs tables."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DiagnosticSpec:
    """Authoritative metadata for a single diagnostic code."""

    code: str
    title: str
    level: str
    summary: str
    cause: str
    example: str
    fix: str
    fixable: bool
    since: str


MD2S001 = "MD2S001"
MD2S002 = "MD2S002"
MD2S003 = "MD2S003"
MD2S004 = "MD2S004"
MD2S005 = "MD2S005"
MD2S006 = "MD2S006"
MD2S007 = "MD2S007"
MD2S008 = "MD2S008"
MD2S009 = "MD2S009"
MD2S010 = "MD2S010"
MD2S011 = "MD2S011"
MD2S012 = "MD2S012"
MD2S013 = "MD2S013"
MD2S014 = "MD2S014"
MD2S015 = "MD2S015"
MD2S016 = "MD2S016"
MD2S017 = "MD2S017"
MD2S018 = "MD2S018"
MD2S019 = "MD2S019"
MD2S020 = "MD2S020"
MD2S021 = "MD2S021"
MD2S022 = "MD2S022"
MD2S023 = "MD2S023"
MD2S024 = "MD2S024"
MD2S025 = "MD2S025"
MD2S026 = "MD2S026"
MD2S027 = "MD2S027"
MD2S028 = "MD2S028"
MD2S029 = "MD2S029"
MD2S030 = "MD2S030"
MD2S031 = "MD2S031"

CATALOG: tuple[DiagnosticSpec, ...] = (
    DiagnosticSpec(
        code=MD2S001,
        title="Broken Markdown link",
        level="warning",
        summary="broken Markdown link (target .md not found)",
        cause=(
            "A Markdown link targets a `.md` page, clean-link path, directory index, "
            "or explicit `nav` entry that does not exist under `docs_dir`."
        ),
        example="[Setup](./setp.md)",
        fix=(
            "Update the link destination to an existing page (check `suggestion`), "
            "or create the missing Markdown file."
        ),
        fixable=True,
        since="0.1.0",
    ),
    DiagnosticSpec(
        code=MD2S002,
        title="Broken file or asset link",
        level="warning",
        summary="broken file/asset link",
        cause=(
            "A Markdown link, embed, or config `favicon` references a local asset "
            "or repository file that cannot be found on disk."
        ),
        example="![Diagram](./assets/archtecture.png)",
        fix="Correct the relative file/asset path (check `suggestion`) or add the missing file.",
        fixable=True,
        since="0.1.0",
    ),
    DiagnosticSpec(
        code=MD2S003,
        title="Ambiguous wikilink",
        level="warning",
        summary="ambiguous wikilink (resolved to nearest)",
        cause=(
            "A `[[wikilink]]` matches multiple pages with the same filename, title, or alias; "
            "md2site selected the nearest match in the directory tree."
        ),
        example="[[Overview]]",
        fix="Qualify the wikilink with its folder path (for example `[[guide/Overview]]`).",
        fixable=False,
        since="0.1.0",
    ),
    DiagnosticSpec(
        code=MD2S004,
        title="Unresolved wikilink",
        level="warning",
        summary="unresolved wikilink",
        cause=(
            "A `[[wikilink]]` or `![[embed]]` does not match any page filename, title, "
            "alias, or asset under `docs_dir`."
        ),
        example="[[Missing Note]]",
        fix="Create the target page or asset, or correct the wikilink spelling.",
        fixable=False,
        since="0.1.0",
    ),
    DiagnosticSpec(
        code=MD2S005,
        title="Broken heading anchor",
        level="warning",
        summary="broken anchor",
        cause=(
            "A link `#fragment` does not match any heading slug or explicit `{#id}` "
            "on the target (or current) page."
        ),
        example="[Install](./setup.md#instal)",
        fix="Match the target heading's generated slug or explicit `{#id}` (check `suggestion`).",
        fixable=True,
        since="0.1.0",
    ),
    DiagnosticSpec(
        code=MD2S006,
        title="Filename case mismatch",
        level="warning",
        summary="case mismatch (works here, breaks on case-sensitive FS)",
        cause=(
            "A local link matches a file only case-insensitively, which can appear to work "
            "on macOS/Windows but fails on Linux and case-sensitive static hosts."
        ),
        example="[Guide](./Guide.md)",
        fix="Match the exact filename and directory casing on disk (check `suggestion`).",
        fixable=True,
        since="0.1.0",
    ),
    DiagnosticSpec(
        code=MD2S007,
        title="Target escapes repo_root",
        level="warning",
        summary="target escapes repo_root",
        cause=(
            "A relative link climbs outside `repo_root`, so it cannot be resolved safely "
            "inside the repository."
        ),
        example="[Secret](../../../etc/passwd)",
        fix=(
            "Keep relative links inside `repo_root`, or configure `repo_root` or an `https://` URL."
        ),
        fixable=False,
        since="0.1.0",
    ),
    DiagnosticSpec(
        code=MD2S008,
        title="Output path collision",
        level="warning",
        summary="output path / slug collision",
        cause=(
            "Two source pages or assets map to the same output path (such as sibling "
            "`index.md` and `README.md`, Unicode NFC/NFD twins, or colliding asset paths)."
        ),
        example="guide/index.md + guide/README.md",
        fix="Rename or remove one of the colliding files so every output path is unique.",
        fixable=False,
        since="0.1.0",
    ),
    DiagnosticSpec(
        code=MD2S009,
        title="Invalid front matter or UTF-8",
        level="warning",
        summary="bad front matter",
        cause=(
            "Opening YAML front matter is unclosed, exceeds `max_front_matter_bytes`, "
            "uses unsupported YAML syntax, has invalid field types, or contains non-UTF-8 bytes."
        ),
        example="---\\ntitle: [unclosed\\n---",
        fix=(
            "Fix the YAML front-matter delimiters/subset syntax (`key: value`, lists) "
            "and UTF-8 encoding."
        ),
        fixable=False,
        since="0.1.0",
    ),
    DiagnosticSpec(
        code=MD2S010,
        title="Remote URL missing for source links",
        level="warning",
        summary="remote/auto mode without remote_repo_url",
        cause=(
            "`source_link_mode` is `remote` or `auto` with links pointing outside `docs_dir`, "
            "but `remote_repo_url` is not configured."
        ),
        example='source_link_mode: "remote", remote_repo_url: ""',
        fix=(
            "Set `remote_repo_url` in `md2site.config.json`, or switch `source_link_mode` "
            "to `relative`."
        ),
        fixable=False,
        since="0.1.0",
    ),
    DiagnosticSpec(
        code=MD2S011,
        title="Cross-filesystem repo link fallback",
        level="warning",
        summary="relative source_link_mode fell back across filesystems",
        cause=(
            "`output_dir` is on a different drive or filesystem from `repo_root`, "
            "so relative links to repo files fell back to `remote_repo_url` or `file:///` URIs."
        ),
        example="md2site build docs --out D:\\site",
        fix=(
            "Pass `--mode remote` with `remote_repo_url` set, or keep `output_dir` "
            "on the same drive."
        ),
        fixable=False,
        since="0.2.0",
    ),
    DiagnosticSpec(
        code=MD2S012,
        title="Ambiguous clean link",
        level="warning",
        summary="ambiguous clean link (both file and directory index exist)",
        cause=(
            "An extensionless clean link matches both `<name>.md` and `<name>/index.md`; "
            "`<name>.md` takes precedence."
        ),
        example="[Guide](/guide)",
        fix="Link explicitly to `./guide.md` or `./guide/` to remove ambiguity.",
        fixable=False,
        since="0.3.0",
    ),
    DiagnosticSpec(
        code=MD2S013,
        title="Duplicate explicit heading ID",
        level="warning",
        summary="duplicate explicit heading id ({#id} used twice on one page)",
        cause=(
            "The same explicit `{#id}` was declared on multiple headings on a single page; "
            "the first keeps the ID and later duplicates receive automatic slugs."
        ),
        example="## Setup {#cfg}\\n## Advanced {#cfg}",
        fix="Assign a distinct `{#id}` to each heading on the page.",
        fixable=False,
        since="0.3.0",
    ),
    DiagnosticSpec(
        code=MD2S014,
        title="Math expression exceeds max_length",
        level="warning",
        summary="math expression exceeds math.max_length (left as literal text)",
        cause=(
            "A TeX math block or inline span exceeds `math.max_length`, so md2site left it "
            "as escaped literal text instead of sending it to KaTeX."
        ),
        example="$... (> 4000 chars) ...$",
        fix="Split or shorten the expression, or increase `math.max_length` in config.",
        fixable=False,
        since="0.3.0",
    ),
    DiagnosticSpec(
        code=MD2S015,
        title="Unterminated container or nesting limit",
        level="warning",
        summary="unterminated container/admonition/tab block (auto-closed at end of document)",
        cause=(
            "A `:::` container reached end-of-file without a matching closing `:::` line, "
            "or block container nesting exceeded the depth cap."
        ),
        example="::: warning\\nUnclosed container body",
        fix="Add a closing `:::` line for every opened container and keep nesting bounded.",
        fixable=False,
        since="0.3.0",
    ),
    DiagnosticSpec(
        code=MD2S016,
        title="Skipped non-Markdown files",
        level="info",
        summary="doc-like files with unsupported extensions were skipped",
        cause=(
            "Files with doc-like extensions such as `.mdx`, `.rst`, `.adoc`, or `.txt` were "
            "found under `docs_dir` and skipped rather than rendered as HTML pages."
        ),
        example="89 .mdx files were not built",
        fix="Convert files to `.md` or add them to `exclude` if intentionally omitted.",
        fixable=False,
        since="0.4.0",
    ),
    DiagnosticSpec(
        code=MD2S017,
        title="Include error",
        level="warning",
        summary="missing include target, anchor error, path escape, cap exceeded, or include cycle",
        cause=(
            "An `{{#include}}`, `{{#rustdoc_include}}`, `{{#playground}}`, or `--8<--` directive "
            "targeted a missing file, invalid range or anchor, path escaping `repo_root`, exceeded "
            "depth or byte limits, or formed an include cycle."
        ),
        example="{{#include snippets/missing.rs}}",
        fix=(
            "Fix the include path, line range, or `ANCHOR:` name, keep includes inside allowed "
            "roots, and break cycles or raise `includes.max_depth` / `includes.max_bytes`."
        ),
        fixable=False,
        since="0.4.0",
    ),
    DiagnosticSpec(
        code=MD2S018,
        title="External link problem",
        level="warning",
        summary="external http(s) link is broken, redirected, or could not be verified",
        cause=(
            "`md2site check --external` found an `http(s)` link that returned 404/410 or another "
            "error status, timed out, failed DNS or TLS, looped, or redirected permanently "
            "(`info`), or could not be verified (401/403/429, private address; `info`)."
        ),
        example="[Docs](https://example.com/gone)",
        fix=(
            "Update the URL (check `suggestion` for permanent redirects; safe ones are applied by "
            "`md2site fix --external --write`), remove the link, or add it to "
            "`external_check.ignore`."
        ),
        fixable=True,
        since="0.4.0",
    ),
    DiagnosticSpec(
        code=MD2S019,
        title="Alias or redirect collision",
        level="warning",
        summary="two pages claim the same URL path or an alias shadows a real page",
        cause=(
            "Multiple pages declare the same `permalink`, `slug`, `url`, `aliases`, or "
            "`redirect_from` path, or a declared alias collides with an existing page's output URL."
        ),
        example="permalink: /docs/setup/ declared by two pages",
        fix="Assign unique alias/permalink values or remove colliding `redirect_from` entries.",
        fixable=False,
        since="0.4.0",
    ),
    DiagnosticSpec(
        code=MD2S020,
        title="Navigation-import entry not found",
        level="warning",
        summary="imported navigation entry target was not found",
        cause=(
            "An imported navigation entry in `SUMMARY.md`, `mkdocs.yml`, or `_sidebar.md` "
            "pointed to a page that does not exist (or was a draft/duplicate/malformed entry)."
        ),
        example="- Ghost: ghost.md",
        fix=(
            "Update the target path in your navigation file (check `suggestion`), create the "
            "missing Markdown page, or remove the stale nav entry."
        ),
        fixable=False,
        since="0.4.0",
    ),
    DiagnosticSpec(
        code=MD2S021,
        title="Dropped disallowed attribute or raw HTML",
        level="info",
        summary="unsafe or disallowed attribute or HTML construct dropped by allowlist/sanitizer",
        cause=(
            "An attribute list contained an attribute blocked by `attr_allowlist`, or raw HTML "
            "authored in Markdown contained disallowed elements, event handlers, inline `style`, "
            'or unsafe URLs under `html_policy: "sanitize"`.'
        ),
        example='[Link](page.md){ onclick="alert(1)" } or <script>…</script>',
        fix=(
            "Remove unsafe attributes/elements, add safe attribute names to `attr_allowlist`, "
            "or switch `html_policy` if raw HTML is intentionally trusted."
        ),
        fixable=False,
        since="0.4.0",
    ),
    DiagnosticSpec(
        code=MD2S022,
        title="Stale or invalid suppression / baseline",
        level="info",
        summary="suppression rule, inline tag, or baseline entry is unused, unmatched, or invalid",
        cause=(
            "An entry in config `ignore` matches no diagnostics or lacks a `reason`, an inline "
            "`<!-- md2site-ignore-start -->`/`-end` comment is unmatched, or an entry in "
            "`md2site-baseline.json` no longer matches any emitted diagnostic."
        ),
        example="Unused ignore rule for MD2S005 in md2site.config.json",
        fix=(
            "Remove stale `ignore` entries, add a non-empty `reason`, pair `-start`/`-end` "
            "comments, or run `md2site check --update-baseline` to refresh the baseline."
        ),
        fixable=False,
        since="0.4.0",
    ),
    DiagnosticSpec(
        code=MD2S023,
        title="Remote resource reference",
        level="info",
        summary="page or artifact references a remote resource (breaks offline promise)",
        cause=(
            "A page or HTML artifact includes a `<script>`, `<link>`, `<img>`, or `<iframe>` "
            "pointing to a remote host, which will not load offline."
        ),
        example='<link rel="stylesheet" href="https://cdn.example.com/app.css">',
        fix="Vendor or copy the resource into `docs/` and reference it with a relative path.",
        fixable=False,
        since="0.5.0",
    ),
    DiagnosticSpec(
        code=MD2S024,
        title="Chart configuration or data error",
        level="warning",
        summary="invalid chart block configuration or data",
        cause=(
            "A ```` ```chart ```` fenced block specifies an unknown chart type, "
            "contains non-numeric data values, is malformed CSV/JSON, "
            "or exceeds `charts.max_points`."
        ),
        example="```chart type=bar\\nlabel,val\\nA,not-a-number\\n```",
        fix=(
            "Use a supported chart type (`bar`, `hbar`, `line`, `sparkline`) "
            "with valid numeric data."
        ),
        fixable=False,
        since="0.5.0",
    ),
    DiagnosticSpec(
        code=MD2S025,
        title="Component misuse",
        level="warning",
        summary="component block structure or content is invalid",
        cause=(
            "A component container (`::: tldr`, `::: steps`, `::: compare`, `::: timeline`, "
            "`::: cards`, `::: stats`, or `::: gallery`) is empty or lacks the expected "
            "inner structure."
        ),
        example="::: steps\\nNot an ordered list\\n:::",
        fix="Match the component's documented Markdown structure (see `md2site components`).",
        fixable=False,
        since="0.5.0",
    ),
    DiagnosticSpec(
        code=MD2S026,
        title="Stale page",
        level="info",
        summary="page exceeds its stale_after age relative to build_date",
        cause=(
            "A page declares both `generated_at` and `stale_after` (days) in front matter, "
            "and `build_date` (or `SOURCE_DATE_EPOCH`) is older than `generated_at + stale_after`."
        ),
        example="generated_at: 2025-01-01\\nstale_after: 30",
        fix="Review and refresh the page content, then update `generated_at`.",
        fixable=False,
        since="0.5.0",
    ),
    DiagnosticSpec(
        code=MD2S027,
        title="HTML asset or skipped artifact",
        level="info",
        summary="HTML file kept as plain asset or artifact skipped",
        cause=(
            "One or more `.html` files in `docs/` were not selected as artifact pages "
            "(kept as plain assets), or a selected artifact was skipped because it exceeded "
            "`artifacts.max_bytes` or failed parsing."
        ),
        example="docs/plain.html (not under artifacts.paths and no md2site:artifact meta)",
        fix=(
            'Add the path to `artifacts.paths` or `<meta name="md2site:artifact" content="true">`.'
        ),
        fixable=False,
        since="0.5.0",
    ),
    DiagnosticSpec(
        code=MD2S028,
        title="Low theme token contrast",
        level="info",
        summary="Theme token pair is below its required WCAG contrast ratio",
        cause=(
            "A theme token foreground/background pair (from `theme.*`, `custom.css`, "
            "`extra_css`, or `design_system.pairs`) falls below the required WCAG contrast "
            "ratio (4.5:1 for text, 3.0:1 for graphics/borders)."
        ),
        example="text-primary/bg-primary in dark mode: 3.12:1 < 4.50:1",
        fix=(
            "Use the suggested passing colour from the diagnostic message, or adjust "
            "`design_system.contrast_policy` (`off` / `info` / `warn`)."
        ),
        fixable=False,
        since="0.6.0",
    ),
    DiagnosticSpec(
        code=MD2S029,
        title="Widget error",
        level="warning",
        summary="Invalid widget parameter, height, source size, or whole-document body",
        cause=(
            "A ```widget fence has an unknown/invalid parameter, height outside 120-1200 px, "
            "missing or oversized `src`, or a full HTML document instead of an HTML fragment."
        ),
        example="```widget height=9999 unknown=1",
        fix=(
            "Fix the fence attributes and keep the widget body an HTML fragment within "
            "`widgets.max_source_kb`; use an HTML artifact page for full documents."
        ),
        fixable=False,
        since="0.6.0",
    ),
    DiagnosticSpec(
        code=MD2S030,
        title="Interactive feature disabled or advisory",
        level="info",
        summary="Widget rendered as code or unsupported API / unresolvable token noticed",
        cause=(
            "Widgets are disabled by `widgets.enabled`, `html_policy` (`sanitize`/`escape`), "
            "or `csp: true`; or widget code/CSS uses an unsupported API (`localStorage`, "
            "`fetch`, `<form>` without `permissions=forms`, remote URL) or unresolvable "
            "CSS `var()`."
        ),
        example="fetch('/api') inside a ```widget block under html_policy: sanitize",
        fix=(
            "Use the `md2site` widget SDK (`setState`/`export`) instead of storage/network APIs, "
            "or enable `html_policy: allow` if widgets are intentionally trusted."
        ),
        fixable=False,
        since="0.6.0",
    ),
    DiagnosticSpec(
        code=MD2S031,
        title="Deprecated configuration key or value",
        level="info",
        summary="Deprecated configuration key or value is still accepted",
        cause=(
            "A configuration key or value in `md2site.config.json` is deprecated and will be "
            "removed in a future major release."
        ),
        example='{"allow_html": true} (replaced by html_policy)',
        fix="Replace the deprecated key or value with the replacement named in the diagnostic.",
        fixable=False,
        since="0.6.0",
    ),
)

CATALOG_BY_CODE: dict[str, DiagnosticSpec] = {spec.code: spec for spec in CATALOG}
ALL_CODES: tuple[str, ...] = tuple(spec.code for spec in CATALOG)
CODE_DESCRIPTIONS: dict[str, str] = {spec.code: spec.summary for spec in CATALOG}


def render_readme_diagnostics_table() -> str:
    """Render the concise diagnostics summary table for ``README.md``."""
    lines = [
        "| Code | Meaning | Fixable | Since |",
        "|---|---|---|---|",
    ]
    for spec in CATALOG:
        fixable = "yes" if spec.fixable else "no"
        lines.append(f"| `{spec.code}` | {spec.summary} | {fixable} | {spec.since} |")
    return "\n".join(lines)


def render_skill_diagnostics_table() -> str:
    """Render the compact diagnostics cheat-sheet table for ``SKILL.md``."""
    lines = [
        "| Code | Meaning | Usual fix |",
        "|---|---|---|",
    ]
    for spec in CATALOG:
        lines.append(f"| `{spec.code}` | {spec.title} | {spec.fix} |")
    return "\n".join(lines)


def render_diagnostics_markdown() -> str:
    """Generate the full ``docs/diagnostics.md`` reference page from ``CATALOG``."""
    lines: list[str] = [
        "---",
        "title: Diagnostics Reference",
        "order: 8",
        "---",
        "",
        "# Diagnostics Reference",
        "",
        "Generated from [`diagnostics_catalog.py`](../src/md2site/diagnostics_catalog.py) "
        "— the single source of truth for all diagnostic codes.",
        "",
        "Run `md2site explain <CODE>` for terminal help or "
        "`md2site check --suggest-patch` for high-confidence automatic link fixes.",
        "",
        "## Summary Table",
        "",
        "| Code | Title | Level | Auto-fixable | Since |",
        "|---|---|---|---|---|",
    ]
    for spec in CATALOG:
        fixable = "yes" if spec.fixable else "no"
        lines.append(
            f"| [`{spec.code}`](#{spec.code.lower()}) | {spec.title} "
            f"| `{spec.level}` | {fixable} | {spec.since} |"
        )

    lines.extend(["", "## Details", ""])
    for spec in CATALOG:
        fix_flag = "true" if spec.fixable else "false"
        lines.extend(
            [
                f"### {spec.code} {{#{spec.code.lower()}}}",
                "",
                f"**{spec.title}** (`{spec.level}`, since `{spec.since}`, "
                f"auto-fixable: `{fix_flag}`)",
                "",
                f"- **Cause:** {spec.cause}",
                f"- **Example:** `{spec.example}`",
                f"- **Fix:** {spec.fix}",
                "",
            ]
        )

    return "\n".join(lines).rstrip() + "\n"
