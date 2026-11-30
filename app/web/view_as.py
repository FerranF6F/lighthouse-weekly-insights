"""The team a page is viewed as (FR-27, FR-28, FR-29): the teams configuration and the selected team, shared by every
route that takes `?team=`, so that they all read the configuration, pick the default team and refuse an unknown one
the same way, in plain words.

The teams configuration is read on every request, so a change to it shows without a restart, as a change of directory
groups would in production (D-05).
"""

from __future__ import annotations

import logging

from fastapi import HTTPException

from ..config import Settings
from ..contracts import Team, TeamsConfig
from ..marketing_os import teams
from ..marketing_os.work import EMAIL_APP

log = logging.getLogger(__name__)


def readable_teams(settings: Settings) -> TeamsConfig | None:
    """The teams configuration, or None when it cannot be read (logged): for what a screen can show without it, as
    the review screen's checks, which then offer every Ask and leave the refusal to the server (D-49)."""
    try:
        return teams.load_teams(settings)
    except (OSError, ValueError):
        log.exception("The teams configuration %s could not be read.", settings.teams_config)
        return None


def teams_config(settings: Settings) -> TeamsConfig:
    """The teams configuration, or an HTTP 500 that says in plain words it could not be read. Where the file is and
    why it failed go to the server's log, not to the page: a browser has no use for the server's folders."""
    try:
        return teams.load_teams(settings)
    except (OSError, ValueError) as error:  # a missing or unreadable file, bad TOML, or no team in it
        log.exception("The teams configuration %s could not be read.", settings.teams_config)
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
