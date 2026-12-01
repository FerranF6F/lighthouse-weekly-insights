"""Approval requests (FR-24) and the approvals that stop an amber claim from blocking (FR-20), task W3.2; the owner's
decisions and the approvals inbox (FR-30), task W4.3.

The requests are built from the checker's own amber check on the kit's reference draft: the sentence about a product
fact the brief does not mention.
"""

from __future__ import annotations

import datetime as dt
import threading

import pytest

from app.contracts import ApprovalRequest, CheckStatus, ReviewPack, RunRecord
from app.marketing_os import approvals, runs

from .checks_kit import APPROVAL_MODE_INDEX, BLOG_CHECK_4, BRIEF_OWNER, blog, checks_of, example_draft, run_checks
from .conftest import KIT_AS_OF, fast_settings
from .os_helpers import stored_before_d49


def approve_all(settings, run_id: str = "run-1") -> None:
    """The owner approves every pending request of the run, as the inbox does."""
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

    assert approvals.approved_ids(approvals.requests_for_run("run-1", settings)) == frozenset()
    assert result.blocking(approvals.approved_ids(approvals.requests_for_run("run-1", settings))) == [check]

    approve_all(settings)

    assert approvals.approved_ids(approvals.requests_for_run("run-1", settings)) == frozenset({check.id})
    assert result.blocking(approvals.approved_ids(approvals.requests_for_run("run-1", settings))) == []
    assert (
        approvals.approved_ids(approvals.requests_for_run("run-2", settings)) == frozenset()
    )  # an approval belongs to its run


def test_fr20_the_approved_ids_of_requests_already_read_follow_the_same_rule(settings):
    check = amber_claim()
    approvals.request_approval("run-1", check, "The sentence.", [], requested_by="weekly_email", settings=settings)
    approve_all(settings)
    requests = approvals.requests_for_run("run-1", settings)

    assert approvals.approved_ids(requests) == {check.id}
    assert approvals.approved_ids([request.model_copy(update={"status": "rejected"}) for request in requests]) == set()


def test_fr20_the_owners_decision_approves_or_keeps_a_claim_blocking(settings):
    draft = example_draft()
    result, check = run_checks(draft), amber_claim(draft)
    request = approvals.request_approval("run-1", check, "x", [], requested_by="weekly_email", settings=settings)

    rejected = approvals.decide(request.id, "rejected", settings)

    assert (rejected.status, rejected.decided_at is not None) == ("rejected", True)
    assert result.blocking(approvals.approved_ids(approvals.requests_for_run("run-1", settings))) == [check]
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
    assert run_checks(draft).blocking(approvals.approved_ids(approvals.requests_for_run("run-1", settings))) == []


def test_fr20_an_approval_stops_covering_its_sentence_once_it_is_edited(settings):
    draft = example_draft()
    approvals.request_approval("run-1", amber_claim(draft), "x", [], requested_by="weekly_email", settings=settings)
    approve_all(settings)
    sentence = draft.body[APPROVAL_MODE_INDEX]
    draft.body[APPROVAL_MODE_INDEX] = sentence.model_copy(
        update={"text": sentence.text.replace("one click", "a click")}
    )

    blocking = run_checks(draft).blocking(approvals.approved_ids(approvals.requests_for_run("run-1", settings)))

    assert [(check.requirement, check.index) for check in blocking] == [("FR-18", APPROVAL_MODE_INDEX)]


# ---------------------------------------------------------------- the owner's decision and the inbox (FR-30)


def ask(settings, run_id: str = "run-1", sentence: str = "The sentence.", owner: str | None = None) -> ApprovalRequest:
    """A request for the kit's amber claim; another sentence stands for another claim, and `owner` changes who the
    claim's approver is."""
    check = amber_claim()
    if sentence != "The sentence.":
        check = check.model_copy(update={"id": f"{check.id}:{sentence}"})
    if owner is not None:
        check = check.model_copy(update={"approver": owner})
    return approvals.request_approval(run_id, check, sentence, ["s1"], requested_by="weekly_email", settings=settings)


