"""The Marketing OS state file (FR-30, FR-34): one SQLite file in the data folder that outlives a connection."""

from __future__ import annotations

from contextlib import closing

from app.marketing_os.store import connect, db_path

from .conftest import fast_settings


def test_fr30_state_written_through_one_connection_is_read_through_the_next(tmp_path):
    settings = fast_settings(data_dir=tmp_path / "data")

    with closing(connect(settings)) as connection, connection:
        connection.execute("CREATE TABLE IF NOT EXISTS probe (name TEXT)")
        connection.execute("INSERT INTO probe VALUES ('kept')")
    with closing(connect(settings)) as connection:
        rows = connection.execute("SELECT name FROM probe").fetchall()

    assert db_path(settings).is_file() and [row["name"] for row in rows] == ["kept"]
