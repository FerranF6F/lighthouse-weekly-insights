"""FR-16 · Numbers on the kit (D-18): a number that states a result must be an approved proof point with all its
limiting elements; any other number must come from the source its sentence cites."""

from __future__ import annotations

from app.checks import check_draft
from app.contracts import (
    AssetRole,
    CheckStatus,
    ClaimsRegister,
    Draft,
    DraftPart,
    FormatRules,
    Knowledge,
    ProofPoint,
    SourceInfo,
    SourceText,
)

from .checks_kit import (
    BLOG_CHECK_1,
    BLOG_CHECK_3,
    BLOG_WHY,
    BRIEF_OWNER,
    PP1_INDEX,
    PP1_SENTENCE,
    blog,
    checks_of,
    example_draft,
    run_checks,
    transcript_id,
    with_sentence,
)

GREEN, WARNING, AMBER, RED = CheckStatus.GREEN, CheckStatus.WARNING, CheckStatus.AMBER, CheckStatus.RED
EURO = chr(0x20AC)
LIMITING_ELEMENTS = ["average", "in the first six months", "2025 customer study", "hotels with 40+ rooms", "n=310"]


def number_checks(text: str, *source_ids: str, proof_point_ids: tuple[str, ...] = ()):
    draft, index = with_sentence(text, *source_ids, proof_point_ids=proof_point_ids)
    return checks_of(run_checks(draft), "FR-16", index=index)


# ---------------------------------------------------------------- the acceptance of FR-16 (kit)


def test_fr16_the_blogs_8_percent_uplift_without_its_limiting_elements_is_red():
    [check] = number_checks("Independent hotels using Pricing Manager see an 8% RevPAR uplift.", blog(BLOG_WHY))

    assert check.status is RED and check.span == "8%"
    assert "PP1" in check.reason
    assert all(element in check.reason for element in LIMITING_ELEMENTS)
    assert check.next_step


def test_fr16_the_8_percent_proof_point_sentence_with_all_its_limiting_elements_is_green():
    checks = checks_of(run_checks(example_draft()), "FR-16", index=PP1_INDEX)

    assert {check.span for check in checks} == {"8%", "six", "2025", "40+", "310"}
    assert all(check.status is GREEN for check in checks)


def test_fr16_the_proof_point_sentence_without_n310_is_red_and_names_n310():
    checks = number_checks(PP1_SENTENCE.replace(", n=310", ""), proof_point_ids=("PP1",))

    [check] = [c for c in checks if c.span == "8%"]
    assert check.status is RED
    assert "n=310" in check.reason
    assert "2025 customer study" not in check.reason  # only what is missing is named


def test_fr16_about_three_times_more_often_is_an_amber_claim_for_the_briefs_owner():
    [check] = number_checks(
        "Hotels that review their rates each week adjust prices around local events about three times more often.",
        blog(BLOG_CHECK_3),
    )

    assert check.status is AMBER and check.span == "three times"
    assert check.approver == BRIEF_OWNER
    assert BRIEF_OWNER in check.next_step


def test_fr16_the_next_14_days_citing_blog_check_1_is_green():
    # the 14 is only in the section's heading: a section includes its heading
    [check] = checks_of(run_checks(example_draft()), "FR-16", index=2)

    assert check.status is GREEN and check.span == "14"


# ---------------------------------------------------------------- the rest of the number table (docs/design.md)


def test_fr16_a_result_number_that_no_source_contains_is_red():
    [check] = number_checks("Hotels see 25% more direct bookings.", blog(BLOG_CHECK_1))

    assert check.status is RED and check.span == "25%"


def test_fr16_a_result_number_found_only_in_a_source_it_does_not_cite_is_red_and_says_where():
    [check] = number_checks("Reviewing each week makes owners react about three times more often.", blog(BLOG_CHECK_1))

    assert check.status is RED
    assert "3. Compare your weekends" in check.reason


def test_fr16_a_number_in_words_or_digits_is_the_same_number():
    [words] = number_checks("The next two weeks matter most.", blog(BLOG_CHECK_1))
    [digits] = number_checks("Owners adjust prices 3x more often around local events.", blog(BLOG_CHECK_3))

    assert words.status is GREEN and words.span == "two"
    assert digits.status is AMBER and digits.span == "3x"


def test_fr16_number_words_start_at_two():
    assert number_checks("Approve each change with one click.", blog(BLOG_CHECK_1)) == []


def test_fr16_twice_half_and_double_state_a_result():
    for sentence in (
        "Owners who check each week review prices twice as often.",
        "You can do it in half the time.",
        "Double your direct bookings this winter.",
    ):
        [check] = number_checks(sentence, blog(BLOG_CHECK_1))
        assert check.status is RED and "result" in check.reason, sentence


