"""State tracking for incremental processing."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from faam.models import ProcessingState


STATE_FILE = ".faam_state.json"


def _file_hash(path: Path) -> str:
    """SHA256 hash of a file."""
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def load_state(base_dir: Path) -> ProcessingState:
    state_path = base_dir / STATE_FILE
    if state_path.exists():
        data = json.loads(state_path.read_text(encoding="utf-8"))
        return ProcessingState(**data)
    return ProcessingState()


def save_state(base_dir: Path, state: ProcessingState) -> None:
    state_path = base_dir / STATE_FILE
    state.last_run = datetime.now(timezone.utc)
    state_path.write_text(state.model_dump_json(indent=2), encoding="utf-8")


def is_file_processed(state: ProcessingState, path: Path) -> bool:
    """Check if a file has already been processed (same hash)."""
    key = str(path)
    if key not in state.processed_files:
        return False
    return state.processed_files[key] == _file_hash(path)


def mark_file_processed(state: ProcessingState, path: Path) -> None:
    state.processed_files[str(path)] = _file_hash(path)
