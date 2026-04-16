"""Tests for LLMClient helpers."""
from __future__ import annotations

import json

import pytest

from faam._llm import _strip_json_fences


def test_strip_json_fences_plain():
    text = '{"key": "value"}'
    assert _strip_json_fences(text) == text


def test_strip_json_fences_with_json_fence():
    text = '```json\n{"key": "value"}\n```'
    result = _strip_json_fences(text)
    assert result == '{"key": "value"}'
    json.loads(result)  # must be valid JSON


def test_strip_json_fences_with_plain_fence():
    text = '```\n{"key": "value"}\n```'
    result = _strip_json_fences(text)
    assert result.strip() == '{"key": "value"}'


def test_strip_json_fences_no_closing():
    # Edge case: fence without closing — should still strip opening
    text = '```json\n{"key": "value"}'
    result = _strip_json_fences(text)
    assert '{"key": "value"}' in result
