"""The checker on the kit: references (FR-13), always-red claims (FR-17), product facts not in the brief (FR-18),
banned words (FR-19), the re-check on every edit and the overdue source warning, which does not block (FR-20)."""

from __future__ import annotations

import datetime as dt
import time

from app.checks import check_draft
from app.contracts import AssetRole, BannedWord, CheckStatus, Freshness

from .checks_kit import (
    APPROVAL_MODE_INDEX,
    BLOG_CHECK_1,
    BLOG_CHECK_4,
    BRIEF_OWNER,
    blog,
    checks_of,
    example_draft,
    kit_knowledge,
    kit_source_texts,
    run_checks,
    with_sentence,
)

GREEN, WARNING, AMBER, RED = CheckStatus.GREEN, CheckStatus.WARNING, CheckStatus.AMBER, CheckStatus.RED
SOFT_HYPHEN, ZERO_WIDTH_SPACE = chr(0x00AD), chr(0x200B)


def sentence_checks(requirement: str, text: str, *source_ids: str, proof_point_ids: tuple[str, ...] = ()):
    draft, index = with_sentence(text, *source_ids, proof_point_ids=proof_point_ids)
    return checks_of(run_checks(draft), requirement, index=index)


# ---------------------------------------------------------------- FR-13 · every reference exists


def test_fr13_the_example_draft_cites_only_sources_that_exist():
    assert checks_of(run_checks(example_draft()), "FR-13") == []


def test_fr13_a_sentence_citing_a_call_that_does_not_exist_is_red():
    [check] = sentence_checks("FR-13", "Owners want to see each change first.", "call_005", "call_999")

    assert check.status is RED and "call_999" in check.reason and check.next_step


def test_fr13_a_sentence_citing_a_section_that_does_not_exist_is_red():
    missing = blog(BLOG_CHECK_1).split("#")[0] + "#99"

    [check] = sentence_checks("FR-13", "Start with the next fortnight.", missing)

    assert check.status is RED and missing in check.reason


def test_fr13_a_proof_point_that_does_not_exist_is_red():
    [check] = sentence_checks("FR-13", "Rates change when demand does.", proof_point_ids=("PP9",))

    assert check.status is RED and "PP9" in check.reason


def test_fr13_a_part_that_cites_nothing_is_a_warning():
    [check] = sentence_checks("FR-13", "A short weekly habit adds up quickly.")

    assert check.status is WARNING and check.next_step


# ---------------------------------------------------------------- FR-17 · always red


def test_fr17_we_guarantee_is_red():
    [check] = sentence_checks("FR-17", "We guarantee better rates for your rooms.", blog(BLOG_CHECK_1))

    assert check.status is RED and check.span == "guarantee"
    assert "Any guaranteed uplift or percentage guarantee." in check.reason  # the brief's own rule


def test_fr17_you_will_get_at_least_10_percent_more_is_red():
    [check] = sentence_checks("FR-17", "With smart pricing you will get at least 10% more.", blog(BLOG_CHECK_1))

    assert check.status is RED and "10%" in check.span


def test_fr17_coming_in_q1_is_red():
    [check] = sentence_checks("FR-17", "A direct connection to more systems is coming in Q1.", blog(BLOG_CHECK_1))

    assert check.status is RED and check.span == "coming in Q1"
    assert "Statements about features on the roadmap." in check.reason


def test_fr17_a_competitor_named_in_the_calls_is_red():
    [check] = sentence_checks("FR-17", "Unlike RateWise, you see the reason for each change.", blog(BLOG_CHECK_4))

    assert check.status is RED and check.span == "RateWise"
    assert "Comparisons that name competitors." in check.reason


def test_fr17_other_promises_and_roadmap_phrasing_are_red():
    for sentence in (
        "Your revenue will grow by 15% this winter.",
        "Smart pricing will boost your bookings.",
        "We are working on a mobile report.",
        "The new report will be available next month.",
        "Results guaranteed.",
    ):
        checks = sentence_checks("FR-17", sentence, blog(BLOG_CHECK_1))
        assert [c.status for c in checks] == [RED], sentence


