"""FR-16 · Numbers on the kit (D-18): a number that states a result must be an approved proof point with all its
limiting elements; any other number must come from the source its sentence cites."""

from __future__ import annotations

import docx

from app.checks import check_draft
from app.checks.numbers import find_numbers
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
    kit_knowledge,
    kit_source_texts,
    run_checks,
    transcript_id,
    with_sentence,
)
from .conftest import REPO_ROOT

GREEN, WARNING, AMBER, RED = CheckStatus.GREEN, CheckStatus.WARNING, CheckStatus.AMBER, CheckStatus.RED
EURO, YEN, ZERO_WIDTH_SPACE, FULL_WIDTH_PERCENT = chr(0x20AC), chr(0x00A5), chr(0x200B), chr(0xFF05)
HALF, THREE_QUARTERS = chr(0x00BD), chr(0x00BE)
LIMITING_ELEMENTS = ["average", "in the first six months", "2025 customer study", "hotels with 40+ rooms", "n=310"]


def number_checks(text: str, *source_ids: str, proof_point_ids: tuple[str, ...] = ()):
    draft, index = with_sentence(text, *source_ids, proof_point_ids=proof_point_ids)
    return checks_of(run_checks(draft), "FR-16", index=index)


# ---------------------------------------------------------------- the acceptance of FR-16 (kit)


def test_fr16_the_blogs_8_percent_uplift_without_its_limiting_elements_is_red():
    [check] = number_checks("Independent hotels using Pricing Manager see an 8% RevPAR uplift.", blog(BLOG_WHY))

    assert check.status is RED and check.span == "8%"
    assert "the brief's proof point 1" in check.reason  # by its place, never "PP1"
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


def test_fr16_a_limiting_element_kept_in_other_words_with_its_numbers_is_amber_for_the_briefs_owner():
    checks = number_checks(PP1_SENTENCE.replace("n=310", "a sample of 310 hotels"), proof_point_ids=("PP1",))

    results = [check for check in checks if check.span in ("8%", "six")]  # the proof point's two numbers
    assert [check.status for check in results] == [AMBER, AMBER] and {c.approver for c in results} == {BRIEF_OWNER}
    eight = results[0]
    assert eight.reason == (
        '"n=310" of the brief\'s proof point 1 may be written in other words: the sentence has "310", but not the '
        "brief's words."
    )
    assert results[1].reason == eight.reason  # the same words for both numbers: the screen shows one line (D-51)
    assert eight.next_step == f'Ask {BRIEF_OWNER} to approve this wording, or use the brief\'s words, "n=310".'
    assert "2025 customer study" not in eight.reason  # only the element in other words is named


def test_fr16_more_than_40_rooms_for_40_plus_rooms_is_amber_since_40_is_there():
    checks = number_checks(
        PP1_SENTENCE.replace("hotels with 40+ rooms", "hotels with more than 40 rooms"), proof_point_ids=("PP1",)
    )

    [eight] = [check for check in checks if check.span == "8%"]
    assert eight.status is AMBER and '"hotels with 40+ rooms" of the brief' in eight.reason
    assert 'may be written in other words: the sentence has "40"' in eight.reason


def test_fr16_a_qualifier_left_out_entirely_stays_red():
    sentence = PP1_SENTENCE.replace(" (2025 customer study, hotels with 40+ rooms, n=310)", "")
    checks = number_checks(sentence, proof_point_ids=("PP1",))

    [eight] = [check for check in checks if check.span == "8%"]
    assert eight.status is RED
    assert all(element in eight.reason for element in ("2025 customer study", "hotels with 40+ rooms", "n=310"))


def test_fr16_an_element_with_no_number_left_out_stays_red_beside_one_kept_in_other_words():
    sentence = PP1_SENTENCE.replace("an average ", "").replace("n=310", "a sample of 310 hotels")
    checks = number_checks(sentence, proof_point_ids=("PP1",))

    [eight] = [check for check in checks if check.span == "8%"]
    assert eight.status is RED and '"average"' in eight.reason and "n=310" not in eight.reason


# Another company's brief, written by the red team: the rule reads only the register the brief compiles into.
WEEK_B_BRIEF = REPO_ROOT / "fixtures" / "redteam" / "week-b" / "assets" / "pmm-guesthouses.docx"
WEEK_B_WORDING = "Guesthouses using Nochtara fill an average of 9% more midweek nights in their first winter."
WEEK_B_QUALIFIER = "Source: Quorvanta winter occupancy study 2026, guesthouses with 5 to 15 rooms, n=412."
WEEK_B_ELEMENTS = [
    "an average of",
    "in their first winter",
    "Quorvanta winter occupancy study 2026",
    "guesthouses with 5 to 15 rooms",
    "n=412",
]
WEEK_B_SENTENCE = (
    "Guesthouses using Nochtara fill an average of 9% more midweek nights in their first winter "
    "(Quorvanta winter occupancy study 2026, guesthouses with 5 to 15 rooms, n=412)."
)


