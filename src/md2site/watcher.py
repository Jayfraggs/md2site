"""Filesystem watcher and incremental rebuild coordinator."""

from __future__ import annotations

import threading
import time
import webbrowser
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Any

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from md2site.assets import MANIFEST_FILENAME
from md2site.build import BuildResult, run_pipeline
from md2site.config import Config, ConfigError, load_config
from md2site.diagnostics import format_diagnostics
from md2site.model import Diagnostic, Site
from md2site.nav import flatten
from md2site.server import first_page_url, start_server, stop_server

_EDITOR_TEMP_SUFFIXES = (".swp", ".swo", ".swx", ".tmp", "~")
_MD_EXTENSIONS = frozenset({".md", ".mdx", ".markdown"})


def should_ignore_path(path: Path, config: Config) -> bool:
    """Return True if a filesystem event path should be ignored by watch mode."""
    name = path.name
    if not name:
        return True
    if name == MANIFEST_FILENAME or name == "4913":
        return True
    if name.endswith(_EDITOR_TEMP_SUFFIXES):
        return True
    if name.startswith(".#") or (name.startswith("#") and name.endswith("#")):
        return True

    # Ignore anything inside output_dir
    out_resolved = config.output_dir.resolve()
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    if resolved == out_resolved or out_resolved in resolved.parents:
        return True

    # Ignore dot-files / dot-directories under docs_dir or config dir
    docs_resolved = config.docs_dir.resolve()
    try:
        rel_parts = resolved.relative_to(docs_resolved).parts
        if any(part.startswith(".") for part in rel_parts):
            return True
    except ValueError:
        if name.startswith("."):
            return True

    return False


class EventDebouncer:
    """Coalesce bursts of filesystem events over ``delay_s`` seconds."""

    def __init__(
        self,
        callback: Callable[[set[Path]], None],
        *,
        delay_s: float = 0.15,
    ) -> None:
        self._callback = callback
        self._delay_s = delay_s
        self._lock = threading.Lock()
        self._pending: set[Path] = set()
        self._timer: threading.Timer | None = None
        self._stopped = False

    def push(self, path: Path) -> None:
        with self._lock:
            if self._stopped:
                return
            self._pending.add(path)
            if self._timer is not None:
                self._timer.cancel()
            timer = threading.Timer(self._delay_s, self._on_timer)
            timer.daemon = True
            self._timer = timer
            timer.start()

    def _on_timer(self) -> None:
        self.flush_now()

    def flush_now(self) -> set[Path]:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            batch = set(self._pending)
            self._pending.clear()
        if batch and not self._stopped:
            self._callback(batch)
        return batch

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            self._pending.clear()