def test_fr24_a_claim_whose_owner_matches_no_team_cannot_be_sent(settings):
    unmatched = (
        "No team can approve this: the brief's owner, Lifecycle Marketing, matches no team. Rewrite the sentence"
    )

    with pytest.raises(ValueError) as named:
        ask(settings, owner="Lifecycle Marketing")
    with pytest.raises(ValueError) as unnamed:
        ask(settings, owner="")

    assert str(named.value).startswith(unmatched)  # the team that writes the email would approve its own claim
    assert str(named.value).endswith("or add Lifecycle Marketing to a team's owner names in config/teams.toml.")
    assert str(unnamed.value) == (
        "No team can approve this: the brief names no owner. Rewrite the sentence so that it claims only what the "
        "brief approves, or name its owner in config/sources.toml."
    )
    assert approvals.inbox(settings) == []  # nothing was stored


def test_fr24_without_a_readable_teams_configuration_no_claim_is_sent(tmp_path):
    settings = fast_settings(data_dir=tmp_path / "data", teams_config=tmp_path / "missing.toml")

    with pytest.raises(ValueError, match="The teams configuration could not be read, so no claim can be sent"):
        ask(settings)


def test_fr24_a_claim_whose_owner_is_the_team_that_writes_the_email_cannot_be_sent(settings):
    with pytest.raises(ValueError) as refused:
        ask(settings, owner="Demand Generation")  # the team that owns the email app

    assert str(refused.value) == (
        "No team can approve this: the brief names Demand Generation, the team that writes this email, as its owner, "
        "and no team approves its own claims. Rewrite the sentence so that it claims only what the brief approves, or "
        "name a different owner for the brief."
    )
    assert approvals.inbox(settings) == []


@pytest.mark.parametrize("owner", ["Lifecycle Marketing", "Demand Generation"])
def test_fr24_a_request_stored_before_d49_that_no_team_may_decide_cannot_be_decided(settings, monkeypatch, owner):
    with stored_before_d49(monkeypatch):  # what an older state file may hold
        stored = ask(settings, owner=owner)

    with pytest.raises(ValueError, match="^No team can approve this: "):
        approvals.decide(stored.id, "approved", settings)

    assert [request.status for request in approvals.inbox(settings)] == ["pending"]  # its claim stays amber


@pytest.mark.parametrize("owner", [BRIEF_OWNER, "Product Marketing (Guesthouses)"])  # the kit's and week-b's briefs
def test_fr24_the_kit_and_week_b_briefs_owners_can_still_be_asked(settings, owner):
    request = ask(settings, owner=owner)

    approvals.decide(request.id, "approved", settings)

    assert [stored.status for stored in approvals.inbox(settings)] == ["approved"]


def test_fr30_a_decision_is_recorded_with_its_time(settings):
    request = ask(settings)

    decided = approvals.decide(request.id, "approved", settings)

    assert (decided.id, decided.status, decided.created_at) == (request.id, "approved", request.created_at)
    assert decided.decided_at is not None and decided.decided_at.tzinfo is not None
    assert approvals.requests_for_run("run-1", settings) == [decided]


def test_fr30_a_decision_stands_and_the_refusal_says_who_decided_and_when(settings):
    request = ask(settings)
    approvals.decide(request.id, "rejected", settings)

    with pytest.raises(ValueError) as again:
        approvals.decide(request.id, "approved", settings)

    assert str(again.value).startswith(f"This request was already decided: {BRIEF_OWNER} rejected this sentence on ")
    assert approvals.requests_for_run("run-1", settings)[0].status == "rejected"


def test_fr30_an_unknown_request_or_decision_is_refused(settings):
    request = ask(settings)

    with pytest.raises(KeyError):
        approvals.decide("no-such-request", "approved", settings)
    with pytest.raises(ValueError, match="approved or rejected"):
        approvals.decide(request.id, "maybe", settings)  # type: ignore[arg-type]
    assert approvals.requests_for_run("run-1", settings)[0].status == "pending"


