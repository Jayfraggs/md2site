"""Opt-in site extension points: head/body HTML, extra CSS/JS assets, and template overrides."""

from __future__ import annotations

import contextlib
import hashlib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from jinja2 import (
    ChoiceLoader,
    Environment,
    FileSystemLoader,
    PackageLoader,
    StrictUndefined,
    TemplateSyntaxError,
    nodes,
)
from markupsafe import Markup

from md2site.config import Config, ConfigError
from md2site.diagnostics_catalog import MD2S016
from md2site.model import Diagnostic

REQUIRED_TEMPLATE_BLOCKS: dict[str, tuple[str, ...]] = {
    "base.html": ("content", "toc_aside"),
    "page.html": ("content",),
    "landing.html": ("content",),
}


@dataclass(frozen=True)
class ExtraAssetEntry:
    """Resolved extra CSS or JS asset (either local file copy or remote URL)."""

    src: Path | None
    dest_rel: PurePosixPath | None
    remote_url: str | None


@dataclass(frozen=True)
class ResolvedExtensions:
    """Resolved site extension HTML fragments, extra assets, and template overrides."""

    head_html: Markup | None
    body_end_html: Markup | None
    extra_css: tuple[ExtraAssetEntry, ...]
    extra_js: tuple[ExtraAssetEntry, ...]
    templates_dir: Path | None
    diagnostics: tuple[Diagnostic, ...]


def config_base_dir(config: Config) -> Path:
    """Return directory used to resolve relative extension paths."""
    if config.config_path is not None:
        return config.config_path.parent
    return config.docs_dir


def is_remote_url(raw: str) -> bool:
    """Return True if ``raw`` uses an ``http://`` or ``https://`` scheme."""
    return raw.strip().lower().startswith(("http://", "https://"))


def resolve_html_fragment(raw: str, base_dir: Path, *, field_name: str) -> Markup | None:
    """Resolve an inline HTML string or ``@path/to/file.html`` relative to ``base_dir``."""
    if not raw:
        return None
    if raw.startswith("@"):
        rel_str = raw[1:].strip()
        if not rel_str or "\x00" in rel_str:
            raise ConfigError(f"Invalid path reference for '{field_name}': {raw!r}")
        target = (base_dir / rel_str).resolve()
        if not target.is_file():
            raise ConfigError(f"Extension file not found for '{field_name}': {target}")
        try:
            content = target.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ConfigError(
                f"Unable to read extension file for '{field_name}' ({target}): {exc}"
            ) from exc
        return Markup(content) if content else None
    return Markup(raw)


def _safe_extra_dest_rel(raw_entry: str, seen_dests: set[str], idx: int) -> PurePosixPath:
    norm = raw_entry.strip().replace("\\", "/")
    parts = [p for p in PurePosixPath(norm).parts if p not in ("", ".", "..", "/")]
    if not parts:
        parts = [f"extra-{idx}"]
    rel = PurePosixPath("assets", "extra", *parts)
    if rel.as_posix() in seen_dests:
        rel = PurePosixPath("assets", "extra", f"{idx}-{rel.name}")
    seen_dests.add(rel.as_posix())
    return rel


def _resolve_extra_assets(
    entries: tuple[str, ...],
    base_dir: Path,
    *,
    field_name: str,
    allow_remote: bool,
    seen_dests: set[str],
) -> tuple[tuple[ExtraAssetEntry, ...], list[Diagnostic]]:
    resolved: list[ExtraAssetEntry] = []
    diags: list[Diagnostic] = []
    for idx, raw in enumerate(entries):
        cleaned = raw.strip()
        if not cleaned or "\x00" in cleaned:
            raise ConfigError(f"Invalid empty or malformed entry in '{field_name}': {raw!r}")
        if is_remote_url(cleaned):
            if not allow_remote:
                raise ConfigError(
                    f"Remote URL {cleaned!r} in '{field_name}' rejected; "
                    "set 'extension_allow_remote': true to allow external URLs "
                    "(breaks offline file:// principle)"
                )
            resolved.append(ExtraAssetEntry(src=None, dest_rel=None, remote_url=cleaned))
            diags.append(
                Diagnostic(
                    level="warning",
                    code=MD2S016,
                    file="md2site.config.json",
                    line=None,
                    message=(
                        f"Remote URL {cleaned!r} in '{field_name}' enabled via "
                        "'extension_allow_remote'; the zero-network offline principle "
                        "no longer holds"
                    ),
                    target=cleaned,
                )
            )
            continue

        src = (base_dir / cleaned).resolve()
        if not src.is_file():
            raise ConfigError(f"Extension asset file not found for '{field_name}': {src}")
        dest_rel = _safe_extra_dest_rel(cleaned, seen_dests, idx)
        resolved.append(ExtraAssetEntry(src=src, dest_rel=dest_rel, remote_url=None))
    return tuple(resolved), diags


def _collect_ast_block_names(tree: nodes.Template) -> set[str]:
    return {node.name for node in tree.find_all(nodes.Block)}


def build_template_env(config: Config, *, strict: bool = False) -> Environment:
    """Create a Jinja2 Environment supporting optional ``templates_dir`` overrides."""
    base_dir = config_base_dir(config)
    pkg_loader = PackageLoader("md2site", "templates")
    if config.templates_dir.strip():
        tpl_dir = (base_dir / config.templates_dir.strip()).resolve()
        if tpl_dir.is_dir():
            return Environment(
                loader=ChoiceLoader([FileSystemLoader(str(tpl_dir)), pkg_loader]),
                autoescape=True,
                undefined=StrictUndefined,
                trim_blocks=True,
                lstrip_blocks=True,
            )
    return Environment(
        loader=pkg_loader,
        autoescape=True,
        undefined=StrictUndefined if strict else Undefined_or_strict(False),
        trim_blocks=True,
        lstrip_blocks=True,
    )


