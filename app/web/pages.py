"""The pages of the Marketing OS and the brand they wear (NFR-07, FR-27, FR-28, FR-29): page routes, the brand
configuration and its logo files. W4.0 implements it; see docs/design.md, "Screens".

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
