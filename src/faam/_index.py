"""IndexManager: read and write index.md + index.json.

index.md  — human-readable markdown table (Obsidian-friendly)
index.json — machine-parseable sidecar kept in sync on every write
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ._wiki_io import now_iso


INDEX_MD_TEMPLATE = """\
---
faam_version: "0.1"
last_updated: "{last_updated}"
page_count: {page_count}
source_count: {source_count}
---

# Wiki Index

## Pages

| slug | title | type | tags | last_updated | source_ids |
|------|-------|------|------|-------------|------------|
{page_rows}

## Source Registry

| source_id | original_name | ingested_at | page_count |
|-----------|--------------|-------------|------------|
{source_rows}
"""


class IndexManager:
    """Manages the wiki index files (``index.md`` and ``index.json``)."""

    def __init__(self, wiki_dir: Path) -> None:
        self.wiki_dir = wiki_dir
        self.index_md = wiki_dir / "index.md"
        self.index_json = wiki_dir / "index.json"

    # ── Read ────────────────────────────────────────────────────────────────

    def load(self) -> dict[str, Any]:
        """Load and return the index as a dict. Returns empty structure if absent."""
        if self.index_json.exists():
            return json.loads(self.index_json.read_text(encoding="utf-8"))
        return self._empty_index()

    def get_pages(self) -> list[dict[str, Any]]:
        return self.load().get("pages", [])

    def get_sources(self) -> dict[str, Any]:
        return self.load().get("sources", {})

    def page_exists(self, slug: str) -> bool:
        return any(p["slug"] == slug for p in self.get_pages())

    def source_exists(self, source_id: str) -> bool:
        return source_id in self.get_sources()

    # ── Write ───────────────────────────────────────────────────────────────

    def add_page(self, page: dict[str, Any]) -> None:
        """Add or replace a page entry in the index."""
        index = self.load()
        pages: list[dict[str, Any]] = index["pages"]
        pages = [p for p in pages if p["slug"] != page["slug"]]
        pages.append(page)
        index["pages"] = pages
        self._save(index)

    def remove_page(self, slug: str) -> None:
        index = self.load()
        index["pages"] = [p for p in index["pages"] if p["slug"] != slug]
        self._save(index)

    def add_source(self, source_id: str, source_info: dict[str, Any]) -> None:
        index = self.load()
        index["sources"][source_id] = source_info
        self._save(index)

    def update_source_page_count(self, source_id: str, delta: int = 1) -> None:
        index = self.load()
        if source_id in index["sources"]:
            index["sources"][source_id]["page_count"] = (
                index["sources"][source_id].get("page_count", 0) + delta
            )
        self._save(index)

    def bulk_update(
        self,
        new_pages: list[dict[str, Any]],
        updated_pages: list[dict[str, Any]],
        source_id: str,
        source_info: dict[str, Any],
    ) -> None:
        """Atomically update the index after an ingest operation."""
        index = self.load()
        existing_slugs = {p["slug"] for p in new_pages + updated_pages}

        # Remove stale entries for pages being replaced
        index["pages"] = [p for p in index["pages"] if p["slug"] not in existing_slugs]
        index["pages"].extend(new_pages)
        index["pages"].extend(updated_pages)

        index["sources"][source_id] = source_info
        index["last_updated"] = now_iso()
        index["page_count"] = len(index["pages"])
        index["source_count"] = len(index["sources"])
        self._save(index)

    # ── Internal ─────────────────────────────────────────────────────────────

    def _empty_index(self) -> dict[str, Any]:
        return {
            "faam_version": "0.1",
            "last_updated": now_iso(),
            "page_count": 0,
            "source_count": 0,
            "pages": [],
            "sources": {},
        }

    def _save(self, index: dict[str, Any]) -> None:
        index["last_updated"] = now_iso()
        index["page_count"] = len(index.get("pages", []))
        index["source_count"] = len(index.get("sources", {}))

        # Write JSON sidecar
        self.index_json.write_text(
            json.dumps(index, indent=2, default=str), encoding="utf-8"
        )

        # Write human-readable markdown
        self._write_markdown(index)

    def _write_markdown(self, index: dict[str, Any]) -> None:
        pages = index.get("pages", [])
        sources = index.get("sources", {})

        page_rows = "\n".join(
            "| {slug} | {title} | {type} | {tags} | {last_updated} | {source_ids} |".format(
                slug=p.get("slug", ""),
                title=p.get("title", ""),
                type=p.get("type", ""),
                tags=", ".join(p.get("tags", [])),
                last_updated=str(p.get("last_updated", ""))[:10],
                source_ids=", ".join(p.get("source_ids", [])),
            )
            for p in pages
        ) or "| (empty) | | | | | |"

        source_rows = "\n".join(
            "| {sid} | {name} | {at} | {pc} |".format(
                sid=sid,
                name=info.get("original_name", ""),
                at=str(info.get("ingested_at", ""))[:19],
                pc=info.get("page_count", 0),
            )
            for sid, info in sources.items()
        ) or "| (empty) | | | |"

        md = INDEX_MD_TEMPLATE.format(
            last_updated=index.get("last_updated", now_iso()),
            page_count=index.get("page_count", 0),
            source_count=index.get("source_count", 0),
            page_rows=page_rows,
            source_rows=source_rows,
        )
        self.index_md.write_text(md, encoding="utf-8")

    def initialize(self) -> None:
        """Create empty index files if they don't exist."""
        if not self.index_json.exists():
            self._save(self._empty_index())
