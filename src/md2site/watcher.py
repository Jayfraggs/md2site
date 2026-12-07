"""Filesystem watcher and incremental rebuild coordinator."""

from __future__ import annotations

import threading
import time
import webbrowser
from collections.abc import Callable, Iterable
from pathlib import Path, PurePosixPath
from typing import Any

from markdown_it import MarkdownIt
from markdown_it.token import Token
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from md2site.assets import MANIFEST_FILENAME, write_if_changed
from md2site.build import BuildResult, run_pipeline
from md2site.config import Config, ConfigError, load_config
from md2site.diagnostics import format_diagnostics
from md2site.diagnostics_catalog import MD2S008
from md2site.frontmatter import split_front_matter
from md2site.links import SiteIndex, build_index, resolve_site_with_index
from md2site.markdown import make_engine, parse, render
from md2site.model import Diagnostic, Page, Site
from md2site.nav import flatten
from md2site.render import RenderSession, render_page
from md2site.search import build_search_payloads
from md2site.server import first_page_url, start_server, stop_server
from md2site.titles import page_title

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


def _extract_outgoing_targets(tokens: Iterable[Token]) -> tuple[str, ...]:
    targets: list[str] = []
    for token in tokens:
        if token.type == "inline" and token.children:
            for child in token.children:
                if child.type == "link_open":
                    wl = child.meta.get("wikilink")
                    if wl is not None:
                        targets.append(f"wl:{wl.get('raw', '')}")
                    else:
                        targets.append(f"href:{child.attrGet('href') or ''}")
                elif child.type == "image":
                    wl = child.meta.get("wikilink")
                    if wl is not None:
                        targets.append(f"wlembed:{wl.get('raw', '')}")
                    else:
                        targets.append(f"src:{child.attrGet('src') or ''}")
    return tuple(targets)


def _page_signature(page: Page, outgoing: tuple[str, ...]) -> tuple[Any, ...]:
    return (
        page.title,
        page.order,
        page.hidden,
        page.draft,
        page.aliases,
        page.meta.get("search"),
        bool(page.meta.get("_has_mermaid")),
        bool(page.meta.get("_has_math")),
        tuple(page.headings),
        outgoing,
    )


