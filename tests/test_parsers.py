"""Tests for conversation parsers."""

import json
import tempfile
from pathlib import Path

from faam.parsers.chatgpt import ChatGPTParser
from faam.parsers.claude import ClaudeParser
from faam.parsers.claude_code import ClaudeCodeParser
from faam.models import Source, Role


def _write_json(tmp: Path, data) -> Path:
    path = tmp / "test.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _write_jsonl(tmp: Path, entries: list[dict]) -> Path:
    path = tmp / "test.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in entries), encoding="utf-8")
    return path


class TestChatGPTParser:
    def test_parse_basic_conversation(self, tmp_path):
        data = [{
            "title": "Test Chat",
            "create_time": 1700000000.0,
            "update_time": 1700001000.0,
            "mapping": {
                "root": {
                    "id": "root",
                    "parent": None,
                    "children": ["msg1"],
                    "message": None,
                },
                "msg1": {
                    "id": "msg1",
                    "parent": "root",
                    "children": ["msg2"],
                    "message": {
                        "id": "msg1",
                        "author": {"role": "user"},
                        "create_time": 1700000000.0,
                        "content": {"content_type": "text", "parts": ["Hello GPT"]},
                        "metadata": {"model_slug": "gpt-4"},
                    },
                },
                "msg2": {
                    "id": "msg2",
                    "parent": "msg1",
                    "children": [],
                    "message": {
                        "id": "msg2",
                        "author": {"role": "assistant"},
                        "create_time": 1700000001.0,
                        "content": {"content_type": "text", "parts": ["Hello! How can I help?"]},
                        "metadata": {"model_slug": "gpt-4"},
                    },
                },
            },
        }]

        parser = ChatGPTParser()
        path = _write_json(tmp_path, data)
        convs = parser.parse_file(path)

        assert len(convs) == 1
        assert convs[0].source == Source.CHATGPT
        assert convs[0].title == "Test Chat"
        assert len(convs[0].messages) == 2
        assert convs[0].messages[0].role == Role.USER
        assert convs[0].messages[0].content == "Hello GPT"
        assert convs[0].messages[1].role == Role.ASSISTANT
        assert convs[0].metadata.model == "gpt-4"

    def test_empty_mapping(self, tmp_path):
        data = [{"title": "Empty", "create_time": 1700000000.0, "mapping": {}}]
        parser = ChatGPTParser()
        convs = parser.parse_file(_write_json(tmp_path, data))
        assert len(convs) == 0


class TestClaudeParser:
    def test_parse_basic_conversation(self, tmp_path):
        data = [{
            "uuid": "abc-123",
            "name": "Test Claude Chat",
            "created_at": "2025-01-15T10:30:00.000000+00:00",
            "updated_at": "2025-01-15T11:00:00.000000+00:00",
            "chat_messages": [
                {
                    "uuid": "m1",
                    "text": "Help me with Python",
                    "sender": "human",
                    "created_at": "2025-01-15T10:30:00.000000+00:00",
                },
                {
                    "uuid": "m2",
                    "text": "Sure! What do you need help with?",
                    "sender": "assistant",
                    "created_at": "2025-01-15T10:31:00.000000+00:00",
                },
            ],
        }]

        parser = ClaudeParser()
        convs = parser.parse_file(_write_json(tmp_path, data))

        assert len(convs) == 1
        assert convs[0].source == Source.CLAUDE
        assert convs[0].title == "Test Claude Chat"
        assert len(convs[0].messages) == 2
        assert convs[0].messages[0].role == Role.USER
        assert convs[0].messages[1].role == Role.ASSISTANT
        assert convs[0].metadata.original_id == "abc-123"


class TestClaudeCodeParser:
    def test_parse_session(self, tmp_path):
        entries = [
            {
                "type": "user",
                "message": {"role": "user", "content": "Fix the bug in main.py"},
                "timestamp": "2025-01-15T10:30:00.000Z",
                "sessionId": "sess-123",
                "cwd": "/home/user/project",
            },
            {
                "type": "assistant",
                "message": {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "I'll look at main.py and fix the bug."},
                        {"type": "tool_use", "name": "Read", "id": "t1", "input": {"path": "main.py"}},
                    ],
                },
                "timestamp": "2025-01-15T10:31:00.000Z",
                "sessionId": "sess-123",
            },
        ]

        parser = ClaudeCodeParser()
        convs = parser.parse_file(_write_jsonl(tmp_path, entries))

        assert len(convs) == 1
        assert convs[0].source == Source.CLAUDE_CODE
        assert convs[0].messages[0].role == Role.USER
        assert convs[0].messages[0].content == "Fix the bug in main.py"
        assert "I'll look at main.py" in convs[0].messages[1].content
        assert "[Tool: Read]" in convs[0].messages[1].content

    def test_skip_tool_results(self, tmp_path):
        entries = [
            {
                "type": "user",
                "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "file contents"}]},
                "timestamp": "2025-01-15T10:32:00.000Z",
                "sessionId": "sess-123",
            },
        ]

        parser = ClaudeCodeParser()
        convs = parser.parse_file(_write_jsonl(tmp_path, entries))
        assert len(convs) == 0
