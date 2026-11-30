"""FR-15 · Format checks on the kit, every limit taken from the rules (FR-03); a limit the rules do not set is not
checked."""

from __future__ import annotations

from app.contracts import CheckStatus

from .checks_kit import (
    PP1_INDEX,
    PP1_SENTENCE,
    checks_of,
    example_draft,
    kit_knowledge,
    part,
    previous_email_draft,
    run_checks,
)

GREEN, WARNING, RED = CheckStatus.GREEN, CheckStatus.WARNING, CheckStatus.RED
SMILE, ROCKET, ELLIPSIS = chr(0x1F642), chr(0x1F680), chr(0x2026)


def format_checks(draft, **rule_changes):
    return checks_of(run_checks(draft, kit_knowledge(**rule_changes)), "FR-15")


def test_fr15_the_example_draft_passes_every_format_check():
    checks = format_checks(example_draft())

    assert checks and all(check.status is GREEN for check in checks), [c.reason for c in checks]
    # subject and preview length, greeting, sign-off, body words, proof points and the button are each checked
    assert {check.part for check in checks} == {"subject", "preview", "greeting", "sign_off", "draft", "cta"}
    assert any("136 words" in check.reason for check in checks)


def test_fr15_a_body_sentence_that_does_not_end_like_a_sentence_is_a_warning():
    draft = example_draft()
    draft.body[2].text = "In approval mode, Pricing Manager suggests a change and gi"  # cut off
    draft.body[3].text = 'It says "check it."'  # a closing quote after the full stop is an ending
    draft.subject.text = "A Monday habit for your rates"  # neither the subject nor the button needs a full stop

    warnings = [check for check in format_checks(draft) if check.status is WARNING]

    assert [(check.part, check.index, check.reason) for check in warnings] == [
        ("body", 2, "Sentence 3 does not end like a sentence: check that it is complete.")
    ]


def test_fr15_a_draft_whose_button_has_no_link_is_a_warning():
    draft = example_draft().model_copy(update={"cta_url": ""})

    warnings = [check for check in format_checks(draft) if check.status is WARNING]

    assert [(check.part, check.reason) for check in warnings] == [
        ("cta", "The button has no link, so it exports as plain text: start the week again with its link.")
    ]
    assert not [c for c in run_checks(draft).blocking(frozenset()) if c.requirement == "FR-15"]  # it blocks nothing


def test_fr15_a_50_character_subject_is_red():
    draft = example_draft()
    draft.subject.text = "A Monday habit for your hotel rates, all year long"
    assert len(draft.subject.text) == 50

    [check] = [c for c in format_checks(draft) if c.part == "subject"]

    assert check.status is RED
    assert "50" in check.reason and "45" in check.reason
    assert check.span == draft.subject.text and check.next_step


def test_fr15_length_counts_characters_as_written():
    draft = example_draft()
    draft.subject.text = "A Monday habit for your hotel rates and more" + ELLIPSIS  # 45 characters; NFKC would make 47

    [check] = [c for c in format_checks(draft) if c.part == "subject"]

    assert check.status is GREEN and "45/45" in check.reason


def test_fr15_the_previous_email_body_fails_the_120_to_150_word_range():
    [check] = [c for c in format_checks(previous_email_draft()) if c.part == "draft" and "words" in c.reason]

    assert check.status is RED
    assert "101 words" in check.reason and "120" in check.reason and "150" in check.reason


def test_fr15_body_words_leave_out_the_greeting_the_button_and_the_sign_off():
    draft = example_draft()
    draft.cta.text = "Read the five checks before your next Monday morning coffee"

    [check] = [c for c in format_checks(draft) if c.part == "draft" and "words" in c.reason]

    assert "136 words" in check.reason


def test_fr15_a_subject_in_capitals_is_red_and_a_word_in_capitals_is_a_warning():
    draft = example_draft()
    draft.subject.text = "A MONDAY HABIT FOR YOUR RATES"
    [all_caps] = [c for c in format_checks(draft) if c.part == "subject" and c.status is not GREEN]

    draft.subject.text = "A Monday habit that SAVES you time"
    [one_word] = [c for c in format_checks(draft) if c.part == "subject" and c.status is not GREEN]

    assert all_caps.status is RED
    assert one_word.status is WARNING and one_word.span == "SAVES"


def test_fr15_an_invisible_character_cannot_split_a_word_in_capitals():
    draft = example_draft()
    draft.subject.text = f"A Monday habit that SA{chr(0x200B)}VES time"

    [check] = [c for c in format_checks(draft) if c.part == "subject" and c.status is not GREEN]

    assert check.status is WARNING and check.span == f"SA{chr(0x200B)}VES"


