"""Parser for ChatGPT data exports.

ChatGPT export (Settings → Data Controls → Export) produces a ZIP containing
conversations.json with this structure:

[
  {
    "title": "...",
    "create_time": 1700000000.0,
    "update_time": 1700000000.0,
    "mapping": {
      "<node-id>": {
        "id": "<node-id>",
        "parent": "<parent-node-id>" | null,
        "children": ["<child-node-id>"],
        "message": {
          "id": "<msg-id>",
          "author": {"role": "user" | "assistant" | "system" | "tool"},
          "create_time": 1700000000.0,
          "content": {
            "content_type": "text",
            "parts": ["message text here"]
          },
          "metadata": {"model_slug": "gpt-4", ...}
        } | null
      }
    }
  }
]

The mapping is a tree structure. We walk from root to leaf following children
to reconstruct the linear conversation.
"""

from __future__ import annotations

import json
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from faam.models import Conversation, ConversationMetadata, Message, Role, Source
from .base import BaseParser


def _ts(ts: float | None) -> datetime | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts, tz=timezone.utc)


def _walk_tree(mapping: dict) -> list[dict]:
    """Walk the ChatGPT mapping tree to extract messages in order."""
    # Find root node (no parent)
    root_id = None
    for node_id, node in mapping.items():
        if node.get("parent") is None:
            root_id = node_id
            break

    if root_id is None:
        return []

    # BFS from root, following first child path
    messages = []
    current = root_id
    while current:
        node = mapping.get(current)
        if node is None:
            break
        msg = node.get("message")
        if msg and msg.get("content"):
            messages.append(msg)
        children = node.get("children", [])
        current = children[0] if children else None

    return messages


def _extract_text(content: dict) -> str:
    """Extract text from ChatGPT content object."""
    if content.get("content_type") == "text":
        parts = content.get("parts", [])
        return "\n".join(str(p) for p in parts if isinstance(p, str))
    return ""


def _parse_role(role_str: str) -> Role:
    role_map = {"user": Role.USER, "assistant": Role.ASSISTANT, "system": Role.SYSTEM, "tool": Role.TOOL}
    return role_map.get(role_str, Role.SYSTEM)


class ChatGPTParser(BaseParser):
    def supported_extensions(self) -> set[str]:
        return {".json", ".zip"}

    def parse_file(self, path: Path) -> list[Conversation]:
        if path.suffix == ".zip":
            return self._parse_zip(path)
        return self._parse_json(path)

    def _parse_zip(self, path: Path) -> list[Conversation]:
        with zipfile.ZipFile(path) as zf:
            for name in zf.namelist():
                if name.endswith("conversations.json"):
                    data = json.loads(zf.read(name))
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
            mapping = conv.get("mapping", {})
            if not mapping:
                continue

            raw_messages = _walk_tree(mapping)
            messages = []
            model_slug = ""

            for msg in raw_messages:
                author = msg.get("author", {})
                role_str = author.get("role", "system")
                if role_str in ("system", "tool"):
                    continue

                content = msg.get("content", {})
                text = _extract_text(content)
                if not text.strip():
                    continue

                if not model_slug:
                    model_slug = msg.get("metadata", {}).get("model_slug", "")

                messages.append(Message(
                    role=_parse_role(role_str),
                    content=text,
                    timestamp=_ts(msg.get("create_time")),
                ))

            if not messages:
                continue

            created = _ts(conv.get("create_time")) or datetime.now(timezone.utc)
            updated = _ts(conv.get("update_time"))

            conversations.append(Conversation(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"chatgpt:{conv.get('id', conv.get('title', ''))}")),
                source=Source.CHATGPT,
                title=conv.get("title", "Untitled"),
                created_at=created,
                updated_at=updated,
                messages=messages,
                metadata=ConversationMetadata(
                    original_id=conv.get("id", ""),
                    model=model_slug,
                    source_file=source_file,
                ),
            ))

        return conversations
