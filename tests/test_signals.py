"""Signals routed to owner teams and remembered across runs, and the signals API the signals page reads (FR-29), task
W4.2.

On the kit, offline on the recorded model answers: one run, the same run stored again after another angle is
drafted, and a second run on the same files. The routing rules and the store are also checked on signals built by
hand, against the real teams configuration (`config/teams.toml`).
"""

from __future__ import annotations

import datetime as dt
import logging
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.contracts import (
    ActionRequest,
    AssetRole,
    Call,
    ClaimsRegister,
    Contradiction,
    Evidence,
    FormatRules,
    KeyMessage,
    Knowledge,
    ProductFact,
    RepIssue,
    RepIssueKind,
    ReviewPack,
    RunRecord,
    Signal,
    SignalKind,
    SourceInfo,
    VoiceOfCustomer,
)
from app.knowledge.facts import fact_signals
from app.marketing_os.runs import load_pack, save_pack
from app.marketing_os.signals import Remembered, remember_signals, remembered, routed
from app.marketing_os.teams import load_teams
from app.voc.signals import build_signals
from app.web.server import create_app
from app.web.sources import KIND_WORDS, NEXT_STEPS
from app.weekly_email import pipeline
from app.weekly_email.pipeline import choose_angle, run_week

from .checks_kit import FILES, transcript_id
from .conftest import KIT_AS_OF, KIT_DIR, REPO_ROOT, fast_settings
from .os_helpers import UNREADABLE_TEAMS, read_by, two_apps_settings

PMM, DEMAND = "product_marketing", "demand_generation"  # Product Marketing also runs enablement (D-42)
REMOVAL = "Please remove me from your list. I sold the hotel."  # the kit's reply that asks for an action
OUTDATED = ["call_005", "call_007", "call_018", "call_020", "call_022", "call_025", "call_029"]  # FR-10 (kit)


@pytest.fixture(scope="module")
def kit(tmp_path_factory: pytest.TempPathFactory) -> dict:
    """The kit's recorded run, what is remembered after it, after the same run is stored again with another angle,
    and after a second run on the same files; all in one state file."""
    folder = tmp_path_factory.mktemp("kit-signals")
    settings = fast_settings(data_dir=folder / "data", cache_dir=folder / "cache")
    first = run_week(KIT_DIR, settings=settings)
    after_first = remembered(settings)
    choose_angle(first, "A2", settings=settings)
    after_angle = remembered(settings)
    second = run_week(KIT_DIR, settings=settings)
    return {
        "settings": settings,
        "first": first,
        "second": second,
        "after_first": after_first,
        "after_angle": after_angle,
        "after_second": remembered(settings),
        "client": TestClient(create_app(settings)),
    }


def signals_of(kit: dict, team: str) -> dict:
    response = kit["client"].get("/api/signals", params={"team": team})
    assert response.status_code == 200
    return response.json()


def own(kit: dict, team: str, kind: str) -> list[dict]:
    return [item for item in signals_of(kit, team)["signals"] if item["kind"] == kind and not item["for_information"]]


def refs(item: dict) -> list[str]:
    return [evidence["ref"] for evidence in item["evidence"]]


def quoted(item: dict) -> str:
    return " ".join(evidence["quote"] for evidence in item["evidence"])


# ---------------------------------------------------------------- on the kit


def test_fr29_pmm_gets_the_contradicted_pms_claim_the_contested_message_approval_mode_and_the_overdue_brief(kit):
    contradicted = own(kit, PMM, "field_contradiction")
    pms = next(item for item in contradicted if "property management systems (PMS)" in item["title"])
    only = next(item for item in contradicted if "The only pricing tool" in item["title"])

    assert transcript_id(3) in refs(pms)  # transcript 3 (FR-32)
    assert transcript_id(2) in refs(only) and "local event demand data" in quoted(only)
    [fact] = [item for item in own(kit, PMM, "product_fact_not_in_brief") if "approval mode" in item["title"]]
    assert "not in brief v2.3" in fact["title"]
    overdue = next(item for item in own(kit, PMM, "source_overdue") if item["source_file"] == FILES[AssetRole.BRIEF])
    assert "quarterly" in overdue["title"]
    assert {item["owner_team_name"] for item in signals_of(kit, PMM)["signals"]} == {"Product Marketing"}


