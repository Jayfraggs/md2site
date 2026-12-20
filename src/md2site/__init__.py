"""md2site: Compile a folder of Markdown into a static, offline-capable HTML docs site."""

from __future__ import annotations

from typing import Any

__version__ = "1.0.0rc1"

__all__ = ["__version__", "main"]


def __getattr__(name: str) -> Any:
    if name == "main":
        from md2site.cli import main

        return main
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