def test_fr30_of_decisions_made_at_the_same_time_only_one_wins(settings):
    request = ask(settings)
    decisions = ["approved", "rejected"] * 4
    start = threading.Barrier(len(decisions))
    won: list[str] = []
    refused: list[str] = []

    def decide(status: str) -> None:
        start.wait()  # every thread decides at once
        try:
            won.append(approvals.decide(request.id, status, settings).status)
        except ValueError:
            refused.append(status)

    threads = [threading.Thread(target=decide, args=(status,)) for status in decisions]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(won) == 1 and len(refused) == len(decisions) - 1
    assert approvals.requests_for_run("run-1", settings)[0].status == won[0]


def test_fr30_the_inbox_lists_pending_requests_oldest_first_with_their_run(settings):
    first = ask(settings, "run-1")
    second = ask(settings, "run-2")
    decided = approvals.decide(ask(settings, "run-1", sentence="Another sentence.").id, "approved", settings)

    everyone = approvals.inbox(settings)

    assert everyone == [first, second, decided]  # pending first, then decided, each in the order asked
    assert [request.run_id for request in everyone] == ["run-1", "run-2", "run-1"]
    assert approvals.waiting(everyone, settings) == [first, second]


def store_run(settings, run_id: str, approved: bool) -> None:
    run = RunRecord(run_id=run_id, started_at=dt.datetime(2026, 11, 27, 9, 0, tzinfo=dt.UTC), as_of=KIT_AS_OF)
    if approved:
        run = run.model_copy(update={"approved_at": dt.datetime(2026, 11, 27, 10, 0, tzinfo=dt.UTC)})
    runs.save_pack(ReviewPack(run=run), settings)


def test_fr30_a_pending_request_of_a_run_approved_without_it_is_closed_and_waits_on_nobody(settings):
    open_request = ask(settings, "run-open")
    closed = ask(settings, "run-approved")
    unstored = ask(settings, "run-not-stored")
    store_run(settings, "run-open", approved=False)
    store_run(settings, "run-approved", approved=True)

    waiting = approvals.waiting(approvals.inbox(settings), settings)

    assert waiting == [open_request, unstored]  # what the inbox lists and what My work counts
    assert approvals.is_closed(closed, runs.load_pack("run-approved", settings).run)
    assert not approvals.is_closed(open_request, runs.load_pack("run-open", settings).run)
    assert not approvals.is_closed(unstored, None)
    with pytest.raises(ValueError, match=f"^{approvals.CLOSED_WORDS}$"):
        approvals.decide(closed.id, "approved", settings)
    assert approvals.requests_for_run("run-approved", settings)[0].status == "pending"  # nothing was decided


def test_fr30_a_decided_request_is_never_closed(settings):
    decided = approvals.decide(ask(settings, "run-approved").id, "rejected", settings)
    store_run(settings, "run-approved", approved=True)

    assert not approvals.is_closed(decided, runs.load_pack("run-approved", settings).run)


def test_fr30_the_inbox_keeps_the_requests_of_an_owner_by_any_of_its_names(settings, monkeypatch):
    pmm = ask(settings)
    sales = ask(settings, sentence="A sales sentence.", owner="Sales enablement")
    with stored_before_d49(monkeypatch):  # a claim with no owner can no longer be sent; an older file may hold one
        unnamed = ask(settings, sentence="A sentence with no owner.", owner="")

    def listed(*owners: str) -> list[str]:
        return [request.id for request in approvals.of_owners(approvals.inbox(settings), owners)]

    assert listed() == [pmm.id, sales.id, unnamed.id]
    assert listed("pmm") == listed(BRIEF_OWNER) == [pmm.id]  # the name an owner contains, as in FR-29
    assert listed("Product Marketing", "PMM") == [pmm.id]
    assert listed(" Sales enablement ") == [sales.id] and listed("Brand") == []
    assert listed("", " ") == [pmm.id, sales.id, unnamed.id]  # an empty name keeps everything


def test_fr30_decisions_survive_a_restart(settings):
    request = ask(settings)
    approvals.decide(request.id, "approved", settings)

    restarted = fast_settings(data_dir=settings.data_dir)  # another process on the same data folder

    assert approvals.waiting(approvals.inbox(restarted), restarted) == []
    assert [stored.status for stored in approvals.inbox(restarted)] == ["approved"]
    assert approvals.approved_ids(approvals.requests_for_run("run-1", restarted)) == {request.check_id}


