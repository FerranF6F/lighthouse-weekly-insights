"""The one SQLite file that keeps the Marketing OS state: run records, approval requests, and later signals.

Every module of the layer opens it here and creates its own tables if they do not exist yet, so two modules never
share a table and the file survives a restart (FR-30, FR-34).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from ..config import Settings

FILE_NAME = "marketing_os.sqlite3"


def db_path(settings: Settings) -> Path:
    """Where the state lives: a file in the configured data folder."""
    return settings.data_dir / FILE_NAME


def connect(settings: Settings) -> sqlite3.Connection:
    """A connection to the state file, creating its folder the first time. Rows come back as sqlite3.Row, so
    columns can be read by name. The caller closes it, for example with contextlib.closing."""
    path = db_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection
