"""Implementation of ``md2site new``, template loading, and generated catalog docs."""

from __future__ import annotations

import datetime
import html as html_lib
import importlib.resources
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from md2site.components import COMPONENTS, COMPONENTS_BY_NAME
from md2site.frontmatter import split_front_matter
from md2site.slug import _base_slug

MAX_USER_TEMPLATE_BYTES = 65_536
_DETERMINISTIC_FALLBACK_DATE = "2026-01-01"
_VAR_PATTERN = re.compile(r"\{\{([a-zA-Z0-9_]+)\}\}")
_WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)

_YAML_CHAR_ESCAPES: dict[str, str] = {
    "\\": "\\\\",
    '"': '\\"',
    "\x00": "\\0",
    "\x07": "\\a",
    "\x08": "\\b",
    "\t": "\\t",
    "\n": "\\n",
    "\x0b": "\\v",
    "\x0c": "\\f",
    "\r": "\\r",
    "\x1b": "\\e",
    "\x85": "\\N",
    "\xa0": "\\_",
    "\u2028": "\\L",
    "\u2029": "\\P",
}


class NewError(RuntimeError):
    """Raised when ``md2site new`` cannot proceed safely."""


@dataclass(frozen=True)
class TemplateSpec:
    """Metadata for a built-in or user-defined page template."""

    name: str
    file: str
    ext: str
    default_status: str
    default_title: str
    summary: str
    when: str
    components: tuple[str, ...]
    source: str = "builtin"
    path: Path | None = None


@dataclass(frozen=True)
class NewResult:
    """Result of creating a new page via ``md2site new``."""

    path: Path
    template: str
    source: str
    next_command: str
    notices: tuple[str, ...] = ()


def load_builtin_templates() -> tuple[TemplateSpec, ...]:
    """Load the authoritative built-in template catalog from ``templates_pack/index.toml``."""
    raw = importlib.resources.files("md2site").joinpath("templates_pack", "index.toml").read_bytes()
    data = tomllib.loads(raw.decode("utf-8"))
    entries = data.get("templates", [])
    specs: list[TemplateSpec] = []
    for item in entries:
        specs.append(
            TemplateSpec(
                name=str(item["name"]),
                file=str(item["file"]),
                ext=str(item["ext"]),
                default_status=str(item["default_status"]),
                default_title=str(item["default_title"]),
                summary=str(item["summary"]),
                when=str(item["when"]),
                components=tuple(str(c) for c in item.get("components", [])),
                source="builtin",
                path=None,
            )
        )
    return tuple(specs)


def _read_template_body(spec: TemplateSpec) -> str:
    if spec.source == "user" and spec.path is not None:
        return spec.path.read_text(encoding="utf-8")
    return (
        importlib.resources.files("md2site")
        .joinpath("templates_pack", spec.file)
        .read_text(encoding="utf-8")
    )


