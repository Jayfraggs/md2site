"""Core shared data model types for md2site."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any

from md2site.config import Config

if TYPE_CHECKING:
    from md2site.graph import LinkGraph


@dataclass(frozen=True, slots=True)
class Heading:
    """A parsed Markdown heading with its generated anchor ID."""

    level: int
    text: str
    id: str


@dataclass(frozen=True, slots=True)
class AssetCopy:
    """An asset file scheduled to be copied into the output directory."""

    src: Path
    dest_rel: PurePosixPath


@dataclass(slots=True)
class Page:
    """A single Markdown page and its parsed/resolved artifacts."""

    src: Path
    rel: PurePosixPath
    out_rel: PurePosixPath
    title: str
    order: float | None
    hidden: bool
    draft: bool
    aliases: tuple[str, ...]
    tags: tuple[str, ...]
    meta: dict[str, Any]
    headings: list[Heading] = field(default_factory=list)
    tokens: list[Any] = field(default_factory=list)
    text: str = ""
    needs: set[str] = field(default_factory=set)
    kind: str = "markdown"
    _body: str | None = field(default=None, init=False, repr=False)
    _body_line_offset: int = field(default=0, init=False, repr=False)


@dataclass(slots=True)
class NavNode:
    """A node in the hierarchical navigation tree."""

    label: str
    page: Page | None
    children: list[NavNode]
    is_dir: bool
    dir_rel: PurePosixPath | None = None
    external_href: str | None = None
    is_separator: bool = False
    is_header: bool = False
    section_out_rel: PurePosixPath | None = None


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """A structured diagnostic (error, warning, or info) produced during build or check."""

    level: str
    code: str
    file: str
    line: int | None
    message: str
    target: str | None = None
    suggestion: str | None = None
    suppressed: bool = False
    baselined: bool = False


@dataclass
class Site:
    """Aggregated site state passed across pipeline stages."""

    config: Config
    pages: list[Page]
    nav: list[NavNode]
    by_rel: dict[PurePosixPath, Page]
    assets: list[AssetCopy]
    diagnostics: list[Diagnostic]
    synthetic_out_rels: set[PurePosixPath] = field(default_factory=set)
    graph: LinkGraph | None = None
    include_dependents: dict[Path, tuple[PurePosixPath, ...]] = field(default_factory=dict)
    nav_source: Path | None = None
    nav_source_kind: str = "auto"
    nav_unlisted_count: int = 0
