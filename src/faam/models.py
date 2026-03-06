"""Unified conversation data models."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class Source(str, Enum):
    CHATGPT = "chatgpt"
    CLAUDE = "claude"
    CLAUDE_CODE = "claude-code"
    GEMINI = "gemini"
    PERPLEXITY = "perplexity"
    V0 = "v0"


class Role(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"
    TOOL = "tool"


class Message(BaseModel):
    role: Role
    content: str
    timestamp: datetime | None = None


class ConversationMetadata(BaseModel):
    original_id: str = ""
    model: str = ""
    tags: list[str] = Field(default_factory=list)
    category: str = ""
    source_file: str = ""


class Conversation(BaseModel):
    id: str
    source: Source
    title: str
    created_at: datetime
    updated_at: datetime | None = None
    messages: list[Message] = Field(default_factory=list)
    metadata: ConversationMetadata = Field(default_factory=ConversationMetadata)

    @property
    def message_count(self) -> int:
        return len(self.messages)

    @property
    def user_messages(self) -> list[Message]:
        return [m for m in self.messages if m.role == Role.USER]

    @property
    def summary_text(self) -> str:
        """First few user messages concatenated, for categorization input."""
        user_msgs = self.user_messages[:3]
        return "\n".join(m.content[:500] for m in user_msgs)


class Category(BaseModel):
    """LLM-generated category assignment."""
    category: str = Field(description="Primary category like 'web-development', 'data-science', 'devops', 'writing', 'research', 'general'")
    tags: list[str] = Field(description="3-5 descriptive tags", default_factory=list)
    summary: str = Field(description="One-sentence summary of the conversation topic", default="")


class ProcessingState(BaseModel):
    """Tracks which files have been processed."""
    processed_files: dict[str, str] = Field(default_factory=dict)  # filepath -> sha256
    last_run: datetime | None = None
