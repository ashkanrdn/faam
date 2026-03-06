"""Markdown file generator for conversations."""

from __future__ import annotations

from pathlib import Path
from datetime import datetime

from faam.models import Conversation, Role


def _sanitize_filename(name: str) -> str:
    """Make a string safe for use as a filename."""
    safe = "".join(c if c.isalnum() or c in " -_" else "" for c in name)
    return safe.strip().replace(" ", "-").lower()[:80]


def _format_message(msg) -> str:
    role_label = {"user": "User", "assistant": "Assistant", "system": "System", "tool": "Tool"}
    label = role_label.get(msg.role.value, msg.role.value)
    return f"### {label}\n\n{msg.content}\n"


class MarkdownExporter:
    def __init__(self, output_dir: Path):
        self.output_dir = output_dir

    def export(self, conversations: list[Conversation]) -> list[Path]:
        """Export conversations to organized markdown files. Returns paths of created files."""
        created = []
        for conv in conversations:
            paths = self._export_conversation(conv)
            created.extend(paths)
        return created

    def _export_conversation(self, conv: Conversation) -> list[Path]:
        """Export a single conversation to markdown, organized by topic, date, and source."""
        md = self._render_markdown(conv)
        filename = f"{_sanitize_filename(conv.title)}.md"
        created = []

        # By source
        source_dir = self.output_dir / "by-source" / conv.source.value
        source_dir.mkdir(parents=True, exist_ok=True)
        path = source_dir / filename
        path.write_text(md, encoding="utf-8")
        created.append(path)

        # By date
        date_str = conv.created_at.strftime("%Y-%m")
        date_dir = self.output_dir / "by-date" / date_str
        date_dir.mkdir(parents=True, exist_ok=True)
        path = date_dir / filename
        path.write_text(md, encoding="utf-8")
        created.append(path)

        # By topic (if categorized)
        if conv.metadata.category:
            topic_dir = self.output_dir / "by-topic" / _sanitize_filename(conv.metadata.category)
            topic_dir.mkdir(parents=True, exist_ok=True)
            path = topic_dir / filename
            path.write_text(md, encoding="utf-8")
            created.append(path)

        return created

    def _render_markdown(self, conv: Conversation) -> str:
        """Render a conversation as a markdown document."""
        tags_str = ", ".join(conv.metadata.tags) if conv.metadata.tags else ""
        date_str = conv.created_at.strftime("%Y-%m-%d")

        lines = [
            "---",
            f"title: \"{conv.title}\"",
            f"source: {conv.source.value}",
            f"date: {date_str}",
            f"model: {conv.metadata.model}",
        ]
        if tags_str:
            lines.append(f"tags: [{tags_str}]")
        if conv.metadata.category:
            lines.append(f"category: {conv.metadata.category}")
        lines.extend([
            "---",
            "",
            f"# {conv.title}",
            "",
            f"**Source:** {conv.source.value} | **Date:** {date_str} | **Model:** {conv.metadata.model} | **Messages:** {conv.message_count}",
            "",
            "---",
            "",
        ])

        for msg in conv.messages:
            lines.append(_format_message(msg))
            lines.append("")

        return "\n".join(lines)
