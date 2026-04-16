"""IngestPipeline: orchestrates the full source → wiki integration flow."""
from __future__ import annotations

import hashlib
import shutil
import time
from pathlib import Path
from typing import Any

from ._errors import IngestError
from ._index import IndexManager
from ._llm import LLMClient
from ._log import LogManager
from ._prompts import (
    INGEST_EXTRACT_ROUTE,
    INGEST_SYNTHESISE_NEW_PAGE,
    INGEST_SYNTHESISE_UPDATED_PAGE,
)
from ._wiki_io import (
    build_page_frontmatter,
    now_iso,
    parse_page_from_markdown,
    read_page_raw,
    slug_to_path,
    slugify,
    update_page_frontmatter,
    write_page,
)
from .config import WikiConfig
from .models import Contradiction, IngestResult

# Max source text length sent to the LLM (characters)
_MAX_SOURCE_CHARS = 80_000


class IngestPipeline:
    """Orchestrates ingesting a single source into the wiki."""

    def __init__(self, config: WikiConfig, llm: LLMClient) -> None:
        self._config = config
        self._llm = llm
        self._wiki_dir = config.wiki_dir
        self._index = IndexManager(self._wiki_dir)
        self._log = LogManager(self._wiki_dir)

    def run(
        self,
        source: str | Path | bytes,
        *,
        source_id: str | None = None,
        source_type: str | None = None,
        metadata: dict[str, Any] | None = None,
        dry_run: bool = False,
    ) -> IngestResult:
        t0 = time.monotonic()
        metadata = metadata or {}

        # ── Step 0: Normalise ────────────────────────────────────────────────
        raw_bytes, original_name, detected_type = _normalise_source(source, source_type)
        effective_type = source_type or detected_type

        if source_id is None:
            source_id = "src-" + hashlib.sha256(raw_bytes).hexdigest()[:12]

        # ── Step 1: Extract text ─────────────────────────────────────────────
        source_text = _extract_text(raw_bytes, effective_type)
        if len(source_text) > _MAX_SOURCE_CHARS:
            source_text = source_text[:_MAX_SOURCE_CHARS] + "\n\n[... source truncated ...]"

        # ── Step 2: Read current wiki state ─────────────────────────────────
        index_data = self._index.load()
        pages = index_data.get("pages", [])
        index_table = _format_index_table(pages)

        # ── Step 3: LLM Prompt A — Extract & Route ───────────────────────────
        prompt_a = INGEST_EXTRACT_ROUTE.format(
            index_table=index_table or "(empty wiki — no existing pages)",
            source_id=source_id,
            original_name=original_name,
            metadata=metadata,
            source_text=source_text,
        )
        try:
            routing = self._llm.complete_json(prompt_a, temperature=0.0)
        except ValueError as exc:
            raise IngestError(f"LLM routing step failed: {exc}") from exc

        source_summary: str = routing.get("source_summary", "")
        new_page_specs: list[dict[str, Any]] = routing.get("new_pages", [])
        update_page_specs: list[dict[str, Any]] = routing.get("update_pages", [])
        contradiction_specs: list[dict[str, Any]] = routing.get("contradictions", [])

        # ── Step 4: Read pages targeted for update ───────────────────────────
        pages_to_update: dict[str, str] = {}
        for spec in update_page_specs:
            slug = spec.get("slug", "")
            page_path = slug_to_path(self._wiki_dir, slug, self._config.page_dir_name)
            if page_path.exists():
                pages_to_update[slug] = read_page_raw(page_path)

        # ── Step 5+6: LLM Prompt B — Synthesise each page ───────────────────
        now = now_iso()
        created_slugs: list[str] = []
        updated_slugs: list[str] = []
        new_page_index_entries: list[dict[str, Any]] = []
        updated_page_index_entries: list[dict[str, Any]] = []

        if not dry_run:
            # New pages
            for spec in new_page_specs:
                slug = slugify(spec.get("slug", "unknown"))
                title = spec.get("title", slug)
                page_type = spec.get("type", "concept")
                tags: list[str] = spec.get("tags", [])
                content_outline = spec.get("content_outline", "")

                tags_yaml = str(tags)
                prompt_b = INGEST_SYNTHESISE_NEW_PAGE.format(
                    source_text=source_text[:40_000],
                    title=title,
                    slug=slug,
                    page_type=page_type,
                    tags=tags,
                    tags_yaml=tags_yaml,
                    content_outline=content_outline,
                    source_id=source_id,
                    now=now,
                )
                try:
                    page_md = self._llm.complete(prompt_b, temperature=0.2)
                except Exception as exc:
                    raise IngestError(f"Page synthesis failed for {slug!r}: {exc}") from exc

                fm, body = parse_page_from_markdown(page_md)
                # Ensure required frontmatter fields
                if not fm:
                    fm = build_page_frontmatter(
                        title=title,
                        slug=slug,
                        page_type=page_type,
                        tags=tags,
                        source_ids=[source_id],
                        created_at=now,
                    )

                page_path = slug_to_path(self._wiki_dir, slug, self._config.page_dir_name)
                write_page(page_path, fm, body)
                created_slugs.append(slug)
                new_page_index_entries.append({
                    "slug": slug,
                    "title": fm.get("title", title),
                    "type": fm.get("type", page_type),
                    "tags": fm.get("tags", tags),
                    "last_updated": now,
                    "source_ids": fm.get("source_ids", [source_id]),
                    "summary": content_outline[:120],
                })

            # Updated pages
            for spec in update_page_specs:
                slug = spec.get("slug", "")
                reason = spec.get("reason", "")
                existing_content = pages_to_update.get(slug, "")
                if not existing_content:
                    continue

                prompt_b_upd = INGEST_SYNTHESISE_UPDATED_PAGE.format(
                    existing_content=existing_content,
                    source_text=source_text[:40_000],
                    update_reason=reason,
                    source_id=source_id,
                    now=now,
                )
                try:
                    page_md = self._llm.complete(prompt_b_upd, temperature=0.2)
                except Exception as exc:
                    raise IngestError(
                        f"Page update synthesis failed for {slug!r}: {exc}"
                    ) from exc

                fm, body = parse_page_from_markdown(page_md)
                page_path = slug_to_path(self._wiki_dir, slug, self._config.page_dir_name)

                if fm:
                    # Ensure source_id is included
                    fm = update_page_frontmatter(fm, new_source_ids=[source_id])
                    write_page(page_path, fm, body)
                else:
                    page_path.write_text(page_md, encoding="utf-8")

                updated_slugs.append(slug)
                existing_fm, _ = parse_page_from_markdown(existing_content)
                updated_page_index_entries.append({
                    "slug": slug,
                    "title": fm.get("title", existing_fm.get("title", slug)),
                    "type": fm.get("type", existing_fm.get("type", "concept")),
                    "tags": fm.get("tags", existing_fm.get("tags", [])),
                    "last_updated": now,
                    "source_ids": fm.get(
                        "source_ids", existing_fm.get("source_ids", []) + [source_id]
                    ),
                    "summary": existing_fm.get("summary", ""),
                })

            # ── Step 7: Write source page ────────────────────────────────────
            source_slug = f"sources/{source_id}"
            source_fm = build_page_frontmatter(
                title=f"Source: {original_name}",
                slug=source_slug,
                page_type="source",
                tags=list(metadata.get("tags", [])),
                source_ids=[source_id],
                created_at=now,
            )
            source_body = f"# {original_name}\n\n{source_summary}\n"
            source_path = slug_to_path(
                self._wiki_dir, source_slug, self._config.page_dir_name
            )
            write_page(source_path, source_fm, source_body)
            new_page_index_entries.append({
                "slug": source_slug,
                "title": f"Source: {original_name}",
                "type": "source",
                "tags": list(metadata.get("tags", [])),
                "last_updated": now,
                "source_ids": [source_id],
                "summary": source_summary[:120],
            })
            created_slugs.append(source_slug)

            # Copy raw source to _sources/
            sources_dir = self._wiki_dir / self._config.sources_dir_name
            sources_dir.mkdir(exist_ok=True)
            ext = Path(original_name).suffix or ".bin"
            dest = sources_dir / f"{source_id}{ext}"
            if isinstance(source, (str, Path)):
                shutil.copy2(source, dest)
            else:
                dest.write_bytes(raw_bytes)

            # ── Step 8: Handle contradictions ────────────────────────────────
            contradictions: list[Contradiction] = []
            for cs in contradiction_specs:
                c = Contradiction(
                    existing_page_slug=cs.get("existing_page_slug", ""),
                    existing_claim=cs.get("existing_claim", ""),
                    new_claim=cs.get("new_claim", ""),
                    resolution="flagged",
                )
                contradictions.append(c)
                _append_contradiction_to_meta(self._wiki_dir, c, self._config, source_id, now)

            # ── Step 9: Update index + log ────────────────────────────────────
            source_info: dict[str, Any] = {
                "original_name": original_name,
                "ingested_at": now,
                "page_count": len(created_slugs),
                "content_hash": hashlib.sha256(raw_bytes).hexdigest(),
            }
            self._index.bulk_update(
                new_page_index_entries,
                updated_page_index_entries,
                source_id,
                source_info,
            )
            self._log.append_ingest(
                source_id, original_name, created_slugs, updated_slugs,
                time.monotonic() - t0
            )

        return IngestResult(
            source_id=source_id,
            pages_created=created_slugs,
            pages_updated=updated_slugs,
            contradictions_found=contradictions if not dry_run else [],
            dry_run=dry_run,
            elapsed_seconds=time.monotonic() - t0,
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _normalise_source(
    source: str | Path | bytes,
    source_type: str | None,
) -> tuple[bytes, str, str]:
    """Return (raw_bytes, original_name, detected_type)."""
    if isinstance(source, bytes):
        return source, "bytes_source", source_type or "text"

    path = Path(source)
    raw_bytes = path.read_bytes()
    original_name = path.name
    ext = path.suffix.lower()
    detected = {
        ".md": "markdown",
        ".txt": "text",
        ".pdf": "pdf",
        ".html": "html",
        ".htm": "html",
    }.get(ext, "text")
    return raw_bytes, original_name, detected


def _extract_text(raw_bytes: bytes, source_type: str) -> str:
    if source_type == "pdf":
        return _extract_pdf(raw_bytes)
    if source_type in ("html", "htm"):
        return _extract_html(raw_bytes)
    # markdown / text / unknown
    return raw_bytes.decode("utf-8", errors="replace")


def _extract_pdf(raw_bytes: bytes) -> str:
    try:
        import io

        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(raw_bytes))
        return "\n\n".join(
            page.extract_text() or "" for page in reader.pages
        )
    except Exception as exc:
        raise IngestError(f"PDF extraction failed: {exc}") from exc