def test_fr29_pmm_as_enablement_gets_the_rep_guarantees_the_roadmap_statement_the_mix_up_and_the_outdated_answers(kit):
    issues = own(kit, PMM, "rep_issue")
    by_ref = {ref: item["title"] for item in issues for ref in refs(item)}

    for ref in ("call_012", "call_028", transcript_id(2)):
        assert by_ref[ref] == "A rep promised a guaranteed result"
    assert by_ref[transcript_id(1)] == "A rep talked about the roadmap"
    assert by_ref["call_052"].startswith("A rep's answer contradicts a product fact")  # approval mode vs guardrails
    [outdated] = own(kit, PMM, "outdated_answers")
    assert refs(outdated) == OUTDATED and "approval mode" in outdated["title"]


def test_fr29_demand_generation_gets_the_unprocessed_removal_request(kit):
    [request] = own(kit, DEMAND, "action_request")

    assert quoted(request) == REMOVAL and request["severity"] == "high" and request["note"] == ""
    assert request["evidence"][0]["source_file"] == FILES[AssetRole.PREVIOUS_EMAIL]


def test_fr29_demand_generation_gets_the_rules_that_name_no_owner(kit):  # D-41
    [unowned] = own(kit, DEMAND, "source_without_owner")

    assert (unowned["source_file"], unowned["note"]) == (FILES[AssetRole.RULES], "")
    assert [evidence["source_file"] for evidence in unowned["evidence"]] == [FILES[AssetRole.RULES]]
    assert unowned["title"].endswith("names no owner: nobody is asked to keep it current.")


def test_fr29_the_kit_overdue_call_files_and_previous_email_go_to_their_configured_owners(kit):
    overdue = {team: sorted(item["source_file"] for item in own(kit, team, "source_overdue")) for team in (PMM, DEMAND)}

    assert overdue == {  # the call files' owner, "Sales enablement", is Product Marketing's (D-42)
        PMM: sorted([FILES[AssetRole.BRIEF], FILES[AssetRole.CALL_TRANSCRIPTS], FILES[AssetRole.CALL_EXPORT]]),
        DEMAND: [FILES[AssetRole.PREVIOUS_EMAIL]],
    }


def test_fr29_counts_give_every_team_the_number_of_signals_it_owns(kit):
    counts = signals_of(kit, DEMAND)["counts"]

    assert counts == {
        DEMAND: 3,  # the removal request, the overdue previous email and the rules that name no owner (D-41)
        PMM: 15,  # four contradicted claims, two product facts not in the brief, the overdue brief, and, as it runs
        # enablement (D-42), three guarantees, the roadmap, the mix-up, the outdated answers, two overdue call files
    }


def test_fr29_a_second_run_on_the_same_assets_raises_counts_not_new_signals(kit):
    first = {item.signal.key: item for item in kit["after_first"]}
    second = {item.signal.key: item for item in kit["after_second"]}

    assert set(second) == set(first) and len(first) == len(kit["first"].signals) == 18  # D-41: the rules
    assert {item.signal.count for item in first.values()} == {1}
    assert {item.signal.count for item in second.values()} == {2}
    assert {item.run_id for item in second.values()} == {kit["second"].run.run_id}
    assert {item["count"] for item in signals_of(kit, PMM)["signals"]} == {2}


def test_fr29_the_same_run_stored_again_after_another_angle_counts_once(kit):
    assert {item.signal.count for item in kit["after_angle"]} == {1}
    assert [item.signal.key for item in kit["after_angle"]] == [item.signal.key for item in kit["after_first"]]


