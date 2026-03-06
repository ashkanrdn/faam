"""Parser for Claude Code session logs.

Claude Code stores sessions as JSONL files at:
  ~/.claude/projects/<project-path>/<session-id>.jsonl

Each line is a JSON object with structure:
{
  "type": "user" | "assistant" | "summary",
  "message": {
    "role": "user" | "assistant",
    "content": "text" | [{"type": "text", "text": "..."}, {"type": "tool_use", ...}]
  },
  "timestamp": "2025-01-15T10:30:00.000Z",
  "sessionId": "...",
  "cwd": "/path/to/project"
}

Tool results appear as:
{
  "type": "user",
  "message": {
    "role": "user",
    "content": [{"type": "tool_result", "tool_use_id": "...", "content": "..."}]
  }
}
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from faam.models import Conversation, ConversationMetadata, Message, Role, Source
from .base import BaseParser


def _parse_ts(ts_str: str | None) -> datetime | None:
    if not ts_str:
        return None
    try:
        return datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def _extract_content(content) -> str:
    """Extract readable text from Claude Code message content."""
    if isinstance(content, str):
        return content

    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict):
                if block.get("type") == "text":
                    parts.append(block.get("text", ""))
                elif block.get("type") == "tool_use":
                    name = block.get("name", "tool")
                    parts.append(f"[Tool: {name}]")
                elif block.get("type") == "tool_result":
                    # Skip tool results to keep conversations readable
                    continue
            elif isinstance(block, str):
                parts.append(block)
        return "\n".join(parts)

    return str(content)


class ClaudeCodeParser(BaseParser):
    def supported_extensions(self) -> set[str]:
        return {".jsonl"}

    def parse_file(self, path: Path) -> list[Conversation]:
        messages = []
        session_id = ""
        cwd = ""
        first_ts = None
        last_ts = None

        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue

            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue

            entry_type = entry.get("type")
            if entry_type not in ("user", "assistant"):
                continue

            msg_data = entry.get("message", {})
            role_str = msg_data.get("role", entry_type)
            content = _extract_content(msg_data.get("content", ""))

            if not content.strip():
                continue

            # Skip pure tool_result messages
            raw_content = msg_data.get("content")
            if isinstance(raw_content, list) and all(
                isinstance(b, dict) and b.get("type") == "tool_result" for b in raw_content
            ):
                continue

            ts = _parse_ts(entry.get("timestamp"))
            if ts and not first_ts:
                first_ts = ts
            if ts:
                last_ts = ts

            if not session_id:
                session_id = entry.get("sessionId", "")
            if not cwd:
                cwd = entry.get("cwd", "")

            role = Role.USER if role_str == "user" else Role.ASSISTANT
            messages.append(Message(role=role, content=content, timestamp=ts))

        if not messages:
            return []

        # Derive title from first user message or filename
        title = path.stem
        for m in messages:
            if m.role == Role.USER:
                title = m.content[:80].replace("\n", " ").strip()
                break

        return [Conversation(
            id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"claude-code:{session_id or path.name}")),
            source=Source.CLAUDE_CODE,
            title=title,
            created_at=first_ts or datetime.now(timezone.utc),
            updated_at=last_ts,
            messages=messages,
            metadata=ConversationMetadata(
                original_id=session_id,
                model="claude-code",
                source_file=str(path),
            ),
        )]
