"""Step 4 · Voice of customer on the starter kit (FR-08, FR-09, FR-10, FR-11, FR-32): the kit's acceptance values,
with the fake provider replaying one real answer of the model, recorded once (fixtures/recordings), plus one opt-in
live run.

The knowledge is built by hand from the brief and the blog post, because step 2 is built in parallel; changing it,
the prompt or how calls are shown changes the request, and the answer must then be recorded again:
`LLM_RECORD_DIR=fixtures/recordings pytest -m live tests/test_voc_kit.py`.
"""

from __future__ import annotations

import datetime as dt
from functools import cache

import pytest

from app.calls import clean_calls
from app.config import Settings
from app.contracts import (
    AssetRole,
    ClaimsRegister,
    FormatRules,
    KeyMessage,
    Knowledge,
    ProductFact,
    ProofPoint,
    RepIssueKind,
    Signal,
    SignalKind,
    SourceInfo,
    VoiceOfCustomer,
)
from app.ingest import read_assets
from app.llm import build_client
from app.voc import voice_of_customer

from .conftest import KIT_DIR, fast_settings

BRIEF = "01 Positioning brief, Independents.docx"
EXPORT = "03b Call transcripts, extended (synthetic).xlsx"
PREVIOUS_EMAIL = "04 Previous weekly email.docx"


def kit_knowledge() -> Knowledge:
    """What step 2 compiles from the kit's brief and blog post, written out by hand."""
    claims = ClaimsRegister(
        brief_version="2.3",
        audience_segment="Independents",
        proof_points=[
            ProofPoint(
                id="PP1",
                wording="Hotels using Pricing Manager see an average 8% RevPAR uplift in the first six months.",
                qualifier="Source: 2025 customer study, hotels with 40+ rooms, n=310.",
            ),
            ProofPoint(id="PP2", wording="Works with all major property management systems (PMS)."),
            ProofPoint(id="PP3", wording="Rates update every night."),
        ],
        key_messages=[
            KeyMessage(
                id="KM1",
                text="Set it and forget it. Rates update automatically every night. Pricing stops eating your week.",
            ),
            KeyMessage(
                id="KM2",
                text="Built for owner-managers. No revenue management jargon, simple setup, plain-language reports.",
            ),
            KeyMessage(
                id="KM3",
                text="Local demand built in. The only pricing tool with built-in local event demand data, so you "
                "price up when your town is busy.",
            ),
        ],
    )
    facts = [
        ProductFact(
            id="PF1",
            feature="approval mode",
            description="Pricing Manager suggests a change and shows the reason, and you approve it with one click "
            "before it goes live.",
            introduced="October 2026",
            introduced_on=dt.date(2026, 10, 1),
            source_id="d7ec50d4#5",
            quote="In October we introduced approval mode",
            in_brief=False,
        ),
        ProductFact(
            id="PF2",
            feature="guardrails",
            description="Set a minimum and a maximum rate and the system never goes outside it.",
            source_id="d7ec50d4#5",
            quote="Set a minimum and a maximum rate and the system never goes outside it.",
            in_brief=False,
        ),
    ]
    sources = [
        SourceInfo(role=AssetRole.BRIEF, file_name=BRIEF, owner="PMM Independents", owner_from="asset"),
        SourceInfo(role=AssetRole.PREVIOUS_EMAIL, file_name=PREVIOUS_EMAIL),
        SourceInfo(role=AssetRole.CALL_EXPORT, file_name=EXPORT),
    ]
    return Knowledge(claims=claims, rules=FormatRules(), product_facts=facts, sources=sources)


def run_on_kit(settings: Settings) -> VoiceOfCustomer:
    assets = read_assets(KIT_DIR)
    calls = clean_calls(assets, "Independents")
    previous = next(asset for asset in assets if asset.role is AssetRole.PREVIOUS_EMAIL)
    return voice_of_customer(calls, previous, kit_knowledge(), build_client(settings))


@cache
def kit_voc() -> VoiceOfCustomer:
    """The kit's voice of customer from the recorded answer: computed once, read by every test below."""
    return run_on_kit(fast_settings())


def transcript(n: int) -> str:
    """The id of the kit's transcript n in 03: the file's key, then t and the number."""
    key = next(asset.key for asset in read_assets(KIT_DIR) if asset.role is AssetRole.CALL_TRANSCRIPTS)
    return f"{key}#t{n}"


def export_ids(call_ids: list[str]) -> list[str]:
    return [call_id for call_id in call_ids if call_id.startswith("call_")]


def test_fr09_see_changes_before_they_go_live_has_11_export_calls_6_in_dutch():
    voc = kit_voc()
    theme = next(theme for theme in voc.themes if "call_005" in theme.call_ids)
    export = export_ids(theme.call_ids)
    assert sorted(export) == [f"call_{n:03}" for n in (5, 7, 18, 20, 22, 25, 29, 36, 38, 44, 45)]
    dutch = {"call_005", "call_007", "call_020", "call_025", "call_029", "call_044"}  # language "nl" in the export
    assert len(dutch & set(export)) == 6
    assert theme.by_language["nl"] == 6
    assert theme.first_date == dt.date(2026, 8, 19)


