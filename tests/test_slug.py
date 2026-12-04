"""Unit tests for GitHub-compatible heading slugification."""

from __future__ import annotations

from md2site.slug import Slugger


def test_slug_basic_punctuation_and_spaces() -> None:
    slugger = Slugger()
    assert slugger.slug("Hello, World!") == "hello-world"
    assert slugger.slug("A & B") == "a--b"
    assert slugger.slug("snake_case-and-kebab") == "snake_case-and-kebab"


def test_slug_duplicates() -> None:
    slugger = Slugger()
    assert slugger.slug("Setup") == "setup"
    assert slugger.slug("Setup") == "setup-1"
    assert slugger.slug("Setup") == "setup-2"
    assert slugger.slug("Setup 1") == "setup-1-1"


def test_slug_unicode_and_emoji() -> None:
    slugger = Slugger()
    assert slugger.slug("Café & Résumé") == "café--résumé"
    assert slugger.slug("🚀 Launch") == "launch"
    assert slugger.slug("🚀") == "section"
    assert slugger.slug("✨") == "section-1"