class WatchSession:
    """Coordinates initial builds, incremental fast-path updates, and full rebuilds."""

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
        self._engine: MarkdownIt = make_engine(config)
        self._outgoing_by_rel: dict[PurePosixPath, tuple[str, ...]] = {}
        self._page_by_src: dict[Path, Page] = {}
        self._include_dependents: dict[Path, tuple[PurePosixPath, ...]] = {}
        self._nav_source: Path | None = None
        self._site_index: SiteIndex | None = None
        self._render_session: RenderSession | None = None
        self._lock = threading.Lock()

    def initial_build(self) -> BuildResult:
        with self._lock:
            result = run_pipeline(self.config, drafts=self.drafts, write=True)
            self.last_result = result
            self._refresh_outgoing_cache(result.site)
            return result

    def _refresh_outgoing_cache(self, site: Site) -> None:
        self._outgoing_by_rel = {p.rel: _extract_outgoing_targets(p.tokens) for p in site.pages}
        self._page_by_src = {p.src: p for p in site.pages}
        self._include_dependents = dict(site.include_dependents)
        self._nav_source = site.nav_source.resolve() if site.nav_source is not None else None
        self._site_index = build_index(site)
        sharded = (
            self.config.search.enabled
            and (self.config.output_dir / "assets" / "search-index-meta.js").is_file()
        )
        self._render_session = RenderSession.create(site, search_sharded=sharded)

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
        t0 = time.perf_counter()
        resolved_changes = {p.resolve() for p in changed_paths}

        # Config changed -> reload and full rebuild
        if self.config_file is not None and self.config_file.resolve() in resolved_changes:
            try:
                new_cfg = load_config(self.path_arg, config_file=self.config_file)
                # Preserve CLI overrides like --out or --mode if they differed from loaded file
                if self.config.output_dir != new_cfg.output_dir and self.config_file is None:
                    pass
                self.config = new_cfg
                self._engine = make_engine(self.config)
            except (ConfigError, OSError) as exc:
                return None, False, f"Config error (serving previous build): {exc}"

        if self.last_result is None:
            result = self.initial_build()
            return result, False, None

        # Changed file is an included dependency or active nav file -> full rebuild
        include_dep_hit = any(p in self._include_dependents for p in resolved_changes)
        nav_file_hit = self._nav_source is not None and self._nav_source in resolved_changes

        # Attempt incremental fast path when exactly 1 existing Markdown page changed
        if not include_dep_hit and not nav_file_hit and len(resolved_changes) == 1:
            changed_file = next(iter(resolved_changes))
            if changed_file.suffix.lower() in _MD_EXTENSIONS and changed_file.is_file():
                target_page = self._page_by_src.get(changed_file)
                if target_page is not None:
                    inc_result = self._try_incremental(target_page, t0)
                    if inc_result is not None:
                        return inc_result, True, None

        try:
            result = run_pipeline(self.config, drafts=self.drafts, write=True)
            self.last_result = result
            self._refresh_outgoing_cache(result.site)
            return result, False, None
        except (ConfigError, OSError) as exc:
            return None, False, f"Build error (serving previous build): {exc}"

    def _try_incremental(self, target_page: Page, t0: float) -> BuildResult | None:
        """Re-render a single page + search index if structure/links are unchanged."""
        assert self.last_result is not None
        try:
            raw_text = target_page.src.read_bytes().decode("utf-8-sig", errors="replace")
        except OSError:
            return None

        meta, body, body_offset, fm_err = split_front_matter(
            raw_text,
            max_bytes=self.config.max_front_matter_bytes,
            parser=self.config.frontmatter.parser,
        )
        if fm_err is not None:
            return None
        if self.config.includes.enabled and ("{{#" in body or "--8<--" in body):
            return None

        new_title = page_title(meta, body, target_page.rel.name)
        raw_order = meta.get("order")
        new_order = (
            float(raw_order)
            if isinstance(raw_order, (int, float)) and not isinstance(raw_order, bool)
            else None
        )
        new_hidden = bool(meta.get("hidden", False))
        new_draft = bool(meta.get("draft", False))
        raw_aliases = meta.get("aliases")
        new_aliases = (
            tuple(str(x) for x in raw_aliases if x is not None)
            if isinstance(raw_aliases, list)
            else ((raw_aliases,) if isinstance(raw_aliases, str) and raw_aliases else ())
        )

        probe = Page(
            src=target_page.src,
            rel=target_page.rel,
            out_rel=target_page.out_rel,
            title=new_title,
            order=new_order,
            hidden=new_hidden,
            draft=new_draft,
            aliases=new_aliases,
            tags=target_page.tags,
            meta=dict(meta),
        )
        parse(probe, body, self._engine, body_line_offset=body_offset)
        site = self.last_result.site
        target_file = target_page.rel.as_posix()
        preserved_diags = [
            d for d in site.diagnostics if d.file != target_file or d.code == MD2S008
        ]
        single_site = Site(
            config=site.config,
            pages=site.pages,
            nav=site.nav,
            by_rel=site.by_rel,
            assets=list(site.assets),
            diagnostics=preserved_diags,
        )
        resolve_site_with_index(single_site, index=self._site_index, pages=[probe])
        new_outgoing = _extract_outgoing_targets(probe.tokens)

        old_outgoing = self._outgoing_by_rel.get(target_page.rel, ())
        if _page_signature(probe, new_outgoing) != _page_signature(target_page, old_outgoing):
            return None

        # Structural metadata, headings, and outgoing links match -> incremental update
        target_page.tokens = probe.tokens
        target_page.text = probe.text
        target_page.meta = probe.meta

        written: list[Path] = []
        skipped = 0
        body_html = render(target_page, self._engine)
        full_html = render_page(site, target_page, body_html, session=self._render_session)
        dest_html = self.config.output_dir / target_page.out_rel
        if write_if_changed(dest_html, full_html.encode("utf-8")):
            written.append(dest_html)
        else:
            skipped += 1

        if self.config.search.enabled:
            assets_dir = self.config.output_dir / "assets"
            was_sharded = (assets_dir / "search-index-meta.js").is_file()
            payloads = build_search_payloads(site)
            if payloads.sharded != was_sharded:
                return None
            if payloads.sharded and payloads.meta_js is not None:
                dest_meta = assets_dir / "search-index-meta.js"
                if write_if_changed(dest_meta, payloads.meta_js.encode("utf-8")):
                    written.append(dest_meta)
                else:
                    skipped += 1
                for idx, shard_js in enumerate(payloads.body_shards):
                    dest_shard = assets_dir / f"search-body-{idx}.js"
                    if write_if_changed(dest_shard, shard_js.encode("utf-8")):
                        written.append(dest_shard)
                    else:
                        skipped += 1
            elif payloads.index_js is not None:
                dest_idx = assets_dir / "search-index.js"
                if write_if_changed(dest_idx, payloads.index_js.encode("utf-8")):
                    written.append(dest_idx)
                else:
                    skipped += 1

        site.diagnostics = single_site.diagnostics
        duration_ms = int((time.perf_counter() - t0) * 1000)
        result = BuildResult(
            site=site,
            diagnostics=list(site.diagnostics),
            written_files=written,
            skipped_count=skipped,
            removed_files=[],
            duration_ms=duration_ms,
        )
        self.last_result = result
        return result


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