def week_b_checks(sentence: str) -> list:
    """The FR-16 checks of one sentence citing week-b's first proof point, with the register as its brief states it."""
    proof_point = ProofPoint(
        id="PP1", wording=WEEK_B_WORDING, qualifier=WEEK_B_QUALIFIER, limiting_elements=WEEK_B_ELEMENTS
    )
    knowledge = kit_knowledge().model_copy(
        update={
            "claims": ClaimsRegister(brief_version="4.1", audience_segment="Guesthouses", proof_points=[proof_point])
        }
    )
    texts = [SourceText(id="PP1", kind="proof_point", text=f"{WEEK_B_WORDING} {WEEK_B_QUALIFIER}")]
    draft, index = with_sentence(sentence, proof_point_ids=("PP1",))
    return checks_of(check_draft(draft, knowledge, [*kit_source_texts(), *texts], []), "FR-16", index=index)


def test_fr16_on_another_companys_brief_a_numeric_limit_in_other_words_is_amber_and_dropped_is_red():
    brief = " ".join(paragraph.text for paragraph in docx.Document(WEEK_B_BRIEF).paragraphs)
    assert WEEK_B_WORDING in brief and WEEK_B_QUALIFIER.removeprefix("Source: ") in brief  # as the brief states it

    kept = week_b_checks(WEEK_B_SENTENCE)
    other_words = week_b_checks(WEEK_B_SENTENCE.replace("n=412", "412 guesthouses in the study"))
    dropped = week_b_checks(WEEK_B_SENTENCE.replace(", n=412", ""))

    nine = {
        name: next(c for c in checks if c.span == "9%")
        for name, checks in (("kept", kept), ("other", other_words), ("dropped", dropped))
    }
    assert nine["kept"].status is GREEN  # every element in the brief's words
    assert nine["other"].status is AMBER and nine["other"].reason.startswith('"n=412" of the brief')
    assert 'may be written in other words: the sentence has "412"' in nine["other"].reason
    assert nine["dropped"].status is RED and '"n=412"' in nine["dropped"].reason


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
    assert checks["six"].status is GREEN  # in the proof point's wording, so checked as the proof point
    assert checks["2025"].status is WARNING  # only in the qualifier: a count the sentence must cite


def test_fr16_numbers_in_the_subject_preview_and_button_are_checked():
    draft = example_draft()
    draft.subject.text = "Save 30% on a Monday"
    draft.cta.text = "Read the 37 checks"

    result = run_checks(draft)

    assert [c.status for c in checks_of(result, "FR-16", part="subject")] == [RED]
    assert [c.status for c in checks_of(result, "FR-16", part="cta")] == [RED]
    assert [c.status for c in checks_of(result, "FR-16", part="preview")] == [GREEN]


# ---------------------------------------------------------------- another brief: nothing about the kit is in the code

FAST_REPLIES = ProofPoint(
    id="PP1",
    wording="Teams answer guest messages twice as fast.",
    qualifier="Internal survey, 2024, n=88.",
    limiting_elements=["Internal survey", "n=88"],
)
FASTER_SETUP = ProofPoint(id="PP1", wording="Setup is 3x faster.", qualifier="Survey of 40 hotels, 2% margin of error.")
MORE_NIGHTS = ProofPoint(id="PP1", wording="Owners book twelve more nights a year.")
SECTION = (
    "We counted 500 guests, 8 rooms, 5 checks, 1 owner and 3 steps; each review takes half an hour. "
    "Owners got 12 more nights."
)


def brief_checks(
    text: str, *cited: str, proof_point: ProofPoint = FAST_REPLIES, with_text: bool = True, section: str = SECTION
) -> list:
    """The FR-16 checks of one body sentence, against an invented brief with one proof point and one blog section.
    `with_text=False` leaves the proof point out of the source texts, as if it had not been built."""
    knowledge = Knowledge(
        claims=ClaimsRegister(brief_version="7", proof_points=[proof_point]),
        rules=FormatRules(),
        sources=[SourceInfo(role=AssetRole.BRIEF, file_name="brief.docx", owner="Brand team")],
    )
    sources = [SourceText(id="S1", kind="section", role=AssetRole.BLOG_POST, text=section)]
    if with_text:
        sources.append(SourceText(id="PP1", kind="proof_point", text=f"{proof_point.wording} {proof_point.qualifier}"))
    sentence = DraftPart(text=text, source_ids=list(cited))
    empty = DraftPart(text="Hello", source_ids=["S1"])
    draft = Draft(angle_id="A", subject=empty, preview=empty, greeting="", body=[sentence], cta=empty, sign_off="")
    return checks_of(check_draft(draft, knowledge, sources, []), "FR-16", index=0)