def test_fr17_next_quarter_we_launch_is_red():
    [check] = sentence_checks("FR-17", "Next quarter we launch a direct booking widget for your website.", "call_005")

    assert check.status is RED and check.span == "Next quarter we launch"
    assert "Statements about features on the roadmap." in check.reason


def test_fr17_coming_in_the_spring_release_is_red():
    [check] = sentence_checks("FR-17", "Breakfast packages are coming in the spring release.", blog(BLOG_CHECK_1))

    assert check.status is RED and check.span == "coming in the spring release"


def test_fr17_soon_you_will_be_able_to_is_red():
    [check] = sentence_checks("FR-17", "Soon you will be able to sell breakfast packages too.", blog(BLOG_CHECK_1))

    assert check.status is RED and check.span == "Soon you will be able to"


def test_fr17_other_ways_of_writing_a_future_release_are_red():
    for sentence, span in (
        ("Next month, we'll add a report for your owners.", "Next month, we'll add"),
        ("This coming spring we are going to release a mobile app.", "This coming spring we are going to release"),
        ("We ship a booking widget next year.", "We ship a booking widget next year"),
        ("We will introduce gift cards later this year.", "We will introduce gift cards later this year"),
        ("In the coming months, you'll be able to sell extras.", "In the coming months, you'll be able to"),
        ("From March, you will be able to sell gift cards.", "From March, you will be able to"),
        ("Next quarter we will be launching gift cards.", "Next quarter we will be launching"),
        ("This summer we're launching gift cards.", "This summer we're launching"),
        ("This year we will introduce gift cards.", "This year we will introduce"),
        ("Next week we launch a direct booking widget.", "Next week we launch"),
        ("We will launch a booking widget.", "We will launch"),
        ("We'll be rolling out gift cards.", "We'll be rolling out"),
        ("Gift cards arrive with our next update.", "arrive with our next update"),
        ("Gift cards are landing in the April 2027 version.", "landing in the April 2027 version"),
        ("Breakfast is due in the summer releases.", "due in the summer releases"),
        ("Next March we're rolling out gift cards.", "Next March we're rolling out"),
    ):
        checks = sentence_checks("FR-17", sentence, blog(BLOG_CHECK_1))
        assert [(c.status, c.span) for c in checks] == [(RED, span)], sentence


def test_fr17_competitor_names_match_ignoring_case():
    draft, index = with_sentence("RATEWISE is slower than a spreadsheet.", blog(BLOG_CHECK_1))

    result = check_draft(draft, kit_knowledge(), kit_source_texts(), ["ratewise"])

    [check] = checks_of(result, "FR-17", index=index)
    assert check.status is RED and check.span == "RATEWISE"


def test_fr17_an_invisible_character_inside_a_competitor_name_does_not_hide_it():
    [check] = sentence_checks("FR-17", f"Unlike Rate{ZERO_WIDTH_SPACE}Wise, you see each reason.", blog(BLOG_CHECK_4))

    assert check.status is RED and check.span == f"Rate{ZERO_WIDTH_SPACE}Wise"


def test_fr17_an_invisible_character_cannot_hide_a_guarantee_or_a_roadmap_phrase():
    [guarantee] = sentence_checks("FR-17", f"We guar{SOFT_HYPHEN}antee better rates.", blog(BLOG_CHECK_1))
    [roadmap] = sentence_checks("FR-17", f"More systems are com{ZERO_WIDTH_SPACE}ing in Q1.", blog(BLOG_CHECK_1))

    assert guarantee.status is RED and guarantee.span == f"guar{SOFT_HYPHEN}antee"
    assert roadmap.status is RED and roadmap.span == f"com{ZERO_WIDTH_SPACE}ing in Q1"


