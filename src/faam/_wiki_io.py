"""Low-level markdown page I/O: read, write, slugify, frontmatter parsing."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import frontmatter


# ---------------------------------------------------------------------------
# Slug helpers
# ---------------------------------------------------------------------------

def slugify(text: str) -> str:
    """Convert arbitrary text to a lowercase, hyphenated slug safe for filesystem use."""
    text = text.lower().strip()
    text = re.sub(r"[^\w\s/-]", "", text)
    text = re.sub(r"[\s_]+", "-", text)
    text = re.sub(r"-{2,}", "-", text)
    text = text.strip("-")
    return text


def slug_to_path(wiki_dir: Path, slug: str, page_dir: str = "pages") -> Path:
    """Convert a slug (e.g. ``concepts/foo-bar``) to an absolute file path."""
    return wiki_dir / page_dir / f"{slug}.md"


def path_to_slug(wiki_dir: Path, path: Path, page_dir: str = "pages") -> str:
    """Convert an absolute file path back to a slug."""
    rel = path.relative_to(wiki_dir / page_dir)
    return str(rel).removesuffix(".md")


# ---------------------------------------------------------------------------
# Page read / write
# ---------------------------------------------------------------------------

def read_page(path: Path) -> tuple[dict[str, Any], str]:
    """Read a markdown page and return ``(frontmatter_dict, body_text)``."""
    post = frontmatter.load(str(path))
    return dict(post.metadata), post.content


def write_page(path: Path, metadata: dict[str, Any], body: str) -> None:
    """Write ``metadata`` and ``body`` to ``path``, creating parent dirs as needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    post = frontmatter.Post(body, **metadata)
    path.write_text(frontmatter.dumps(post), encoding="utf-8")


def read_page_raw(path: Path) -> str:
    """Return the full raw markdown (frontmatter + body) as a string."""
    return path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Frontmatter construction helpers
# ---------------------------------------------------------------------------

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def build_page_frontmatter(
    *,
    title: str,
    slug: str,
    page_type: str,
    tags: list[str],
    source_ids: list[str],
    related_pages: list[str] | None = None,
    created_at: str | None = None,
    contradictions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    now = now_iso()
    return {
        "title": title,
        "slug": slug,
        "type": page_type,
        "tags": tags,
        "created_at": created_at or now,
        "last_updated": now,
        "source_ids": source_ids,
        "related_pages": related_pages or [],
        "contradictions": contradictions or [],
        "faam_version": "0.1",
    }


def update_page_frontmatter(
    existing: dict[str, Any],
    *,
    new_source_ids: list[str] | None = None,
    new_related_pages: list[str] | None = None,
    new_contradiction: dict[str, Any] | None = None,
    new_tags: list[str] | None = None,
) -> dict[str, Any]:
    """Return an updated copy of ``existing`` frontmatter."""
    fm = dict(existing)
    fm["last_updated"] = now_iso()

    if new_source_ids:
        existing_ids: list[str] = fm.get("source_ids", [])
        fm["source_ids"] = list(dict.fromkeys(existing_ids + new_source_ids))

    if new_related_pages:
        existing_related: list[str] = fm.get("related_pages", [])
        fm["related_pages"] = list(dict.fromkeys(existing_related + new_related_pages))

    if new_contradiction:
        fm.setdefault("contradictions", []).append(new_contradiction)

    if new_tags:
        existing_tags: list[str] = fm.get("tags", [])
        fm["tags"] = list(dict.fromkeys(existing_tags + new_tags))

    return fm


def parse_page_from_markdown(raw: str) -> tuple[dict[str, Any], str]:
    """Parse raw markdown string (may or may not have frontmatter)."""
    post = frontmatter.loads(raw)
    return dict(post.metadata), post.content
