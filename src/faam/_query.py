"""QueryEngine: answer questions from the wiki."""
from __future__ import annotations

import time
from typing import Any

from ._errors import QueryError
from ._index import IndexManager
from ._llm import LLMClient
from ._log import LogManager
from ._prompts import QUERY_RANK_PAGES, QUERY_SYNTHESISE_ANSWER
from ._wiki_io import now_iso, read_page_raw, slug_to_path, slugify, build_page_frontmatter, write_page
from .config import WikiConfig
from .models import QueryResult


class QueryEngine:
    """Orchestrates answering a question from the wiki."""

    def __init__(self, config: WikiConfig, llm: LLMClient) -> None:
        self._config = config
        self._llm = llm
        self._wiki_dir = config.wiki_dir
        self._index = IndexManager(self._wiki_dir)
        self._log = LogManager(self._wiki_dir)

    def run(
        self,
        question: str,
        *,
        scope: list[str] | None = None,
        top_k: int | None = None,
        answer_back: bool | None = None,
    ) -> QueryResult:
        t0 = time.monotonic()
        effective_top_k = top_k if top_k is not None else self._config.max_pages_per_query
        effective_answer_back = answer_back if answer_back is not None else self._config.answer_back

        # ── Step 1: Parse index ─────────────────────────────────────────────
        index_data = self._index.load()
        pages = index_data.get("pages", [])

        if scope:
            pages = [p for p in pages if p.get("slug") in scope]

        if not pages:
            result = QueryResult(
                question=question,
                answer="The wiki is empty. Ingest some sources first.",
                confidence="none",
                elapsed_seconds=time.monotonic() - t0,
            )
            self._log.append_query(question, [], "none", result.elapsed_seconds)
            return result

        index_table = _format_index_for_query(pages)

        # ── Step 2: LLM Prompt Q1 — Relevance ranking ───────────────────────
        prompt_q1 = QUERY_RANK_PAGES.format(
            question=question,
            index_table=index_table,
            top_k=effective_top_k,
        )
        try:
            ranking = self._llm.complete_json(prompt_q1, temperature=0.0)
        except ValueError as exc:
            raise QueryError(f"Relevance ranking failed: {exc}") from exc

        ranked: list[dict[str, Any]] = ranking.get("ranked_pages", [])[:effective_top_k]
        ranked_slugs = [r["slug"] for r in ranked if "slug" in r]

        if not ranked_slugs:
            result = QueryResult(
                question=question,
                answer="No relevant pages found in the wiki for this question.",
                confidence="none",
                elapsed_seconds=time.monotonic() - t0,
            )
            self._log.append_query(question, [], "none", result.elapsed_seconds)
            return result

        # ── Step 3: Read page content ────────────────────────────────────────
        pages_content = _read_pages(self._wiki_dir, ranked_slugs, self._config.page_dir_name)

        # ── Step 4: LLM Prompt Q2 — Answer synthesis ────────────────────────
        prompt_q2 = QUERY_SYNTHESISE_ANSWER.format(
            question=question,
            pages_content=pages_content,
        )
        try:
            synthesis = self._llm.complete_json(prompt_q2, temperature=0.3)
        except ValueError as exc:
            raise QueryError(f"Answer synthesis failed: {exc}") from exc

        answer: str = synthesis.get("answer", "")
        confidence: str = synthesis.get("confidence", "none")
        supporting: list[str] = synthesis.get("supporting_pages", ranked_slugs)

        # ── Step 5: Optional answer-back ─────────────────────────────────────
        answer_page_slug: str | None = None
        if effective_answer_back and answer and confidence != "none":
            answer_page_slug = _write_qa_page(
                self._wiki_dir, question, answer, supporting, self._config
            )

        elapsed = time.monotonic() - t0
        self._log.append_query(question, supporting, confidence, elapsed)

        return QueryResult(
            question=question,
            answer=answer,
            pages_consulted=supporting,
            confidence=confidence,  # type: ignore[arg-type]
            answer_page_slug=answer_page_slug,
            elapsed_seconds=elapsed,
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _format_index_for_query(pages: list[dict[str, Any]]) -> str:
    rows = ["slug | title | type | tags", "---- | ----- | ---- | ----"]
    for p in pages:
        tags_str = ", ".join(p.get("tags", []))
        rows.append(
            f"{p.get('slug','')} | {p.get('title','')} | {p.get('type','')} | {tags_str}"
        )
    return "\n".join(rows)


def _read_pages(wiki_dir: Any, slugs: list[str], page_dir: str) -> str:
    sections: list[str] = []
    for slug in slugs:
        path = slug_to_path(wiki_dir, slug, page_dir)
        if path.exists():
            content = read_page_raw(path)
            sections.append(f"### [{slug}]\n\n{content}")
    return "\n\n---\n\n".join(sections)


def _write_qa_page(
    wiki_dir: Any,
    question: str,
    answer: str,
    supporting: list[str],
    config: WikiConfig,
) -> str:
    now = now_iso()
    raw_slug = slugify(question[:60])
    slug = f"qa/{raw_slug}"
    fm = build_page_frontmatter(
        title=question[:80],
        slug=slug,
        page_type="qa",
        tags=["qa"],
        source_ids=[],
        related_pages=supporting,
        created_at=now,
    )
    body = f"# Q: {question}\n\n{answer}\n"
    path = slug_to_path(wiki_dir, slug, config.page_dir_name)
    write_page(path, fm, body)
    return slug