def discover_templates(repo_root: Path | None = None) -> tuple[list[TemplateSpec], list[str]]:
    """Return available templates (built-ins + optional ``.md2site/templates/*.md``)."""
    builtins = load_builtin_templates()
    by_name: dict[str, TemplateSpec] = {t.name: t for t in builtins}
    order: list[str] = [t.name for t in builtins]
    notices: list[str] = []

    if repo_root is not None:
        resolved_root = repo_root.resolve()
        tpl_dir = repo_root / ".md2site" / "templates"
        if tpl_dir.exists():
            resolved_tpl_dir = tpl_dir.resolve()
            if not resolved_tpl_dir.is_relative_to(resolved_root) or not resolved_tpl_dir.is_dir():
                raise NewError(
                    f"User template directory escapes repo_root or is not a directory: {tpl_dir}"
                )
            for entry in sorted(resolved_tpl_dir.iterdir(), key=lambda p: p.name):
                if entry.suffix.lower() != ".md":
                    continue
                resolved_entry = entry.resolve()
                if not resolved_entry.is_relative_to(resolved_tpl_dir):
                    raise NewError(f"User template symlink escapes template directory: {entry}")
                if not resolved_entry.is_file():
                    continue
                size = resolved_entry.stat().st_size
                if size > MAX_USER_TEMPLATE_BYTES:
                    raise NewError(
                        f"User template {entry.name} exceeds {MAX_USER_TEMPLATE_BYTES} bytes"
                    )
                text = resolved_entry.read_text(encoding="utf-8")
                sanitized_for_fm = _VAR_PATTERN.sub("placeholder", text)
                meta, _, _, fm_err = split_front_matter(sanitized_for_fm, parser="builtin")
                if fm_err is not None:
                    raise NewError(f"Invalid front matter in user template {entry.name}: {fm_err}")
                desc = meta.get("template")
                summary = (
                    str(desc).strip()
                    if isinstance(desc, str) and desc.strip()
                    else f"User template from .md2site/templates/{entry.name}"
                )
                name = entry.stem
                if name in by_name:
                    notices.append(
                        f"User template {name!r} (.md2site/templates/{entry.name}) "
                        "overrides built-in template."
                    )
                else:
                    order.append(name)
                by_name[name] = TemplateSpec(
                    name=name,
                    file=entry.name,
                    ext=".md",
                    default_status="draft",
                    default_title=f"TODO: {name}",
                    summary=summary,
                    when=summary,
                    components=(),
                    source="user",
                    path=resolved_entry,
                )

    return [by_name[name] for name in order], notices


def yaml_quote(value: str) -> str:
    """Encode ``value`` as a YAML 1.1/1.2 double-quoted scalar safe for builtin & PyYAML."""
    out: list[str] = ['"']
    for ch in value:
        if ch in _YAML_CHAR_ESCAPES:
            out.append(_YAML_CHAR_ESCAPES[ch])
        else:
            code = ord(ch)
            if code < 0x20 or (0x7F <= code <= 0x9F):
                out.append(f"\\x{code:02x}")
            else:
                out.append(ch)
    out.append('"')
    return "".join(out)


def _can_use_block_scalar(value: str) -> bool:
    if not value or value.endswith("\n"):
        return False
    for ch in value:
        if ch in ("\n", "\t"):
            continue
        code = ord(ch)
        if code < 0x20 or (0x7F <= code <= 0x9F) or ch in ("\u2028", "\u2029"):
            return False
    return True


def yaml_prompt_value(value: str) -> str:
    """Encode a prompt string as a YAML block scalar when safe, else double-quoted."""
    if _can_use_block_scalar(value):
        indented = "\n".join(f"  {line}" if line else "" for line in value.split("\n"))
        return f"|-\n{indented}"
    return yaml_quote(value)


def yaml_sources_value(sources: list[str]) -> str:
    """Encode source paths as a single-line YAML flow sequence."""
    if not sources:
        return "[]"
    return "[" + ", ".join(yaml_quote(s) for s in sources) + "]"


def resolve_date_value(date_arg: str | None) -> str:
    """Resolve deterministic date from ``--date`` or ``SOURCE_DATE_EPOCH``."""
    if date_arg is not None:
        cleaned = date_arg.strip()
        if cleaned.lower() == "today":
            return datetime.date.today().isoformat()
        if not cleaned:
            raise NewError("--date cannot be empty.")
        return cleaned
    epoch_raw = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch_raw is not None and epoch_raw.strip():
        try:
            epoch_int = int(epoch_raw.strip())
        except ValueError as exc:
            raise NewError(f"Invalid SOURCE_DATE_EPOCH value: {epoch_raw!r}") from exc
        return datetime.datetime.fromtimestamp(epoch_int, tz=datetime.UTC).date().isoformat()
    return _DETERMINISTIC_FALLBACK_DATE


