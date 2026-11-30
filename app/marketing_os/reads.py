"""The texts the second read has read, by run and part of the draft (FR-33, D-45).

The second read reads the whole draft, but the run keeps only what it flagged. This module keeps, in its own table
of the shared state file, every text of every part a read was given after the draft was written, so the screen can
tell a sentence the model has read from one it has not: a part whose text is neither the generated one, which the
run's own second read read, nor one recorded here is shown as changed and not yet read, never as passing. Texts are
only ever added. A part is named as the screen names it: "subject", "preview", "greeting", "body-0", "cta",
"sign_off".
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from contextlib import closing

from ..config import Settings
from .store import connect

TABLE = "second_reads"


def record_read(run_id: str, texts: Mapping[str, str], settings: Settings) -> None:
    """Keep that the second read has read these texts of the run's parts."""
    with closing(connect(settings)) as connection, connection:
        _create_table(connection)
        connection.executemany(
            f"INSERT OR IGNORE INTO {TABLE} (run_id, part, text) VALUES (?, ?, ?)",
            [(run_id, part, text) for part, text in texts.items()],
        )


def read_texts(run_id: str, settings: Settings) -> dict[str, set[str]]:
    """Every text the second read has read for each part of the run, after the draft was written."""
    with closing(connect(settings)) as connection, connection:
        _create_table(connection)
        rows = connection.execute(f"SELECT part, text FROM {TABLE} WHERE run_id = ?", (run_id,)).fetchall()
    read: dict[str, set[str]] = {}
    for row in rows:
        read.setdefault(row["part"], set()).add(row["text"])
    return read


def _create_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        f"""CREATE TABLE IF NOT EXISTS {TABLE} (
            run_id TEXT NOT NULL,
            part TEXT NOT NULL,
            text TEXT NOT NULL,
            PRIMARY KEY (run_id, part, text)
        )"""
    )