def test_fr17_a_competitor_only_the_brief_names_is_red():
    knowledge = kit_knowledge()
    knowledge.claims.competitors = ["PriceBot"]
    draft, index = with_sentence("Unlike pricebot, you see the reason for each change.", blog(BLOG_CHECK_4))

    result = check_draft(draft, knowledge, kit_source_texts(), [])  # no names from the calls

    [check] = checks_of(result, "FR-17", index=index)
    assert check.status is RED and check.span == "pricebot"


def test_fr17_a_promise_or_a_competitor_in_the_greeting_is_red_too():
    draft = example_draft()
    draft.greeting = "Hi, we guarantee 20% more revenue, unlike RateWise!"

    result = run_checks(draft, kit_knowledge(greeting=""))  # rules without a fixed greeting: no format check on it

    assert sorted(c.span for c in checks_of(result, "FR-17", part="greeting")) == ["RateWise", "guarantee"]
    assert [c.status for c in checks_of(result, "FR-16", part="greeting")] == [RED]
    assert checks_of(result, "FR-13", part="greeting") == []  # the greeting cites nothing, and needs not


def test_fr17_ordinary_sentences_are_not_red():
    assert checks_of(run_checks(example_draft()), "FR-17") == []
    for sentence in (
        "With more bookings coming in this weekend, check your rates.",
        "Next month's review will be faster with a short log.",
        "Your rates will follow demand when your town is busy.",
    ):
        assert sentence_checks("FR-17", sentence, blog(BLOG_CHECK_1)) == [], sentence


def test_fr17_sentences_close_to_a_roadmap_statement_are_not_red():
    """The roadmap phrases need a release in the future: a time ahead next to a release or a new ability, or "coming"
    with a release. A time ahead alone, a release in the past or a habit is ordinary copy."""
    for sentence in (
        "As soon as you can, check next month's rates.",
        "Next month's demand looks stronger than last year's.",
        "We add your town's events every week, so next month looks clearer.",
        "With approval mode you will be able to see each reason.",
        "In October we introduced approval mode.",
        "The October update added guardrails.",
        "Next week we look at weekend prices.",
        "Bookings for the spring are coming in early.",
        "The details are coming in the release notes.",
    ):
        assert sentence_checks("FR-17", sentence, blog(BLOG_CHECK_1)) == [], sentence


def test_fr17_a_time_ahead_in_another_clause_is_not_a_release():
    """The time must end the clause of the release: past a comma or a semicolon, it belongs to another clause."""
    for sentence in (
        "We add fresh demand data every morning, so check again soon.",
        "We release a new issue every Monday; the next one is out soon.",
    ):
        assert sentence_checks("FR-17", sentence, blog(BLOG_CHECK_1)) == [], sentence


def test_fr17_what_the_market_will_let_hotels_do_is_not_a_roadmap_statement():
    """A new ability counts only right after a time ahead; with the time after it, or after "this summer" or "next
    week", "will be able to" is what the market lets hotels do, which the email writes about."""
    for sentence in (
        "With the festival in town, hotels will be able to charge more later this month.",
        "You'll be able to fill those midweek gaps next month.",
        "This summer, hotels will be able to charge more for festival nights.",
        "Next week you'll be able to fill your rooms for the fair.",
    ):
        assert sentence_checks("FR-17", sentence, blog(BLOG_CHECK_1)) == [], sentence


def test_fr17_the_newsletter_a_translation_or_a_press_release_is_not_a_product_release():
    for sentence in (
        "Your full pickup report is coming in the weekly update.",
        "Rates are coming in the Spanish version of this email.",
        "The details are coming in the release note.",
        "More details are coming in our press release.",
    ):
        assert sentence_checks("FR-17", sentence, blog(BLOG_CHECK_1)) == [], sentence


# ---------------------------------------------------------------- FR-18 · product facts not in the brief


