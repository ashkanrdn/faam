from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal


@dataclass
class PageRef:
    """Lightweight reference to a wiki page (from the index, no full content)."""

    slug: str
    title: str
    type: Literal["concept", "entity", "source", "qa", "meta"]
    tags: list[str]
    last_updated: datetime
    source_ids: list[str]
    summary: str = ""


@dataclass
class Contradiction:
    """A claim in an existing wiki page that contradicts something in a new source."""

    existing_page_slug: str
    existing_claim: str
    new_claim: str
    resolution: Literal["flagged", "superseded", "merged"] = "flagged"


@dataclass
class IngestResult:
    """Result of a single ingest operation."""

    source_id: str
    pages_created: list[str] = field(default_factory=list)
    """Slugs of newly created pages."""

    pages_updated: list[str] = field(default_factory=list)
    """Slugs of existing pages that were modified."""

    contradictions_found: list[Contradiction] = field(default_factory=list)
    """Contradictions detected between the new source and existing wiki content."""

    dry_run: bool = False
    elapsed_seconds: float = 0.0


@dataclass
class QueryResult:
    """Result of a query against the wiki."""

    question: str
    answer: str
    pages_consulted: list[str] = field(default_factory=list)
    """Slugs of pages that were read to produce the answer."""

    confidence: Literal["high", "medium", "low", "none"] = "none"
    answer_page_slug: str | None = None
    """Set when ``answer_back=True`` and a Q&A page was written to the wiki."""

    elapsed_seconds: float = 0.0


@dataclass
class LintIssue:
    """A single issue found during a lint pass."""

    slug: str
    severity: Literal["error", "warning", "info"]
    code: str
    """Machine-readable issue code, e.g. ``broken_link``, ``stale_source_ref``."""

    description: str
    auto_fixable: bool = False


@dataclass
class LintResult:
    """Result of a lint pass over the wiki."""

    issues: list[LintIssue] = field(default_factory=list)
    pages_fixed: list[str] = field(default_factory=list)
    """Slugs of pages that were automatically fixed."""

    elapsed_seconds: float = 0.0
