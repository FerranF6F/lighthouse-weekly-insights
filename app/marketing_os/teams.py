"""Teams: who sees which app, which team an owner named in an asset belongs to, and where signals go (FR-27, FR-29).

Read from the teams configuration file (`Settings.teams_config`, `config/teams.toml`), which stands in for the
company's directory groups and single sign-on (D-05). Written by the lead before wave 4, so that the "View as" screens
(W4.1) and the routing of signals (W4.2) read teams the same way.
"""

from __future__ import annotations

import tomllib

from ..config import Settings
from ..contracts import AppInfo, Team, TeamsConfig
from ..text import comparable


def load_teams(settings: Settings) -> TeamsConfig:
    """The teams configuration. Raises OSError when the file cannot be read and ValueError when it holds no team."""
    with settings.teams_config.open("rb") as file:
        raw = tomllib.load(file)
    teams = [Team.model_validate(team) for team in raw.get("team", [])]
    if not teams:
        raise ValueError(f"The teams configuration {settings.teams_config} names no team.")
    apps = [AppInfo(id=key, **value) for key, value in raw.get("apps", {}).items()]
    return TeamsConfig(teams=teams, apps=apps, routing=raw.get("routing", {}))


def team_for_owner(owner: str, config: TeamsConfig) -> Team | None:
    """The team an owner named in an asset belongs to: the one with an owner name the owner contains, ignoring case
    ("PMM, hotels" belongs to the team named "PMM"). When several teams match, the longest name decides, so the
    most specific team wins. None when no team matches: the caller routes to the app's owner team, with a note."""
    named = comparable(owner)
    if not named:
        return None
    matches = [
        (len(name), team) for team in config.teams for name in team.owner_names if comparable(name) in named and name
    ]
    return max(matches, key=lambda match: match[0])[1] if matches else None


def team_by_id(team_id: str, config: TeamsConfig) -> Team | None:
    """The team with this id, or None."""
    return next((team for team in config.teams if team.id == team_id), None)


def app_owner(app_id: str, config: TeamsConfig) -> Team | None:
    """The team that owns the app, or None when the app or its owner is not configured."""
    app = next((app for app in config.apps if app.id == app_id), None)
    return team_by_id(app.owner, config) if app else None


def default_team(app_id: str, config: TeamsConfig) -> Team:
    """The team the screens show when none is selected, and the one an owner that matches no team goes to: the
    app's owner, or the first team when the configuration gives the app no owner (FR-27, FR-29)."""
    return app_owner(app_id, config) or config.teams[0]