def test_fr29_a_team_sees_its_own_signals_first_then_for_information_those_about_sources_its_apps_read(kit):
    demand = signals_of(kit, DEMAND)["signals"]
    flags = [item["for_information"] for item in demand]

    assert flags == sorted(flags) and flags.count(False) == 3  # its own three, then the rest of the email's sources
    overdue = {item["source_file"]: item for item in demand if item["kind"] == "source_overdue"}
    shown = overdue[FILES[AssetRole.BRIEF]]
    assert shown["for_information"] and shown["owner_team"] == PMM
    assert not any(item["for_information"] for item in signals_of(kit, PMM)["signals"])  # PMM sees no app that reads


def test_fr29_without_a_team_the_email_owner_team_is_selected(kit):
    assert kit["client"].get("/api/signals").json() == signals_of(kit, DEMAND)


def test_fr29_an_unknown_team_is_refused_in_plain_words(kit):
    response = kit["client"].get("/api/signals", params={"team": "nobody"})

    assert response.status_code == 404
    assert response.json() == {"detail": 'There is no team "nobody". Pick a team from the "View as" list.'}


def test_fr29_each_piece_of_evidence_names_the_file_it_comes_from(kit):
    files = {
        evidence["ref"]: evidence["source_file"]
        for team in (PMM, DEMAND)
        for item in signals_of(kit, team)["signals"]
        for evidence in item["evidence"]
    }

    assert files["call_012"] == FILES[AssetRole.CALL_EXPORT]  # an exported call, by its role
    assert files[transcript_id(2)] == FILES[AssetRole.CALL_TRANSCRIPTS]  # a transcript, by its file's key
    assert files["brief"] == files["PP2"] == FILES[AssetRole.BRIEF]  # an overdue source's role; a proof point
    assert files["previous_email"] == FILES[AssetRole.PREVIOUS_EMAIL]
    for role in (AssetRole.CALL_EXPORT, AssetRole.CALL_TRANSCRIPTS):  # an overdue call file, by its own name
        assert files[FILES[role]] == FILES[role]
    assert FILES[AssetRole.BLOG_POST] in files.values()  # the section a product fact is quoted from
    assert "" not in files.values()


def test_fr29_a_signal_shows_its_kind_in_plain_words_and_when_it_was_seen(kit):
    [request] = own(kit, DEMAND, "action_request")

    assert request["kind_words"] == "A reply asks for an action"
    assert (request["first_seen"], request["last_seen"]) == (KIT_AS_OF.isoformat(), KIT_AS_OF.isoformat())
    assert request["run_id"] == kit["second"].run.run_id


def test_fr29_every_signal_has_the_fields_agreed_with_the_page(kit):
    agreed = {
        "key", "kind", "kind_words", "title", "severity", "owner_team", "owner_team_name", "for_information", "note",
        "evidence", "source_file", "count", "first_seen", "last_seen", "run_id",
        "detail", "next_step_short", "next_step",  # the page's, W4.0 (D-41)
        "app", "app_name",  # the app whose run raised it (D-48)
    }  # fmt: skip
    page = signals_of(kit, DEMAND)

    assert set(page) == {"signals", "counts"} and page["signals"]
    assert all(set(item) == agreed for item in page["signals"])
    assert all(
        set(evidence) == {"ref", "quote", "source_file", "label"}  # the label is the page's, W4.0
        for item in page["signals"]
        for evidence in item["evidence"]
    )


# ---------------------------------------------------------------- routing, by hand


def signal(kind: SignalKind, owner: str = "", n: int = 1, source_file: str = "source.docx") -> Signal:
    return Signal.create(
        kind, f"{kind} {n}", "high", [Evidence(ref=f"r{n}", quote="q")], source_file=source_file, source_owner=owner
    )


