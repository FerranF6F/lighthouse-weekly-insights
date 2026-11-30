"""Teams, "View as" and My work: the JSON API (FR-27), task W4.1.

The runs and the approval requests are built here and stored as the pipeline and Ask PMM store them, so the counts do
not depend on the recorded kit draft. One test runs the kit itself, from the run to Ask PMM to My work.
"""

from __future__ import annotations

import datetime as dt
import logging
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

import pytest
from fastapi.testclient import TestClient

from app.contracts import (
    ApprovalRequest,
    AssetRole,
    Check,
    CheckResult,
    CheckStatus,
    Draft,
    DraftPart,
    ReviewPack,
    RunRecord,
    SourceInfo,
)
from app.marketing_os import approvals, runs
from app.marketing_os import work as work_module
from app.web.edits import draft_texts
from app.web.server import create_app
from app.weekly_email.pipeline import run_week

from .checks_kit import BRIEF_OWNER
from .conftest import KIT_AS_OF, KIT_DIR, fast_settings
from .os_helpers import with_outside_team

STARTED = dt.datetime(2026, 11, 27, 9, 0, tzinfo=dt.UTC)
KIT_OWNERS = {  # the owner of each source of the kit, as its brief and config/sources.toml name them
    AssetRole.BRIEF: BRIEF_OWNER,
    AssetRole.RULES: "",
    AssetRole.BLOG_POST: "Content",
    AssetRole.CALL_TRANSCRIPTS: "Sales enablement",
    AssetRole.CALL_EXPORT: "Sales enablement",
    AssetRole.PREVIOUS_EMAIL: "Demand Generation",
}


@pytest.fixture
def settings(tmp_path):
    return fast_settings(data_dir=tmp_path / "data", cache_dir=tmp_path / "cache")


@pytest.fixture
def client(settings) -> TestClient:
    return TestClient(create_app(settings))


def a_draft() -> Draft:
    return Draft(
        angle_id="angle-1",
        subject=DraftPart(text="This week"),
        preview=DraftPart(text="What hotels asked"),
        greeting="Hi,",
        body=[DraftPart(text="A first sentence."), DraftPart(text="A second sentence.")],
        cta=DraftPart(text="Read more"),
        sign_off="The team",
    )


def store_run(
    settings,
    run_id: str = "run-1",
    *,
    minutes: int = 0,
    audience: str = "Independents",
    error: str = "",
    sources: dict[AssetRole, str] | None = None,
    approvers: tuple[str, ...] = (),
    green: tuple[str, ...] = (),
    as_of: dt.date = KIT_AS_OF,
) -> ReviewPack:
    """A stored run, as the pipeline leaves it: with a draft, or without one and the reason. `sources` gives the owner
    of each source the run read, `approvers` the approver of each amber claim of its draft, `green` the approver
    named by each green check."""
    started = STARTED + dt.timedelta(minutes=minutes)
    named = [(CheckStatus.AMBER, name) for name in approvers] + [(CheckStatus.GREEN, name) for name in green]
    checks = [
        Check(id=f"check-{n}", requirement="FR-18", status=status, part="body", reason="A reason.", approver=name)
        for n, (status, name) in enumerate(named)
    ]
    pack = ReviewPack(
        run=RunRecord(run_id=run_id, started_at=started, as_of=as_of, draft_ready_at=None if error else started),
        audience=audience,
        sources=[
            SourceInfo(role=role, file_name=f"{role}.docx", owner=owner, used_by=["weekly_email"])
            for role, owner in (sources or {}).items()
        ],
        draft=None if error else a_draft(),
        checks=None if error else CheckResult(checks=checks),
        error=error,
    )
    runs.save_pack(pack, settings)
    return pack


def ask(
    settings, owner: str, run_id: str = "run-1", claim: str = "Approval mode", sentence: str = ""
) -> ApprovalRequest:
    """Ask PMM: a request to the owner of an amber claim, as the review screen sends it. The sentence is "<claim> is
    new." unless given, so two claims can share one sentence."""
    check = Check(
        id=f"{run_id}/{owner}/{claim}",
        requirement="FR-18",
        status=CheckStatus.AMBER,
        part="body",
        index=0,
        span=claim,
        reason="A product fact the brief does not mention.",
        approver=owner,
    )
    return approvals.request_approval(
        run_id, check, sentence or f"{claim} is new.", [], requested_by="weekly_email", settings=settings
    )


