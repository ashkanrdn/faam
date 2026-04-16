"""ContextBuilder: build prompt-injectable wiki context blocks.

No LLM calls are made here — this is a pure-Python, zero-latency operation
that scores pages against a query using TF-IDF over the index table.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Literal

from ._index import IndexManager
from ._wiki_io import read_page_raw, slug_to_path
from .config import WikiConfig


class ContextBuilder:
    """Builds context blocks for prompt injection from wiki pages."""

    def __init__(self, config: WikiConfig) -> None:
        self._config = config
        self._wiki_dir = config.wiki_dir
        self._index = IndexManager(self._wiki_dir)

    def build(
        self,
        query: str,
        *,
        max_tokens: int | None = None,
        fmt: Literal["xml", "markdown", "plain"] | None = None,
        include_pages: list[str] | None = None,
    ) -> str:
        effective_max = max_tokens if max_tokens is not None else self._config.max_context_tokens
        effective_fmt = fmt or self._config.context_format

        index_data = self._index.load()
        pages = index_data.get("pages", [])

        if not pages:
            return _empty_context(query, effective_fmt)

        # ── Score pages ──────────────────────────────────────────────────────
        query_tokens = _tokenise(query)
        scores = _score_pages(pages, query_tokens)

        # Force-include requested pages at the top
        forced = set(include_pages or [])
        ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)

        # Reorder: forced pages first, then by score
        ordered_slugs: list[str] = []
        for slug in (include_pages or []):
            if slug in {s for s, _ in ranked}:
                ordered_slugs.append(slug)
        for slug, _score in ranked:
            if slug not in forced:
                ordered_slugs.append(slug)

        # ── Read pages within token budget ───────────────────────────────────
        selected: list[tuple[str, str, float]] = []  # (slug, content, score)
        token_used = 0

        for slug in ordered_slugs:
            path = slug_to_path(self._wiki_dir, slug, self._config.page_dir_name)
            if not path.exists():
                continue
            content = read_page_raw(path)
            tokens = self._config.count_tokens(content)
            if token_used + tokens > effective_max and selected:
                break  # budget exceeded; keep at least one page
            selected.append((slug, content, scores.get(slug, 0.0)))
            token_used += tokens

        if not selected:
            return _empty_context(query, effective_fmt)

        return _format_context(query, selected, effective_fmt)


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------

def _tokenise(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _score_pages(pages: list[dict[str, Any]], query_tokens: list[str]) -> dict[str, float]:
    """Score each page using TF-IDF over title + tags + type fields."""
    if not query_tokens:
        return {p["slug"]: 0.0 for p in pages}

    query_set = set(query_tokens)

    # Build a simple IDF: count how many pages contain each token
    doc_freq: Counter[str] = Counter()
    page_token_sets: list[tuple[str, set[str]]] = []

    for page in pages:
        page_text = " ".join([
            page.get("title", ""),
            " ".join(page.get("tags", [])),
            page.get("type", ""),
            page.get("summary", ""),
        ])
        tokens = set(_tokenise(page_text))
        page_token_sets.append((page["slug"], tokens))
        for tok in tokens:
            doc_freq[tok] += 1

    n_docs = len(pages) or 1
    scores: dict[str, float] = {}

    for slug, token_set in page_token_sets:
        score = 0.0
        for q_tok in query_set:
            if q_tok in token_set:
                idf = math.log((n_docs + 1) / (doc_freq.get(q_tok, 0) + 1)) + 1.0
                score += idf
        scores[slug] = score

    return scores


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------

def _format_context(
    query: str,
    pages: list[tuple[str, str, float]],
    fmt: str,
) -> str:
    if fmt == "xml":
        parts = [f'<wiki_context query="{_escape_xml(query)}">']
        for slug, content, score in pages:
            parts.append(f'  <page slug="{slug}" relevance="{score:.3f}">')
            parts.append(content)
            parts.append("  </page>")
        parts.append("</wiki_context>")
        return "\n".join(parts)

    if fmt == "markdown":
        parts = [f"## Wiki Context: {query}", ""]
        for slug, content, _score in pages:
            parts.append(f"### {slug}")
            parts.append(content)
            parts.append("")
        return "\n".join(parts)

    # plain
    parts = [f"# Wiki Context: {query}", ""]
    for slug, content, _score in pages:
        parts.append(f"--- {slug} ---")
        parts.append(content)
        parts.append("")
    return "\n".join(parts)


def _empty_context(query: str, fmt: str) -> str:
    msg = "No wiki pages found."
    if fmt == "xml":
        return f'<wiki_context query="{_escape_xml(query)}">{msg}</wiki_context>'
    if fmt == "markdown":
        return f"## Wiki Context: {query}\n\n{msg}"
    return f"# Wiki Context: {query}\n\n{msg}"


def _escape_xml(text: str) -> str:
    return text.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
