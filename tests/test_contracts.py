"""The contracts are the only interface between modules: each one documents itself and survives a trip through
JSON unchanged, so steps can hand them over as files or API payloads (NFR-06)."""

from __future__ import annotations

import inspect
from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel

from app import contracts as c


def sample_review_pack() -> c.ReviewPack:
    part = c.DraftPart(text="Start with the next two weeks.", source_ids=["blog_post#2"])
    return c.ReviewPack(
        run=c.RunRecord(
            run_id="run-1",
            started_at=datetime(2026, 1, 5, 9, 30),
            as_of=date(2026, 1, 5),
            asset_files={"brief.docx": "ab12"},
            model_calls=[c.ModelCall(step="knowledge", provider="fake", model="m", attempts=1)],
            owner_edits=[c.OwnerEdit(part="body", index=0, before="a", after="b")],
        ),
        assets=[c.AssetSummary(file_name="brief.docx", role=c.AssetRole.BRIEF, role_confident=True, role_reason="x")],
        sources=[c.SourceInfo(role=c.AssetRole.BRIEF, file_name="brief.docx", status=c.Freshness.OVERDUE)],
        ignored=[c.IgnoredItem(kind=c.IgnoredKind.DUPLICATE, ref="row-2", reason="Same text as row 1.")],
        voc=c.VoiceOfCustomer(
            themes=[c.Theme(id="t1", label="See changes first", call_ids=["row-1"], by_language={"en": 1})],
            rep_issues=[c.RepIssue(call_id="row-1", kind=c.RepIssueKind.ROADMAP, quote="q", explanation="e")],
        ),
        angles=[c.Angle(id="a1", title="t", rationale="r", blog_section_id="blog_post#2", evidence_calls=1)],
        draft=c.Draft(angle_id="a1", subject=part, preview=part, greeting="Hi,", body=[part], cta=part, sign_off="Bye"),
        checks=c.CheckResult(
            checks=[c.Check(id="k1", requirement="FR-15", status=c.CheckStatus.AMBER, part="cta", reason="r")]
        ),
        claim_flags=[c.ClaimFlag(part="body", index=0, sentence="s", kind="promise", reason="r")],
        signals=[c.Signal(key="s1", kind=c.SignalKind.REP_ISSUE, title="t", severity="high")],
    )


def contract_classes() -> list[type]:
    return [
        member
        for _, member in inspect.getmembers(c, inspect.isclass)
        if member.__module__ == c.__name__ and issubclass(member, (BaseModel, Enum))
    ]


def test_nfr06_contracts_round_trip_through_json():
    pack = sample_review_pack()
    knowledge = c.Knowledge(
        claims=c.ClaimsRegister(proof_points=[c.ProofPoint(id="PP1", wording="w", limiting_elements=["w"])]),
        rules=c.FormatRules(subject_max_chars=40, checklist=[c.ChecklistItem(text="t", checked_by_app=False)]),
        product_facts=[c.ProductFact(id="f1", feature="f", description="d", source_id="s", quote="q", in_brief=False)],
    )
    request = c.ApprovalRequest(
        id="r1", check_id="k1", claim="c", sentence="s", owner_team="t", requested_by="u", created_at=datetime.now()
    )

    for model in (pack, knowledge, request):
        assert type(model).model_validate_json(model.model_dump_json()) == model


def test_nfr06_every_contract_has_its_own_docstring():
    undocumented = [cls.__name__ for cls in contract_classes() if not cls.__dict__.get("__doc__")]

    assert undocumented == []


def test_nfr06_contracts_reject_unknown_fields():
    try:
        c.IgnoredItem(kind=c.IgnoredKind.DUPLICATE, ref="r", reason="x", reson="typo")
    except ValueError:
        return
    raise AssertionError("an unknown field was accepted")


def test_fr29_the_same_evidence_gives_the_same_signal_key():
    first = [c.Evidence(ref="call_1", quote="We guarantee it."), c.Evidence(ref="call_2", quote="Coming soon.")]
    again = list(reversed(first))  # a later run may find the same evidence in another order

    one = c.Signal.create(c.SignalKind.REP_ISSUE, "A rep promised results", "high", first)
    two = c.Signal.create(c.SignalKind.REP_ISSUE, "Another title", "medium", again, last_seen=date(2026, 1, 5))
    other = c.Signal.create(c.SignalKind.REP_ISSUE, "A rep promised results", "high", first[:1])

    assert one.key == two.key and one.key.startswith("rep_issue:") and len(one.key) == len("rep_issue:") + 12
    assert other.key != one.key


def test_fr29_a_signal_about_the_same_thing_keeps_its_key_whatever_the_model_quoted():
    kind = c.SignalKind.FIELD_CONTRADICTION
    claim = c.Evidence(ref="KM3", quote="Local demand built in.")
    quoted = [claim, c.Evidence(ref="t2", quote="They show events too.")]
    longer = [claim, c.Evidence(ref="t2", quote="They show events too. Is that something you have?")]

    one = c.Signal.create(kind, "Customers contradict key message 3", "high", quoted, about="KM3")
    two = c.Signal.create(kind, "Customers contradict key message 3", "high", longer, about="KM3")
    other = c.Signal.create(kind, "Customers contradict proof point 2", "high", quoted, about="PP2")

    assert one.key == two.key and one.key.startswith("field_contradiction:")
    assert other.key != one.key
    assert c.Signal.create(kind, "", "high", quoted).key != c.Signal.create(kind, "", "high", longer).key
