"""Tests for _wiki_io utilities."""
from __future__ import annotations

from pathlib import Path

import pytest

from faam._wiki_io import (
    build_page_frontmatter,
    parse_page_from_markdown,
    read_page,
    slug_to_path,
    slugify,
    write_page,
)


def test_slugify_basic():
    assert slugify("Hello World") == "hello-world"


def test_slugify_special_chars():
    assert slugify("Foo & Bar: Baz!") == "foo-bar-baz"


def test_slugify_subdir():
    # Subdir slashes are preserved
    assert slugify("concepts/my topic") == "concepts/my-topic"


def test_slug_to_path(tmp_path: Path):
    wiki_dir = tmp_path / "wiki"
    path = slug_to_path(wiki_dir, "concepts/foo", "pages")
    assert path == wiki_dir / "pages" / "concepts" / "foo.md"


def test_write_and_read_page(tmp_path: Path):
    path = tmp_path / "test.md"
    fm = {"title": "Test", "slug": "test", "type": "concept"}
    body = "# Test\n\nHello world."
    write_page(path, fm, body)

    read_fm, read_body = read_page(path)
    assert read_fm["title"] == "Test"
    assert "Hello world" in read_body


def test_parse_page_from_markdown_with_frontmatter():
    raw = """\
---
title: Test Page
slug: test-page
---

# Body
"""
    fm, body = parse_page_from_markdown(raw)
    assert fm["title"] == "Test Page"
    assert "# Body" in body


def test_parse_page_from_markdown_no_frontmatter():
    raw = "# Just a body\n\nNo frontmatter here."
    fm, body = parse_page_from_markdown(raw)
    assert fm == {}
    assert "Just a body" in body


def test_build_page_frontmatter():
    fm = build_page_frontmatter(
        title="My Page",
        slug="concepts/my-page",
        page_type="concept",
        tags=["python"],
        source_ids=["src-abc"],
    )
    assert fm["title"] == "My Page"
    assert fm["type"] == "concept"
    assert "src-abc" in fm["source_ids"]
    assert "created_at" in fm
    assert "last_updated" in fm
