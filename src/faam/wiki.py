"""WikiMemory: the primary public interface for faam."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Literal

from ._context import ContextBuilder
from ._errors import PageNotFoundError
from ._index import IndexManager
from ._ingest import IngestPipeline
from ._lint import LintEngine
from ._llm import LLMClient
from ._log import LogManager
from ._query import QueryEngine
from ._watcher import FileWatcher
from ._wiki_io import now_iso, read_page_raw, slug_to_path
from .config import WikiConfig
from .models import IngestResult, LintResult, PageRef, QueryResult


class WikiMemory:
    """Persistent wiki memory system for coding agents.

    The wiki is a directory of LLM-generated and LLM-maintained markdown files.
    When a source is ingested, the library reads it, extracts key information,
    and integrates it into the wiki — updating entity pages, noting contradictions,
    and maintaining cross-references. Queries are answered from the already-
    synthesised wiki, not from raw re-retrieval.

    Usage::

        wiki = WikiMemory("/path/to/wiki")
        wiki.ingest("path/to/document.md")
        result = wiki.query("What does the document say about X?")
        print(result.answer)

    Or as a context manager (stops the file watcher on exit)::

        with WikiMemory(config) as wiki:
            wiki.ingest("doc.pdf")
            print(wiki.query("What is this about?").answer)
    """

    def __init__(self, config: WikiConfig | str | Path) -> None:
        if isinstance(config, (str, Path)):
            config = WikiConfig(wiki_dir=config)
        self._config = config
        self._lock = threading.RLock()
        self._watcher: FileWatcher | None = None

        # Ensure wiki directory structure exists
        self._init_dirs()

        # Shared LLM client
        self._llm = LLMClient(self._config)

        # Pipeline instances (stateless workers, share state via disk)
        self._ingest_pipeline = IngestPipeline(self._config, self._llm)
        self._query_engine = QueryEngine(self._config, self._llm)
        self._lint_engine = LintEngine(self._config, self._llm)
        self._context_builder = ContextBuilder(self._config)

        if self._config.auto_watch:
            self._validate_watch_dir()
            self._watcher = FileWatcher(self)
            self._watcher.start()

    # ── Ingest ───────────────────────────────────────────────────────────────

    def ingest(
        self,
        source: str | Path | bytes,
        *,
        source_id: str | None = None,
        source_type: str | None = None,
        metadata: dict[str, Any] | None = None,
        dry_run: bool = False,
    ) -> IngestResult:
        """Ingest a source document into the wiki.

        Reads the source, extracts key information, and integrates it into the
        persistent wiki — creating new pages and updating existing ones.

        Args:
            source: Path to a file, a URL string (``http://...``), or raw bytes.
            source_id: Stable identifier for this source. Auto-generated from
                the content hash if not provided.
            source_type: One of ``"markdown"``, ``"text"``, ``"pdf"``, ``"html"``.
                Auto-detected from the file extension if not provided.
            metadata: Arbitrary key-value pairs merged into generated page frontmatter.
            dry_run: If True, return the planned changes without writing anything.

        Returns:
            :class:`IngestResult` describing pages created, updated, and any
            contradictions found.
        """
        with self._lock:
            return self._ingest_pipeline.run(
                source,
                source_id=source_id,
                source_type=source_type,
                metadata=metadata,
                dry_run=dry_run,
            )

    # ── Query ────────────────────────────────────────────────────────────────

    def query(
        self,
        question: str,
        *,
        scope: list[str] | None = None,
        top_k: int | None = None,
        answer_back: bool | None = None,
    ) -> QueryResult:
        """Ask a question and get an answer synthesised from the wiki.

        Args:
            question: Natural language question.
            scope: Restrict the search to specific page slugs.
            top_k: Maximum number of pages to consult. Overrides
                ``WikiConfig.max_pages_per_query`` for this call.
            answer_back: If True, write the answer as a Q&A page in the wiki.
                Overrides ``WikiConfig.answer_back`` for this call.

        Returns:
            :class:`QueryResult` with the answer, confidence, and pages consulted.
        """
        with self._lock:
            return self._query_engine.run(
                question, scope=scope, top_k=top_k, answer_back=answer_back
            )

    # ── Lint ─────────────────────────────────────────────────────────────────

    def lint(
        self,
        *,
        pages: list[str] | None = None,
        fix: bool | None = None,
    ) -> LintResult:
        """Run a health-check over the wiki.

        Checks for broken links, missing frontmatter, stale source references,
        near-duplicate pages, and unresolved contradictions.

        Args:
            pages: Slugs to lint. If None, lint all pages.
            fix: If True, auto-apply non-destructive fixes (broken links,
                slug mismatches, orphaned index entries). Overrides
                ``WikiConfig.lint_fix`` for this call.

        Returns:
            :class:`LintResult` with issues found and pages fixed.
        """
        with self._lock:
            return self._lint_engine.run(pages=pages, fix=fix)

    # ── Context builder ───────────────────────────────────────────────────────

    def context_for(
        self,
        query: str,
        *,
        max_tokens: int | None = None,
        fmt: Literal["xml", "markdown", "plain"] | None = None,
        include_pages: list[str] | None = None,
    ) -> str:
        """Build a prompt-injectable context block from the wiki.

        Unlike :meth:`query`, this makes **no LLM calls** — it is a pure-Python,
        zero-latency operation that scores pages against the query using TF-IDF
        over the index table and returns the relevant page content formatted for
        injection into a prompt.

        Args:
            query: The query string used to score page relevance.
            max_tokens: Soft token budget (estimated as ``len // 4``). Overrides
                ``WikiConfig.max_context_tokens``.
            fmt: Output format: ``"xml"`` (default, Claude-optimised),
                ``"markdown"``, or ``"plain"``.
            include_pages: Slugs to force-include regardless of relevance score.

        Returns:
            A string ready to inject into a system prompt or user message.
        """
        return self._context_builder.build(
            query, max_tokens=max_tokens, fmt=fmt, include_pages=include_pages
        )

    # ── File watcher ──────────────────────────────────────────────────────────

    def start_watching(self) -> None:
        """Start the file-system watcher for auto-ingestion."""
        self._validate_watch_dir()
        if self._watcher is not None and not self._watcher._stop_event.is_set():
            return  # already running
        self._watcher = FileWatcher(self)
        self._watcher.start()

    def stop_watching(self) -> None:
        """Stop the file-system watcher."""
        if self._watcher is not None:
            self._watcher.stop()

    # ── Introspection ─────────────────────────────────────────────────────────

    def list_pages(self) -> list[PageRef]:
        """Return lightweight references to all pages in the wiki."""
        from datetime import datetime

        index = IndexManager(self._config.wiki_dir)
        pages = index.get_pages()
        refs: list[PageRef] = []
        for p in pages:
            last_updated_raw = p.get("last_updated", "")
            try:
                last_updated = datetime.fromisoformat(last_updated_raw)
            except (ValueError, TypeError):
                last_updated = datetime.min
            refs.append(PageRef(
                slug=p.get("slug", ""),
                title=p.get("title", ""),
                type=p.get("type", "concept"),  # type: ignore[arg-type]
                tags=p.get("tags", []),
                last_updated=last_updated,
                source_ids=p.get("source_ids", []),
                summary=p.get("summary", ""),
            ))
        return refs

    def get_page(self, slug: str) -> str:
        """Return the raw markdown content of a page by slug.

        Raises:
            PageNotFoundError: if no page with that slug exists.
        """
        path = slug_to_path(self._config.wiki_dir, slug, self._config.page_dir_name)
        if not path.exists():
            raise PageNotFoundError(f"No page found for slug {slug!r}")
        return read_page_raw(path)

    def delete_page(self, slug: str) -> None:
        """Delete a wiki page and remove it from the index.

        Raises:
            PageNotFoundError: if no page with that slug exists.
        """
        path = slug_to_path(self._config.wiki_dir, slug, self._config.page_dir_name)
        if not path.exists():
            raise PageNotFoundError(f"No page found for slug {slug!r}")
        path.unlink()
        index = IndexManager(self._config.wiki_dir)
        index.remove_page(slug)

    def stats(self) -> dict[str, Any]:
        """Return summary statistics about the wiki."""
        index = IndexManager(self._config.wiki_dir)
        data = index.load()
        return {
            "page_count": data.get("page_count", 0),
            "source_count": data.get("source_count", 0),
            "last_updated": data.get("last_updated"),
            "wiki_dir": str(self._config.wiki_dir),
            "model": self._config.model,
            "watching": self._watcher is not None and not self._watcher._stop_event.is_set(),
        }

    # ── Context manager ───────────────────────────────────────────────────────

    def __enter__(self) -> "WikiMemory":
        return self

    def __exit__(self, *args: Any) -> None:
        self.stop_watching()

    # ── Internal ──────────────────────────────────────────────────────────────

    def _init_dirs(self) -> None:
        wiki_dir = self._config.wiki_dir
        wiki_dir.mkdir(parents=True, exist_ok=True)
        (wiki_dir / self._config.page_dir_name).mkdir(exist_ok=True)
        (wiki_dir / self._config.sources_dir_name).mkdir(exist_ok=True)
        for subdir in ("concepts", "entities", "sources", "qa", "meta"):
            (wiki_dir / self._config.page_dir_name / subdir).mkdir(exist_ok=True)

        index = IndexManager(wiki_dir)
        index.initialize()
        log = LogManager(wiki_dir)
        log.initialize()

    def _validate_watch_dir(self) -> None:
        watch_dir = self._config.watch_dir
        if watch_dir is None:
            raise ValueError(
                "auto_watch=True requires watch_dir to be set explicitly. "
                "Setting watch_dir to wiki_dir risks infinite ingest loops."
            )
        if Path(watch_dir) == self._config.wiki_dir:
            raise ValueError(
                "watch_dir must differ from wiki_dir to prevent feedback loops. "
                "Point watch_dir at a separate inbox directory."
            )
