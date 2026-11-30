"""The teams configuration (FR-27, FR-29): who sees which app and which team an owner named in an asset belongs to."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.marketing_os.teams import app_owner, default_team, load_teams, team_by_id, team_for_owner
from app.web.server import create_app

from .conftest import fast_settings
from .os_helpers import with_outside_team


@pytest.fixture
def config():
    return load_teams(fast_settings())


def test_fr27_the_teams_configuration_says_which_apps_each_team_sees(config):
    pmm = team_by_id("product_marketing", config)
    demand = team_by_id("demand_generation", config)

    assert pmm is not None and "weekly_email" not in pmm.apps and "approvals" in pmm.apps
    assert demand is not None and "weekly_email" in demand.apps


def test_fr27_the_shipped_configuration_keeps_two_teams(config):
    assert [(team.id, team.name) for team in config.teams] == [
        ("demand_generation", "Demand Generation"),
        ("product_marketing", "Product Marketing"),
    ]


def test_fr27_a_team_the_configuration_does_not_give_an_app_does_not_see_it(tmp_path):
    settings = with_outside_team(fast_settings(data_dir=tmp_path / "data"), tmp_path)

    outside = team_by_id("outside", load_teams(settings))
    listed = TestClient(create_app(settings)).get("/api/teams").json()["teams"]

    assert outside is not None and "weekly_email" not in outside.apps
    assert {team["id"]: "weekly_email" in team["apps"] for team in listed} == {
        "demand_generation": True,
        "product_marketing": False,
        "outside": False,
    }


@pytest.mark.parametrize(
    ("owner", "team"),
    [
        ("PMM Independents", "product_marketing"),  # contains "PMM", ignoring the segment
        ("Product Marketing (Guesthouses)", "product_marketing"),
        ("demand generation (email owner)", "demand_generation"),  # case is ignored
        ("Sales enablement", "product_marketing"),  # Product Marketing runs enablement (D-42)
    ],
)
def test_fr29_an_owner_named_in_an_asset_belongs_to_the_team_whose_name_it_contains(config, owner, team):
    found = team_for_owner(owner, config)

    assert found is not None and found.id == team


@pytest.mark.parametrize("owner", ["Lifecycle Marketing", "Content", "", "   "])
def test_fr29_an_owner_that_matches_no_team_belongs_to_none(config, owner):
    assert team_for_owner(owner, config) is None


def test_fr29_the_email_app_is_owned_by_demand_generation(config):
    owner = app_owner("weekly_email", config)

    assert owner is not None and owner.id == "demand_generation"
    assert config.routing["action_request"] == "app_owner"
    assert config.routing["rep_issue"] == config.routing["outdated_answers"] == "product_marketing"  # D-42


def test_fr27_the_default_team_is_the_apps_owner(config):
    assert default_team("weekly_email", config).id == "demand_generation"


def test_fr27_an_app_without_a_configured_owner_defaults_to_the_first_team(config):
    assert default_team("no_such_app", config).id == config.teams[0].id


def test_fr27_a_configuration_with_no_team_is_refused(tmp_path):
    empty = tmp_path / "teams.toml"
    empty.write_text("[routing]\nrep_issue = 'product_marketing'\n", encoding="utf-8")

    with pytest.raises(ValueError, match="names no team"):
        load_teams(fast_settings(teams_config=empty))
