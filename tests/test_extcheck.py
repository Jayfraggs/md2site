"""External link checker tests (no real internet: local servers only)."""

from __future__ import annotations

import json
import socket
from pathlib import Path

import pytest

import md2site.extcheck  # noqa: F401  (import ssl etc. before sockets are patched)
from md2site.cli import main
from md2site.config import ConfigError, load_config


def write_docs(
    tmp_path: Path, files: dict[str, str], config: dict[str, object] | None = None
) -> Path:
    docs = tmp_path / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    for rel, content in files.items():
        target = docs / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    if config is not None:
        (docs / "md2site.config.json").write_text(json.dumps(config), encoding="utf-8")
    return docs


def test_check_without_external_never_touches_the_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """MANDATORY: plain `check` must not open a socket or create external.json."""
    docs = write_docs(
        tmp_path,
        {"index.md": "# Home\n\n[x](https://example.com/a) ![i](http://example.org/i.png)\n"},
    )

    def boom(*args: object, **kwargs: object) -> None:
        raise AssertionError("network access attempted without --external")

    monkeypatch.setattr(socket, "socket", boom)
    monkeypatch.setattr(socket, "create_connection", boom)
    monkeypatch.setattr(socket, "getaddrinfo", boom)
    assert main(["check", str(docs)]) == 0
    assert main(["check", str(docs), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert "external" not in out
    assert not list(tmp_path.rglob("external.json"))


def test_refresh_and_allow_private_require_external(tmp_path: Path) -> None:
    docs = write_docs(tmp_path, {"index.md": "# Home\n"})
    assert main(["check", str(docs), "--refresh"]) == 2
    assert main(["fix", str(docs), "--allow-private"]) == 2


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("timeout", 0),
        ("timeout", 121),
        ("concurrency", 33),
        ("concurrency", 0),
        ("retries", 6),
        ("ttl_hours", -1),
        ("per_host", 9),
        ("per_host", 0),
    ],
)
def test_external_check_config_validation(tmp_path: Path, key: str, value: int) -> None:
    docs = write_docs(tmp_path, {"index.md": "# Home\n"}, {"external_check": {key: value}})
    with pytest.raises(ConfigError, match=f"external_check.{key}"):
        load_config(docs)


def test_external_check_config_defaults(tmp_path: Path) -> None:
    docs = write_docs(tmp_path, {"index.md": "# Home\n"})
    cfg = load_config(docs).external_check
    assert (cfg.timeout, cfg.concurrency, cfg.retries, cfg.ttl_hours, cfg.per_host) == (
        10,
        8,
        1,
        168,
        2,
    )
    assert cfg.ignore == ()