def _check_windows_reserved(path: Path) -> None:
    if os.name != "nt":
        return
    for part in path.parts:
        stem = part.split(".")[0].upper()
        if stem in _WINDOWS_RESERVED_NAMES:
            raise NewError(f"Refusing Windows reserved filename component: {part!r}")


def resolve_safe_output_path(docs_dir: Path, raw_path: str, *, default_ext: str) -> Path:
    """Resolve ``raw_path`` inside ``docs_dir``, rejecting traversals and symlink escapes."""
    cleaned = raw_path.strip()
    if not cleaned or "\x00" in cleaned:
        raise NewError(f"Invalid target path: {raw_path!r}")

    docs_resolved = docs_dir.resolve()
    candidate_input = Path(cleaned)
    candidate = candidate_input if candidate_input.is_absolute() else (docs_dir / candidate_input)
    if candidate.exists() and candidate.is_dir():
        raise NewError(f"Target path is a directory: {candidate}")
    if not candidate.suffix:
        candidate = candidate.with_suffix(default_ext)

    _check_windows_reserved(candidate)

    # Walk from candidate up to an existing ancestor to catch symlink escapes before mkdir.
    probe = candidate
    tail_parts: list[str] = []
    while not probe.exists() and not probe.is_symlink():
        if probe == probe.parent:
            break
        tail_parts.append(probe.name)
        probe = probe.parent

    resolved_base = probe.resolve()
    if not resolved_base.is_relative_to(docs_resolved):
        raise NewError(f"Target path escapes docs_dir ({docs_resolved}): {raw_path}")

    resolved_target = resolved_base
    for part in reversed(tail_parts):
        resolved_target = resolved_target / part
    if not resolved_target.resolve().is_relative_to(docs_resolved):
        raise NewError(f"Target path escapes docs_dir ({docs_resolved}): {raw_path}")

    if candidate.exists() and candidate.is_dir():
        raise NewError(f"Target path is a directory: {candidate}")

    return resolved_target


def _strip_nul_normalize_crlf(text: str) -> str:
    return text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")


def _substitute_vars(text: str, mapping: dict[str, str]) -> str:
    return _VAR_PATTERN.sub(lambda m: mapping.get(m.group(1), m.group(0)), text)


def render_template_content(
    spec: TemplateSpec,
    *,
    title: str,
    date: str,
    owner: str,
    status: str,
    prompt: str,
    sources: list[str],
    slug: str,
) -> str:
    """Render template content with single-pass, YAML/HTML-safe variable substitution."""
    raw = _read_template_body(spec)

    if spec.ext == ".html":
        html_vars = {
            "title": html_lib.escape(_strip_nul_normalize_crlf(title), quote=True),
            "date": html_lib.escape(_strip_nul_normalize_crlf(date), quote=True),
            "owner": html_lib.escape(_strip_nul_normalize_crlf(owner), quote=True),
            "status": html_lib.escape(_strip_nul_normalize_crlf(status), quote=True),
            "prompt": html_lib.escape(_strip_nul_normalize_crlf(prompt), quote=True),
            "sources": html_lib.escape(
                ", ".join(_strip_nul_normalize_crlf(s) for s in sources), quote=True
            ),
            "slug": html_lib.escape(slug, quote=True),
        }
        return _substitute_vars(raw, html_vars)

    # Split Markdown front matter from body so YAML values are quoted while body stays readable.
    lines = raw.splitlines(keepends=True)
    fm_end = -1
    if lines and lines[0].rstrip("\r\n") == "---":
        for idx in range(1, len(lines)):
            if lines[idx].rstrip("\r\n") == "---":
                fm_end = idx
                break

    yaml_vars = {
        "title": yaml_quote(title),
        "date": yaml_quote(date),
        "owner": yaml_quote(owner),
        "status": yaml_quote(status),
        "prompt": yaml_prompt_value(prompt),
        "sources": yaml_sources_value(sources),
        "slug": yaml_quote(slug),
    }
    body_vars = {
        "title": _strip_nul_normalize_crlf(title).replace("\n", " "),
        "date": _strip_nul_normalize_crlf(date),
        "owner": _strip_nul_normalize_crlf(owner),
        "status": _strip_nul_normalize_crlf(status),
        "prompt": _strip_nul_normalize_crlf(prompt),
        "sources": ", ".join(_strip_nul_normalize_crlf(s) for s in sources),
        "slug": slug,
    }

    if fm_end != -1:
        fm_text = "".join(lines[: fm_end + 1])
        body_text = "".join(lines[fm_end + 1 :])
        return _substitute_vars(fm_text, yaml_vars) + _substitute_vars(body_text, body_vars)
    return _substitute_vars(raw, body_vars)


