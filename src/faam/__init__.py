"""faam — Persistent wiki memory system for coding agents.

Usage::

    from faam import WikiMemory, WikiConfig

    wiki = WikiMemory("/path/to/wiki")
    wiki.ingest("path/to/document.md")
    result = wiki.query("What does the document say about X?")
    print(result.answer)

    # Or use context_for() for zero-latency prompt injection (no LLM call):
    context = wiki.context_for("What is the auth flow?")
    # ... inject context into your own prompt ...
"""

from .config import WikiConfig
from ._errors import FaamError, IngestError, LintError, PageNotFoundError, QueryError, WikiCorruptError
from .models import (
    Contradiction,
    IngestResult,
    LintIssue,
    LintResult,
    PageRef,
    QueryResult,
)
from .wiki import WikiMemory

__all__ = [
    "WikiMemory",
    "WikiConfig",
    "IngestResult",
    "QueryResult",
    "LintResult",
    "LintIssue",
    "PageRef",
    "Contradiction",
    "FaamError",
    "IngestError",
    "QueryError",
    "LintError",
    "PageNotFoundError",
    "WikiCorruptError",
]