def test_fr16_another_briefs_proof_point_is_checked_the_same_way():
    full = brief_checks("Teams answer guest messages twice as fast (internal survey, 2024, n=88).", "PP1")
    short = brief_checks("Teams answer guest messages twice as fast (internal survey, 2024).", "PP1")

    assert [c.status for c in full] == [GREEN, GREEN, GREEN]
    [twice] = [c for c in short if c.span == "twice"]
    assert twice.status is RED and "n=88" in twice.reason


# ---------------------------------------------------------------- green only for the approved wording (review fix 1)


def test_fr16_the_proof_points_number_in_other_words_is_amber_for_the_briefs_owner():
    sentence = PP1_SENTENCE.replace("RevPAR uplift", "drop in occupancy")  # every limiting element is still there

    [check] = [c for c in number_checks(sentence, proof_point_ids=("PP1",)) if c.span == "8%"]

    assert check.status is AMBER and "the brief's proof point 1" in check.reason and "wording" in check.reason
    assert check.approver == BRIEF_OWNER and "Hotels using Pricing Manager" in check.next_step


def test_fr16_a_multiple_that_measures_something_else_is_amber():
    [doubled, _] = brief_checks("Your bookings doubled (internal survey, n=88).", "PP1")
    [triple] = brief_checks("Triple your revenue.", "S1", proof_point=FASTER_SETUP)

    assert doubled.status is AMBER and doubled.span == "doubled"
    assert triple.status is AMBER and triple.span == "Triple"  # no limiting elements to miss, still not the wording


def test_fr16_a_result_number_is_matched_against_the_proof_points_wording_not_its_qualifier():
    [cited] = brief_checks("Bookings grow 2% with a faster setup.", "PP1", proof_point=FASTER_SETUP)
    [uncited] = brief_checks("Bookings grow 2% with a faster setup.", "S1", proof_point=FASTER_SETUP)

    assert cited.status is AMBER and "the brief's proof point 1 holds it" in cited.reason  # sourced, not approved
    assert uncited.status is RED


def test_fr16_a_proof_point_with_no_source_text_covers_no_number():
    [count] = brief_checks("Setup takes 40 minutes.", "PP1", proof_point=FASTER_SETUP, with_text=False)

    assert count.status is RED  # and FR-13 calls the citation red


# ---------------------------------------------------------------- lossy number forms (review fix 2)


def test_fr16_a_number_touching_a_currency_sign_a_slash_a_decimal_comma_or_percent_states_a_result():
    # the section holds 500, 8, 5, 1, 3 and "half an hour" as counts: read as counts, each of these would be green
    for sentence, span in (
        (f"Owners save 500{EURO} a month.", f"500{EURO}"),
        (f"Owners save 500 {EURO} a month.", f"500 {EURO}"),
        ("Owners see 8,5% more revenue.", "8,5%"),
        ("Revenue rose 8-percent.", "8-percent"),
        ("1/3 of owners raised revenue.", "1/3"),
        ("Cut your pricing work in half.", "half"),
        ("Expect x3 more bookings.", "x3"),
        ("Bookings grew threefold.", "threefold"),
    ):
        [check] = brief_checks(sentence, "S1")
        assert check.status is RED and check.span == span and "result" in check.reason, sentence


def test_fr16_a_number_code_cannot_read_is_never_green_without_a_proof_point():
    [check] = brief_checks("Owners rated it 3,5 last year.", "S1")

    assert check.status is RED and "cannot read" in check.reason


def test_fr16_half_is_a_duration_only_before_a_unit_or_after_first_second_or_last():
    phrases = ["half an hour", "half a day", "the first half of the year", "in half", "half the time", "half price"]

    kinds = [find_numbers(phrase)[0].kind for phrase in phrases]

    assert kinds == ["other", "other", "other", "multiple", "multiple", "multiple"]
    [hour] = brief_checks("Each review takes half an hour.", "S1")
    assert hour.status is GREEN  # a duration the cited section holds


# ---------------------------------------------------------------- comparatives and proof point numbers (D-30)


