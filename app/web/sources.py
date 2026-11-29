"""Sources and signals (FR-04, FR-28, FR-29): the JSON API the pages read. W4.2 implements it; the agreed shapes
are in docs/design.md, "Wave 4 API".

Created empty by the lead before wave 4, already included by `server.py`, so that each wave-4 task owns its own
module and no two tasks edit the server.
"""

from __future__ import annotations

from fastapi import APIRouter

from ..config import Settings


def routes(settings: Settings) -> APIRouter:
    """The routes of this module, on the given settings."""
    router = APIRouter()
    return router