def my_work(client: TestClient, team: str | None = None) -> dict[str, Any]:
    response = client.get("/api/my-work", params={"team": team} if team is not None else {})
    assert response.status_code == 200, response.text
    return response.json()


def opened_by(client: TestClient, link: str) -> list[dict[str, Any]]:
    """The requests the inbox lists when its page is opened on this link: `/inbox#owner=PMM` asks the inbox's API
    for that owner's requests, as the page does."""
    owners = parse_qs(urlsplit(link).fragment).get("owner", [])
    response = client.get("/api/approvals", params={"owner": owners})
    assert response.status_code == 200, response.text
    return response.json()["requests"]


def outside(settings, tmp_path) -> TestClient:
    """The API on the same state file, with the shipped teams and a team "outside" that the configuration does not
    give the email app, written to a temporary teams file for this test (`os_helpers.with_outside_team`)."""
    return TestClient(create_app(with_outside_team(settings, tmp_path)))


def cards(requests: list[dict[str, Any]]) -> int:
    """How many cards the inbox shows for these requests: one per run, sentence and owner (`inbox.html`)."""
    return len({(request["run"]["id"], request["sentence"], request["owner"]) for request in requests})


# ---------------------------------------------------------------- teams and "View as"


def test_fr27_only_the_email_owner_team_gets_the_email_app(client):
    answer = client.get("/api/teams").json()
    apps_of = {team["id"]: team["apps"] for team in answer["teams"]}

    assert "weekly_email" not in apps_of["product_marketing"]
    assert "weekly_email" in apps_of["demand_generation"]
    assert {"id": "weekly_email", "name": "Weekly Insights", "owner": "demand_generation"} in answer["apps"]


def test_fr27_the_teams_come_in_the_configuration_order_with_the_email_owner_as_default(client):
    answer = client.get("/api/teams").json()

    assert [team["id"] for team in answer["teams"]][:2] == ["demand_generation", "product_marketing"]
    assert answer["teams"][1] == {
        "id": "product_marketing",
        "name": "Product Marketing",
        "apps": ["my_work", "approvals", "sources", "signals"],
    }
    assert answer["default_team"] == "demand_generation"


def test_fr27_a_teams_configuration_that_cannot_be_read_is_said_in_plain_words(tmp_path, caplog):
    missing = fast_settings(data_dir=tmp_path / "data", teams_config=tmp_path / "nowhere.toml")
    client = TestClient(create_app(missing))

    for route in ("/api/teams", "/api/my-work"):
        with caplog.at_level(logging.ERROR):
            response = client.get(route)
        detail = response.json()["detail"]
        assert response.status_code == 500
        assert detail.startswith("The teams configuration could not be read")
        assert "nowhere.toml" not in detail and str(tmp_path) not in detail  # the server's folders stay in its log
    assert "nowhere.toml" in caplog.text


# ---------------------------------------------------------------- My work: the items


def test_fr27_after_an_ask_pmm_demand_generation_sees_the_draft_waiting_on_pmm(client, settings):
    store_run(settings)
    ask(settings, BRIEF_OWNER)

    (item,) = my_work(client, "demand_generation")["items"]

    assert item == {
        "app": "weekly_email",
        "title": "Weekly Insights · Independents",
        "run_id": "run-1",
        "as_of": KIT_AS_OF.isoformat(),  # the week, as My work lists it (W4.0)
        "status": "waiting_on_others",
        "status_words": "Draft ready · 1 approval waiting on Product Marketing",
        "waiting_on": [
            {"team": "product_marketing", "team_name": "Product Marketing", "what": "1 approval", "count": 1}
        ],
        "updated_at": item["updated_at"],
        "draft_ready_at": STARTED.isoformat(),
        "approved_at": None,
        "link": "/#run=run-1",
        "role": "owner",  # the team works on the app
        "role_words": "",
    }


