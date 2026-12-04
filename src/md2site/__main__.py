"""Entry point for ``python -m md2site``."""

from __future__ import annotations

import sys

from md2site.cli import main

if __name__ == "__main__":
    sys.exit(main())
