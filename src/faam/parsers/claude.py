"""Parser for Claude.ai data exports.

Claude.ai export (Settings → Export Data) produces a ZIP/JSON with structure:

[
  {
    "uuid": "...",
    "name": "Conversation Title",
    "created_at": "2025-01-15T10:30:00.000000+00:00",
    "updated_at": "2025-01-15T11:00:00.000000+00:00",
    "chat_messages": [
      {
        "uuid": "...",
        "text": "message content",
        "sender": "human" | "assistant",
        "created_at": "2025-01-15T10:30:00.000000+00:00",
        "attachments": [],
        "files": []
      }
    ]
  }
]
"""

from __future__ import annotations

import json
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from faam.models import Conversation, ConversationMetadata, Message, Role, Source
from .base import BaseParser


def _parse_ts(ts_str: str | None) -> datetime | None:
    if not ts_str:
        return None
    try:
        return datetime.fromisoformat(ts_str)
    except (ValueError, TypeError):
        return None


def _sender_to_role(sender: str) -> Role:
    return Role.USER if sender == "human" else Role.ASSISTANT


class ClaudeParser(BaseParser):
    def supported_extensions(self) -> set[str]:
        return {".json", ".zip"}

    def parse_file(self, path: Path) -> list[Conversation]:
        if path.suffix == ".zip":
            return self._parse_zip(path)
        return self._parse_json(path)

    def _parse_zip(self, path: Path) -> list[Conversation]:
        with zipfile.ZipFile(path) as zf:
            for name in zf.namelist():
                if name.endswith("conversations.json") or name.endswith(".json"):
                    data = json.loads(zf.read(name))
                    if isinstance(data, list):
                        return self._parse_conversations(data, str(path))
        return []

    def _parse_json(self, path: Path) -> list[Conversation]:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return self._parse_conversations(data, str(path))
        return []

    def _parse_conversations(self, data: list[dict], source_file: str) -> list[Conversation]:
        conversations = []
        for conv in data:
            chat_messages = conv.get("chat_messages", [])
            if not chat_messages:
                continue

            messages = []
            for msg in chat_messages:
                text = msg.get("text", "")
                if not text.strip():
                    continue
                messages.append(Message(
                    role=_sender_to_role(msg.get("sender", "human")),
                    content=text,
                    timestamp=_parse_ts(msg.get("created_at")),
                ))

            if not messages:
                continue

            created = _parse_ts(conv.get("created_at")) or datetime.now(timezone.utc)
            updated = _parse_ts(conv.get("updated_at"))

            conversations.append(Conversation(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"claude:{conv.get('uuid', '')}")),
                source=Source.CLAUDE,
                title=conv.get("name", "Untitled"),
                created_at=created,
                updated_at=updated,
                messages=messages,
                metadata=ConversationMetadata(
                    original_id=conv.get("uuid", ""),
                    model=conv.get("model", ""),
                    source_file=source_file,
                ),
            ))

        return conversations
