"""Integration tests for WikiMemory."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from faam import WikiMemory, WikiConfig
from faam._errors import PageNotFoundError


def test_wiki_init_creates_structure(wiki_dir: Path, config: WikiConfig):
    wiki = WikiMemory(config)
    assert (wiki_dir / "pages").exists()
    assert (wiki_dir / "_sources").exists()
    assert (wiki_dir / "index.md").exists()
    assert (wiki_dir / "log.md").exists()


def test_wiki_accepts_path(wiki_dir: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    wiki = WikiMemory(wiki_dir)
    assert wiki._config.wiki_dir == wiki_dir


def test_wiki_stats_empty(wiki: WikiMemory):
    stats = wiki.stats()
    assert stats["page_count"] == 0
    assert stats["source_count"] == 0
    assert not stats["watching"]


def test_ingest_text_source(wiki: WikiMemory, tmp_path: Path):
    source = tmp_path / "doc.txt"
    source.write_text("Hello world. This is a test document about Python agents.")

    result = wiki.ingest(source)
    assert result.source_id.startswith("src-")
    assert not result.dry_run
    # Pages created includes the new concept page + source page
    assert len(result.pages_created) >= 1


def test_ingest_dry_run(wiki: WikiMemory, tmp_path: Path):
    source = tmp_path / "doc.txt"
    source.write_text("Test content.")

    result = wiki.ingest(source, dry_run=True)
    assert result.dry_run
    # In dry_run mode no pages are written
    assert result.pages_created == []
    assert result.pages_updated == []


def test_ingest_custom_source_id(wiki: WikiMemory, tmp_path: Path):
    source = tmp_path / "doc.txt"
    source.write_text("Test.")
    result = wiki.ingest(source, source_id="my-custom-id")
    assert result.source_id == "my-custom-id"


def test_list_pages_after_ingest(wiki: WikiMemory, tmp_path: Path):
    source = tmp_path / "doc.txt"
    source.write_text("Test content for agents.")
    wiki.ingest(source)

    pages = wiki.list_pages()
    assert len(pages) >= 1


def test_get_page_after_ingest(wiki: WikiMemory, tmp_path: Path):
    source = tmp_path / "doc.txt"
    source.write_text("Test content.")
    result = wiki.ingest(source)

    if result.pages_created:
        slug = result.pages_created[0]
        content = wiki.get_page(slug)
        assert isinstance(content, str)
        assert len(content) > 0


def test_get_page_not_found(wiki: WikiMemory):
    with pytest.raises(PageNotFoundError):
        wiki.get_page("concepts/does-not-exist")


def test_delete_page(wiki: WikiMemory, tmp_path: Path):
    source = tmp_path / "doc.txt"
    source.write_text("Test content.")
    result = wiki.ingest(source)

    if result.pages_created:
        slug = result.pages_created[0]
        wiki.delete_page(slug)
        with pytest.raises(PageNotFoundError):
            wiki.get_page(slug)


def test_context_manager(config: WikiConfig):
    with WikiMemory(config) as wiki:
        assert wiki is not None
    # Stop_watching was called (no-op if not watching)


def test_auto_watch_requires_explicit_watch_dir(wiki_dir: Path):
    config = WikiConfig(
        wiki_dir=wiki_dir,
        anthropic_api_key="test-key",
        auto_watch=True,
        watch_dir=None,  # Not set
    )
    with pytest.raises(ValueError, match="watch_dir"):
        WikiMemory(config)


def test_auto_watch_rejects_same_dir(wiki_dir: Path):
    config = WikiConfig(
        wiki_dir=wiki_dir,
        anthropic_api_key="test-key",
        auto_watch=True,
        watch_dir=wiki_dir,  # Same as wiki_dir
    )
    with pytest.raises(ValueError, match="feedback loop"):
        WikiMemory(config)