class WatchSession:
    """Coordinates initial builds and warm incremental rebuilds."""

    def __init__(
        self,
        config: Config,
        *,
        path_arg: Path | str = ".",
        config_file: Path | str | None = None,
        drafts: bool = False,
    ) -> None:
        self.config = config
        self.path_arg = path_arg
        self.config_file = Path(config_file).resolve() if config_file else config.config_path
        self.drafts = drafts
        self.last_result: BuildResult | None = None
        self._headings_by_rel: dict[PurePosixPath, tuple[Any, ...]] = {}
        self._title_by_rel: dict[PurePosixPath, str] = {}
        self._page_rel_by_src: dict[Path, PurePosixPath] = {}
        self._include_dependents: dict[Path, tuple[PurePosixPath, ...]] = {}
        self._nav_source: Path | None = None
        self._warm_cache: Any = None
        self._watch_mem: dict[str, Any] = {}
        self._lock = threading.Lock()

    def initial_build(self) -> BuildResult:
        with self._lock:
            result = run_pipeline(
                self.config,
                drafts=self.drafts,
                write=True,
                use_cache=True,
                _watch_mem=self._watch_mem,
            )
            self.last_result = result
            self._warm_cache = result._warm_cache
            self._refresh_watch_state(result.site)
            return result

    def _refresh_watch_state(self, site: Site) -> None:
        self._headings_by_rel = {p.rel: tuple(p.headings) for p in site.pages}
        self._title_by_rel = {p.rel: p.title for p in site.pages}
        self._page_rel_by_src = {p.src: p.rel for p in site.pages}
        self._include_dependents = dict(site.include_dependents)
        self._nav_source = site.nav_source.resolve() if site.nav_source is not None else None

    def handle_changes(
        self, changed_paths: set[Path]
    ) -> tuple[BuildResult | None, bool, str | None]:
        """Process a coalesced batch of changed paths.

        Returns ``(result, was_incremental, error_message)``. On mid-edit
        config/syntax errors, keeps the last good build intact and returns an
        error string instead of raising.
        """
        with self._lock:
            return self._handle_changes_locked(changed_paths)

    def _handle_changes_locked(
        self, changed_paths: set[Path]
    ) -> tuple[BuildResult | None, bool, str | None]:
        resolved_changes = {p.resolve() for p in changed_paths}

        cfg_hit = self.config_file is not None and self.config_file.resolve() in resolved_changes
        if cfg_hit:
            try:
                new_cfg = load_config(self.path_arg, config_file=self.config_file)
                self.config = new_cfg
            except (ConfigError, OSError) as exc:
                return None, False, f"Config error (serving previous build): {exc}"

        if self.last_result is None:
            result = run_pipeline(
                self.config,
                drafts=self.drafts,
                write=True,
                use_cache=True,
                _in_memory_cache=self._warm_cache,
                _watch_mem=self._watch_mem,
            )
            self.last_result = result
            self._warm_cache = result._warm_cache
            self._refresh_watch_state(result.site)
            return result, False, None

        include_dep_hit = any(p in self._include_dependents for p in resolved_changes)
        nav_file_hit = self._nav_source is not None and self._nav_source in resolved_changes

        prev_headings = self._headings_by_rel
        prev_titles = self._title_by_rel
        prev_rel_by_src = self._page_rel_by_src

        hints = (
            resolved_changes if (not cfg_hit and not include_dep_hit and not nav_file_hit) else None
        )
        if hints is None:
            self._watch_mem.clear()
            self.last_result = None
        try:
            result = run_pipeline(
                self.config,
                drafts=self.drafts,
                write=True,
                use_cache=True,
                _in_memory_cache=self._warm_cache,
                _watch_changed_hints=hints,
                _watch_mem=self._watch_mem,
            )
        except (ConfigError, OSError) as exc:
            return None, False, f"Build error (serving previous build): {exc}"

        single_page_body_only = False
        if (
            not cfg_hit
            and not include_dep_hit
            and not nav_file_hit
            and len(resolved_changes) == 1
            and result.cache_reused_count > 0
            and result.cache_rendered_count <= 1
            and not result.removed_files
        ):
            changed_file = next(iter(resolved_changes))
            target_rel = prev_rel_by_src.get(changed_file)
            if target_rel is not None:
                cur_page = next((p for p in result.site.pages if p.rel == target_rel), None)
                if (
                    cur_page is not None
                    and tuple(cur_page.headings) == prev_headings.get(target_rel)
                    and cur_page.title == prev_titles.get(target_rel)
                ):
                    single_page_body_only = True

        self.last_result = result
        self._warm_cache = result._warm_cache
        self._refresh_watch_state(result.site)
        return result, single_page_body_only, None