def test_fr16_a_number_followed_by_a_comparative_directly_or_after_one_word_states_a_result():
    # blog check 1 holds "two" as a count ("two weeks"): as a count, "two hours less" would be green
    for sentence, span in (
        ("Owners get twelve more nights a year.", "twelve"),
        ("Pricing takes two hours less a week.", "two"),
        ("Expect 3 fewer late changes.", "3"),
    ):
        [check] = number_checks(sentence, blog(BLOG_CHECK_1))
        assert check.status is RED and check.span == span and "result" in check.reason, sentence


def test_fr16_a_sourced_comparison_is_an_amber_claim():
    [check] = brief_checks("Owners got twelve extra nights.", "S1")  # the section says "12 more nights"

    assert check.status is AMBER and check.span == "twelve"


def test_fr16_a_comparative_after_a_link_word_or_before_the_number_is_not_a_result():
    [two] = number_checks("Book two or more nights.", blog(BLOG_CHECK_1))
    rooms = number_checks(PP1_SENTENCE.replace("40+ rooms", "more than 40 rooms"), proof_point_ids=("PP1",))

    assert two.status is GREEN  # a count: blog check 1 holds "two"
    assert [c.status for c in rooms if c.span == "40"] == [GREEN]  # a count inside the qualifier, not a result
    assert number_checks("One more thing: start with your weekends.", blog(BLOG_CHECK_1)) == []


def test_fr16_a_proof_point_number_followed_by_the_same_word_is_checked_as_the_proof_point():
    [check] = number_checks("Results show within 6 months.", blog(BLOG_CHECK_1))  # PP1's wording: "six months"

    assert check.status is RED and "the brief's proof point 1" in check.reason and "n=310" in check.reason


def test_fr16_a_proof_point_number_before_another_word_is_an_ordinary_number():
    [weeks] = number_checks("Check the next 6 weeks first.", blog(BLOG_CHECK_1))
    [tips] = brief_checks("Here are twelve tips.", "S1", proof_point=MORE_NIGHTS)

    assert weeks.status is WARNING and "n=310" not in weeks.reason  # a count, found only in an uncited source
    assert tips.status is RED and "proof point" not in tips.reason  # a count no document holds, not the proof point


def test_fr16_a_proof_point_number_in_another_form_with_the_same_word_is_the_proof_point():
    [check] = brief_checks("Owners book 12 more nights a year.", "S1", proof_point=MORE_NIGHTS)

    assert check.status is AMBER and "the brief's proof point 1" in check.reason and "wording" in check.reason


# ---------------------------------------------------------------- only the number inside the approved wording is green


def statuses(checks: list, span: str) -> list:
    return [c.status for c in checks if c.span == span]


def test_fr16_a_comparison_beside_the_proof_point_with_the_same_value_is_not_green():
    checks = number_checks(PP1_SENTENCE[:-1] + ", and 8 more bookings a week.", proof_point_ids=("PP1",))

    assert statuses(checks, "8%") == [GREEN] and statuses(checks, "8") == [RED]  # "8 more" is not "8%"


def test_fr16_a_multiple_beside_the_proof_point_with_the_value_of_six_is_not_green():
    checks = number_checks(PP1_SENTENCE[:-1] + ", and 6x more direct bookings.", proof_point_ids=("PP1",))

    assert statuses(checks, "6x") == [RED]  # "6x" is not the "six" of "six months"


def test_fr16_a_money_amount_beside_the_proof_point_with_the_same_value_is_not_green():
    checks = number_checks(PP1_SENTENCE[:-1] + f", and {EURO}8 more per room.", proof_point_ids=("PP1",))

    assert statuses(checks, f"{EURO}8") == [RED]


def test_fr16_a_second_8_percent_after_the_proof_point_is_checked_on_its_own():
    checks = number_checks(PP1_SENTENCE[:-1] + ", and 8% more direct bookings.", proof_point_ids=("PP1",))

    assert statuses(checks, "8%") == [GREEN, AMBER]  # the one in the approved wording, then the extra one
    assert "not the one in the approved wording of the brief's proof point 1" in checks[-1].reason


def test_fr16_an_8_percent_before_the_proof_point_is_the_amber_one():
    checks = number_checks("Expect 8% more direct bookings: " + PP1_SENTENCE, proof_point_ids=("PP1",))

    assert statuses(checks, "8%") == [AMBER, GREEN]


