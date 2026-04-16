"""FileWatcher: watchdog-based auto-ingest daemon.

Watches a directory for new/modified files and triggers wiki.ingest() via
a debounced background thread.
"""
from __future__ import annotations

import fnmatch
import logging
import threading
import time
from collections import deque
from pathlib import Path
from typing import TYPE_CHECKING, Any

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from .wiki import WikiMemory


class FileWatcher:
    """Watches a directory and auto-ingests new/modified files into the wiki.

    The watcher runs two daemon threads:
    - An OS-level watchdog observer that enqueues file events
    - A debounce thread that drains the queue and calls ``wiki.ingest()``

    File events within ``debounce_seconds`` of each other for the same path
    are collapsed into a single ingest call.
    """

    def __init__(self, wiki: "WikiMemory") -> None:
        self._wiki = wiki
        self._config = wiki._config
        self._watch_dir = Path(self._config.watch_dir)  # type: ignore[arg-type]
        self._debounce = self._config.debounce_seconds
        self._patterns = self._config.watch_patterns

        # Queue of (path, mtime) — debounce thread drains this
        self._queue: deque[tuple[Path, float]] = deque()
        self._queue_lock = threading.Lock()

        self._stop_event = threading.Event()
        self._observer: Any = None
        self._debounce_thread: threading.Thread | None = None

    def start(self) -> None:
        """Start the file watcher (non-blocking — runs in daemon threads)."""
        try:
            from watchdog.events import FileSystemEventHandler
            from watchdog.observers import Observer
        except ImportError as exc:
            raise ImportError(
                "watchdog is required for auto-watch mode. "
                "Install it with: pip install faam[watch]"
            ) from exc

        self._stop_event.clear()

        handler = _Handler(self)
        self._observer = Observer()
        self._observer.schedule(handler, str(self._watch_dir), recursive=True)
        self._observer.daemon = True
        self._observer.start()

        self._debounce_thread = threading.Thread(
            target=self._debounce_loop, daemon=True, name="faam-watcher-debounce"
        )
        self._debounce_thread.start()
        logger.info("faam: file watcher started on %s", self._watch_dir)

    def stop(self) -> None:
        """Stop the file watcher and wait for threads to exit."""
        self._stop_event.set()
        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=5)
        if self._debounce_thread is not None:
            self._debounce_thread.join(timeout=5)
        logger.info("faam: file watcher stopped")

    def _enqueue(self, path: Path) -> None:
        """Called by the watchdog handler on file events."""
        if not self._matches_patterns(path):
            return
        if self._is_wiki_internal(path):
            return
        with self._queue_lock:
            self._queue.append((path, time.monotonic()))

    def _matches_patterns(self, path: Path) -> bool:
        return any(fnmatch.fnmatch(path.name, pat) for pat in self._patterns)

    def _is_wiki_internal(self, path: Path) -> bool:
        """Exclude files written by faam itself to prevent feedback loops."""
        wiki_dir = self._config.wiki_dir
        try:
            path.relative_to(wiki_dir)
            return True  # path is inside wiki_dir
        except ValueError:
            return False

    def _debounce_loop(self) -> None:
        """Drain the queue, collapsing rapid events for the same file."""
        # path -> last_seen_time
        pending: dict[Path, float] = {}

        while not self._stop_event.is_set():
            # Move queue into pending dict (dedup by path)
            with self._queue_lock:
                while self._queue:
                    path, t = self._queue.popleft()
                    pending[path] = t

            now = time.monotonic()
            ready = [p for p, t in list(pending.items()) if now - t >= self._debounce]

            for path in ready:
                del pending[path]
                self._ingest_safe(path)

            time.sleep(0.25)

    def _ingest_safe(self, path: Path) -> None:
        try:
            result = self._wiki.ingest(path)
            logger.info(
                "faam: auto-ingested %s → created=%s updated=%s",
                path.name,
                result.pages_created,
                result.pages_updated,
            )
        except Exception:
            logger.exception("faam: auto-ingest failed for %s", path)


class _Handler:
    """Watchdog event handler — funnels events into the watcher queue."""

    def __init__(self, watcher: FileWatcher) -> None:
        self._watcher = watcher

    def dispatch(self, event: Any) -> None:
        if event.is_directory:
            return
        if hasattr(event, "src_path"):
            self._watcher._enqueue(Path(event.src_path))

    # watchdog calls these:
    def on_created(self, event: Any) -> None:
        self.dispatch(event)

    def on_modified(self, event: Any) -> None:
        self.dispatch(event)

    def on_moved(self, event: Any) -> None:
        if hasattr(event, "dest_path"):
            self._watcher._enqueue(Path(event.dest_path))
