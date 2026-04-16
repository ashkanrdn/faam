"""Tests for IndexManager."""
from __future__ import annotations

from pathlib import Path

import pytest

from faam._index import IndexManager
from faam._wiki_io import now_iso


def test_initialize_creates_files(tmp_path: Path):
    idx = IndexManager(tmp_path)
    idx.initialize()
    assert (tmp_path / "index.md").exists()
    assert (tmp_path / "index.json").exists()


def test_load_empty(tmp_path: Path):
    idx = IndexManager(tmp_path)
    data = idx.load()
    assert data["pages"] == []
    assert data["sources"] == {}


def test_add_and_retrieve_page(tmp_path: Path):
    idx = IndexManager(tmp_path)
    idx.initialize()
    page = {
        "slug": "concepts/foo",
        "title": "Foo",
        "type": "concept",
        "tags": ["test"],
        "last_updated": now_iso(),
        "source_ids": ["src-abc"],
    }
    idx.add_page(page)
    assert idx.page_exists("concepts/foo")
    pages = idx.get_pages()
    assert any(p["slug"] == "concepts/foo" for p in pages)


def test_remove_page(tmp_path: Path):
    idx = IndexManager(tmp_path)
    idx.initialize()
    page = {"slug": "concepts/bar", "title": "Bar", "type": "concept",
            "tags": [], "last_updated": now_iso(), "source_ids": []}
    idx.add_page(page)
    idx.remove_page("concepts/bar")
    assert not idx.page_exists("concepts/bar")


def test_add_source(tmp_path: Path):
    idx = IndexManager(tmp_path)
    idx.initialize()
    idx.add_source("src-abc", {"original_name": "doc.md", "ingested_at": now_iso(), "page_count": 2})
    assert idx.source_exists("src-abc")


def test_bulk_update(tmp_path: Path):
    idx = IndexManager(tmp_path)
    idx.initialize()
    new_pages = [
        {"slug": "concepts/x", "title": "X", "type": "concept", "tags": [],
         "last_updated": now_iso(), "source_ids": ["src-1"], "summary": ""}
    ]
    idx.bulk_update(new_pages, [], "src-1", {"original_name": "x.md", "ingested_at": now_iso(), "page_count": 1})
    data = idx.load()
    assert data["page_count"] == 1
    assert data["source_count"] == 1
