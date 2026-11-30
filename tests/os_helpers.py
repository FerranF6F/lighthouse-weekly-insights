"""Helpers shared by the tests of the Marketing OS teams, My work, sources and signals (FR-27, FR-28, FR-29): a teams
configuration with two apps, the shipped one with a team outside the email or with no team for the brief's owner,
requests stored as before D-49, sources read by one app, and the plain words of an unreadable teams configuration."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import pytest

from app.config import Settings
from app.contracts import AssetRole, SourceInfo
from app.marketing_os import approvals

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


def teams_without_the_brief_owner(folder: Path) -> Path:
    """A teams file like the shipped one, in which no team has the brief's owner's name ("PMM"), so the kit's brief
    owner, "PMM Independents", matches no team (D-49). Written to `folder`, never to `config/teams.toml`."""
    shipped = (REPO_ROOT / "config" / "teams.toml").read_text(encoding="utf-8")
    named = 'owner_names = ["PMM", "Product Marketing", "Sales enablement"]'
    assert named in shipped, "the shipped teams changed: this helper must follow"
    teams = folder / "teams-without-the-brief-owner.toml"
    teams.write_text(
        shipped.replace(named, 'owner_names = ["Product Marketing", "Sales enablement"]'), encoding="utf-8"
    )
    return teams


def teams_where_the_writer_owns_the_brief(folder: Path) -> Path:
    """A teams file like the shipped one, in which the brief's owner's name ("PMM") is Demand Generation's, the team
    that owns the email app, so the kit's brief owner is the writer's own team (D-49)."""
    shipped = (REPO_ROOT / "config" / "teams.toml").read_text(encoding="utf-8")
    pmm, demand = (
        'owner_names = ["PMM", "Product Marketing", "Sales enablement"]',
        'owner_names = ["Demand Generation", "Email owner"]',
    )
    assert pmm in shipped and demand in shipped, "the shipped teams changed: this helper must follow"
    teams = folder / "teams-where-the-writer-owns-the-brief.toml"
    written = shipped.replace(pmm, 'owner_names = ["Product Marketing", "Sales enablement"]')
    teams.write_text(
        written.replace(demand, 'owner_names = ["Demand Generation", "Email owner", "PMM"]'), encoding="utf-8"
    )
    return teams


@contextmanager
def stored_before_d49(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Requests asked inside are stored as they were before D-49, when a claim whose owner is no team could still be
    sent: what an older state file may hold."""
    with monkeypatch.context() as patch:
        patch.setattr(approvals, "no_team_reason", lambda owner, config, app: "")
        yield


def read_by(file_name: str, *apps: str) -> SourceInfo:
    """A source that the given apps read; none, as a run stored before sources named their apps."""
    return SourceInfo(role=AssetRole.BRIEF, file_name=file_name, used_by=list(apps))
