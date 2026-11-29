"""The Marketing OS · sources: every source of the latest run (FR-04, FR-28).

Sources are read by everyone and changed only by their owner (D-05), so every team sees the same list. It is the
latest stored run's: the newest run that got as far as reading its sources, since a run that stopped before (no
brief, no model) says nothing new about them. Their freshness is the one that run computed on its "as of" date. The
list shows first what needs attention: overdue, due, unknown, then current, each in the run's order.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from ..config import Settings
from ..contracts import Freshness, SourceInfo
from .runs import recent_packs

ATTENTION = (Freshness.OVERDUE, Freshness.DUE, Freshness.UNKNOWN, Freshness.CURRENT)  # the order a list shows them in


@dataclass(frozen=True)
class LatestSources:
    """The sources of one run, in the order a list shows them, and the run and the date their freshness is from."""

    run_id: str
    as_of: dt.date
    sources: list[SourceInfo]


def latest_sources(settings: Settings) -> LatestSources | None:
    """The sources of the newest stored run that read them, needing attention first; None when no stored run did."""
    pack = next((pack for pack in recent_packs(settings) if pack.sources), None)
    if pack is None:
        return None
    ordered = sorted(pack.sources, key=lambda source: ATTENTION.index(source.status))  # stable: the run's order
    return LatestSources(pack.run.run_id, pack.run.as_of, ordered)