def test_fr16_on_another_brief_only_the_number_inside_the_approved_wording_is_green():
    faster = brief_checks(
        "Teams answer guest messages twice as fast and bookings doubled (internal survey, n=88).", "PP1"
    )
    nights = brief_checks("Owners book twelve more nights a year, and 12 more guests.", "PP1", proof_point=MORE_NIGHTS)

    assert statuses(faster, "twice") == [GREEN] and statuses(faster, "doubled") == [AMBER]
    assert statuses(nights, "twelve") == [GREEN] and statuses(nights, "12") == [AMBER]


# ---------------------------------------------------------------- shares, look-alikes and verbs (review round 3)


def test_fr16_a_slash_number_that_is_not_a_smaller_share_is_a_form_code_cannot_read():
    for sentence, span in (("Our team is there 24/7.", "24/7"), ("Join us on 12/03 for a demo.", "12/03")):
        [check] = number_checks(sentence, blog(BLOG_CHECK_1))
        assert check.status is RED and check.span == span and "cannot read" in check.reason, sentence


def test_fr16_a_count_that_reads_like_a_proof_point_number_says_so():
    [check] = number_checks("Plan your prices for the next six months.", blog(BLOG_CHECK_1))

    assert check.status is RED
    assert 'reads like the "six months" of the brief\'s proof point 1' in check.reason
    assert check.next_step.startswith("If this is not that result, rephrase it")


def test_fr16_double_and_triple_as_verbs_state_a_result_wherever_they_stand():
    for sentence, span in (
        ("Bookings double.", "double"),
        ("Revenue doubles in summer.", "doubles"),
        ("Direct bookings triple over a season.", "triple"),
    ):
        [check] = number_checks(sentence, blog(BLOG_CHECK_1))
        assert check.status is RED and check.span == span and "result" in check.reason, sentence
    assert number_checks("Our doubles fill first.", blog(BLOG_CHECK_1)) == []
    assert number_checks("Book a double.", blog(BLOG_CHECK_1)) == []


def test_fr16_an_invisible_character_cannot_hide_a_number():
    [percent] = brief_checks(f"Owners see 8{ZERO_WIDTH_SPACE}% more revenue.", "S1")  # the section holds "8 rooms"
    [months] = number_checks(f"Results show within 6 mon{ZERO_WIDTH_SPACE}ths.", blog(BLOG_CHECK_1))

    assert percent.status is RED and percent.span == f"8{ZERO_WIDTH_SPACE}%"  # a percentage, not the count 8
    assert (
        months.status is RED and "the brief's proof point 1" in months.reason
    )  # still "six months" of the proof point


def test_fr16_any_currency_sign_or_three_capital_code_makes_a_money_amount():
    # each sentence cites a section with the same words: a money amount is sourced, not approved, so amber; read as
    # a count it would be green
    for sentence, span in (
        ("Hotels save CHF 500 a month.", "CHF 500"),
        (f"Hotels save {YEN}500 a month.", f"{YEN}500"),
        ("Hotels save 500 SEK a month.", "500 SEK"),
        ("Hotels save EUR500 a month.", "EUR500"),
    ):
        [check] = brief_checks(sentence, "S1", section=sentence)
        assert check.status is AMBER and check.span == span and "result" in check.reason, sentence
    [plain] = brief_checks("Hotels save CHF 500 a month.", "S1")  # the section holds "500 guests", a count
    assert plain.status is RED


def test_fr16_pct_is_a_percentage():
    [check] = brief_checks("Revenue rose 8 pct.", "S1")  # the section holds "8 rooms", a count

    assert check.status is RED and check.span == "8 pct" and "result" in check.reason


def test_fr16_a_full_width_percent_sign_counts_like_the_plain_one():
    [check] = brief_checks(f"Revenue rose 8{FULL_WIDTH_PERCENT}.", "S1")

    assert check.status is RED and check.span == f"8{FULL_WIDTH_PERCENT}" and "result" in check.reason


def test_fr16_a_fraction_sign_is_a_share_not_two_counts():
    # blog check 1 holds a "1" (its heading) and the section below holds a 3 and a 4: read as counts, both pass
    [half] = number_checks(f"Do it in {HALF} the time.", blog(BLOG_CHECK_1))
    [three_quarters] = brief_checks(f"{THREE_QUARTERS} of owners raised revenue.", "S1", section="Step 3 of 4.")

    assert half.status is RED and half.span == HALF and "result" in half.reason
    assert three_quarters.status is RED and three_quarters.span == THREE_QUARTERS


def test_fr16_a_currency_sign_after_the_number_is_the_same_amount():
    [check] = number_checks(f"One owner set a minimum of 95 {EURO}.", transcript_id(6))  # the call says "{EURO}95"

    assert check.status is AMBER and check.span == f"95 {EURO}"
