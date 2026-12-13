"""Centralized read-only SQLite connection management.

No other module should open a dataset database.  SQLite URI mode prevents writes
even if a future query accidentally contains a mutating statement.
"""

from __future__ import annotations

import sqlite3
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Final


DATABASE_FILES: Final[dict[str, str]] = {
    "ads": "ads.sqlite",
    "case_scopes": "case_scopes.sqlite",
    "delivery_report": "delivery_report.sqlite",
    "outcome_reports": "outcome_reports.sqlite",
    "secondary_reports": "secondary_reports.sqlite",
    "ad_limits": "ad_limits.sqlite",
    "ab_tests": "ab_tests.sqlite",
    "video_segment_metrics": "video_segment_metrics.sqlite",
}


class DatabaseGateway(AbstractContextManager["DatabaseGateway"]):
    """Owns the eight dataset connections for one retrieval operation."""

    def __init__(self, dataset_dir: Path) -> None:
        self._dataset_dir = dataset_dir.resolve()
        self._connection: sqlite3.Connection | None = None

    def __enter__(self) -> "DatabaseGateway":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _connection_for(self, database: str) -> sqlite3.Connection:
        """Return the managed session with all known databases attached read-only.

        The ``database`` argument validates a caller's intended source while the
        returned shared session permits safe, explicit cross-database joins.
        """
        if database not in DATABASE_FILES:
            raise ValueError(f"Unknown dataset database: {database!r}")
        if self._connection is None:
            # ``uri=True`` is required not only for this in-memory URI but also
            # for the attached ``file:...?...mode=ro`` database URIs below.
            connection = sqlite3.connect("file::memory:?cache=private", uri=True)
            connection.row_factory = sqlite3.Row
            for alias, filename in DATABASE_FILES.items():
                path = self._dataset_dir / filename
                if not path.is_file():
                    raise FileNotFoundError(path)
                uri = f"file:{path.as_posix()}?mode=ro"
                connection.execute(f'ATTACH DATABASE ? AS "{alias}"', (uri,))
            connection.execute("PRAGMA query_only = ON")
            self._connection = connection
        return self._connection

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None
