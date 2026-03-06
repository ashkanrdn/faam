"""Base parser interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from faam.models import Conversation


class BaseParser(ABC):
    """Abstract base for all source parsers."""

    @abstractmethod
    def parse_file(self, path: Path) -> list[Conversation]:
        """Parse a single export file and return conversations."""
        ...

    @abstractmethod
    def supported_extensions(self) -> set[str]:
        """File extensions this parser handles."""
        ...

    def can_parse(self, path: Path) -> bool:
        return path.suffix.lower() in self.supported_extensions()