def run_new(
    template_type: str,
    target_path: str,
    *,
    docs_dir: Path,
    repo_root: Path | None = None,
    title: str | None = None,
    prompt_text: str | None = None,
    prompt_file: str | None = None,
    sources_raw: str | None = None,
    status: str | None = None,
    owner: str | None = None,
    date: str | None = None,
    force: bool = False,
) -> NewResult:
    """Create a new document from a built-in or user template inside ``docs_dir``."""
    templates, notices = discover_templates(repo_root)
    by_name = {t.name: t for t in templates}
    key = template_type.strip().lower()
    spec = by_name.get(key)
    if spec is None:
        avail = ", ".join(t.name for t in templates)
        raise NewError(f"Unknown template {template_type!r}. Available: {avail}")

    out_path = resolve_safe_output_path(docs_dir, target_path, default_ext=spec.ext)
    if out_path.exists() and not force:
        raise NewError(f"Refusing to overwrite existing file ({out_path}); pass --force")

    if prompt_file is not None:
        pf = Path(prompt_file)
        if not pf.is_file():
            raise NewError(f"Prompt file not found: {prompt_file}")
        resolved_prompt = pf.read_text(encoding="utf-8")
    elif prompt_text is not None:
        resolved_prompt = prompt_text
    else:
        resolved_prompt = "TODO: Describe the prompt or task."

    sources: list[str] = []
    if sources_raw:
        sources = [part.strip() for part in sources_raw.split(",") if part.strip()]

    resolved_date = resolve_date_value(date)
    resolved_title = title if title is not None else spec.default_title
    resolved_status = status if status is not None else spec.default_status
    resolved_owner = owner if owner is not None else "TODO: @owner"
    resolved_slug = _base_slug(out_path.stem or resolved_title) or "page"

    rendered = render_template_content(
        spec,
        title=resolved_title,
        date=resolved_date,
        owner=resolved_owner,
        status=resolved_status,
        prompt=resolved_prompt,
        sources=sources,
        slug=resolved_slug,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8")

    try:
        rel_display = out_path.relative_to(Path.cwd()).as_posix()
    except ValueError:
        rel_display = out_path.as_posix()

    return NewResult(
        path=out_path,
        template=spec.name,
        source=spec.source,
        next_command=f"md2site check {rel_display}",
        notices=tuple(notices),
    )


def template_to_dict(spec: TemplateSpec) -> dict[str, Any]:
    """Return a JSON-serializable dictionary for a ``TemplateSpec``."""
    return {
        "name": spec.name,
        "source": spec.source,
        "ext": spec.ext,
        "summary": spec.summary,
        "when": spec.when,
        "components": list(spec.components),
        "default_status": spec.default_status,
    }


def component_template_usage() -> dict[str, list[str]]:
    """Map each component name to the sorted list of built-in templates that use it."""
    usage: dict[str, list[str]] = {c.name: [] for c in COMPONENTS}
    for spec in load_builtin_templates():
        for comp_name in spec.components:
            if comp_name in usage:
                usage[comp_name].append(spec.name)
    for comp_name in usage:
        usage[comp_name].sort()
    return usage


def render_templates_docs() -> str:
    """Generate ``docs/templates.md`` from ``templates_pack/index.toml`` and ``components.py``."""
    templates = load_builtin_templates()
    lines: list[str] = [
        "---",
        "title: Page Templates",
        "order: 6",
        "---",
        "",
        "# Page Templates",
        "",
        "Generated from [`index.toml`](../src/md2site/templates_pack/index.toml) and "
        "[`components.py`](../src/md2site/components.py). Scaffold any shape with:",
        "",
        "```bash",
        'md2site new <type> <path> --title "My Title" --sources src/app.py',
        "```",
        "",
        "User-defined templates in `.md2site/templates/*.md` (≤ 64 KB, with `template: <desc>` "
        "front matter) are listed alongside built-ins and override matching names.",
        "",
        "## Quick Pick Table",
        "",
        "| Template | When to use | Components |",
        "|---|---|---|",
    ]
    for t in templates:
        comps = ", ".join(f"[`{c}`](./components.md#{c.replace('_', '-')})" for c in t.components)
        lines.append(f"| [`{t.name}`](#{t.name}) | {t.when} | {comps} |")

    lines.extend(["", "## Template Details", ""])
    for t in templates:
        comps = ", ".join(
            f"[`{c}`](./components.md#{c.replace('_', '-')})"
            for c in t.components
            if c in COMPONENTS_BY_NAME
        )
        sample_path = f"docs/{t.name}{t.ext}"
        lines.extend(
            [
                f"### {t.name} {{#{t.name}}}",
                "",
                t.summary,
                "",
                f"- **When to use:** {t.when}",
                f"- **Components:** {comps}",
                f"- **Default status:** `{t.default_status}`",
                "",
                "```bash",
                f"md2site new {t.name} {sample_path}",
                "```",
                "",
            ]
        )

    return "\n".join(lines).rstrip() + "\n"


def render_recipes_markdown() -> str:
    """Generate ``src/md2site/skill/RECIPES.md`` (<= 200 lines) from index.toml + catalog."""
    templates = load_builtin_templates()
    lines: list[str] = [
        "# md2site Authoring Recipes",
        "",
        "Generated from `templates_pack/index.toml` and `components.py`. "
        "Use `md2site new <type> <path>` to start from a validated shape.",
        "",
        "## Pick a Shape",
        "",
        "| Request / Artifact | Template | Key Components |",
        "|---|---|---|",
    ]
    for t in templates:
        comps = ", ".join(f"`{c}`" for c in t.components)
        lines.append(f"| {t.when} | `{t.name}` | {comps} |")

    lines.extend(
        [
            "",
            "## Component Cheat-Sheet",
            "",
        ]
    )
    for c in COMPONENTS:
        one_line = c.syntax.replace("\n", " / ")
        lines.append(f"- **`{c.name}`** ({c.kind}): `{one_line}`")

    lines.extend(
        [
            "",
            "## Conventions That Make Pages Good",
            "",
            "- **Always fill `sources` and `prompt`:** Pass `--sources` (files read) and "
            "`--prompt` / `--prompt-file` to `md2site new` so readers see provenance.",
            "- **Put a TL;DR first:** Lead explainers, plans, PRs, incidents, and runbooks "
            "with `::: tldr`.",
            "- **Use badges for severity:** `[Blocking]{.badge .danger}`, "
            "`[Warning]{.badge .warning}`, `[Ready]{.badge .success}`, `[Nit]{.badge .neutral}`.",
            "- **Prefer structure over prose walls:** Use `::: steps`, `::: compare`, "
            "`::: timeline`, `::: stats`, and `::: cards`.",
            "- **Use charts only with real data:** Never invent fake metrics; replace "
            "placeholder numbers.",
            "- **Interactive HTML artifacts:** Use `md2site new html-artifact <path>`, keep "
            "CSS/JS offline and self-contained, and preserve the clipboard export fallback.",
            "- **Never hand-edit `_site/`:** Always edit source files, run "
            "`md2site check --json`, then `md2site build`.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"
