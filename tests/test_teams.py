"""The teams configuration (FR-27, FR-29): who sees which app and which team an owner named in an asset belongs to."""

from __future__ import annotations

import pytest

from app.marketing_os.teams import app_owner, default_team, load_teams, team_by_id, team_for_owner

from .conftest import fast_settings


@pytest.fixture
def config():
    return load_teams(fast_settings())


def test_fr27_the_teams_configuration_says_which_apps_each_team_sees(config):
    field = team_by_id("field_marketing", config)
    demand = team_by_id("demand_generation", config)

    assert field is not None and "weekly_email" not in field.apps
    assert demand is not None and "weekly_email" in demand.apps


@pytest.mark.parametrize(
    ("owner", "team"),
    [
        ("PMM Independents", "product_marketing"),  # contains "PMM", ignoring the segment
        ("Product Marketing (Guesthouses)", "product_marketing"),
        ("demand generation (email owner)", "demand_generation"),  # case is ignored
        ("Sales enablement", "sales_enablement"),
    ],
)
def test_fr29_an_owner_named_in_an_asset_belongs_to_the_team_whose_name_it_contains(config, owner, team):
    found = team_for_owner(owner, config)

    assert found is not None and found.id == team


@pytest.mark.parametrize("owner", ["Lifecycle Marketing", "", "   "])
def test_fr29_an_owner_that_matches_no_team_belongs_to_none(config, owner):
    assert team_for_owner(owner, config) is None


def test_fr29_the_email_app_is_owned_by_demand_generation(config):
    owner = app_owner("weekly_email", config)

    assert owner is not None and owner.id == "demand_generation"
    assert config.routing["rep_issue"] == "sales_enablement" and config.routing["action_request"] == "app_owner"


def test_fr27_the_default_team_is_the_apps_owner(config):
    assert default_team("weekly_email", config).id == "demand_generation"


def test_fr27_an_app_without_a_configured_owner_defaults_to_the_first_team(config):
    assert default_team("no_such_app", config).id == config.teams[0].id


def test_fr27_a_configuration_with_no_team_is_refused(tmp_path):
    empty = tmp_path / "teams.toml"
    empty.write_text("[routing]\nrep_issue = 'sales_enablement'\n", encoding="utf-8")

    with pytest.raises(ValueError, match="names no team"):
        load_teams(fast_settings(teams_config=empty))