def test_fr15_more_emoji_than_the_rules_allow_is_red():
    draft = example_draft()
    draft.subject.text = f"A Monday habit {SMILE}"
    assert [c.status for c in format_checks(draft) if c.part == "subject"] == [GREEN]

    draft.subject.text = f"A Monday habit {SMILE}{ROCKET}"
    [check] = [c for c in format_checks(draft) if c.part == "subject" and c.status is not GREEN]

    assert check.status is RED and "2 emoji" in check.reason


def test_fr15_a_preview_longer_than_the_limit_or_repeating_the_subject_is_red():
    draft = example_draft()
    draft.preview.text = "A Monday habit for your hotel rates: five checks."
    [repeats] = [c for c in format_checks(draft) if c.part == "preview" and c.status is RED]

    draft.preview.text = "Five checks " * 8
    [too_long] = [c for c in format_checks(draft) if c.part == "preview" and c.status is RED]

    assert repeats.span == "A Monday habit for your hotel rates"
    assert "90" in too_long.reason


def test_fr15_greeting_and_sign_off_must_match_the_rules():
    draft = example_draft()
    draft.greeting = "Hello {{first_name}},"
    draft.sign_off = "Best,\nThe team"

    checks = {c.part: c for c in format_checks(draft) if c.part in ("greeting", "sign_off")}

    assert checks["greeting"].status is RED and "Hi {{first_name}}," in checks["greeting"].reason
    assert checks["sign_off"].status is RED


def test_fr15_line_breaks_and_a_final_period_do_not_change_the_sign_off():
    draft = example_draft()
    draft.sign_off = "Warm regards,\n\nThe Lighthouse team."

    [check] = [c for c in format_checks(draft) if c.part == "sign_off"]

    assert check.status is GREEN


def test_fr15_a_button_that_does_not_start_with_a_known_verb_is_a_warning():
    draft = example_draft()
    draft.cta.text = "Five checks for Monday"

    [check] = [c for c in format_checks(draft) if c.part == "cta"]

    assert check.status is WARNING and check.span == "Five"
    assert "check that the button starts with a verb" in check.next_step


def test_fr15_a_button_without_text_is_red():
    draft = example_draft()
    draft.cta.text = "  "

    [check] = [c for c in format_checks(draft) if c.part == "cta"]

    assert check.status is RED


def proof_point_check(draft):
    [check] = [c for c in format_checks(draft) if "proof point" in c.reason]
    return check


def test_fr15_the_draft_must_use_as_many_proof_points_as_the_rules_require():
    draft = example_draft()
    draft.body[0] = part("Rates update every night.", "PP3")  # a second proof point, used verbatim
    two = proof_point_check(draft)

    draft = example_draft()
    draft.body[PP1_INDEX] = part("A short weekly habit adds up quickly.")
    none = proof_point_check(draft)

    assert two.status is RED and two.span == ""  # nothing quoted: the reason names them
    assert "2 proof points: the brief's proof point 1, the brief's proof point 3;" in two.reason
    assert none.status is RED and "0 proof points" in none.reason


def test_fr15_a_proof_point_cited_but_not_used_is_not_counted():
    draft = example_draft()
    sentence = "Hotels that keep a short weekly routine tend to catch the costly mistakes in good time."
    draft.body[PP1_INDEX] = part(sentence, proof_point_ids=("PP1",))

    check = proof_point_check(draft)

    assert check.status is RED and "0 proof points" in check.reason


def test_fr15_a_proof_point_used_but_not_declared_is_counted():
    draft = example_draft()
    draft.body[PP1_INDEX] = part(PP1_SENTENCE)  # the approved wording and its qualifier, citing nothing

    check = proof_point_check(draft)

    assert check.status is GREEN and check.span == "" and check.reason.endswith(": the brief's proof point 1.")


def test_fr15_a_limit_the_rules_do_not_set_is_not_checked():
    draft = example_draft()
    draft.subject.text = "A Monday habit for your hotel rates that is far longer than any limit"

    checks = format_checks(
        draft, subject_max_chars=None, body_min_words=None, body_max_words=None, greeting="", sign_off=""
    )

    assert not [c for c in checks if c.part in ("subject", "greeting", "sign_off")]
    assert not [c for c in checks if "words" in c.reason]


def test_fr15_a_changed_limit_in_the_rules_changes_the_check():
    [check] = [c for c in format_checks(example_draft(), body_max_words=130) if "words" in c.reason]

    assert check.status is RED and "130" in check.reason


def test_fr15_a_one_word_body_is_counted_in_the_singular():
    draft = example_draft()
    draft.body = [draft.body[0].model_copy(update={"text": "Hello."})]

    [check] = [c for c in format_checks(draft) if c.reason.startswith("The body has")]

    assert check.status is RED and check.reason.startswith("The body has 1 word;")