def test_fr18_a_sentence_about_approval_mode_is_amber_and_says_not_in_brief_v23():
    [check] = checks_of(run_checks(example_draft()), "FR-18", index=APPROVAL_MODE_INDEX)

    assert check.status is AMBER and check.span == "Approval mode"
    assert "not in brief v2.3" in check.reason
    assert check.approver == BRIEF_OWNER and BRIEF_OWNER in check.next_step


def test_fr18_a_product_fact_written_with_a_hyphen_is_still_found():
    [check] = sentence_checks("FR-18", "Turn on approval-mode for your weekends.", blog(BLOG_CHECK_4))

    assert check.status is AMBER and check.span == "approval-mode"


def test_fr18_a_product_fact_the_brief_mentions_is_not_flagged():
    assert sentence_checks("FR-18", "Nightly rate updates keep you current.", blog(BLOG_CHECK_1)) == []


# ---------------------------------------------------------------- FR-19 · banned words


def test_fr19_cutting_edge_and_adr_are_red():
    [cutting_edge] = sentence_checks("FR-19", "Our cutting-edge pricing does the work.", blog(BLOG_CHECK_1))
    [adr] = sentence_checks("FR-19", "Keep your ADR healthy on quiet nights.", blog(BLOG_CHECK_1))

    assert cutting_edge.status is RED and cutting_edge.span == "cutting-edge"
    assert adr.status is RED and adr.span == "ADR"


def test_fr19_banned_words_match_whole_words_only():
    assert sentence_checks("FR-19", "Check the address on your invoices.", blog(BLOG_CHECK_1)) == []


def test_fr19_a_banned_word_with_an_english_ending_is_red():
    knowledge = kit_knowledge()
    knowledge.claims.banned_words += [
        BannedWord(word="skyrocket", source=AssetRole.RULES),
        BannedWord(word="leverage", source=AssetRole.RULES),
    ]
    for sentence, span in (
        ("Your bookings keep skyrocketing.", "skyrocketing"),
        ("We leveraged local events.", "leveraged"),
        ("Two game-changers for your week.", "game-changers"),
        ("Fewer ADRs to track.", "ADRs"),
    ):
        draft, index = with_sentence(sentence, blog(BLOG_CHECK_1))
        [check] = checks_of(run_checks(draft, knowledge), "FR-19", index=index)
        assert check.status is RED and check.span == span, sentence


def test_fr19_an_ending_never_makes_a_word_inside_another_word():
    knowledge = kit_knowledge()
    knowledge.claims.banned_words.append(BannedWord(word="OTA", source=AssetRole.BRIEF))
    draft, index = with_sentence("Notably, quotas and yielding hotels are fine.", blog(BLOG_CHECK_1))

    assert [c.span for c in checks_of(run_checks(draft, knowledge), "FR-19", index=index)] == ["yielding"]


def test_fr19_a_hyphen_and_a_space_count_as_the_same():
    [check] = sentence_checks("FR-19", "Our cutting edge pricing does the work.", blog(BLOG_CHECK_1))

    assert check.status is RED and check.span == "cutting edge"


def test_fr19_an_invisible_character_inside_a_banned_word_does_not_hide_it():
    for invisible in (SOFT_HYPHEN, ZERO_WIDTH_SPACE):
        [check] = sentence_checks("FR-19", f"Our cutting{invisible}edge pricing does the work.", blog(BLOG_CHECK_1))
        assert check.status is RED, repr(invisible)


def test_fr19_a_banned_word_in_the_sign_off_is_red():
    draft = example_draft()
    draft.sign_off = "Cutting-edge regards"

    [check] = checks_of(run_checks(draft, kit_knowledge(sign_off="")), "FR-19", part="sign_off")

    assert check.status is RED and check.span == "Cutting-edge"


# ---------------------------------------------------------------- FR-20 · the re-check


def test_fr20_the_example_draft_is_blocked_only_by_its_product_fact_claim():
    [blocking] = run_checks(example_draft()).blocking()

    assert blocking.requirement == "FR-18" and blocking.index == APPROVAL_MODE_INDEX


