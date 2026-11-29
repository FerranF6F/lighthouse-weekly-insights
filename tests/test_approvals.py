"""Approval requests (FR-24) and the approvals that stop an amber claim from blocking (FR-20), task W3.2.

The requests are built from the checker's own amber check on the kit's reference draft: the sentence about a product
fact the brief does not mention.
"""

from __future__ import annotations

import pytest

from app.contracts import CheckStatus
from app.marketing_os import approvals

from .checks_kit import APPROVAL_MODE_INDEX, BLOG_CHECK_4, BRIEF_OWNER, blog, checks_of, example_draft, run_checks
from .conftest import fast_settings


def approve_all(settings, run_id: str = "run-1") -> None:
    """The owner approves every pending request of the run, as the inbox will (W4.3)."""
    for request in approvals.requests_for_run(run_id, settings):
        if request.status == "pending":
            approvals.decide(request.id, "approved", settings)


def amber_claim(draft=None):
    draft = draft or example_draft()
    (check,) = checks_of(run_checks(draft), "FR-18", index=APPROVAL_MODE_INDEX)
    assert check.status is CheckStatus.AMBER
    return check


@pytest.fixture
def settings(tmp_path):
    return fast_settings(data_dir=tmp_path / "data")


def test_fr24_a_request_holds_the_claim_the_sentence_and_its_sources_for_the_approver(settings):
    sentence = example_draft().body[APPROVAL_MODE_INDEX]
    check = amber_claim()

    request = approvals.request_approval(
        "run-1", check, sentence.text, sentence.source_ids, requested_by="weekly_email", settings=settings
    )

    assert (request.claim, request.sentence, request.source_ids) == (
        "Approval mode",
        sentence.text,
        [blog(BLOG_CHECK_4)],
    )
    assert (request.check_id, request.owner_team, request.requested_by) == (check.id, BRIEF_OWNER, "weekly_email")
    assert request.status == "pending" and request.created_at.tzinfo is not None


def test_fr24_requests_are_kept_in_the_state_file_by_run(settings):
    check = amber_claim()
    approvals.request_approval("run-1", check, "The sentence.", ["s1"], requested_by="weekly_email", settings=settings)

    (stored,) = approvals.requests_for_run("run-1", settings)

    assert (stored.check_id, stored.sentence, stored.source_ids) == (check.id, "The sentence.", ["s1"])
    assert approvals.requests_for_run("run-2", settings) == []


def test_fr24_asking_again_for_the_same_claim_keeps_one_request(settings):
    check = amber_claim()
    first = approvals.request_approval(
        "run-1", check, "The sentence.", [], requested_by="weekly_email", settings=settings
    )
    again = approvals.request_approval(
        "run-1", check, "The sentence.", [], requested_by="weekly_email", settings=settings
    )

    assert again == first and len(approvals.requests_for_run("run-1", settings)) == 1


def test_fr24_only_an_amber_claim_can_be_sent_to_its_owner(settings):
    green = next(check for check in run_checks(example_draft()).checks if check.status is CheckStatus.GREEN)

    with pytest.raises(ValueError, match="amber"):
        approvals.request_approval("run-1", green, "Text.", [], requested_by="weekly_email", settings=settings)
    assert approvals.requests_for_run("run-1", settings) == []


def test_fr20_only_a_request_its_owner_approved_stops_blocking(settings):
    draft = example_draft()
    result = run_checks(draft)
    check = amber_claim(draft)
    approvals.request_approval("run-1", check, "The sentence.", [], requested_by="weekly_email", settings=settings)

    assert approvals.approved_check_ids("run-1", settings) == frozenset()
    assert result.blocking(approvals.approved_check_ids("run-1", settings)) == [check]

    approve_all(settings)

    assert approvals.approved_check_ids("run-1", settings) == frozenset({check.id})
    assert result.blocking(approvals.approved_check_ids("run-1", settings)) == []
    assert approvals.approved_check_ids("run-2", settings) == frozenset()  # an approval belongs to its run


def test_fr20_the_approved_ids_of_requests_already_read_follow_the_same_rule(settings):
    check = amber_claim()
    approvals.request_approval("run-1", check, "The sentence.", [], requested_by="weekly_email", settings=settings)
    approve_all(settings)
    requests = approvals.requests_for_run("run-1", settings)

    assert approvals.approved_ids(requests) == approvals.approved_check_ids("run-1", settings) == {check.id}
    assert approvals.approved_ids([request.model_copy(update={"status": "rejected"}) for request in requests]) == set()


def test_fr20_the_owners_decision_approves_or_keeps_a_claim_blocking(settings):
    draft = example_draft()
    result, check = run_checks(draft), amber_claim(draft)
    request = approvals.request_approval("run-1", check, "x", [], requested_by="weekly_email", settings=settings)

    rejected = approvals.decide(request.id, "rejected", settings)

    assert (rejected.status, rejected.decided_at is not None) == ("rejected", True)
    assert result.blocking(approvals.approved_check_ids("run-1", settings)) == [check]
    with pytest.raises(ValueError, match="already"):
        approvals.decide(request.id, "approved", settings)  # a decision stands: a new sentence is a new claim
    with pytest.raises(KeyError):
        approvals.decide("no-such-request", "approved", settings)


def test_fr20_an_approval_decided_by_the_owner_lets_the_claim_through(settings):
    draft = example_draft()
    check = amber_claim(draft)
    request = approvals.request_approval("run-1", check, "x", [], requested_by="weekly_email", settings=settings)

    approved = approvals.decide(request.id, "approved", settings)

    assert approved.status == "approved" and approvals.requests_for_run("run-1", settings) == [approved]
    assert run_checks(draft).blocking(approvals.approved_check_ids("run-1", settings)) == []


def test_fr20_an_approval_stops_covering_its_sentence_once_it_is_edited(settings):
    draft = example_draft()
    approvals.request_approval("run-1", amber_claim(draft), "x", [], requested_by="weekly_email", settings=settings)
    approve_all(settings)
    sentence = draft.body[APPROVAL_MODE_INDEX]
    draft.body[APPROVAL_MODE_INDEX] = sentence.model_copy(
        update={"text": sentence.text.replace("one click", "a click")}
    )

    blocking = run_checks(draft).blocking(approvals.approved_check_ids("run-1", settings))

    assert [(check.requirement, check.index) for check in blocking] == [("FR-18", APPROVAL_MODE_INDEX)]