def Undefined_or_strict(strict: bool) -> type:
    from jinja2 import Undefined

    return StrictUndefined if strict else Undefined


def validate_templates_dir(tpl_dir: Path) -> list[Diagnostic]:
    """Validate overridden templates for Jinja syntax and required blocks."""
    diags: list[Diagnostic] = []
    if not tpl_dir.is_dir():
        return [
            Diagnostic(
                level="error",
                code=MD2S016,
                file=str(tpl_dir),
                line=None,
                message=f"Configured 'templates_dir' does not exist: {tpl_dir}",
                target=str(tpl_dir),
            )
        ]

    env = Environment(
        loader=ChoiceLoader(
            [FileSystemLoader(str(tpl_dir)), PackageLoader("md2site", "templates")]
        ),
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    files = sorted(
        (p for p in tpl_dir.rglob("*") if p.is_file()),
        key=lambda p: p.relative_to(tpl_dir).as_posix(),
    )
    for fp in files:
        rel = fp.relative_to(tpl_dir).as_posix()
        try:
            source = fp.read_text(encoding="utf-8")
            ast = env.parse(source)
        except TemplateSyntaxError as exc:
            diags.append(
                Diagnostic(
                    level="error",
                    code=MD2S016,
                    file=rel,
                    line=exc.lineno,
                    message=f"Template override '{rel}' has Jinja syntax error: {exc.message}",
                    target=rel,
                )
            )
            continue
        except (OSError, UnicodeDecodeError) as exc:
            diags.append(
                Diagnostic(
                    level="error",
                    code=MD2S016,
                    file=rel,
                    line=None,
                    message=f"Unable to read template override '{rel}': {exc}",
                    target=rel,
                )
            )
            continue

        req_blocks = REQUIRED_TEMPLATE_BLOCKS.get(rel, ())
        if req_blocks:
            defined_blocks = _collect_ast_block_names(ast)
            for blk in req_blocks:
                if blk not in defined_blocks:
                    diags.append(
                        Diagnostic(
                            level="error",
                            code=MD2S016,
                            file=rel,
                            line=1,
                            message=(
                                f"Template override '{rel}' is missing required block '{blk}'"
                            ),
                            target=blk,
                        )
                    )
    return diags


def resolve_extensions(config: Config) -> ResolvedExtensions:
    """Resolve and validate all configured extension points for ``config``."""
    base_dir = config_base_dir(config)
    diags: list[Diagnostic] = []

    head_html = resolve_html_fragment(config.head_html, base_dir, field_name="head_html")
    body_end_html = resolve_html_fragment(
        config.body_end_html, base_dir, field_name="body_end_html"
    )

    seen_dests: set[str] = set()
    extra_css, css_diags = _resolve_extra_assets(
        config.extra_css,
        base_dir,
        field_name="extra_css",
        allow_remote=config.extension_allow_remote,
        seen_dests=seen_dests,
    )
    extra_js, js_diags = _resolve_extra_assets(
        config.extra_js,
        base_dir,
        field_name="extra_js",
        allow_remote=config.extension_allow_remote,
        seen_dests=seen_dests,
    )
    diags.extend(css_diags)
    diags.extend(js_diags)

    templates_dir: Path | None = None
    if config.templates_dir.strip():
        cand = (base_dir / config.templates_dir.strip()).resolve()
        diags.extend(validate_templates_dir(cand))
        if cand.is_dir():
            templates_dir = cand

    return ResolvedExtensions(
        head_html=head_html,
        body_end_html=body_end_html,
        extra_css=extra_css,
        extra_js=extra_js,
        templates_dir=templates_dir,
        diagnostics=tuple(diags),
    )


def compute_extensions_fingerprint(config: Config) -> str:
    """Compute a deterministic SHA-256 over all external extension files & template overrides."""
    has_any = bool(
        config.head_html
        or config.body_end_html
        or config.extra_css
        or config.extra_js
        or config.templates_dir.strip()
    )
    if not has_any:
        return ""

    hasher = hashlib.sha256()
    base_dir = config_base_dir(config)

    for key, val in (("head_html", config.head_html), ("body_end_html", config.body_end_html)):
        hasher.update(key.encode("utf-8"))
        hasher.update(b"\x00")
        if val.startswith("@"):
            p = (base_dir / val[1:].strip()).resolve()
            with contextlib.suppress(OSError):
                hasher.update(p.read_bytes())
        else:
            hasher.update(val.encode("utf-8"))
        hasher.update(b"\x00")

    for kind, items in (("extra_css", config.extra_css), ("extra_js", config.extra_js)):
        hasher.update(kind.encode("utf-8"))
        hasher.update(b"\x00")
        for item in items:
            s = item.strip()
            hasher.update(s.encode("utf-8"))
            hasher.update(b"\x00")
            if s and not is_remote_url(s):
                p = (base_dir / s).resolve()
                with contextlib.suppress(OSError):
                    hasher.update(p.read_bytes())
                hasher.update(b"\x00")

    if config.templates_dir.strip():
        tpl_dir = (base_dir / config.templates_dir.strip()).resolve()
        hasher.update(b"templates_dir\x00")
        if tpl_dir.is_dir():
            files = sorted(
                (p for p in tpl_dir.rglob("*") if p.is_file()),
                key=lambda p: p.relative_to(tpl_dir).as_posix(),
            )
            for fp in files:
                hasher.update(fp.relative_to(tpl_dir).as_posix().encode("utf-8"))
                hasher.update(b"\x00")
                with contextlib.suppress(OSError):
                    hasher.update(fp.read_bytes())
                hasher.update(b"\x00")

    return hasher.hexdigest()
