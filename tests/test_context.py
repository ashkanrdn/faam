"""Tests for ContextBuilder."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from faam._context import ContextBuilder, _tokenise, _score_pages
from faam._index import IndexManager
from faam._wiki_io import build_page_frontmatter, now_iso, slug_to_path, write_page
from faam.config import WikiConfig


@pytest.fixture
def populated_wiki(tmp_path: Path) -> WikiConfig:
    """Wiki with a couple of pages already written."""
    config = WikiConfig(wiki_dir=tmp_path / "wiki", anthropic_api_key="test")
    wiki_dir = config.wiki_dir
    wiki_dir.mkdir(parents=True)
    (wiki_dir / "pages" / "concepts").mkdir(parents=True)
    (wiki_dir / "pages" / "entities").mkdir(parents=True)

    idx = IndexManager(wiki_dir)
    idx.initialize()

    # Write a concept page
    fm = build_page_frontmatter(
        title="Python Agents",
        slug="concepts/python-agents",
        page_type="concept",
        tags=["python", "agents"],
        source_ids=["src-1"],
        created_at=now_iso(),
    )
    write_page(slug_to_path(wiki_dir, "concepts/python-agents", "pages"), fm, "# Python Agents\n\nAgents.")
    idx.add_page({
        "slug": "concepts/python-agents", "title": "Python Agents",
        "type": "concept", "tags": ["python", "agents"],
        "last_updated": now_iso(), "source_ids": ["src-1"], "summary": "Agent frameworks",
    })

    # Write an entity page
    fm2 = build_page_frontmatter(
        title="Auth Service",
        slug="entities/auth-service",
        page_type="entity",
        tags=["auth", "backend"],
        source_ids=["src-2"],
        created_at=now_iso(),
    )
    write_page(slug_to_path(wiki_dir, "entities/auth-service", "pages"), fm2, "# Auth Service\n\nHandles auth.")
    idx.add_page({
        "slug": "entities/auth-service", "title": "Auth Service",
        "type": "entity", "tags": ["auth", "backend"],
        "last_updated": now_iso(), "source_ids": ["src-2"], "summary": "Auth",
    })
    return config


def test_tokenise():
    tokens = _tokenise("Hello World! 123")
    assert "hello" in tokens
    assert "world" in tokens
    assert "123" in tokens


def test_score_pages_ranks_relevant_higher():
    pages = [
        {"slug": "a", "title": "Python Agents Guide", "type": "concept", "tags": ["python"], "summary": ""},
        {"slug": "b", "title": "Database Setup", "type": "concept", "tags": ["db"], "summary": ""},
    ]
    query_tokens = _tokenise("python agent")
    scores = _score_pages(pages, query_tokens)
    assert scores["a"] > scores["b"]


def test_context_xml_format(populated_wiki: WikiConfig):
    builder = ContextBuilder(populated_wiki)
    ctx = builder.build("python agents", fmt="xml")
    assert "<wiki_context" in ctx
    assert "python-agents" in ctx


def test_context_markdown_format(populated_wiki: WikiConfig):
    builder = ContextBuilder(populated_wiki)
    ctx = builder.build("auth service", fmt="markdown")
    assert "## Wiki Context" in ctx


def test_context_plain_format(populated_wiki: WikiConfig):
    builder = ContextBuilder(populated_wiki)
    ctx = builder.build("auth", fmt="plain")
    assert "# Wiki Context" in ctx


def test_context_empty_wiki(tmp_path: Path):
    config = WikiConfig(wiki_dir=tmp_path / "empty-wiki", anthropic_api_key="test")
    config.wiki_dir.mkdir(parents=True)
    IndexManager(config.wiki_dir).initialize()
    builder = ContextBuilder(config)
    ctx = builder.build("anything")
    assert "No wiki pages found" in ctx


def test_context_token_budget(populated_wiki: WikiConfig):
    # Very small budget — should still return at least one page
    builder = ContextBuilder(populated_wiki)
    ctx = builder.build("python", max_tokens=10)
    assert len(ctx) > 0


def test_context_force_include(populated_wiki: WikiConfig):
    builder = ContextBuilder(populated_wiki)
    ctx = builder.build("unrelated query", include_pages=["entities/auth-service"], fmt="xml")
    assert "auth-service" in ctx
