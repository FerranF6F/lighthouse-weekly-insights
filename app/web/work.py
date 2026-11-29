"""Teams, "View as" and My work (FR-27): the JSON API the pages read, in the shapes of docs/design.md, "Wave 4:
screens and API".

`/api/teams` gives the teams, the apps each one sees and the team selected when none is; `/api/my-work` gives the
selected team's items in progress and what waits on it (`app.marketing_os.work`). The teams configuration is read on
every request, so a change to it shows without a restart, as a change of directory groups would in production
(D-05). A team the configuration does not hold is refused in plain words.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException

from ..config import Settings
from ..contracts import Team, TeamsConfig
from ..marketing_os import teams
from ..marketing_os.work import EMAIL_APP, my_work

log = logging.getLogger(__name__)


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


def teams_config(settings: Settings) -> TeamsConfig:
    """The teams configuration, or an HTTP 500 that says in plain words it could not be read. Where the file is and
    why it failed go to the server's log, not to the page: a browser has no use for the server's folders."""
    try:
        return teams.load_teams(settings)
    except (OSError, ValueError) as error:  # a missing or unreadable file, bad TOML, or no team in it
        log.error("The teams configuration %s could not be read: %s", settings.teams_config, error)
        raise HTTPException(
            500, "The teams configuration could not be read, so no team can be shown. Ask whoever runs the app."
        ) from error


def selected_team(team_id: str, config: TeamsConfig) -> Team:
    """The team a route was asked for, or the email app's owner team when none is named. Raises an HTTP 404 in plain
    words for a team the configuration does not hold."""
    if not team_id.strip():
        return teams.default_team(EMAIL_APP, config)
    team = teams.team_by_id(team_id.strip(), config)
    if team is None:
        raise HTTPException(404, f'There is no team "{team_id}". Pick a team from the "View as" list.')
    return team