def test_fr27_each_item_says_when_its_draft_was_ready_and_when_it_was_approved(client, settings):
    store_run(settings, "run-no-draft", minutes=0, error="The model could not be reached, so there is no draft.")
    ready = store_run(settings, "run-ready", minutes=10)
    an_hour_east = dt.timezone(dt.timedelta(hours=1))  # a time stored with another offset is still given in UTC
    ready_at = dt.datetime(2026, 11, 27, 10, 10, tzinfo=an_hour_east)
    runs.save_pack(
        ready.model_copy(update={"run": ready.run.model_copy(update={"draft_ready_at": ready_at})}), settings
    )
    store_run(settings, "run-approved", minutes=20)
    runs.record_approval("run-approved", [], dt.datetime(2026, 11, 27, 10, 30, tzinfo=dt.UTC), settings)

    times = {item["run_id"]: (item["draft_ready_at"], item["approved_at"]) for item in my_work(client)["items"]}

    assert times == {
        "run-no-draft": (None, None),
        "run-ready": ("2026-11-27T09:10:00+00:00", None),
        "run-approved": ("2026-11-27T09:20:00+00:00", "2026-11-27T10:30:00+00:00"),
    }


def test_fr27_approvals_are_counted_by_owner_team_whatever_name_the_asset_gives(client, settings):
    store_run(settings)
    ask(settings, BRIEF_OWNER, claim="Approval mode")
    ask(settings, "Product Marketing (Guesthouses)", claim="Rate alerts")
    ask(settings, "Sales enablement", claim="Onboarding in a day")  # Product Marketing runs enablement (D-42)
    ask(settings, "Demand Generation", claim="Group rates")

    (item,) = my_work(client)["items"]

    assert item["waiting_on"] == [
        {"team": "product_marketing", "team_name": "Product Marketing", "what": "3 approvals", "count": 3},
        {"team": "demand_generation", "team_name": "Demand Generation", "what": "1 approval", "count": 1},
    ]
    assert item["status_words"] == (
        "Draft ready · 3 approvals waiting on Product Marketing; 1 approval waiting on Demand Generation"
    )


def test_fr27_a_decided_request_no_longer_waits(client, settings):
    store_run(settings)
    request = ask(settings, BRIEF_OWNER)
    decided = approvals.decide(request.id, "approved", settings)

    (item,) = my_work(client)["items"]

    assert (item["status"], item["status_words"], item["waiting_on"]) == ("draft_ready", "Draft ready for review", [])
    assert item["updated_at"] == decided.decided_at.isoformat()  # the last thing that happened to the run


def test_fr27_an_approved_run_shows_as_approved_not_waiting(client, settings):
    store_run(settings)
    ask(settings, BRIEF_OWNER)  # rewritten away, so still pending when the run is approved
    record = runs.record_approval("run-1", [], dt.datetime.now(dt.UTC), settings)

    (item,) = my_work(client)["items"]

    assert (item["status"], item["waiting_on"]) == ("approved", [])
    assert item["status_words"] == f"Approved on {approvals.when_words(record.approved_at)}"
    assert item["updated_at"] == record.approved_at.isoformat()
    assert my_work(client, "product_marketing")["for_you"] == []  # nothing waits on PMM's decision any more


def test_fr27_a_run_without_a_draft_says_why(client, settings):
    store_run(settings, error="The model could not be reached, so there is no draft.")

    (item,) = my_work(client)["items"]

    assert item["status"] == "no_draft"
    assert item["status_words"] == "No draft. The model could not be reached, so there is no draft."


def test_fr27_runs_are_listed_newest_first(client, settings):
    store_run(settings, "run-old", minutes=0)
    store_run(settings, "run-new", minutes=30, audience="")

    items = my_work(client)["items"]

    assert [item["run_id"] for item in items] == ["run-new", "run-old"]
    assert items[0]["title"] == "Weekly Insights"  # no audience: the app's name alone
    assert items[0]["updated_at"] == (STARTED + dt.timedelta(minutes=30)).isoformat()


def test_fr27_a_run_id_is_quoted_in_its_link(client, settings):
    store_run(settings, "run 1&x")

    (item,) = my_work(client)["items"]

    assert item["link"] == "/#run=run%201%26x"


def test_fr27_a_team_the_configuration_does_not_give_the_email_app_does_not_see_it(settings, tmp_path):
    store_run(settings, sources=KIT_OWNERS, approvers=(BRIEF_OWNER,))
    ask(settings, BRIEF_OWNER)

    assert my_work(outside(settings, tmp_path), "outside") == {
        "team": {"id": "outside", "name": "Outside"},
        "items": [],
        "for_you": [],
    }


# ---------------------------------------------------------------- My work: read-only, for approvers and source owners


