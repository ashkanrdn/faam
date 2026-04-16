"""Tests for LogManager."""
from __future__ import annotations

from pathlib import Path

import pytest

from faam._log import LogManager


def test_initialize_creates_file(tmp_path: Path):
    log = LogManager(tmp_path)
    log.initialize()
    assert (tmp_path / "log.md").exists()


def test_append_creates_entry(tmp_path: Path):
    log = LogManager(tmp_path)
    log.initialize()
    log.append("test-event", {"key": "value", "list": ["a", "b"]})
    content = (tmp_path / "log.md").read_text()
    assert "test-event" in content
    assert "key: value" in content


def test_append_ingest(tmp_path: Path):
    log = LogManager(tmp_path)
    log.initialize()
    log.append_ingest("src-abc", "doc.md", ["concepts/foo"], [], 1.23)
    content = (tmp_path / "log.md").read_text()
    assert "ingest src-abc" in content
    assert "doc.md" in content


def test_append_query(tmp_path: Path):
    log = LogManager(tmp_path)
    log.initialize()
    log.append_query("What is X?", ["concepts/x"], "high", 0.5)
    content = (tmp_path / "log.md").read_text()
    assert "query" in content
    assert "What is X?" in content


def test_entries_prepended(tmp_path: Path):
    log = LogManager(tmp_path)
    log.initialize()
    log.append("first-event", {"n": "1"})
    log.append("second-event", {"n": "2"})
    content = (tmp_path / "log.md").read_text()
    # second-event heading should appear before first-event heading (newest first)
    assert content.index("second-event") < content.index("first-event")
