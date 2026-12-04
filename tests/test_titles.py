"""Unit tests for title humanization, H1 extraction, and title precedence."""

from __future__ import annotations

import pytest

from md2site.titles import extract_h1, humanize, page_title


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("01_getting-started", "Getting Started"),
        ("api_reference", "API Reference"),
        ("2-quick start", "Quick Start"),
        ("café_guide", "Café Guide"),
        ("cli-ui-css-html-json-url", "CLI UI CSS HTML JSON URL"),
        ("ai_sql_ci_cd_ide", "AI SQL CI CD IDE"),
        ("003.overview", "Overview"),
        ("01", "01"),
    ],
)
def test_humanize(raw: str, expected: str) -> None:
    assert humanize(raw) == expected


def test_extract_h1_ignores_fenced_code_blocks() -> None:
    body = """\
Intro paragraph.

```markdown
# Not a title in backtick fence
```

~~~python
# Not a title in tilde fence
~~~

## Subheading first

# Real Document Title #

# Second H1 Ignored
"""
    assert extract_h1(body) == "Real Document Title"


def test_extract_h1_returns_none_when_absent() -> None:
    body = "```bash\n# comment\n```\n\n## Only H2\n"
    assert extract_h1(body) is None


def test_page_title_precedence() -> None:
    body = "# Heading Title\n\nBody text.\n"
    assert page_title({"title": "Front Matter Title"}, body, "01_file.md") == "Front Matter Title"
    assert page_title({}, body, "01_file.md") == "Heading Title"
    assert page_title({}, "No heading here.", "01_getting-started.md") == "Getting Started"