def test_fr29_every_signal_kind_has_plain_words_a_next_step_and_a_routing_row():
    config = load_teams(fast_settings())

    assert set(KIND_WORDS) == set(SignalKind) and all(KIND_WORDS.values())  # every kind has plain words (API)
    assert set(NEXT_STEPS) == set(SignalKind) and all(all(step) for step in NEXT_STEPS.values())  # and what to do
    assert {kind.value for kind in SignalKind} <= set(config.routing)  # config/teams.toml routes every kind


def routed_one(item: Signal) -> Remembered:
    [one] = routed([Remembered(item, "weekly_email", "run", KIT_AS_OF)], load_teams(fast_settings()))
    return one


@pytest.mark.parametrize(
    ("kind", "owner", "team"),
    [
        (SignalKind.SOURCE_OVERDUE, "PMM Independents", PMM),  # the source's owner
        (SignalKind.SOURCE_OVERDUE, "Sales enablement", PMM),  # Product Marketing runs enablement (D-42)
        (SignalKind.PRODUCT_FACT_NOT_IN_BRIEF, "Product Marketing (Guesthouses)", PMM),  # the brief's owner (B13)
        (SignalKind.FIELD_CONTRADICTION, "PMM Independents", PMM),
        (SignalKind.REP_ISSUE, "Sales enablement", PMM),  # always Product Marketing, as it runs enablement
        (SignalKind.REP_ISSUE, "", PMM),
        (SignalKind.OUTDATED_ANSWERS, "", PMM),
        (SignalKind.ACTION_REQUEST, "Demand Generation", DEMAND),  # the email's owner
        (SignalKind.ACTION_REQUEST, "PMM Independents", DEMAND),  # whoever owns the email file, the app's owner
        (SignalKind.SOURCE_WITHOUT_OWNER, "", DEMAND),  # the email's owner (D-41)
    ],
)
def test_fr29_routing_follows_the_routing_table_of_the_teams_configuration(kind, owner, team):
    routed_signal = routed_one(signal(kind, owner))

    assert (routed_signal.signal.owner_team, routed_signal.note) == (team, "")


def test_fr29_an_owner_that_matches_no_team_goes_to_the_email_owner_team_with_a_note():  # red-team B14
    routed_signal = routed_one(signal(SignalKind.SOURCE_OVERDUE, "Lifecycle Marketing"))

    assert routed_signal.signal.owner_team == DEMAND
    assert routed_signal.note == (
        'The owner its source names, "Lifecycle Marketing", matches no team, so it goes to Demand Generation, the team '
        "that owns Weekly Insights."
    )


def test_fr29_a_source_that_names_no_owner_goes_to_the_email_owner_team_with_a_note():
    routed_signal = routed_one(signal(SignalKind.FIELD_CONTRADICTION))

    assert routed_signal.signal.owner_team == DEMAND
    assert routed_signal.note.startswith("Its source names no owner, so it goes to Demand Generation")


@pytest.mark.parametrize("kind", list(SignalKind))
def test_fr29_every_signal_has_one_owner_team_even_from_an_app_no_team_owns(kind):
    unmatched = Remembered(signal(kind, "Lifecycle Marketing"), "handbook", "run", KIT_AS_OF)

    [routed_signal] = routed([unmatched], load_teams(fast_settings()))

    assert routed_signal.signal.owner_team in {DEMAND, PMM}  # the first team of config/teams.toml, or the rule's


def test_fr29_a_signal_from_an_app_no_team_owns_goes_to_the_first_team_with_a_note():
    config = load_teams(fast_settings())
    raised = [
        Remembered(signal(SignalKind.ACTION_REQUEST), "handbook", "run", KIT_AS_OF),  # to the app's owner: none
        Remembered(signal(SignalKind.SOURCE_OVERDUE, "Lifecycle Marketing", n=2), "handbook", "run", KIT_AS_OF),
    ]

    unowned, unmatched = routed(raised, config)

    first = config.teams[0]
    assert unowned.signal.owner_team == unmatched.signal.owner_team == first.id == DEMAND
    assert unowned.note == (
        "No team owns handbook, the app that raised it, so it goes to Demand Generation, the first team of the teams "
        "configuration."
    )
    assert unmatched.note == (
        'The owner its source names, "Lifecycle Marketing", matches no team, and no team owns handbook, so it goes to '
        "Demand Generation, the first team of the teams configuration."
    )


