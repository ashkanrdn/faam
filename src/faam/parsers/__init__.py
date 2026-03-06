"""Parsers for different AI service export formats."""

from .base import BaseParser
from .chatgpt import ChatGPTParser
from .claude import ClaudeParser
from .claude_code import ClaudeCodeParser

PARSERS = {
    "chatgpt": ChatGPTParser,
    "claude": ClaudeParser,
    "claude-code": ClaudeCodeParser,
}

__all__ = ["BaseParser", "ChatGPTParser", "ClaudeParser", "ClaudeCodeParser", "PARSERS"]
