"""The texts the second read has read, by run, draft and part of the draft (FR-33, D-45).

The second read reads the whole draft, but the run keeps only what it flagged. This module keeps, in its own table
of the shared state file, every text of every part a read was given after the draft was written, so the screen can
tell a sentence the model has read from one it has not: a part whose text is neither the generated one, which the
run's own second read read, nor one recorded here is shown as changed and not yet read, never as passing.

A record belongs to one draft written for the run, named by the caller's key for it (`draft_key`): what was read on one
draft says nothing once another draft, with flags of its own, replaces it, even one with the same words (D-47). Texts
are only ever added. A part is named by its key, as the page's fields are: "subject", "preview", "greeting", "body-0",
"cta", "sign_off". An earlier table that keyed reads by run alone (`second_reads`) is left as it is and no longer read.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from contextlib import closing

from ..config import Settings
from .store import connect

TABLE = "draft_reads"


def record_read(run_id: str, draft_key: str, texts: Mapping[str, str], settings: Settings) -> None:
    """Keep that the second read has read these texts of the parts of this draft written for the run."""
    with closing(connect(settings)) as connection, connection:
        _create_table(connection)
        connection.executemany(
            f"INSERT OR IGNORE INTO {TABLE} (run_id, draft_key, part, text) VALUES (?, ?, ?, ?)",
            [(run_id, draft_key, part, text) for part, text in texts.items()],
        )


def read_texts(run_id: str, draft_key: str, settings: Settings) -> dict[str, set[str]]:
    """Every text the second read has read for each part of this draft written for the run, since it was written."""
    with closing(connect(settings)) as connection, connection:
        _create_table(connection)
        rows = connection.execute(
            f"SELECT part, text FROM {TABLE} WHERE run_id = ? AND draft_key = ?", (run_id, draft_key)
        ).fetchall()
    read: dict[str, set[str]] = {}
    for row in rows:
        read.setdefault(row["part"], set()).add(row["text"])
    return read


def _create_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        f"""CREATE TABLE IF NOT EXISTS {TABLE} (
            run_id TEXT NOT NULL,
            draft_key TEXT NOT NULL,
            part TEXT NOT NULL,
            text TEXT NOT NULL,
            PRIMARY KEY (run_id, draft_key, part, text)
        )"""
    )
