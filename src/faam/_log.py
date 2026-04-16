"""LogManager: append-only audit log (log.md)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ._wiki_io import now_iso

LOG_HEADER = """\
---
faam_version: "0.1"
---

# Audit Log

<!-- Entries are prepended (newest first) -->

"""


class LogManager:
    """Manages the append-only ``log.md`` audit file."""

    def __init__(self, wiki_dir: Path) -> None:
        self.log_md = wiki_dir / "log.md"

    def initialize(self) -> None:
        if not self.log_md.exists():
            self.log_md.write_text(LOG_HEADER, encoding="utf-8")

    def append(self, event_type: str, details: dict[str, Any]) -> None:
        """Prepend a new log entry (newest first)."""
        timestamp = now_iso()
        lines = [f"## {timestamp} — {event_type}", ""]
        for key, value in details.items():
            if isinstance(value, list):
                lines.append(f"- {key}: {', '.join(str(v) for v in value) or '(none)'}")
            else:
                lines.append(f"- {key}: {value}")
        lines += ["", ""]
        entry = "\n".join(lines)

        existing = self.log_md.read_text(encoding="utf-8")
        # Insert after the header block (after the comment line)
        insert_after = "<!-- Entries are prepended (newest first) -->\n\n"
        if insert_after in existing:
            idx = existing.index(insert_after) + len(insert_after)
            updated = existing[:idx] + entry + existing[idx:]
        else:
            updated = existing + entry

        self.log_md.write_text(updated, encoding="utf-8")

    def append_ingest(
        self,
        source_id: str,
        original_name: str,
        pages_created: list[str],
        pages_updated: list[str],
        elapsed: float,
        error: str | None = None,
    ) -> None:
        details: dict[str, Any] = {
            "source": original_name,
            "source_id": source_id,
            "pages_created": pages_created,
            "pages_updated": pages_updated,
            "duration": f"{elapsed:.2f}s",
        }
        if error:
            details["error"] = error
        self.append(f"ingest {source_id}", details)

    def append_query(
        self,
        question: str,
        pages_consulted: list[str],
        confidence: str,
        elapsed: float,
    ) -> None:
        self.append(
            "query",
            {
                "question": question[:120],
                "pages_consulted": pages_consulted,
                "confidence": confidence,
                "duration": f"{elapsed:.2f}s",
            },
        )

    def append_lint(
        self,
        issue_count: int,
        pages_fixed: list[str],
        elapsed: float,
    ) -> None:
        self.append(
            "lint",
            {
                "issues_found": issue_count,
                "pages_fixed": pages_fixed,
                "duration": f"{elapsed:.2f}s",
            },
        )
