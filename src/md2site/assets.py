"""Static asset copying, content-hash write skipping, and stale output cleanup."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import threading
import time
from collections.abc import Iterable, Sequence
from pathlib import Path, PurePosixPath

from md2site.config import Config, ConfigError
from md2site.markdown import pygments_css
from md2site.model import Site

_PACKAGE_STATIC_DIR = Path(__file__).resolve().parent / "static"
MANIFEST_FILENAME = ".md2site-manifest.json"


def write_if_changed(
    dest: Path | str,
    data: bytes,
    *,
    created_dirs: set[str] | set[Path] | None = None,
    check_existing: bool = True,
) -> bool:
    """Atomically write ``data`` to ``dest`` only if missing or byte-different.

    Returns ``True`` if the file was written, ``False`` if skipped.
    """
    dest_str = os.fspath(dest)
    if check_existing:
        with contextlib.suppress(OSError), open(dest_str, "rb") as existing:
            if existing.read() == data:
                return False

    parent_str = os.path.dirname(dest_str)
    if created_dirs is None or parent_str not in created_dirs:
        if parent_str:
            os.makedirs(parent_str, exist_ok=True)
        if created_dirs is not None:
            created_dirs.add(parent_str)  # type: ignore[arg-type]

    tmp_path = f"{parent_str}{os.sep}.tmp.{os.getpid()}.{threading.get_ident()}"
    try:
        with open(tmp_path, "wb") as handle:
            handle.write(data)
        for attempt in range(10):
            try:
                os.replace(tmp_path, dest_str)
                break
            except PermissionError:
                if os.path.exists(dest_str):
                    with contextlib.suppress(OSError), open(dest_str, "rb") as existing:
                        if existing.read() == data:
                            with contextlib.suppress(OSError):
                                os.unlink(tmp_path)
                            return False
                if attempt == 9:
                    raise
                time.sleep(0.01 * (attempt + 1))
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp_path)
        raise
    return True


def copy_if_changed(src: Path, dest: Path) -> bool:
    """Copy ``src`` bytes to ``dest`` only if missing or byte-different."""
    data = src.read_bytes()
    return write_if_changed(dest, data)


def validate_safe_output_dir(out_dir: Path, config: Config) -> None:
    """Refuse dangerous output directories such as docs_dir, repo_root, or ancestors."""
    resolved_out = out_dir.resolve()
    resolved_docs = config.docs_dir.resolve()
    resolved_repo = config.repo_root.resolve()

    if resolved_out == resolved_out.parent:
        raise ConfigError(f"Refusing unsafe output_dir at filesystem root: {resolved_out}")
    if resolved_out == resolved_docs or resolved_out in resolved_docs.parents:
        raise ConfigError(
            f"Refusing unsafe output_dir ({resolved_out}): "
            f"cannot equal or contain docs_dir ({resolved_docs})"
        )
    if resolved_out == resolved_repo or resolved_out in resolved_repo.parents:
        raise ConfigError(
            f"Refusing unsafe output_dir ({resolved_out}): "
            f"cannot equal or contain repo_root ({resolved_repo})"
        )
    if (resolved_out / ".git").exists():
        raise ConfigError(f"Refusing unsafe output_dir containing .git: {resolved_out}")


def plan_static_rel_paths(
    config: Config,
    *,
    has_mermaid: bool = False,
    has_math: bool = False,
    has_components_js: bool = False,
    has_widgets: bool = False,
    has_search_index: bool = False,
    search_shard_count: int = 0,
    search_sharded: bool = False,
    nav_windowed: bool = False,
    extra_dests: Sequence[PurePosixPath] = (),
) -> list[PurePosixPath]:
    """Return sorted relative POSIX paths of static files emitted for ``config``."""
    paths: list[PurePosixPath] = [
        PurePosixPath("assets/md2site.css"),
        PurePosixPath("assets/pygments.css"),
        PurePosixPath("assets/app.js"),
    ]
    if has_components_js:
        paths.append(PurePosixPath("assets/components.js"))
    if has_widgets:
        paths.append(PurePosixPath("assets/widgets.js"))
    if nav_windowed:
        paths.append(PurePosixPath("assets/nav-tree.js"))
        paths.append(PurePosixPath("assets/nav-data.js"))
    if config.search.enabled:
        paths.append(PurePosixPath("assets/search-core.js"))
        paths.append(PurePosixPath("assets/search.js"))
        if search_sharded:
            paths.append(PurePosixPath("assets/search-index-meta.js"))
            for idx in range(search_shard_count):
                paths.append(PurePosixPath(f"assets/search-body-{idx}.js"))
        elif has_search_index:
            paths.append(PurePosixPath("assets/search-index.js"))
    if has_mermaid and config.mermaid:
        paths.append(PurePosixPath("assets/mermaid-init.js"))
        paths.append(PurePosixPath("assets/vendor/mermaid.min.js"))
    if has_math and config.math.enabled:
        paths.append(PurePosixPath("assets/math-init.js"))
        paths.append(PurePosixPath("assets/vendor/katex.min.js"))
    if (config.docs_dir / "custom.css").is_file():
        paths.append(PurePosixPath("custom.css"))
    paths.extend(extra_dests)
    return sorted(paths, key=lambda p: p.as_posix())


def emit_static(
    config: Config,
    out_dir: Path,
    *,
    has_mermaid: bool = False,
    has_math: bool = False,
    has_components_js: bool = False,
    has_widgets: bool = False,
    search_index_js: str | None = None,
    search_meta_js: str | None = None,
    search_body_shards: Sequence[str] = (),
    nav_data_js: str | None = None,
    skip_search_write: bool = False,
    skip_nav_data_write: bool = False,
    extra_files: Sequence[tuple[Path, PurePosixPath]] = (),
) -> list[Path]:
    """Emit built-in CSS/JS, vendored Mermaid/KaTeX (if needed), Pygments CSS, and custom.css.

    Skips writes whose destination bytes are already identical. Returns the list
    of files that were actually written.
    """
    validate_safe_output_dir(out_dir, config)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    def _copy_pkg(rel_src: str, rel_dest: str) -> None:
        src = _PACKAGE_STATIC_DIR / rel_src
        dest = out_dir / rel_dest
        if copy_if_changed(src, dest):
            written.append(dest)

    _copy_pkg("css/md2site.css", "assets/md2site.css")
    _copy_pkg("js/app.js", "assets/app.js")
    if has_components_js:
        _copy_pkg("js/components.js", "assets/components.js")
    if has_widgets:
        _copy_pkg("js/widgets.js", "assets/widgets.js")

    if nav_data_js is not None or skip_nav_data_write:
        _copy_pkg("js/nav-tree.js", "assets/nav-tree.js")
        if nav_data_js is not None:
            dest_nav = out_dir / "assets" / "nav-data.js"
            if write_if_changed(dest_nav, nav_data_js.encode("utf-8")):
                written.append(dest_nav)

    if config.search.enabled:
        _copy_pkg("js/search-core.js", "assets/search-core.js")
        _copy_pkg("js/search.js", "assets/search.js")
        if search_meta_js is not None:
            dest_meta = out_dir / "assets" / "search-index-meta.js"
            if write_if_changed(dest_meta, search_meta_js.encode("utf-8")):
                written.append(dest_meta)
            for idx, shard_js in enumerate(search_body_shards):
                dest_shard = out_dir / "assets" / f"search-body-{idx}.js"
                if write_if_changed(dest_shard, shard_js.encode("utf-8")):
                    written.append(dest_shard)
        elif search_index_js is not None:
            dest_idx = out_dir / "assets" / "search-index.js"
            if write_if_changed(dest_idx, search_index_js.encode("utf-8")):
                written.append(dest_idx)

    if has_mermaid and config.mermaid:
        _copy_pkg("js/mermaid-init.js", "assets/mermaid-init.js")
        _copy_pkg("vendor/mermaid.min.js", "assets/vendor/mermaid.min.js")

    if has_math and config.math.enabled:
        _copy_pkg("js/math-init.js", "assets/math-init.js")
        _copy_pkg("vendor/katex.min.js", "assets/vendor/katex.min.js")

    pyg_css = pygments_css(config.theme.code_theme_light, config.theme.code_theme_dark)
    dest_pyg = out_dir / "assets" / "pygments.css"
    if write_if_changed(dest_pyg, pyg_css.encode("utf-8")):
        written.append(dest_pyg)

    custom_css = config.docs_dir / "custom.css"
    if custom_css.is_file():
        dest_custom = out_dir / "custom.css"
        if copy_if_changed(custom_css, dest_custom):
            written.append(dest_custom)

    for src_file, dest_rel in sorted(extra_files, key=lambda item: item[1].as_posix()):
        dest_extra = out_dir / dest_rel
        if copy_if_changed(src_file, dest_extra):
            written.append(dest_extra)

    return written


def emit_copies(site: Site, out_dir: Path) -> list[Path]:
    """Copy planned ``AssetCopy`` files into ``out_dir`` using content-hash skipping."""
    validate_safe_output_dir(out_dir, site.config)
    written: list[Path] = []
    for asset in sorted(site.assets, key=lambda a: a.dest_rel.as_posix()):
        dest = out_dir / asset.dest_rel
        if copy_if_changed(asset.src, dest):
            written.append(dest)
    return written


def _is_live_tmp_file(name: str) -> bool:
    """Return True if ``name`` is a ``.tmp.*`` file that must be preserved.

    Orphaned ``.tmp.<pid>.<tid>`` files left behind when a build process is
    killed (e.g. ``SIGKILL``) are safe to remove once ``<pid>`` is no longer
    running. Unknown ``.tmp.*`` names and live PIDs are preserved so
    concurrent builds never delete each other's in-flight writes.
    """
    if not name.startswith(".tmp."):
        return False
    parts = name.split(".")
    if len(parts) != 4 or not parts[2].isdigit() or not parts[3].isdigit():
        return True
    if os.name != "posix":
        return True
    pid = int(parts[2])
    if pid <= 0:
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def clean_stale_files(
    out_dir: Path,
    expected_rel_paths: Iterable[PurePosixPath | str],
    config: Config,
) -> list[Path]:
    """Remove files in ``out_dir`` not produced by the current build and update manifest.

    Refuses to delete anything if ``out_dir`` fails safety validation. Returns
    removed file paths in deterministic order.
    """
    validate_safe_output_dir(out_dir, config)
    resolved_out = out_dir.resolve()
    if not resolved_out.exists():
        return []

    expected = sorted({p if isinstance(p, str) else p.as_posix() for p in expected_rel_paths})
    expected_set = set(expected)
    expected_set.add(MANIFEST_FILENAME)
    cache_dir_rel = PurePosixPath(config.cache.dir.strip("/")).as_posix()

    removed: list[Path] = []
    dirs_bottom_up: list[str] = []

    def _scan_dir(curr_str: str, rel_dir_str: str) -> None:
        with os.scandir(curr_str) as it:
            entries = sorted(it, key=lambda e: e.name)
        for entry in entries:
            name = entry.name
            entry_rel_posix = name if not rel_dir_str else f"{rel_dir_str}/{name}"
            if entry_rel_posix == cache_dir_rel:
                continue
            e_path_str = entry.path
            if entry.is_dir(follow_symlinks=False):
                _scan_dir(e_path_str, entry_rel_posix)
                dirs_bottom_up.append(e_path_str)
            elif (
                (entry.is_file(follow_symlinks=False) or entry.is_symlink())
                and not _is_live_tmp_file(name)
                and entry_rel_posix not in expected_set
            ):
                ep = Path(e_path_str)
                ep.unlink(missing_ok=True)
                removed.append(ep)

    _scan_dir(str(resolved_out), "")

    for directory_str in dirs_bottom_up:
        try:
            with os.scandir(directory_str) as it:
                if next(it, None) is None:
                    os.rmdir(directory_str)
        except OSError:
            pass

    manifest_bytes = (json.dumps({"files": expected}, indent=2) + "\n").encode("utf-8")
    write_if_changed(resolved_out / MANIFEST_FILENAME, manifest_bytes)
    return sorted(removed)


def clean_output_dir(out_dir: Path, config: Config) -> tuple[int, bool]:
    """Remove manifest-tracked outputs and warm cache inside ``out_dir``.

    Refuses unsafe directories via ``validate_safe_output_dir`` and ignores any
    manifest path resolving outside ``out_dir``. Returns ``(removed_files, removed_cache)``.
    """
    validate_safe_output_dir(out_dir, config)
    resolved_out = out_dir.resolve()
    if not resolved_out.exists():
        return 0, False
    if not resolved_out.is_dir():
        raise ConfigError(f"Output path is not a directory: {resolved_out}")

    removed_count = 0
    manifest_path = resolved_out / MANIFEST_FILENAME
    if manifest_path.is_file():
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        raw_files = data.get("files", []) if isinstance(data, dict) else []
        if isinstance(raw_files, list):
            for rel_item in raw_files:
                if not isinstance(rel_item, str):
                    continue
                rel_posix = PurePosixPath(rel_item.replace("\\", "/"))
                if (
                    not rel_posix.parts
                    or rel_posix.is_absolute()
                    or ".." in rel_posix.parts
                    or rel_posix == PurePosixPath(".")
                ):
                    continue
                candidate = resolved_out / rel_posix
                try:
                    parent_res = candidate.parent.resolve()
                except OSError:
                    continue
                if parent_res != resolved_out and resolved_out not in parent_res.parents:
                    continue
                if candidate.is_symlink() or candidate.is_file():
                    candidate.unlink(missing_ok=True)
                    removed_count += 1
        manifest_path.unlink(missing_ok=True)
        removed_count += 1

    removed_cache = False
    cache_rel = PurePosixPath(config.cache.dir.strip("/"))
    if cache_rel.parts and ".." not in cache_rel.parts and not cache_rel.is_absolute():
        cache_path = resolved_out / cache_rel
        try:
            cache_res = cache_path.resolve()
        except OSError:
            cache_res = cache_path
        if (cache_path.is_dir() and not cache_path.is_symlink()) and (
            resolved_out in cache_res.parents
        ):
            shutil.rmtree(cache_path)
            removed_cache = True
        elif cache_path.is_symlink():
            cache_path.unlink(missing_ok=True)
            removed_cache = True

    # Prune now-empty directories inside resolved_out bottom-up
    for root_str, _dirnames, _ in os.walk(resolved_out, topdown=False, followlinks=False):
        root_p = Path(root_str)
        if root_p == resolved_out:
            continue
        with contextlib.suppress(OSError):
            if not any(root_p.iterdir()):
                root_p.rmdir()

    return removed_count, removed_cache