def test_fr27_pmm_sees_the_run_as_an_approver_after_an_ask_and_its_item_leads_to_its_inbox(client, settings):
    store_run(settings)
    ask(settings, BRIEF_OWNER)

    (owners,) = my_work(client, "demand_generation")["items"]
    (item,) = my_work(client, "product_marketing")["items"]

    assert (item["role"], item["role_words"]) == ("approver", "You approve its claims")
    assert item["link"] == "/inbox#run=run-1" and owners["link"] == "/#run=run-1"  # never into the email app (D-48)
    assert {**item, "role": "owner", "role_words": "", "link": owners["link"]} == owners  # the same run otherwise


def test_fr27_an_amber_claim_shows_the_run_to_its_approver_before_anyone_asks(client, settings):
    store_run(settings, approvers=("Product Marketing (Guesthouses)",))

    (item,) = my_work(client, "product_marketing")["items"]

    assert (item["status"], item["role"], item["role_words"]) == ("draft_ready", "approver", "You approve its claims")


def test_fr27_an_approver_still_sees_the_run_after_deciding_and_after_approval(client, settings):
    store_run(settings)
    approvals.decide(ask(settings, BRIEF_OWNER).id, "approved", settings)
    runs.record_approval("run-1", [], dt.datetime.now(dt.UTC), settings)

    (item,) = my_work(client, "product_marketing")["items"]

    assert (item["status"], item["role"]) == ("approved", "approver")


def test_fr27_the_owner_of_a_source_the_run_reads_sees_it_and_its_item_leads_to_that_source(client, settings):
    stored = store_run(settings, sources=KIT_OWNERS)

    (pmm,) = my_work(client, "product_marketing")["items"]

    brief = next(source.file_name for source in stored.sources if source.role is AssetRole.BRIEF)
    assert pmm["link"] == f"/sources#file={quote(brief, safe='')}"  # its first source the run reads, in view (D-48)

    assert (pmm["role"], pmm["role_words"]) == (
        "source_owner",
        "It reads your positioning brief, call transcripts and call export",  # "Sales enablement" is PMM's (D-42)
    )


def test_fr27_sources_are_named_as_the_sources_page_names_them(client, settings):
    store_run(settings, sources={AssetRole.RULES: "PMM", AssetRole.PREVIOUS_EMAIL: "Product Marketing"})

    (item,) = my_work(client, "product_marketing")["items"]

    assert item["role_words"] == "It reads your email rules and previous email"


def test_fr27_a_green_check_does_not_make_its_approver_see_the_run(client, settings):
    store_run(settings, green=(BRIEF_OWNER,))

    assert my_work(client, "product_marketing")["items"] == []


def test_fr27_a_team_that_approves_and_owns_a_source_is_an_approver_and_says_both(client, settings):
    store_run(settings, sources=KIT_OWNERS, approvers=(BRIEF_OWNER,))

    (item,) = my_work(client, "product_marketing")["items"]

    assert (item["role"], item["role_words"]) == (
        "approver",
        "You approve its claims and it reads your positioning brief, call transcripts and call export",
    )


def test_fr27_the_team_that_works_on_the_app_sees_it_as_owner_whatever_else_it_owns(client, settings):
    store_run(settings, sources=KIT_OWNERS, approvers=("Demand Generation",))

    (item,) = my_work(client, "demand_generation")["items"]

    assert (item["role"], item["role_words"]) == ("owner", "")


def test_fr27_owner_items_come_first_then_the_others_each_newest_first(client, settings, monkeypatch):
    # With one app a team is owner of every run or of none, so the roles are set here per run to see the order.
    roles = {"run-a": ("approver", "You approve its claims"), "run-b": ("owner", ""), "run-c": ("owner", "")}
    monkeypatch.setattr(work_module, "_role", lambda team, pack, asked, config: roles[pack.run.run_id])
    for minutes, run_id in enumerate(["run-c", "run-a", "run-b"]):
        store_run(settings, run_id, minutes=minutes)

    items = my_work(client, "product_marketing")["items"]

    assert [(item["run_id"], item["role"]) for item in items] == [
        ("run-b", "owner"),
        ("run-c", "owner"),
        ("run-a", "approver"),
    ]