def test_fr16_a_share_is_a_percentage_in_words():
    # blog check 1 holds a "1" (its heading) and a "two" ("two weeks"): read as counts, these shares would pass
    for sentence, span in (
        ("Two-thirds of owners check their rates each week.", "Two-thirds"),
        ("Nine out of ten owners start with the next fortnight.", "Nine out of ten"),
        ("1 in 2 owners start with the next fortnight.", "1 in 2"),
    ):
        [check] = number_checks(sentence, blog(BLOG_CHECK_1))
        assert check.status is RED and check.span == span and "result" in check.reason, sentence


def test_fr16_a_double_room_and_a_frequency_are_not_results():
    assert number_checks("Your double rooms fill first on busy nights.", blog(BLOG_CHECK_1)) == []

    # "three times a week" is a frequency: a count, found in the cited call ("three days later"); as a multiple it
    # would be a result that the call does not contain, so red
    [frequency] = number_checks("Some owners check their rates three times a week.", transcript_id(1))

    assert frequency.status is WARNING and frequency.span == "three times"


def test_fr16_a_money_amount_states_a_result():
    [unsourced] = number_checks(f"Owners save {EURO}500 a month.", blog(BLOG_CHECK_1))
    [sourced] = number_checks(f"One owner set a minimum of {EURO}95.", transcript_id(6))

    assert unsourced.status is RED and unsourced.span == f"{EURO}500"
    assert sourced.status is AMBER  # sourced from a call, not approved


def test_fr16_a_number_from_a_cited_call_is_a_warning():
    [check] = number_checks("Ten minutes each Monday is enough.", transcript_id(3))

    assert check.status is WARNING and "call" in check.reason


def test_fr16_a_number_found_only_in_a_source_the_sentence_does_not_cite_is_a_warning():
    [check] = number_checks("Book a 20-minute walkthrough.", blog(BLOG_CHECK_1))

    assert check.status is WARNING and "cite its source" in check.next_step.lower()
    assert "Why it matters" in check.reason


def test_fr16_a_number_in_none_of_the_weeks_documents_is_red():
    [check] = number_checks("Join 4,321 hotels that check their rates every Monday.", blog(BLOG_CHECK_1))

    assert check.status is RED and check.span == "4,321"


def test_fr16_a_proof_point_stated_without_citing_it_still_needs_its_numbers_cited():
    checks = {c.span: c for c in number_checks(PP1_SENTENCE, blog(BLOG_WHY))}

    assert checks["8%"].status is GREEN  # an approved proof point with all its limiting elements
    assert checks["six"].status is WARNING  # in the proof point, which the sentence does not cite


def test_fr16_numbers_in_the_subject_preview_and_button_are_checked():
    draft = example_draft()
    draft.subject.text = "Save 30% on a Monday"
    draft.cta.text = "Read the 37 checks"

    result = run_checks(draft)

    assert [c.status for c in checks_of(result, "FR-16", part="subject")] == [RED]
    assert [c.status for c in checks_of(result, "FR-16", part="cta")] == [RED]
    assert [c.status for c in checks_of(result, "FR-16", part="preview")] == [GREEN]


def test_fr16_another_briefs_proof_point_is_checked_the_same_way():
    """Nothing about the kit is in the code: a proof point from a different brief works without changes."""
    proof_point = ProofPoint(
        id="PP1",
        wording="Teams answer guest messages twice as fast.",
        qualifier="Internal survey, 2024, n=88.",
        limiting_elements=["Internal survey", "n=88"],
    )
    knowledge = Knowledge(
        claims=ClaimsRegister(brief_version="7", proof_points=[proof_point]),
        rules=FormatRules(),
        sources=[SourceInfo(role=AssetRole.BRIEF, file_name="brief.docx", owner="Brand team")],
    )
    sources = [SourceText(id="PP1", kind="proof_point", text=f"{proof_point.wording} {proof_point.qualifier}")]

    def checks(text: str) -> list:
        sentence = DraftPart(text=text, source_ids=["PP1"], proof_point_ids=["PP1"])
        empty = DraftPart(text="Hello", source_ids=["PP1"])
        draft = Draft(angle_id="A", subject=empty, preview=empty, greeting="", body=[sentence], cta=empty, sign_off="")
        return checks_of(check_draft(draft, knowledge, sources, []), "FR-16", index=0)

    full = checks("Teams answer guest messages twice as fast (internal survey, 2024, n=88).")
    short = checks("Teams answer guest messages twice as fast (internal survey, 2024).")

    assert [c.status for c in full] == [GREEN, GREEN, GREEN]
    [twice] = [c for c in short if c.span == "twice"]
    assert twice.status is RED and "n=88" in twice.reason
