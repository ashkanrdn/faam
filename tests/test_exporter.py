"""Tests for markdown exporter."""

from datetime import datetime, timezone
from pathlib import Path

from faam.exporters.markdown import MarkdownExporter
from faam.models import Conversation, ConversationMetadata, Message, Role, Source


def _make_conversation(**kwargs) -> Conversation:
    defaults = dict(
        id="test-id",
        source=Source.CHATGPT,
        title="Test Conversation",
        created_at=datetime(2025, 1, 15, tzinfo=timezone.utc),
        messages=[
            Message(role=Role.USER, content="Hello"),
            Message(role=Role.ASSISTANT, content="Hi there!"),
        ],
        metadata=ConversationMetadata(model="gpt-4"),
    )
    defaults.update(kwargs)
    return Conversation(**defaults)


class TestMarkdownExporter:
    def test_export_by_source(self, tmp_path):
        conv = _make_conversation()
        exporter = MarkdownExporter(tmp_path)
        files = exporter.export([conv])

        source_file = tmp_path / "by-source" / "chatgpt" / "test-conversation.md"
        assert source_file.exists()
        content = source_file.read_text()
        assert "Test Conversation" in content
        assert "chatgpt" in content

    def test_export_by_date(self, tmp_path):
        conv = _make_conversation()
        exporter = MarkdownExporter(tmp_path)
        exporter.export([conv])

        date_file = tmp_path / "by-date" / "2025-01" / "test-conversation.md"
        assert date_file.exists()

    def test_export_by_topic_when_categorized(self, tmp_path):
        conv = _make_conversation(
            metadata=ConversationMetadata(model="gpt-4", category="web-development", tags=["react", "frontend"]),
        )
        exporter = MarkdownExporter(tmp_path)
        exporter.export([conv])

        topic_file = tmp_path / "by-topic" / "web-development" / "test-conversation.md"
        assert topic_file.exists()
        content = topic_file.read_text()
        assert "react, frontend" in content

    def test_frontmatter_format(self, tmp_path):
        conv = _make_conversation()
        exporter = MarkdownExporter(tmp_path)
        exporter.export([conv])

        content = (tmp_path / "by-source" / "chatgpt" / "test-conversation.md").read_text()
        assert content.startswith("---\n")
        assert "title: \"Test Conversation\"" in content
        assert "source: chatgpt" in content
        assert "date: 2025-01-15" in content