def test_fr27_a_source_with_no_owner_or_an_unknown_one_shows_the_run_to_nobody(client, settings, tmp_path):
    unplaced = {AssetRole.RULES: "", AssetRole.BLOG_POST: "Content", AssetRole.PREVIOUS_EMAIL: "Lifecycle Marketing"}
    store_run(settings, sources=unplaced)  # "Content", the kit's blog owner, matches no team since D-42

    assert my_work(client, "product_marketing")["items"] == []
    assert my_work(outside(settings, tmp_path), "outside")["items"] == []


def test_fr27_read_only_items_follow_the_runs_newest_first(client, settings):
    store_run(settings, "run-old", minutes=0, sources={AssetRole.CALL_EXPORT: "Sales enablement"})
    store_run(settings, "run-none", minutes=10)
    store_run(settings, "run-new", minutes=30, sources={AssetRole.CALL_EXPORT: "Sales enablement"})

    items = my_work(client, "product_marketing")["items"]

    assert [item["run_id"] for item in items] == ["run-new", "run-old"]


def test_fr27_read_only_items_are_only_the_newest_weeks_runs(client, settings):
    last_week = KIT_AS_OF - dt.timedelta(days=7)
    calls = {AssetRole.CALL_EXPORT: "Sales enablement"}
    store_run(settings, "run-last-week", minutes=0, as_of=last_week, sources=calls, approvers=(BRIEF_OWNER,))
    store_run(settings, "run-this-week", minutes=10, sources=calls, approvers=(BRIEF_OWNER,))
    store_run(settings, "run-again", minutes=20, sources=calls)  # a second run of the same week

    def run_ids(team: str) -> list[str]:
        return [item["run_id"] for item in my_work(client, team)["items"]]

    assert run_ids("product_marketing") == ["run-again", "run-this-week"]
    assert run_ids("demand_generation") == ["run-again", "run-this-week", "run-last-week"]  # the writers keep it all


# ---------------------------------------------------------------- My work: what waits on the team itself


def test_fr27_pmm_sees_the_sentences_to_approve_with_a_link_to_its_inbox(client, settings):
    store_run(settings)
    ask(settings, BRIEF_OWNER, claim="Approval mode")
    ask(settings, BRIEF_OWNER, claim="Rate alerts")
    ask(settings, "Demand Generation", claim="Onboarding in a day")

    work = my_work(client, "product_marketing")

    assert work["team"] == {"id": "product_marketing", "name": "Product Marketing"}
    assert work["for_you"] == [
        {
            "kind": "approval",
            "count": 2,
            "words": "2 sentences to approve for PMM Independents",
            "link": "/inbox#owner=PMM%20Independents",
        }
    ]


def test_fr27_two_claims_on_one_sentence_count_as_one_sentence_to_approve(client, settings):
    sentence = "Approval mode is new this month."
    ask(settings, BRIEF_OWNER, claim="Approval mode", sentence=sentence)  # the product fact code found
    ask(settings, BRIEF_OWNER, claim=sentence, sentence=sentence)  # the second read's flag on the whole sentence
    store_run(settings)

    (entry,) = my_work(client, "product_marketing")["for_you"]
    opened = opened_by(client, entry["link"])

    assert (entry["count"], entry["words"]) == (1, "1 sentence to approve for PMM Independents")
    assert (len(opened), cards(opened)) == (2, 1)  # two requests, one card in the inbox


def test_fr27_two_claims_on_one_sentence_wait_as_one_approval_on_the_owner_team(client, settings):
    sentence = "Approval mode is new this month."
    ask(settings, BRIEF_OWNER, claim="Approval mode", sentence=sentence)  # the product fact code found
    ask(settings, BRIEF_OWNER, claim=sentence, sentence=sentence)  # the second read's flag on the whole sentence
    ask(settings, BRIEF_OWNER, claim="Rate alerts")  # another sentence
    store_run(settings)

    (item,) = my_work(client, "demand_generation")["items"]

    assert item["waiting_on"] == [
        {"team": "product_marketing", "team_name": "Product Marketing", "what": "2 approvals", "count": 2}
    ]
    assert item["status_words"] == "Draft ready · 2 approvals waiting on Product Marketing"


