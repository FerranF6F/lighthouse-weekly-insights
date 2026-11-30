"""Helpers shared by the tests of the Marketing OS teams, My work, sources and signals (FR-27, FR-28, FR-29): a teams
configuration with two apps, the shipped one with a team outside the email, sources read by one app, and the plain
words of an unreadable teams configuration."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from app.config import Settings
from app.contracts import AssetRole, SourceInfo

from .conftest import REPO_ROOT, fast_settings

UNREADABLE_TEAMS = "The teams configuration could not be read, so no team can be shown. Ask whoever runs the app."
OUTSIDE = """
[[team]]
id = "outside"
name = "Outside"
owner_names = ["Outside"]
apps = ["my_work", "sources", "signals"]
"""
TWO_APPS = """
[[team]]
id = "demand_generation"
name = "Demand Generation"
owner_names = ["Demand Generation"]
apps = ["weekly_email"]

[[team]]
id = "newsletter_team"
name = "Newsletter team"
owner_names = ["Newsletter team"]
apps = ["newsletter"]

[[team]]
id = "product_marketing"
name = "Product Marketing"
owner_names = ["PMM"]
apps = []

[apps.weekly_email]
name = "Weekly Insights"
owner = "demand_generation"

[apps.newsletter]
name = "Newsletter"
owner = "newsletter_team"

[routing]
source_overdue = "source_owner"
outdated_answers = "product_marketing"
"""


def two_apps_settings(tmp_path: Path) -> Settings:
    """Settings with a state file of their own and a teams configuration with two apps: Weekly Insights, which
    Demand Generation sees, and a newsletter, which a newsletter team sees."""
    config = tmp_path / "two-apps.toml"
    config.write_text(TWO_APPS, encoding="utf-8")
    return fast_settings(data_dir=tmp_path / "data", teams_config=config)


def with_outside_team(settings: Settings, folder: Path) -> Settings:
    """These settings on a temporary teams file: the shipped configuration and one more team, "outside", that the
    configuration does not give the email app and whose name no file of the week uses (FR-27, D-42). The shipped
    configuration has no such team, so a test that needs one adds it here, never in `config/teams.toml`."""
    shipped = (REPO_ROOT / "config" / "teams.toml").read_text(encoding="utf-8")
    teams = folder / "teams-with-outside.toml"
    teams.write_text(shipped + OUTSIDE, encoding="utf-8")
    return replace(settings, teams_config=teams)


def read_by(file_name: str, *apps: str) -> SourceInfo:
    """A source that the given apps read; none, as a run stored before sources named their apps."""
    return SourceInfo(role=AssetRole.BRIEF, file_name=file_name, used_by=list(apps))
