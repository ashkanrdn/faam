from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Literal


@dataclass
class WikiConfig:
    """Configuration for a WikiMemory instance.

    Only ``wiki_dir`` is required; all other fields have sensible defaults.
    """

    wiki_dir: str | Path
    """Directory where the wiki markdown files are stored (created if absent)."""

    # ── LLM ──────────────────────────────────────────────────────────────────

    anthropic_api_key: str | None = None
    """Anthropic API key. Falls back to the ``ANTHROPIC_API_KEY`` environment variable."""

    model: str = "claude-sonnet-4-6"
    """Claude model used for all internal synthesis calls."""

    max_tokens: int = 8192
    """Max tokens per LLM response."""

    # ── Ingest ───────────────────────────────────────────────────────────────

    auto_watch: bool = False
    """Start the file-system watcher automatically on construction.
    Requires ``watch_dir`` to be set explicitly (and not equal to ``wiki_dir``)."""

    watch_dir: str | Path | None = None
    """Directory to watch for new source files. Must differ from ``wiki_dir`` when
    ``auto_watch=True`` to avoid feedback loops."""

    watch_patterns: list[str] = field(
        default_factory=lambda: ["*.md", "*.txt", "*.pdf", "*.html"]
    )
    """Glob patterns for files the watcher will auto-ingest."""

    debounce_seconds: float = 2.0
    """Watcher debounce window in seconds — rapid writes to the same file are collapsed."""

    # ── Query ────────────────────────────────────────────────────────────────

    max_pages_per_query: int = 20
    """Hard cap on the number of wiki pages read during a single query."""

    answer_back: bool = False
    """If True, successful queries write a Q&A page back into the wiki."""

    # ── Context builder ──────────────────────────────────────────────────────

    context_format: Literal["xml", "markdown", "plain"] = "xml"
    """Default output format for ``context_for()``."""

    max_context_tokens: int = 16_000
    """Soft token budget for ``context_for()`` output (estimated as ``len // 4``)."""

    token_counter: Callable[[str], int] | None = None
    """Optional custom token counter. Defaults to ``len(text) // 4`` if None."""

    # ── Lint ─────────────────────────────────────────────────────────────────

    lint_fix: bool = False
    """If True, lint auto-applies non-destructive fixes (broken links, slug mismatches)."""

    # ── Storage ──────────────────────────────────────────────────────────────

    page_dir_name: str = "pages"
    """Name of the subdirectory inside ``wiki_dir`` that holds page files."""

    sources_dir_name: str = "_sources"
    """Name of the subdirectory inside ``wiki_dir`` that holds raw source copies."""

    def __post_init__(self) -> None:
        self.wiki_dir = Path(self.wiki_dir)
        if self.watch_dir is not None:
            self.watch_dir = Path(self.watch_dir)
        if self.anthropic_api_key is None:
            self.anthropic_api_key = os.environ.get("ANTHROPIC_API_KEY")

    def resolved_api_key(self) -> str:
        """Return the API key or raise if none is configured."""
        if not self.anthropic_api_key:
            raise ValueError(
                "No Anthropic API key found. Set anthropic_api_key in WikiConfig "
                "or the ANTHROPIC_API_KEY environment variable."
            )
        return self.anthropic_api_key

    def count_tokens(self, text: str) -> int:
        """Estimate token count for ``text``."""
        if self.token_counter is not None:
            return self.token_counter(text)
        return len(text) // 4