def test_fr27_one_sentence_with_two_claims_reads_one_approval_waiting(client, settings):
    sentence = "Approval mode is new this month."
    ask(settings, BRIEF_OWNER, claim="Approval mode", sentence=sentence)
    ask(settings, BRIEF_OWNER, claim=sentence, sentence=sentence)
    store_run(settings)

    (item,) = my_work(client, "demand_generation")["items"]

    assert item["status_words"] == "Draft ready · 1 approval waiting on Product Marketing"


def test_fr27_sentence_count_is_one_per_run_sentence_and_owner(settings):
    store_run(settings)
    store_run(settings, "run-2", minutes=5)
    same = "Approval mode is new this month."
    requests = [
        ask(settings, BRIEF_OWNER, claim="Approval mode", sentence=same),
        ask(settings, BRIEF_OWNER, claim=same, sentence=same),  # the same sentence: no new one
        ask(settings, BRIEF_OWNER, run_id="run-2", claim="Approval mode", sentence=same),  # another run
        ask(settings, "Demand Generation", claim="Approval mode", sentence=same),  # another owner
        ask(settings, BRIEF_OWNER, claim="Rate alerts"),  # another sentence
    ]

    assert work_module.sentence_count(requests) == 4


def test_fr27_each_for_you_count_is_what_its_link_opens_in_the_inbox(client, settings):
    store_run(settings)
    ask(settings, BRIEF_OWNER, claim="Approval mode")
    ask(settings, "PMM", claim="Rate alerts")  # "PMM Independents" contains it: the inbox's PMM link lists both
    ask(settings, "pmm independents", claim="Night audit")  # the same name in other case
    ask(settings, "  PMM Independents ", claim="Group rates")  # and with spaces around it
    ask(settings, "Product Marketing (Guesthouses)", claim="Channel mix")  # contains no other name: its own link

    for_you = my_work(client, "product_marketing")["for_you"]

    assert [(entry["count"], entry["link"]) for entry in for_you] == [
        (4, "/inbox#owner=PMM"),
        (1, "/inbox#owner=Product%20Marketing%20%28Guesthouses%29"),
    ]
    assert [cards(opened_by(client, entry["link"])) for entry in for_you] == [4, 1]
    assert sum(entry["count"] for entry in for_you) == 5  # no sentence counted twice


def test_fr27_an_unmatched_owner_waits_on_the_email_owner_team_not_on_pmm(client, settings):
    store_run(settings)
    ask(settings, "Lifecycle Marketing", claim="Approval mode")
    ask(settings, "", claim="Rate alerts")

    assert my_work(client, "product_marketing")["for_you"] == []
    assert [entry["count"] for entry in my_work(client, "demand_generation")["for_you"]] == [1, 1]


def test_fr27_requests_of_every_run_wait_on_the_owner(client, settings):
    store_run(settings, "run-1")
    store_run(settings, "run-2", minutes=5)
    ask(settings, BRIEF_OWNER, run_id="run-1")
    ask(settings, BRIEF_OWNER, run_id="run-2")

    (entry,) = my_work(client, "product_marketing")["for_you"]

    assert (entry["count"], entry["words"]) == (
        2,
        "2 sentences to approve for PMM Independents",
    )  # one sentence, two runs


def test_fr27_an_owner_that_matches_no_team_goes_to_the_email_owner_team_with_a_note(client, settings):
    store_run(settings)
    ask(settings, "Lifecycle Marketing", claim="Approval mode")
    ask(settings, "", claim="Rate alerts")  # a brief that names no owner

    work = my_work(client, "demand_generation")
    (item,) = work["items"]

    assert item["waiting_on"] == [
        {
            "team": "demand_generation",
            "team_name": "Demand Generation",
            "what": "1 approval for Lifecycle Marketing (no team matches this owner)",
            "count": 1,
        },
        {
            "team": "demand_generation",
            "team_name": "Demand Generation",
            "what": "1 approval (no owner is named)",
            "count": 1,
        },
    ]
    unmatched, unnamed = work["for_you"]
    assert unmatched == {
        "kind": "approval",
        "count": 1,
        "words": "1 sentence to approve for Lifecycle Marketing (no team matches this owner)",
        "link": "/inbox#owner=Lifecycle%20Marketing",
    }
    assert [request["claim"] for request in opened_by(client, unmatched["link"])] == ["Approval mode"]
    assert unnamed == {
        "kind": "approval",
        "count": 1,
        "words": "1 sentence to approve (no owner is named): the inbox shows it among every owner's requests",
        "link": "/inbox",
    }
    assert "Rate alerts" in [request["claim"] for request in opened_by(client, unnamed["link"])]