def test_fr30_a_rejected_sentence_asked_again_word_for_word_is_refused(settings):
    request = ask(settings)
    approvals.decide(request.id, "rejected", settings)

    with pytest.raises(ValueError) as again:
        ask(settings)

    assert str(again.value).startswith(f"{BRIEF_OWNER} rejected this sentence on ")
    assert "Rewrite it or remove it" in str(again.value)
    (stored,) = approvals.requests_for_run("run-1", settings)
    assert (stored.status, approvals.approved_ids(approvals.requests_for_run("run-1", settings))) == (
        "rejected",
        frozenset(),
    )


def test_fr30_a_rejected_sentence_moved_to_another_place_in_the_draft_is_refused(settings):
    check = amber_claim()
    request = approvals.request_approval(
        "run-1", check, "The sentence.", ["s1"], requested_by="weekly_email", settings=settings
    )
    approvals.decide(request.id, "rejected", settings)
    moved = check.model_copy(update={"id": "another-check-id", "index": (check.index or 0) + 1})  # same words

    with pytest.raises(ValueError, match=f"^{BRIEF_OWNER} rejected this sentence on "):
        approvals.request_approval(
            "run-1", moved, "The sentence.", ["s1"], requested_by="weekly_email", settings=settings
        )
    other_run = approvals.request_approval(
        "run-2", moved, "The sentence.", ["s1"], requested_by="weekly_email", settings=settings
    )
    rewritten = approvals.request_approval(
        "run-1", moved, "The new sentence.", ["s1"], requested_by="weekly_email", settings=settings
    )

    assert [stored.status for stored in approvals.requests_for_run("run-1", settings)] == ["rejected", "pending"]
    assert other_run.status == rewritten.status == "pending"  # another run, or other words, is another claim


def test_fr24_asking_again_for_an_approved_claim_returns_the_approval(settings):
    approved = approvals.decide(ask(settings).id, "approved", settings)

    assert ask(settings) == approved


def test_fr30_a_decision_is_said_in_plain_words():
    request = ApprovalRequest(
        id="r1",
        check_id="c1",
        claim="c",
        sentence="s",
        owner_team="",
        requested_by="weekly_email",
        status="approved",
        created_at=dt.datetime(2026, 12, 1, 8, 0, tzinfo=dt.UTC),
        decided_at=dt.datetime(2026, 12, 1, 9, 5, tzinfo=dt.UTC),
    )
    an_hour_east = dt.timezone(dt.timedelta(hours=1))
    words = approvals.decision_words(request)

    assert words == "The brief's owner approved this sentence on 1 December 2026 at 09:05 UTC"
    assert approvals.when_words(dt.datetime(2026, 12, 1, 10, 5, tzinfo=an_hour_east)) == "1 December 2026 at 09:05 UTC"


def test_fr30_a_table_written_before_notes_keeps_working(settings):
    from contextlib import closing  # noqa: PLC0415 - only this test writes the old table by hand

    from app.marketing_os.store import connect  # noqa: PLC0415

    with closing(connect(settings)) as connection, connection:
        connection.execute(
            f"""CREATE TABLE {approvals.TABLE} (id TEXT PRIMARY KEY, run_id TEXT NOT NULL, check_id TEXT NOT NULL,
            claim TEXT NOT NULL, sentence TEXT NOT NULL, source_ids TEXT NOT NULL, owner_team TEXT NOT NULL,
            requested_by TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL, decided_at TEXT)"""
        )
        connection.execute(
            f"INSERT INTO {approvals.TABLE} VALUES ('r1', 'run-1', 'c1', 'claim', 'The sentence.', '[]', 'PMM', "
            "'weekly_email', 'pending', '2026-11-27T09:00:00+00:00', NULL)"
        )

    (old,) = approvals.inbox(settings)
    rejected = approvals.decide("r1", "rejected", settings, note="Not this one.")

    assert old.note == "" and rejected.note == "Not this one."
