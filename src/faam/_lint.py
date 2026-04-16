"""LintEngine: structural and LLM-assisted wiki health checks."""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from ._errors import LintError
from ._index import IndexManager
from ._llm import LLMClient
from ._log import LogManager
from ._prompts import LINT_ANALYSE_PAGES
from ._wiki_io import (
    now_iso,
    parse_page_from_markdown,
    read_page_raw,
    slug_to_path,
    update_page_frontmatter,
    write_page,
)
from .config import WikiConfig
from .models import LintIssue, LintResult

# Matches [[slug]] cross-reference links in page bodies
_WIKI_LINK_RE = re.compile(r"\[\[([^\]]+)\]\]")

# Required frontmatter keys
_REQUIRED_FM_KEYS = {"title", "slug", "type", "tags", "created_at", "last_updated", "source_ids"}


class LintEngine:
    """Orchestrates a lint pass over the wiki."""

    def __init__(self, config: WikiConfig, llm: LLMClient) -> None:
        self._config = config
        self._llm = llm
        self._wiki_dir = config.wiki_dir
        self._index = IndexManager(self._wiki_dir)
        self._log = LogManager(self._wiki_dir)

    def run(
        self,
        *,
        pages: list[str] | None = None,
        fix: bool | None = None,
    ) -> LintResult:
        t0 = time.monotonic()
        effective_fix = fix if fix is not None else self._config.lint_fix

        index_data = self._index.load()
        all_pages = index_data.get("pages", [])
        all_slugs = {p["slug"] for p in all_pages}
        sources = index_data.get("sources", {})

        # Determine which pages to check
        if pages:
            target_slugs = [s for s in pages if s in all_slugs]
        else:
            target_slugs = list(all_slugs)

        issues: list[LintIssue] = []
        pages_fixed: list[str] = []

        # ── Structural checks (no LLM) ───────────────────────────────────────
        for slug in target_slugs:
            page_path = slug_to_path(self._wiki_dir, slug, self._config.page_dir_name)
            if not page_path.exists():
                issues.append(LintIssue(
                    slug=slug,
                    severity="error",
                    code="orphaned_page",
                    description=f"Page {slug!r} is in index but file does not exist.",
                    auto_fixable=True,
                ))
                continue

            raw = read_page_raw(page_path)
            fm, body = parse_page_from_markdown(raw)

            # Missing frontmatter fields
            missing = _REQUIRED_FM_KEYS - set(fm.keys())
            if missing:
                issues.append(LintIssue(
                    slug=slug,
                    severity="error",
                    code="missing_frontmatter",
                    description=f"Missing required frontmatter fields: {', '.join(sorted(missing))}",
                    auto_fixable=False,
                ))

            # Slug/filename mismatch
            fm_slug = fm.get("slug", "")
            if fm_slug and fm_slug != slug:
                issue = LintIssue(
                    slug=slug,
                    severity="warning",
                    code="slug_mismatch",
                    description=f"Frontmatter slug {fm_slug!r} doesn't match file path slug {slug!r}.",
                    auto_fixable=True,
                )
                issues.append(issue)
                if effective_fix:
                    new_fm = dict(fm)
                    new_fm["slug"] = slug
                    new_fm["last_updated"] = now_iso()
                    _, body_text = parse_page_from_markdown(raw)
                    write_page(page_path, new_fm, body_text)
                    pages_fixed.append(slug)

            # Broken [[wiki links]]
            for match in _WIKI_LINK_RE.finditer(body):
                linked_slug = match.group(1).strip()
                if linked_slug not in all_slugs:
                    issue = LintIssue(
                        slug=slug,
                        severity="warning",
                        code="broken_link",
                        description=f"Link to [[{linked_slug}]] does not resolve to any wiki page.",
                        auto_fixable=True,
                    )
                    issues.append(issue)
                    if effective_fix and slug not in pages_fixed:
                        # Remove the broken link from body
                        _, body_text = parse_page_from_markdown(raw)
                        fixed_body = _WIKI_LINK_RE.sub(
                            lambda m: m.group(1) if m.group(1).strip() not in all_slugs else m.group(0),
                            body_text,
                        )
                        write_page(page_path, fm, fixed_body)
                        pages_fixed.append(slug)

            # Dangling source_ids
            for sid in fm.get("source_ids", []):
                if sid and sid not in sources:
                    issues.append(LintIssue(
                        slug=slug,
                        severity="info",
                        code="stale_source_ref",
                        description=f"Page references source {sid!r} which is not in the source registry.",
                        auto_fixable=False,
                    ))

        # Pages in index but not on disk (orphans check for index)
        for entry in all_pages:
            slug = entry.get("slug", "")
            page_path = slug_to_path(self._wiki_dir, slug, self._config.page_dir_name)
            if not page_path.exists() and slug not in [i.slug for i in issues if i.code == "orphaned_page"]:
                issues.append(LintIssue(
                    slug=slug,
                    severity="error",
                    code="orphaned_page",
                    description=f"Page {slug!r} is in index but file is missing.",
                    auto_fixable=True,
                ))
                if effective_fix:
                    self._index.remove_page(slug)
                    pages_fixed.append(slug)

        # ── LLM-assisted checks ──────────────────────────────────────────────
        if target_slugs:
            llm_issues = self._run_llm_checks(target_slugs, sources)
            issues.extend(llm_issues)

        elapsed = time.monotonic() - t0
        self._log.append_lint(len(issues), pages_fixed, elapsed)

        return LintResult(issues=issues, pages_fixed=pages_fixed, elapsed_seconds=elapsed)

    def _run_llm_checks(
        self,
        slugs: list[str],
        sources: dict[str, Any],
    ) -> list[LintIssue]:
        # Read page content for LLM analysis (batch in chunks of 10)
        chunk_size = 10
        all_issues: list[LintIssue] = []

        for i in range(0, len(slugs), chunk_size):
            chunk = slugs[i : i + chunk_size]
            pages_content = _build_pages_content(self._wiki_dir, chunk, self._config.page_dir_name)
            source_registry = _format_source_registry(sources)

            prompt = LINT_ANALYSE_PAGES.format(
                pages_content=pages_content,
                source_registry=source_registry,
            )
            try:
                result = self._llm.complete_json(prompt, temperature=0.0)
            except ValueError:
                continue  # Skip LLM check on parse failure; structural checks still run

            for raw_issue in result.get("issues", []):
                all_issues.append(LintIssue(
                    slug=raw_issue.get("slug", "unknown"),
                    severity=raw_issue.get("severity", "info"),
                    code=raw_issue.get("code", "unknown"),
                    description=raw_issue.get("description", ""),
                    auto_fixable=bool(raw_issue.get("auto_fixable", False)),
                ))

        return all_issues


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_pages_content(wiki_dir: Any, slugs: list[str], page_dir: str) -> str:
    sections: list[str] = []
    for slug in slugs:
        path = slug_to_path(wiki_dir, slug, page_dir)
        if path.exists():
            sections.append(f"### [{slug}]\n\n{read_page_raw(path)}")
    return "\n\n---\n\n".join(sections)


def _format_source_registry(sources: dict[str, Any]) -> str:
    if not sources:
        return "(no sources)"
    rows = ["source_id | original_name | ingested_at", "--------- | ------------- | ----------"]
    for sid, info in sources.items():
        rows.append(f"{sid} | {info.get('original_name','')} | {str(info.get('ingested_at',''))[:19]}")
    return "\n".join(rows)