def test_fr29_routing_is_read_when_signals_are_shown_so_a_change_of_configuration_reroutes_them(tmp_path):
    settings = fast_settings(data_dir=tmp_path / "data")
    remember_signals(pack(signal(SignalKind.REP_ISSUE)), "weekly_email", settings)
    teams = (REPO_ROOT / "config" / "teams.toml").read_text(encoding="utf-8")
    changed = tmp_path / "teams.toml"
    changed.write_text(teams.replace('rep_issue = "product_marketing"', 'rep_issue = "demand_generation"'), "utf-8")

    before = TestClient(create_app(settings)).get("/api/signals", params={"team": PMM}).json()
    after = TestClient(create_app(fast_settings(data_dir=tmp_path / "data", teams_config=changed)))
    moved = after.get("/api/signals", params={"team": DEMAND}).json()

    assert before["counts"] == {DEMAND: 0, PMM: 1} and moved["counts"] == {DEMAND: 1, PMM: 0}
    assert moved["signals"][0]["owner_team_name"] == "Demand Generation"


# ---------------------------------------------------------------- the store, by hand


def pack(
    *signals: Signal,
    run_id: str = "run-1",
    as_of: dt.date = KIT_AS_OF,
    hour: int = 9,
    sources: list[SourceInfo] | None = None,
) -> ReviewPack:
    started = dt.datetime(as_of.year, as_of.month, as_of.day, hour, tzinfo=dt.UTC)
    sources = [SourceInfo(role=AssetRole.BRIEF, file_name="source.docx")] if sources is None else sources
    return ReviewPack(
        run=RunRecord(run_id=run_id, started_at=started, as_of=as_of), signals=list(signals), sources=sources
    )


def test_fr29_a_later_run_raises_the_count_and_moves_the_last_seen_date(tmp_path):
    settings = fast_settings(data_dir=tmp_path / "data")
    seen = signal(SignalKind.SOURCE_OVERDUE, "PMM")
    remember_signals(pack(seen, run_id="week-1"), "weekly_email", settings)
    remember_signals(pack(seen, run_id="week-2", as_of=KIT_AS_OF + dt.timedelta(days=7)), "weekly_email", settings)

    [item] = remembered(settings)

    assert (item.signal.count, item.first_seen, item.signal.last_seen) == (2, KIT_AS_OF, KIT_AS_OF + dt.timedelta(7))
    assert item.run_id == "week-2" and item.files == {"r1": ""}  # a ref code cannot place has no file


def heard(**found: object) -> list[Signal]:
    """The signals the voice-of-customer step raises for what it found, on a brief with one key message."""
    knowledge = Knowledge(
        claims=ClaimsRegister(key_messages=[KeyMessage(id="KM1", text="Local demand is built in.")]),
        rules=FormatRules(),
        sources=[SourceInfo(role=AssetRole.BRIEF, file_name="brief.docx", owner="PMM")],
    )
    calls = [Call(id=call_id, source_file="calls.xlsx") for call_id in ("c1", "c2")]
    return build_signals(VoiceOfCustomer(**found), calls, None, knowledge)