def _extract_html(raw_bytes: bytes) -> str:
    try:
        import html2text

        h = html2text.HTML2Text()
        h.ignore_links = False
        return h.handle(raw_bytes.decode("utf-8", errors="replace"))
    except Exception as exc:
        raise IngestError(f"HTML extraction failed: {exc}") from exc


def _format_index_table(pages: list[dict[str, Any]]) -> str:
    if not pages:
        return ""
    rows = ["slug | title | type | tags", "---- | ----- | ---- | ----"]
    for p in pages:
        tags_str = ", ".join(p.get("tags", []))
        rows.append(f"{p.get('slug','')} | {p.get('title','')} | {p.get('type','')} | {tags_str}")
    return "\n".join(rows)


def _append_contradiction_to_meta(
    wiki_dir: Path,
    contradiction: Contradiction,
    config: WikiConfig,
    source_id: str,
    now: str,
) -> None:
    meta_path = slug_to_path(wiki_dir, "meta/contradictions", config.page_dir_name)
    if not meta_path.exists():
        fm = build_page_frontmatter(
            title="Contradictions",
            slug="meta/contradictions",
            page_type="meta",
            tags=["meta", "contradictions"],
            source_ids=[],
            created_at=now,
        )
        body = "# Contradictions\n\nThis page tracks unresolved contradictions between sources.\n\n"
        write_page(meta_path, fm, body)

    entry = (
        f"\n## {now} — {contradiction.existing_page_slug}\n\n"
        f"**Existing claim:** {contradiction.existing_claim}\n\n"
        f"**New claim (from {source_id}):** {contradiction.new_claim}\n\n"
        f"**Status:** {contradiction.resolution}\n\n"
    )
    current = meta_path.read_text(encoding="utf-8")
    meta_path.write_text(current + entry, encoding="utf-8")