class _WatchdogHandler(FileSystemEventHandler):
    """Forwards non-ignored watchdog events into ``EventDebouncer``."""

    def __init__(self, config: Config, debouncer: EventDebouncer) -> None:
        self._config = config
        self._debouncer = debouncer

    def _maybe_push(self, raw_path: str | bytes) -> None:
        path_str = (
            raw_path.decode("utf-8", errors="replace") if isinstance(raw_path, bytes) else raw_path
        )
        path = Path(path_str)
        if not should_ignore_path(path, self._config):
            self._debouncer.push(path)

    def on_modified(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._maybe_push(event.src_path)

    def on_created(self, event: FileSystemEvent) -> None:
        self._maybe_push(event.src_path)

    def on_deleted(self, event: FileSystemEvent) -> None:
        self._maybe_push(event.src_path)

    def on_moved(self, event: FileSystemEvent) -> None:
        self._maybe_push(event.src_path)
        dest = getattr(event, "dest_path", None)
        if dest:
            self._maybe_push(dest)


def watch_and_serve(
    config: Config,
    *,
    path_arg: Path | str = ".",
    config_file: Path | str | None = None,
    host: str = "127.0.0.1",
    port: int = 8000,
    open_browser: bool = False,
    emit_msg: Callable[[str], None] | None = None,
) -> int:
    """Build, serve with SSE live reload, and watch for changes until Ctrl-C."""

    def _log(msg: str) -> None:
        if emit_msg is not None:
            emit_msg(msg)

    session = WatchSession(config, path_arg=path_arg, config_file=config_file)
    initial = session.initial_build()
    _print_watch_diagnostics(
        _log, initial.diagnostics, initial.duration_ms, len(initial.site.pages)
    )

    server, thread = start_server(config.output_dir, host=host, port=port)
    flat = flatten(initial.site.nav)
    first_rel = flat[0].out_rel if flat else PurePosixPath("index.html")
    url = first_page_url(server, first_rel)
    _log(f"Serving {config.output_dir} at {url} (Ctrl-C to stop)")

    if open_browser:
        webbrowser.open(url)

    def _on_debounced(paths: set[Path]) -> None:
        result, incremental, err = session.handle_changes(paths)
        if err is not None:
            _log(err)
            return
        if result is not None:
            mode = "incremental" if incremental else "full"
            _print_watch_diagnostics(
                _log,
                result.diagnostics,
                result.duration_ms,
                len(result.site.pages),
                mode=mode,
            )
            server.broadcaster.broadcast("reload")

    debouncer = EventDebouncer(_on_debounced, delay_s=0.15)
    handler = _WatchdogHandler(config, debouncer)
    observer = Observer()
    docs_res = config.docs_dir.resolve()
    observer.schedule(handler, str(docs_res), recursive=True)
    watched_dirs: set[Path] = {docs_res}
    if config.config_path is not None:
        cfg_dir = config.config_path.resolve().parent
        if cfg_dir != docs_res and docs_res not in cfg_dir.parents:
            observer.schedule(handler, str(cfg_dir), recursive=False)
            watched_dirs.add(cfg_dir)
    for inc_dep in sorted(initial.site.include_dependents):
        dep_dir = inc_dep.parent.resolve()
        if dep_dir not in watched_dirs and docs_res not in dep_dir.parents:
            observer.schedule(handler, str(dep_dir), recursive=False)
            watched_dirs.add(dep_dir)
    if initial.site.nav_source is not None:
        nav_dir = initial.site.nav_source.resolve().parent
        if nav_dir not in watched_dirs and docs_res not in nav_dir.parents:
            observer.schedule(handler, str(nav_dir), recursive=False)
            watched_dirs.add(nav_dir)
    del initial
    observer.start()

    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        _log("Stopping watch server...")
    finally:
        observer.stop()
        observer.join(timeout=2.0)
        debouncer.stop()
        stop_server(server, thread)

    return 0


def _print_watch_diagnostics(
    log: Callable[[str], None],
    diagnostics: list[Diagnostic],
    duration_ms: int,
    pages_count: int,
    *,
    mode: str = "initial",
) -> None:
    if diagnostics:
        log(format_diagnostics(diagnostics))
    log(f"[{mode}] {pages_count} pages built in {duration_ms} ms ({len(diagnostics)} diagnostics)")