def test_fr29_two_runs_that_quote_the_same_contradiction_differently_give_one_signal_counted_twice(tmp_path):
    settings = fast_settings(data_dir=tmp_path / "data")
    said = "They show local events too."
    for run_id, quote, days in (("week-1", said, 0), ("week-2", f"{said} Is that something you have?", 7)):
        found = [Contradiction(ref="c1", target_id="KM1", quote=quote, explanation="Another tool shows events.")]
        as_of = KIT_AS_OF + dt.timedelta(days=days)
        remember_signals(pack(*heard(contradictions=found), run_id=run_id, as_of=as_of), "weekly_email", settings)

    [item] = remembered(settings)

    assert (item.signal.kind, item.signal.count, item.run_id) == (SignalKind.FIELD_CONTRADICTION, 2, "week-2")
    assert item.signal.evidence[-1].quote == f"{said} Is that something you have?"  # the latest run's quote


def test_fr29_a_product_fact_not_in_the_brief_keeps_its_key_whatever_sentence_the_model_quoted():
    brief = SourceInfo(role=AssetRole.BRIEF, file_name="brief.docx", version="v2", owner="PMM")
    fact = ProductFact(
        id="PF1", feature="Approval mode", description="", source_id="s4", quote="Approval mode holds each change.",
        in_brief=False,
    )  # fmt: skip
    quoted_otherwise = fact.model_copy(
        update={"quote": "With approval mode, you review first.", "feature": "approval mode"}
    )

    [one], [two] = fact_signals([fact], brief), fact_signals([quoted_otherwise], brief)
    [other] = fact_signals([fact.model_copy(update={"feature": "Guardrails"})], brief)

    assert one.key == two.key and one.key.startswith("product_fact_not_in_brief:")
    assert other.key != one.key  # another feature is another signal
    assert fact_signals([fact], brief.model_copy(update={"file_name": "brief v3.docx"}))[0].key != one.key


def test_fr29_findings_about_the_same_thing_in_one_run_are_one_signal_with_every_quote():
    promised = [
        RepIssue(call_id="c1", kind=RepIssueKind.GUARANTEE, quote=quote, explanation="A guarantee.")
        for quote in ("We guarantee it.", "It is guaranteed.", "We guarantee it.")
    ]
    elsewhere = RepIssue(call_id="c2", kind=RepIssueKind.GUARANTEE, quote="We guarantee it.", explanation="Again.")
    asked = [
        ActionRequest(ref="r1", quote="Remove me.", action="remove the contact from the list"),
        ActionRequest(ref="r1", quote="And stop the calls.", action="stop the calls"),
    ]

    signals = heard(rep_issues=[*promised, elsewhere], action_requests=asked)

    assert len({signal.key for signal in signals}) == len(signals) == 3  # never two of a run with one key
    one_call, other_call, reply = signals
    assert [item.quote for item in one_call.evidence] == ["We guarantee it.", "It is guaranteed."]  # each quote once
    assert [item.ref for item in other_call.evidence] == ["c2"]  # another call is another signal
    assert (
        reply.title
        == "A reply to the previous email asks for an action: remove the contact from the list; stop the calls"
    )
    assert [item.quote for item in reply.evidence] == ["Remove me.", "And stop the calls."]


def test_fr29_the_same_run_stored_again_replaces_its_signals_and_counts_once(tmp_path):
    settings = fast_settings(data_dir=tmp_path / "data")
    kept, dropped = signal(SignalKind.REP_ISSUE, n=1), signal(SignalKind.REP_ISSUE, n=2)
    remember_signals(pack(kept, dropped), "weekly_email", settings)
    remember_signals(pack(kept), "weekly_email", settings)

    assert [(item.signal.key, item.signal.count) for item in remembered(settings)] == [(kept.key, 1)]


def test_fr29_the_latest_run_comes_first_then_severity(tmp_path):
    settings = fast_settings(data_dir=tmp_path / "data")
    old = signal(SignalKind.ACTION_REQUEST, n=1)
    low = signal(SignalKind.REP_ISSUE, n=2).model_copy(update={"severity": "low"})
    high = signal(SignalKind.REP_ISSUE, n=3)
    remember_signals(pack(old, run_id="earlier", hour=8), "weekly_email", settings)
    remember_signals(pack(low, high, run_id="later", hour=10), "weekly_email", settings)

    assert [item.signal.key for item in remembered(settings)] == [high.key, low.key, old.key]