def test_fr20_the_overdue_brief_warning_does_not_block():
    result = run_checks(example_draft())  # the kit's brief: last updated 14 August 2026, reviewed quarterly

    [warning] = checks_of(result, "FR-04")
    assert warning.status is WARNING and warning.part == "draft"
    assert "Positioning brief: Independents, Pricing Manager" in warning.reason
    assert "quarterly" in warning.reason and BRIEF_OWNER in warning.reason
    assert BRIEF_OWNER in warning.next_step
    assert warning not in result.blocking()


def test_fr20_a_source_that_is_due_or_current_gives_no_warning():
    for status in (Freshness.DUE, Freshness.CURRENT, Freshness.UNKNOWN):
        knowledge = kit_knowledge()
        knowledge.sources[0].status = status

        assert checks_of(run_checks(example_draft(), knowledge), "FR-04") == [], status


def test_fr20_every_overdue_source_is_named_and_one_without_an_owner_says_so():
    knowledge = kit_knowledge()
    rules = knowledge.sources[1]
    rules.status, rules.review_rhythm, rules.last_updated = Freshness.OVERDUE, "monthly", dt.date(2026, 9, 1)

    warnings = checks_of(run_checks(example_draft(), knowledge), "FR-04")

    assert [w.status for w in warnings] == [WARNING, WARNING]
    assert "Email writing rules" in warnings[1].reason and "no owner" in warnings[1].reason
    assert "1 September 2026" in warnings[1].reason and "monthly" in warnings[1].reason


def test_fr20_checks_rerun_on_the_kit_in_under_half_a_second():
    draft = example_draft()
    run_checks(draft)  # the kit's files are read once by the test helper, outside the budget

    started = time.perf_counter()
    run_checks(draft)
    elapsed = time.perf_counter() - started

    assert elapsed < 0.5, f"{elapsed:.3f} s"


def test_fr20_an_edited_sentence_gets_new_check_ids_and_its_approval_no_longer_covers_it():
    draft = example_draft()
    [claim] = run_checks(draft).blocking()
    approved = frozenset({claim.id})
    assert run_checks(draft).blocking(approved) == []  # same text, same id: the approval holds

    draft.body[APPROVAL_MODE_INDEX].text = draft.body[APPROVAL_MODE_INDEX].text.replace("one click", "a click")
    [reopened] = run_checks(draft).blocking(approved)

    assert reopened.id != claim.id and reopened.index == APPROVAL_MODE_INDEX


def test_fr20_two_identical_sentences_get_their_own_ids_and_their_own_approvals():
    # the body index is part of the id: approving one sentence does not approve its twin
    draft = example_draft()
    draft.body.append(draft.body[APPROVAL_MODE_INDEX].model_copy(deep=True))
    first, second = checks_of(run_checks(draft), "FR-18")

    assert first.span == second.span and first.id != second.id
    assert [c for c in run_checks(draft).blocking(frozenset({first.id})) if c.requirement == "FR-18"] == [second]


def test_fr20_parts_that_were_not_edited_keep_their_check_ids():
    draft = example_draft()
    before = {(c.index, c.span): c.id for c in checks_of(run_checks(draft), "FR-16", part="body")}

    draft.body[0].text = "Pricing your rooms should not eat your week."
    after = {(c.index, c.span): c.id for c in checks_of(run_checks(draft), "FR-16", part="body")}

    assert before == after


def test_fr20_check_ids_are_unique_and_every_check_that_is_not_green_says_what_to_do():
    draft, _ = with_sentence(
        "We guarantee a cutting-edge 25% uplift, coming in Q1, unlike RateWise.", "call_999", blog(BLOG_CHECK_1)
    )
    checks = run_checks(draft).checks

    assert len({check.id for check in checks}) == len(checks)
    for check in checks:
        assert check.reason
        assert check.status is GREEN or check.next_step, check
