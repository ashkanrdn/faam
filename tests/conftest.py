"""Shared fixtures for faam tests."""
from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from faam.config import WikiConfig
from faam.wiki import WikiMemory


@pytest.fixture
def wiki_dir(tmp_path: Path) -> Path:
    return tmp_path / "wiki"


@pytest.fixture
def config(wiki_dir: Path) -> WikiConfig:
    return WikiConfig(
        wiki_dir=wiki_dir,
        anthropic_api_key="test-key",
        model="claude-sonnet-4-6",
    )


@pytest.fixture
def mock_llm_client() -> MagicMock:
    """A mock LLMClient that returns canned responses."""
    client = MagicMock()
    client.complete.return_value = _SAMPLE_PAGE_MD
    client.complete_json.return_value = _SAMPLE_ROUTING
    return client


@pytest.fixture
def wiki(config: WikiConfig, mock_llm_client: MagicMock, monkeypatch: pytest.MonkeyPatch) -> WikiMemory:
    """A WikiMemory instance with a mocked LLM client."""
    w = WikiMemory(config)
    # Patch the LLM client on all pipelines
    w._llm = mock_llm_client
    w._ingest_pipeline._llm = mock_llm_client
    w._query_engine._llm = mock_llm_client
    w._lint_engine._llm = mock_llm_client
    return w


# ---------------------------------------------------------------------------
# Canned LLM responses
# ---------------------------------------------------------------------------

_SAMPLE_ROUTING: dict[str, Any] = {
    "source_summary": "A test document about Python agents.",
    "new_pages": [
        {
            "slug": "concepts/python-agents",
            "title": "Python Agents",
            "type": "concept",
            "tags": ["python", "agents"],
            "content_outline": "Overview of Python agent frameworks.",
        }
    ],
    "update_pages": [],
    "contradictions": [],
}

_SAMPLE_PAGE_MD = """\
---
title: Python Agents
slug: concepts/python-agents
type: concept
tags:
  - python
  - agents
created_at: "2025-01-01T00:00:00+00:00"
last_updated: "2025-01-01T00:00:00+00:00"
source_ids:
  - src-abc123
related_pages: []
contradictions: []
faam_version: "0.1"
---

# Python Agents

Python agent frameworks allow LLMs to take actions.
"""
