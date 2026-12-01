"""Teams, "View as" and My work (FR-27): the JSON API the pages read, in the shapes of docs/design.md, "Wave 4:
screens and API".

`/api/teams` gives the teams, the apps each one sees and the team selected when none is; `/api/my-work` gives the
selected team's items in progress and what waits on it (`app.marketing_os.work`). The teams configuration and the
selected team come from `view_as.py`, as on every route that takes `?team=`.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ..config import Settings
from ..marketing_os import teams
from ..marketing_os.runs import EMAIL_APP
from ..marketing_os.work import my_work
from .view_as import selected_team, teams_config


def routes(settings: Settings) -> APIRouter:
    """The routes of this module, on the given settings."""
    router = APIRouter()

    @router.get("/api/teams")
    def team_list() -> dict[str, Any]:
        """Every team with the apps it sees, every app with its owner, and the team selected when none is."""
        config = teams_config(settings)
        return {
            "teams": [{"id": team.id, "name": team.name, "apps": team.apps} for team in config.teams],
            "apps": [app.model_dump() for app in config.apps],
            "default_team": teams.default_team(EMAIL_APP, config).id,
        }

    @router.get("/api/my-work")
    def work(team: str = "") -> dict[str, Any]:
        """The selected team's items in progress and what waits on it; without `team`, the email app's owner's."""
        config = teams_config(settings)
        return my_work(selected_team(team, config), config, settings)

    return router
