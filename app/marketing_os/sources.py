"""The Marketing OS · sources: every source of the latest run of each app (FR-04, FR-28).

Sources are read by everyone and changed only by their owner (D-05), so every team sees the same list. It holds the
sources of the latest stored run of each app, that is the newest run that got as far as reading its sources, since a
run that stopped before (no brief, no model) says nothing new about them. An app is known by the `used_by` of its
run's sources; a run stored before sources named their apps belongs to no app and is left out. A file that several
apps read is one entry, as the newest of their runs saw it, used by all of them. Its freshness is the one that run
computed on its "as of" date. The list shows first what needs attention: overdue, due, unknown, then current; then
the newest run first, each run in its own order.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, replace

from ..config import Settings
from ..contracts import Freshness, SourceInfo
from .runs import recent_packs

ATTENTION = (Freshness.OVERDUE, Freshness.DUE, Freshness.UNKNOWN, Freshness.CURRENT)  # the order a list shows them in


@dataclass(frozen=True)
class LatestSource:
    """A source as the newest run that read it saw it, with the apps whose latest run read it."""

    source: SourceInfo  # its used_by: every app whose latest run read it
    run_id: str
    as_of: dt.date  # the date its freshness was computed on


def latest_sources(settings: Settings) -> list[LatestSource]:
    """The sources of the latest run of each app, one entry per file, needing attention first."""
    latest: dict[str, LatestSource] = {}  # file name -> its entry, in the order first met
    apps_seen: set[str] = set()
    for pack in recent_packs(settings):  # newest first
        apps = {app for source in pack.sources for app in source.used_by}
        if not apps or apps <= apps_seen:  # it stopped early or names no app, or a newer run of its app is in
            continue
        apps_seen |= apps
        for source in pack.sources:
            known = latest.get(source.file_name)
            if known is None:
                latest[source.file_name] = LatestSource(source, pack.run.run_id, pack.run.as_of)
            else:  # a newer run of another app read it too: one entry, used by both
                used_by = list(dict.fromkeys([*known.source.used_by, *source.used_by]))
                latest[source.file_name] = replace(known, source=known.source.model_copy(update={"used_by": used_by}))
    return sorted(latest.values(), key=lambda entry: ATTENTION.index(entry.source.status))  # stable: newest first