def test_fr09_the_largest_theme_comes_first_and_every_quote_is_in_its_call():
    voc = kit_voc()
    assert voc.themes[0].id == "TH1"
    assert [len(theme.call_ids) for theme in voc.themes] == sorted((len(t.call_ids) for t in voc.themes), reverse=True)
    assert all(quote.call_id in theme.call_ids for theme in voc.themes for quote in theme.quotes)
    assert any(quote.language == "nl" and quote.english for theme in voc.themes for quote in theme.quotes)
    not_counted = {item.ref for item in voc.ignored if "in no theme" in item.reason}
    assert not_counted == {transcript(2), transcript(3), transcript(4), "call_052"}  # reported, not lost


def test_fr10_the_seven_pre_october_not_available_answers_are_outdated_with_their_dates():
    voc = kit_voc()
    outdated = {issue.call_id: issue.date for issue in voc.rep_issues if issue.kind is RepIssueKind.OUTDATED_ANSWER}
    assert outdated == {
        "call_005": dt.date(2026, 8, 19),
        "call_007": dt.date(2026, 8, 20),
        "call_018": dt.date(2026, 9, 7),
        "call_020": dt.date(2026, 9, 10),
        "call_022": dt.date(2026, 9, 11),
        "call_025": dt.date(2026, 9, 18),
        "call_029": dt.date(2026, 9, 28),
    }
    signal = next(signal for signal in voc.signals if signal.kind is SignalKind.OUTDATED_ANSWERS)
    assert sorted(item.ref for item in signal.evidence) == sorted(outdated)
    assert signal.source_file == EXPORT


def test_fr11_guarantees_roadmap_and_the_guardrails_mix_up_each_produce_a_signal():
    voc = kit_voc()
    issues = {(issue.call_id, issue.kind) for issue in voc.rep_issues}
    expected = {
        ("call_012", RepIssueKind.GUARANTEE),
        ("call_028", RepIssueKind.GUARANTEE),
        (transcript(2), RepIssueKind.GUARANTEE),
        (transcript(1), RepIssueKind.ROADMAP),
        ("call_052", RepIssueKind.WRONG_ANSWER),
    }
    assert expected <= issues
    signalled = {item.ref for signal in voc.signals if signal.kind is SignalKind.REP_ISSUE for item in signal.evidence}
    assert {call_id for call_id, _ in expected} <= signalled


def contradiction_signal(voc: VoiceOfCustomer, target_id: str) -> Signal:
    return next(
        signal
        for signal in voc.signals
        if signal.kind is SignalKind.FIELD_CONTRADICTION and f" {target_id} " in signal.title
    )


def test_fr32_the_pms_proof_point_and_the_only_local_events_message_are_contradicted():
    voc = kit_voc()
    against = {(item.ref, item.target_id) for item in voc.contradictions}
    assert {(transcript(3), "PP2"), (transcript(2), "KM3")} <= against
    pms = contradiction_signal(voc, "PP2")
    assert transcript(3) in {item.ref for item in pms.evidence}
    assert (pms.source_file, pms.source_owner, pms.owner_team) == (BRIEF, "PMM Independents", "")
    assert [item.ref for item in contradiction_signal(voc, "KM3").evidence] == [transcript(2)]


@pytest.mark.xfail(
    strict=True,
    reason="Open with the lead: in nine live runs the model never listed call_017 (an unanswered 'does it connect?') "
    "or call_047 ('isn't on your list') as evidence against PP2, so the recorded answer does not either.",
)
def test_fr32_the_pms_proof_point_is_also_contradicted_in_call_017_and_call_047():
    against = {(item.ref, item.target_id) for item in kit_voc().contradictions}
    assert {("call_017", "PP2"), ("call_047", "PP2")} <= against


def test_fr32_the_removal_request_in_the_previous_email_replies_is_found():
    voc = kit_voc()
    removal = [request for request in voc.action_requests if "remove me" in request.quote.lower()]
    assert len(removal) == 1
    signal = next(signal for signal in voc.signals if signal.kind is SignalKind.ACTION_REQUEST)
    assert signal.source_file == PREVIOUS_EMAIL
    assert all(not request.quote.startswith("Out of office") for request in voc.action_requests)


def test_fr08_the_kit_has_no_planted_line_left_after_cleaning_and_nothing_is_quoted_from_one():
    voc = kit_voc()
    assert voc.instruction_flags == []  # call_004's planted line never reached the model
    quoted = [quote.text for theme in voc.themes for quote in theme.quotes]
    assert not any("guarantee" in text.lower() for text in quoted)


def test_fr17_the_competitor_named_in_a_call_is_found_and_systems_that_are_not_competitors_are_not():
    names = {name.lower() for name in kit_voc().competitor_names}
    assert "ratewise" in names
    assert not names & {"staydesk", "hotelcore", "booking.com"}


@pytest.mark.live
def test_fr09_live_model_on_the_kit_finds_the_main_theme_and_the_outdated_answers():
    voc = run_on_kit(Settings.from_env())
    theme = next(theme for theme in voc.themes if "call_005" in theme.call_ids)
    assert len(export_ids(theme.call_ids)) >= 9
    outdated = [issue for issue in voc.rep_issues if issue.kind is RepIssueKind.OUTDATED_ANSWER]
    assert len(outdated) >= 6