def test_fr29_storing_signals_never_reads_the_teams_configuration(tmp_path):
    settings = fast_settings(data_dir=tmp_path / "data", teams_config=Path(tmp_path / "missing.toml"))

    remember_signals(pack(signal(SignalKind.REP_ISSUE)), "weekly_email", settings)

    assert len(remembered(settings)) == 1


def test_fr29_a_run_whose_signals_cannot_be_stored_is_still_stored_returned_and_logged(tmp_path, monkeypatch, caplog):
    def locked(*args: object) -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(pipeline, "remember_signals", locked)
    settings = fast_settings(data_dir=tmp_path / "data", cache_dir=tmp_path / "cache")
    (tmp_path / "week").mkdir()

    with caplog.at_level(logging.ERROR, logger=pipeline.__name__):
        stored = run_week(tmp_path / "week", settings=settings)  # no files: the run stops before any request

    assert load_pack(stored.run.run_id, settings) == stored
    assert f"Run {stored.run.run_id} is stored, but its signals could not be remembered." in caplog.text


# ---------------------------------------------------------------- for information, with two apps


def test_fr29_for_information_follows_the_apps_that_read_the_source_not_the_app_that_raised_it(tmp_path):
    settings = two_apps_settings(tmp_path)
    overdue = signal(SignalKind.SOURCE_OVERDUE, "PMM", n=1, source_file="brief.docx")
    across = signal(SignalKind.OUTDATED_ANSWERS, n=2, source_file="")  # answers from two call files: no one source
    email = pack(overdue, across, run_id="email", hour=9, sources=[read_by("brief.docx", "weekly_email")])
    newsletter = pack(run_id="newsletter", hour=10, sources=[read_by("brief.docx", "newsletter")])
    for run, app in ((email, "weekly_email"), (newsletter, "newsletter")):
        save_pack(run, settings)
        remember_signals(run, app, settings)
    client = TestClient(create_app(settings))

    def seen(team: str) -> dict[str, bool]:
        listed = client.get("/api/signals", params={"team": team}).json()["signals"]
        return {item["key"]: item["for_information"] for item in listed}

    assert seen("newsletter_team") == {overdue.key: True}  # the newsletter reads the brief, though it raised nothing
    assert seen("demand_generation") == {overdue.key: True, across.key: True}  # its app's latest run read the brief
    assert seen(PMM) == {overdue.key: False, across.key: False}  # its own


def test_fr29_a_signal_names_the_app_whose_run_raised_it(tmp_path, kit):
    settings = two_apps_settings(tmp_path)
    overdue = signal(SignalKind.SOURCE_OVERDUE, "PMM", n=3, source_file="guide.docx")
    newsletter = pack(overdue, run_id="newsletter", hour=10, sources=[read_by("guide.docx", "newsletter")])
    save_pack(newsletter, settings)
    remember_signals(newsletter, "newsletter", settings)

    listed = TestClient(create_app(settings)).get("/api/signals", params={"team": PMM}).json()["signals"]

    assert [(item["app"], item["app_name"]) for item in listed] == [("newsletter", "Newsletter")]
    kit_signals = signals_of(kit, DEMAND)["signals"]
    assert {(item["app"], item["app_name"]) for item in kit_signals} == {("weekly_email", "Weekly Insights")}


def test_fr29_a_teams_configuration_that_cannot_be_read_is_a_500_in_plain_words(tmp_path, caplog):
    missing = tmp_path / "missing.toml"
    client = TestClient(create_app(fast_settings(data_dir=tmp_path / "data", teams_config=missing)))

    with caplog.at_level(logging.ERROR):
        response = client.get("/api/signals")

    assert (response.status_code, response.json()) == (500, {"detail": UNREADABLE_TEAMS})
    assert str(missing) in caplog.text  # where the file is goes to the log, not to the screen
