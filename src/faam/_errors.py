class FaamError(Exception):
    """Base exception for all faam errors."""


class IngestError(FaamError):
    """Raised when source ingestion fails."""


class QueryError(FaamError):
    """Raised when a wiki query fails."""


class LintError(FaamError):
    """Raised when a lint pass fails unexpectedly."""


class WikiCorruptError(FaamError):
    """Raised when the wiki directory is in an unrecoverable inconsistent state."""


class PageNotFoundError(FaamError):
    """Raised when a requested page slug does not exist."""