def test_fr27_the_same_unmatched_owner_in_other_case_waits_once(client, settings):
    store_run(settings)
    ask(settings, "Lifecycle Marketing", claim="Approval mode")
    ask(settings, " lifecycle marketing", claim="Rate alerts")

    work = my_work(client)
    (item,) = work["items"]
    (entry,) = work["for_you"]

    assert [(wait["what"], wait["count"]) for wait in item["waiting_on"]] == [
        ("2 approvals for Lifecycle Marketing (no team matches this owner)", 2)
    ]
    assert (entry["count"], cards(opened_by(client, entry["link"]))) == (2, 2)


# ---------------------------------------------------------------- the selected team


def test_fr27_without_a_team_the_email_owner_team_is_used(client, settings):
    store_run(settings)

    work = my_work(client)

    assert work["team"] == {"id": "demand_generation", "name": "Demand Generation"}
    assert [item["run_id"] for item in work["items"]] == ["run-1"]


@pytest.mark.parametrize("team", ["", "   "])
def test_fr27_an_empty_or_blank_team_falls_back_to_the_email_owner_team(client, settings, team):
    store_run(settings)

    work = my_work(client, team)

    assert work["team"] == {"id": "demand_generation", "name": "Demand Generation"}
    assert [item["run_id"] for item in work["items"]] == ["run-1"]


def test_fr27_an_unknown_team_gets_404_in_plain_words(client):
    response = client.get("/api/my-work", params={"team": "marketing_ops"})

    assert response.status_code == 404
    assert response.json() == {"detail": 'There is no team "marketing_ops". Pick a team from the "View as" list.'}


# ---------------------------------------------------------------- the kit, end to end


def test_fr27_on_the_kit_an_ask_pmm_reaches_both_teams_my_work(client, settings, tmp_path):
    pack = run_week(KIT_DIR, settings=settings)
    run_id = pack.run.run_id
    screen = client.get(f"/api/runs/{run_id}").json()
    claim = next(check for check in screen["checks"]["checks"] if check["can_ask"])
    asked = client.post(
        f"/api/runs/{run_id}/ask",
        json={"check_id": claim["id"], "texts": draft_texts(pack.draft).model_dump()},
    )
    assert asked.status_code == 200, asked.text

    (item,) = my_work(client, "demand_generation")["items"]
    pmm = my_work(client, "product_marketing")
    (entry,) = pmm["for_you"]
    (approver,) = pmm["items"]

    assert (item["title"], item["status"], item["role"]) == (
        f"Weekly Insights · {pack.audience}",
        "waiting_on_others",
        "owner",
    )
    assert item["status_words"] == "Draft ready · 1 approval waiting on Product Marketing"
    assert (entry["count"], entry["link"]) == (1, f"/inbox#owner={BRIEF_OWNER.replace(' ', '%20')}")
    assert (approver["run_id"], approver["role"], approver["role_words"]) == (
        run_id,
        "approver",
        "You approve its claims and it reads your positioning brief, call transcripts and call export",
    )
    assert my_work(outside(settings, tmp_path), "outside")["items"] == []


def test_fr27_on_the_kit_asking_every_claim_of_two_sentences_is_two_sentences_to_approve(client, settings):
    pack = run_week(KIT_DIR, settings=settings)
    run_id = pack.run.run_id
    screen = client.get(f"/api/runs/{run_id}").json()
    texts = draft_texts(pack.draft).model_dump()
    for claim in [check for check in screen["checks"]["checks"] if check["can_ask"]]:
        asked = client.post(f"/api/runs/{run_id}/ask", json={"check_id": claim["id"], "texts": texts})
        assert asked.status_code == 200, asked.text

    (entry,) = my_work(client, "product_marketing")["for_you"]
    (item,) = my_work(client, "demand_generation")["items"]
    requests = approvals.requests_for_run(run_id, settings)

    assert len(requests) > len({request.sentence for request in requests}) == 2  # two claims on some sentence
    assert (entry["count"], entry["words"]) == (2, f"2 sentences to approve for {BRIEF_OWNER}")
    assert cards(opened_by(client, entry["link"])) == 2
    assert item["status_words"] == "Draft ready · 2 approvals waiting on Product Marketing"  # the same two
