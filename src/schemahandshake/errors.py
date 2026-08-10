"""Expected user-facing errors."""


class SchemaHandshakeError(Exception):
    """Base class for errors that should be shown without a traceback."""


class ExtractionError(SchemaHandshakeError):
    """Input source could not be converted to a valid snapshot."""


class SnapshotError(SchemaHandshakeError):
    """A snapshot could not be loaded or validated."""


class HistoryError(SchemaHandshakeError):
    """A local history operation failed."""
