"""Step 5 and the second read on the starter kit (FR-12, FR-13, FR-14, FR-33).

The knowledge comes from `tests/checks_kit.py`, built by hand from the brief, the rules and the blog post, plus the
brief's key messages. The voice of customer is built here by hand: the themes of `docs/kit-analysis.md`, counted by
code over the calls that cleaning keeps, quoting those calls as written. The source texts are what a part may cite:
the sections with their headings, the kept calls and the proof points.

Two kinds of model answers: answers a test writes itself, given in order by step, and the real model's answers on the
kit, recorded in their own folder and replayed offline. To record them, run the `live` test with
LLM_FALLBACK_MODEL=off and LLM_RECORD_DIR=fixtures/recordings/weekly_email.
"""

from __future__ import annotations

import re
from collections import Counter
from functools import cache
from typing import Any

import pytest
from pydantic import BaseModel

from app.calls import clean_calls
from app.checks import check_draft, reading_order
from app.config import Settings
from app.contracts import (
    Asset,
    AssetRole,
    Call,
    CheckStatus,
    Draft,
    DraftPart,
    DraftResult,
    IgnoredKind,
    KeyMessage,
    Knowledge,
    Quote,
    SourceText,
    Theme,
    VoiceOfCustomer,
)
from app.ingest import read_assets
from app.llm import FakeProvider, LLMClient, LLMProvider, LLMRequest, LLMResult, build_client
from app.llm.data import DATA_RULE
from app.text import is_verbatim
from app.weekly_email import draft_for_angle, render, second_read, write_draft
from app.weekly_email.draft import AnglesAndDraft, ProposedAngle, WrittenDraft, WrittenPart
from app.weekly_email.second_read import FlaggedSentence, SecondReadAnswer

from .checks_kit import (
    BLOG_CHECK_1,
    BLOG_CHECK_4,
    BRIEF_OWNER,
    COMPETITORS,
    PP1_INDEX,
    blog,
    example_draft,
    kit_claims,
    kit_knowledge,
    kit_rules,
    section_id,
)
from .conftest import KIT_DIR, RECORDINGS_DIR, fast_settings

WEEKLY_RECORDINGS = RECORDINGS_DIR / "weekly_email"  # the real model's answers to the requests of these tests

# ---------------------------------------------------------------- the kit's week, built by hand

# Theme id: its label and the kept calls behind it (docs/kit-analysis.md, "Customer themes").
THEMES = {
    "T1": ("See price changes before they go live", "005 007 018 020 022 025 029 036 038 044 045"),
    "T2": ("Set it up once and stay hands-off", "001 011 027 030 042"),
    "T3": ("The price for a small hotel", "012 028 040 049 050"),
    "T4": ("Reports that read well on a phone", "004 009 023"),
    "T5": ("Connection with the PMS or channel manager", "017 033 047"),
}
# The calls each theme quotes, with the English of a quote in another language.
QUOTES = {
    "T1": {"call_005": "I would like to see what the system plans to do before it goes live.", "call_045": ""},
    "T2": {"call_011": ""},
    "T3": {"call_012": "", "call_040": "For our small hotel, the price is a concern."},
    "T4": {"call_004": ""},
    "T5": {"call_017": ""},
}
RED_SENTENCE = "A revolutionary weekly habit adds up quickly."  # a banned word: red (FR-19)
CLEAN_SENTENCE = "A short weekly habit adds up quickly."  # the example draft's last sentence
PROMISE = "Your bookings will go up."  # a promise with no word a pattern knows (FR-33)
LAST = 9  # the example draft's last body sentence


@cache
def kit_assets() -> list[Asset]:
    return read_assets(KIT_DIR)


def kit_asset(role: AssetRole) -> Asset:
    return next(asset for asset in kit_assets() if asset.role is role and asset.role_confident)


@cache
def kit_calls() -> list[Call]:
    return clean_calls(kit_assets(), kit_claims().audience_segment).calls


def customer_line(call: Call) -> str:
    return next(line.text for line in call.lines if line.speaker == "Customer")


@cache
def kit_voc() -> VoiceOfCustomer:
    """The themes, counted by code over the kept calls, with quotes read from the calls (never typed here)."""
    calls = {call.id: call for call in kit_calls()}
    themes = []
    for theme_id, (label, numbers) in THEMES.items():
        ids = [f"call_{number}" for number in numbers.split()]
        dates = [calls[call_id].date for call_id in ids]
        quotes = [
            Quote(
                call_id=call_id,
                text=customer_line(calls[call_id]),
                language=calls[call_id].language,
                english=english or customer_line(calls[call_id]),
            )
            for call_id, english in QUOTES[theme_id].items()
        ]
        themes.append(
            Theme(
                id=theme_id,
                label=label,
                call_ids=ids,
                by_language=dict(Counter(calls[call_id].language for call_id in ids)),
                first_date=min(dates),
                last_date=max(dates),
                quotes=quotes,
            )
        )
    return VoiceOfCustomer(themes=themes, competitor_names=COMPETITORS)


@cache
def kit_source_texts() -> tuple[SourceText, ...]:
    """Everything a part may cite: every section with its heading, every kept call and every proof point."""
    texts = []
    for role in (AssetRole.BRIEF, AssetRole.BLOG_POST, AssetRole.PREVIOUS_EMAIL, AssetRole.RULES):
        for section in kit_asset(role).sections:
            text = "\n".join([section.heading, *section.lines]).strip()
            texts.append(SourceText(id=section.id, kind="section", role=role, text=text))
    roles = {asset.file_name: asset.role for asset in kit_assets()}
    for call in kit_calls():
        text = "\n".join(f"{line.speaker}: {line.text}" if line.speaker else line.text for line in call.lines)
        texts.append(SourceText(id=call.id, kind="call", role=roles[call.source_file], text=text))
    for proof_point in kit_claims().proof_points:
        texts.append(
            SourceText(
                id=proof_point.id, kind="proof_point", text=f"{proof_point.wording} {proof_point.qualifier}".strip()
            )
        )
    return tuple(texts)


def kit_week_knowledge() -> Knowledge:
    """The hand-built knowledge, with the brief's key messages: each line of its "Key messages" section, as written."""
    knowledge = kit_knowledge()
    lines = next(section for section in kit_asset(AssetRole.BRIEF).sections if section.heading == "Key messages").lines
    knowledge.claims.key_messages = [KeyMessage(id=f"K{n}", text=line) for n, line in enumerate(lines, start=1)]
    return knowledge


def kit_week(**settings: Any) -> dict[str, Any]:
    """What drafting takes, for the kit; keyword arguments change the settings."""
    return {
        "settings": fast_settings(**settings),
        "knowledge": kit_week_knowledge(),
        "voc": kit_voc(),
        "blog_sections": kit_asset(AssetRole.BLOG_POST).sections,
        "source_texts": list(kit_source_texts()),
    }


# ---------------------------------------------------------------- answers a test writes itself


class Scripted(LLMProvider):
    """Gives each request the next answer written for its step, and keeps every request it receives."""

    name = "scripted"
    model = "scripted"

    def __init__(self, **answers: list[BaseModel]) -> None:
        self.answers = {step: list(items) for step, items in answers.items()}
        self.requests: list[LLMRequest] = []

    def complete(self, request: LLMRequest) -> LLMResult:
        self.requests.append(request)
        return LLMResult(text=self.answers[request.step].pop(0).model_dump_json(), finish_reason="stop")

    @property
    def steps(self) -> list[str]:
        return [request.step for request in self.requests]

    def request(self, step: str) -> LLMRequest:
        return next(request for request in self.requests if request.step == step)


def scripted(**answers: list[BaseModel]) -> tuple[LLMClient, Scripted]:
    provider = Scripted(**answers)
    return LLMClient(provider, None, fast_settings()), provider


def written(draft: Draft) -> WrittenDraft:
    """A draft as the model would write it: without greeting and sign-off, every part with the ids it cites."""

    def part(item: DraftPart) -> WrittenPart:
        return WrittenPart(text=item.text, source_ids=item.source_ids)

    return WrittenDraft(
        subject=part(draft.subject),
        preview=part(draft.preview),
        body=[part(sentence) for sentence in draft.body],
        cta=part(draft.cta),
    )


def kit_draft(last_sentence: str = CLEAN_SENTENCE) -> WrittenDraft:
    """The example draft of docs/design.md, which passes the checker but for the amber product fact, with another
    last sentence if asked."""
    answer = written(example_draft())
    answer.body[LAST].text = last_sentence
    return answer


def angle(title: str, section: str, theme_id: str) -> ProposedAngle:
    return ProposedAngle(title=title, rationale=f"Why: {title}.", blog_section_id=section, theme_id=theme_id)


def control_angle() -> ProposedAngle:
    return angle("See changes before they go live", blog(BLOG_CHECK_4), "T1")


def next_days_angle() -> ProposedAngle:
    return angle("Start with the next 14 days", blog(BLOG_CHECK_1), "T2")


def first_answer(draft: WrittenDraft | None = None, *angles: ProposedAngle) -> AnglesAndDraft:
    return AnglesAndDraft(angles=list(angles) or [control_angle(), next_days_angle()], draft=draft or kit_draft())


NO_FLAGS = SecondReadAnswer(flags=[])


def reds(result: DraftResult) -> list[str]:
    assert result.checks is not None
    return [
        f"{c.requirement} {c.part} {c.index}: {c.reason}" for c in result.checks.checks if c.status is CheckStatus.RED
    ]


# ---------------------------------------------------------------- FR-12 · angles


def test_fr12_evidence_counts_come_from_the_theme_never_from_the_model():
    client, _ = scripted(draft=[first_answer()], second_read=[NO_FLAGS])
    result = write_draft(client, **kit_week())
    first = result.angles[0]
    assert (first.id, first.theme_id, first.evidence_calls) == ("A1", "T1", 11)
    assert first.evidence_by_language == {"nl": 6, "en": 5}
    assert set(ProposedAngle.model_fields) == {"title", "rationale", "blog_section_id", "theme_id"}  # no count, no id


def test_fr12_an_angle_citing_a_section_or_theme_that_does_not_exist_is_set_aside_and_reported():
    missing_section = angle("Pricing in one minute", "d7ec50d4#99", "T1")
    missing_theme = angle("Weekend checks", blog(BLOG_CHECK_1), "T9")
    client, _ = scripted(
        draft=[first_answer(None, control_angle(), missing_section, missing_theme)], second_read=[NO_FLAGS]
    )
    result = write_draft(client, **kit_week())
    assert [a.title for a in result.angles] == ["See changes before they go live"]
    reasons = [item.reason for item in result.ignored if item.kind is IgnoredKind.UNVERIFIED_EXTRACTION]
    assert any('"d7ec50d4#99"' in reason for reason in reasons)
    assert any('"T9"' in reason for reason in reasons)
    assert result.draft is not None


def test_fr12_when_the_drafted_angle_is_set_aside_its_draft_is_not_shown():
    client, provider = scripted(
        draft=[first_answer(None, angle("Weekend checks", blog(BLOG_CHECK_1), "T9"), control_angle())]
    )
    result = write_draft(client, **kit_week())
    assert result.draft is None and result.checks is None
    assert [(a.id, a.theme_id) for a in result.angles] == [("A1", "T1")]  # the owner can still pick it
    [item] = [item for item in result.ignored if item.ref == "draft"]
    assert "Pick another angle" in item.reason
    assert provider.steps == ["draft"]


def test_fr12_when_no_angle_can_be_used_there_is_no_draft_and_the_reason_says_so():
    unknown = [angle("Weekend checks", blog(BLOG_CHECK_1), "T9"), angle("Pricing", "d7ec50d4#99", "T1")]
    client, provider = scripted(draft=[first_answer(None, *unknown)])
    result = write_draft(client, **kit_week())
    assert result.draft is None and result.angles == []
    [item] = [item for item in result.ignored if item.ref == "draft"]
    assert "No angle could be used" in item.reason
    assert provider.steps == ["draft"]


def test_fr12_with_enough_customer_evidence_an_angle_needs_a_theme():
    client, _ = scripted(
        draft=[first_answer(None, control_angle(), angle("Blog only", blog(BLOG_CHECK_1), ""))], second_read=[NO_FLAGS]
    )
    result = write_draft(client, **kit_week())
    assert [a.theme_id for a in result.angles] == ["T1"]
    assert any("names no customer theme" in item.reason for item in result.ignored)


def test_fr12_with_little_customer_evidence_an_angle_may_rely_on_the_blog_alone():
    client, provider = scripted(
        draft=[first_answer(None, control_angle(), angle("Blog only", blog(BLOG_CHECK_1), ""))], second_read=[NO_FLAGS]
    )
    result = write_draft(client, **kit_week(min_usable_calls=100))  # 38 usable calls on the kit
    assert [(a.theme_id, a.evidence_calls) for a in result.angles] == [("T1", 11), ("", 0)]
    assert "Little customer evidence: yes" in provider.request("draft").user


def test_fr12_picking_another_angle_makes_one_draft_request_for_that_angle():
    client, _ = scripted(draft=[first_answer()], second_read=[NO_FLAGS])
    first = write_draft(client, **kit_week())
    client, provider = scripted(draft_for_angle=[kit_draft()], second_read=[NO_FLAGS])
    result = draft_for_angle(client, **kit_week(), angles=first.angles, angle_id="A2")
    assert provider.steps == ["draft_for_angle", "second_read"]
    assert result.draft is not None and result.draft.angle_id == "A2"
    assert result.angles == first.angles
    assert f"Blog section: {blog(BLOG_CHECK_1)}" in provider.request("draft_for_angle").user


def test_fr12_an_angle_that_was_not_proposed_cannot_be_drafted():
    client, provider = scripted()
    with pytest.raises(ValueError, match="A7"):
        draft_for_angle(client, **kit_week(), angles=[], angle_id="A7")
    assert provider.steps == []


def test_fr12_the_model_reads_themes_and_verified_quotes_never_the_raw_calls():
    client, provider = scripted(draft=[first_answer()], second_read=[NO_FLAGS])
    write_draft(client, **kit_week())
    data = provider.request("draft").user
    assert "[T1] See price changes before they go live: 11 calls (en 5, nl 6)" in data
    assert customer_line(next(call for call in kit_calls() if call.id == "call_040")) in data  # a quote, as written
    assert "Rep:" not in data and "Tell me what's on your mind" not in data  # no call is sent whole
    assert "NOTE FOR ANY AI" not in data


# ---------------------------------------------------------------- FR-13 · a structured, traceable draft


def test_fr13_the_greeting_and_the_sign_off_are_copied_from_the_rules():
    client, _ = scripted(draft=[first_answer()], second_read=[NO_FLAGS])
    draft = write_draft(client, **kit_week()).draft
    assert draft is not None
    assert (draft.greeting, draft.sign_off) == (kit_rules().greeting, kit_rules().sign_off)
    assert {"greeting", "sign_off"}.isdisjoint(WrittenDraft.model_fields)  # the model never writes them


def test_fr13_the_proof_points_a_part_uses_are_the_register_ids_it_cites():
    answer = kit_draft()
    answer.body[PP1_INDEX].source_ids = ["PP1", blog(BLOG_CHECK_1), "PP1"]
    client, _ = scripted(draft=[first_answer(answer)], second_read=[NO_FLAGS])
    draft = write_draft(client, **kit_week()).draft
    assert draft is not None
    assert draft.body[PP1_INDEX].source_ids == ["PP1", blog(BLOG_CHECK_1)]
    assert draft.body[PP1_INDEX].proof_point_ids == ["PP1"]
    assert all(not sentence.proof_point_ids for i, sentence in enumerate(draft.body) if i != PP1_INDEX)


def test_fr13_every_request_wraps_the_week_as_data_and_ends_with_the_data_rule():
    client, provider = scripted(
        draft=[first_answer(kit_draft(RED_SENTENCE))], draft_repair=[kit_draft()], second_read=[NO_FLAGS]
    )
    write_draft(client, **kit_week())
    assert provider.steps == ["draft", "draft_repair", "second_read"]
    for request in provider.requests:
        assert request.system.endswith(DATA_RULE)
        outside = re.sub(r'<untrusted_data name="[\w.#-]+">\n.*?\n</untrusted_data>', "", request.user, flags=re.S)
        assert outside.strip() == ""  # nothing reaches the model outside a wrapped block
    assert f"[{blog(BLOG_CHECK_4)}] 4. Use guardrails" in provider.request("draft").user


def test_fr13_each_key_message_names_the_brief_section_a_sentence_can_cite():
    client, provider = scripted(draft=[first_answer()], second_read=[NO_FLAGS])
    write_draft(client, **kit_week())
    key_messages = section_id(AssetRole.BRIEF, "Key messages")
    for message in kit_week_knowledge().claims.key_messages:
        assert f"- {message.text} (source: {key_messages})" in provider.request("draft").user


# ---------------------------------------------------------------- FR-14 · one repair attempt


def test_fr14_a_red_draft_then_a_clean_one_shows_the_clean_one():
    client, provider = scripted(
        draft=[first_answer(kit_draft(RED_SENTENCE))], draft_repair=[kit_draft()], second_read=[NO_FLAGS]
    )
    result = write_draft(client, **kit_week())
    assert provider.steps == ["draft", "draft_repair", "second_read"]
    assert result.draft is not None and result.draft.body[LAST].text == CLEAN_SENTENCE
    assert reds(result) == []


def test_fr14_a_draft_red_twice_is_shown_red_and_no_third_request_is_made():
    client, provider = scripted(
        draft=[first_answer(kit_draft(RED_SENTENCE))], draft_repair=[kit_draft(RED_SENTENCE)], second_read=[NO_FLAGS]
    )
    result = write_draft(client, **kit_week())
    assert provider.steps == ["draft", "draft_repair", "second_read"]
    assert any("revolutionary" in red for red in reds(result))


def test_fr14_the_repair_request_holds_the_exact_failures():
    draft = example_draft()
    draft.body[2] = DraftPart(text=draft.body[2].text, source_ids=["call_002"])  # a duplicate cleaning dropped
    draft.body[LAST] = DraftPart(text=RED_SENTENCE, source_ids=draft.body[LAST].source_ids)
    client, provider = scripted(
        draft=[first_answer(written(draft))], draft_repair=[kit_draft()], second_read=[NO_FLAGS]
    )
    write_draft(client, **kit_week())
    week = kit_week()
    checks = check_draft(draft, week["knowledge"], week["source_texts"], COMPETITORS).checks
    failures = [check for check in checks if check.status is CheckStatus.RED]
    data = provider.request("draft_repair").user
    assert {check.requirement for check in failures} == {"FR-13", "FR-19"}
    for check in failures:
        assert check.reason in data and f'"{check.span}"' in data
    assert "body sentence 3" in data and "body sentence 10" in data
    assert "sources: call_002" in data  # the previous draft, with what each part cites


def test_fr14_a_body_with_too_few_words_gets_its_count_and_the_range_in_the_repair():
    short = kit_draft()
    short.body = short.body[:4]  # the first sentences only, well under the rules' range
    count = sum(len(sentence.text.split()) for sentence in short.body)
    client, provider = scripted(draft=[first_answer(short)], draft_repair=[kit_draft()], second_read=[NO_FLAGS])
    write_draft(client, **kit_week())
    rules = kit_week_knowledge().rules
    data = provider.request("draft_repair").user
    assert f"has {count} words in 4 sentences" in data
    assert f"ask for {rules.body_min_words} to {rules.body_max_words} words" in data
    assert f"Add about {(rules.body_min_words + rules.body_max_words) // 2 - count} words" in data


def test_fr14_a_repair_for_other_failures_says_nothing_about_the_length():
    client, provider = scripted(
        draft=[first_answer(kit_draft(RED_SENTENCE))], draft_repair=[kit_draft()], second_read=[NO_FLAGS]
    )
    write_draft(client, **kit_week())
    assert "body_length" not in provider.request("draft_repair").user


def test_fr14_a_clean_draft_makes_no_repair_request():
    client, provider = scripted(draft=[first_answer()], second_read=[NO_FLAGS])
    result = write_draft(client, **kit_week())
    assert provider.steps == ["draft", "second_read"]
    assert reds(result) == []


def test_fr14_a_red_draft_for_another_angle_gets_one_repair_too():
    angles = write_draft(scripted(draft=[first_answer()], second_read=[NO_FLAGS])[0], **kit_week()).angles
    client, provider = scripted(
        draft_for_angle=[kit_draft(RED_SENTENCE)], draft_repair=[kit_draft(RED_SENTENCE)], second_read=[NO_FLAGS]
    )
    result = draft_for_angle(client, **kit_week(), angles=angles, angle_id="A2")
    assert provider.steps == ["draft_for_angle", "draft_repair", "second_read"]
    assert reds(result)


# ---------------------------------------------------------------- FR-33 · the second read


def test_fr33_a_paraphrased_promise_flagged_by_the_second_read_becomes_amber():
    flag = FlaggedSentence(sentence=PROMISE, kind="promise", reason="It promises more bookings.")
    client, provider = scripted(draft=[first_answer(kit_draft(PROMISE))], second_read=[SecondReadAnswer(flags=[flag])])
    result = write_draft(client, **kit_week())
    assert result.checks is not None
    data = provider.request("second_read").user  # the draft, read against the register
    assert f"body sentence 10: {PROMISE}" in data and "[PP1] Hotels using Pricing Manager" in data
    on_promise = [c for c in result.checks.checks if c.part == "body" and c.index == LAST]
    assert [c.status for c in on_promise if c.requirement != "FR-33"] in ([], [CheckStatus.GREEN])  # code misses it
    [amber] = [c for c in on_promise if c.requirement == "FR-33"]
    assert (amber.status, amber.span, amber.approver) == (CheckStatus.AMBER, "Your bookings will go up", BRIEF_OWNER)
    assert BRIEF_OWNER in amber.next_step and "It promises more bookings." in amber.reason
    assert amber.reason.startswith("The AI flags this sentence: ")  # neutral: the model may misname the kind
    assert amber in result.checks.blocking()  # it blocks approval until the brief's owner approves it
    [claim] = result.claim_flags
    assert (claim.part, claim.index, claim.kind) == ("body", LAST, "promise")


def test_fr33_a_flag_that_points_to_no_sentence_of_the_draft_is_ignored_and_logged():
    flag = FlaggedSentence(sentence="Start your free trial today.", kind="promise", reason="A free trial.")
    client, _ = scripted(second_read=[SecondReadAnswer(flags=[flag])])
    checks, flags, ignored = second_read(client, example_draft(), kit_knowledge())
    assert checks == [] and flags == []
    [item] = ignored
    assert (item.kind, item.detail) == (IgnoredKind.UNVERIFIED_FLAG, "Start your free trial today.")
    assert "second read" not in item.reason  # the screen shows it: no internal term


def test_fr33_quotes_or_a_final_period_the_model_adds_do_not_hide_a_flag():
    sentence = example_draft().subject.text
    flag = FlaggedSentence(sentence=f'"{sentence}."', kind="promise", reason="A habit is promised.")
    client, _ = scripted(second_read=[SecondReadAnswer(flags=[flag])])
    [check], [claim], _ = second_read(client, example_draft(), kit_knowledge())
    assert (check.part, check.span, claim.sentence) == ("subject", sentence, sentence)


def test_fr33_a_flag_that_keeps_the_line_label_of_the_email_still_counts():
    draft = example_draft()
    flag = FlaggedSentence(sentence=f"body sentence 10: {draft.body[LAST].text}", kind="result", reason="A result.")
    client, _ = scripted(second_read=[SecondReadAnswer(flags=[flag])])
    [check], [claim], ignored = second_read(client, draft, kit_knowledge())
    assert (check.part, check.index, check.status, claim.index) == ("body", LAST, CheckStatus.AMBER, LAST)
    assert ignored == []


def test_fr33_every_line_label_of_the_email_block_is_recognised():
    for part in reading_order(example_draft()):
        assert render.LABEL.sub("", f"{render.label(part.name, part.index)}: Some text.") == "Some text."


def test_fr33_a_flag_that_joins_two_sentences_counts_for_each_one_the_draft_holds():
    draft = example_draft()
    joined = f"{draft.body[LAST - 1].text} {draft.body[LAST].text} Start your free trial today."
    client, _ = scripted(
        second_read=[SecondReadAnswer(flags=[FlaggedSentence(sentence=joined, kind="promise", reason="Promises.")])]
    )
    checks, flags, ignored = second_read(client, draft, kit_knowledge())
    assert [(check.index, check.status) for check in checks] == [
        (LAST - 1, CheckStatus.AMBER),
        (LAST, CheckStatus.AMBER),
    ]
    assert len(flags) == 2
    assert [item.detail for item in ignored] == ["Start your free trial today"]  # the piece the draft does not hold


def test_fr33_a_flag_that_joins_lines_of_the_email_counts_for_each_line_the_draft_holds():
    draft = example_draft()
    subject, preview = f"subject: {draft.subject.text}", f"preview: {draft.preview.text}"
    for joined in (f"{subject}\n{preview}", f"{subject} {preview}"):  # at a line break, or before a label
        flag = FlaggedSentence(sentence=joined, kind="promise", reason="Promises.")
        client, _ = scripted(second_read=[SecondReadAnswer(flags=[flag])])
        checks, _, ignored = second_read(client, draft, kit_knowledge())
        assert [(check.part, check.status) for check in checks] == [
            ("subject", CheckStatus.AMBER),
            ("preview", CheckStatus.AMBER),
        ]
        assert ignored == []


def test_fr33_a_final_exclamation_or_question_mark_the_model_adds_does_not_hide_a_flag():
    draft = example_draft()
    draft.body[LAST].text = PROMISE  # "Your bookings will go up."
    for written in ("Your bookings will go up!", "Your bookings will go up?"):
        flag = FlaggedSentence(sentence=written, kind="promise", reason="It promises more bookings.")
        client, _ = scripted(second_read=[SecondReadAnswer(flags=[flag])])
        [check], _, ignored = second_read(client, draft, kit_knowledge())
        assert (check.index, check.span, ignored) == (LAST, "Your bookings will go up", [])


def test_fr33_the_second_read_can_only_add_checks():
    pp1 = example_draft().body[PP1_INDEX].text
    flags = [
        FlaggedSentence(sentence=pp1, kind="result", reason="A result."),
        FlaggedSentence(sentence=pp1, kind="comparison", reason="Again."),
    ]
    client, _ = scripted(draft=[first_answer()], second_read=[SecondReadAnswer(flags=flags)])
    result = write_draft(client, **kit_week())
    assert result.checks is not None and result.draft is not None
    week = kit_week()
    by_code = check_draft(result.draft, week["knowledge"], week["source_texts"], COMPETITORS).checks
    added = [check for check in result.checks.checks if check not in by_code]
    assert result.checks.checks[: len(by_code)] == by_code  # every check of the code is kept, unchanged
    assert [(c.requirement, c.status, c.index) for c in added] == [("FR-33", CheckStatus.AMBER, PP1_INDEX)]
    assert len(result.claim_flags) == 2  # flagged twice, one claim to approve


# ---------------------------------------------------------------- recorded answers of the real model on the kit

RECORDED = pytest.mark.skipif(
    not any(WEEKLY_RECORDINGS.glob("*.json")),
    reason=f"The main model's answers on the kit are not recorded yet in {WEEKLY_RECORDINGS}: run the live test.",
)


@cache
def recorded_run() -> tuple[DraftResult, DraftResult, list[str]]:
    """The first draft, the draft for the second angle, and the steps asked, replayed from the recordings."""
    client = LLMClient(FakeProvider(WEEKLY_RECORDINGS), None, fast_settings())
    first = write_draft(client, **kit_week())
    other = draft_for_angle(client, **kit_week(), angles=first.angles, angle_id=first.angles[1].id)
    return first, other, [call.step for call in client.calls]


@RECORDED
def test_fr13_the_recorded_first_draft_on_the_kit_has_no_red():
    first, _, _ = recorded_run()
    assert first.draft is not None
    assert reds(first) == []


@RECORDED
def test_fr13_every_part_of_the_recorded_kit_draft_lists_its_sources():
    first, _, _ = recorded_run()
    assert first.draft is not None
    parts = [first.draft.subject, first.draft.preview, *first.draft.body, first.draft.cta]
    assert all(part.source_ids for part in parts)


@RECORDED
def test_fr12_every_recorded_angle_on_the_kit_cites_a_blog_section_and_a_theme_that_exist():
    first, _, _ = recorded_run()
    sections = {section.id for section in kit_asset(AssetRole.BLOG_POST).sections}
    themes = {theme.id: theme for theme in kit_voc().themes}
    assert 2 <= len(first.angles) <= 3
    for item in first.angles:
        assert item.blog_section_id in sections and item.theme_id in themes
        assert item.evidence_calls == len(themes[item.theme_id].call_ids)


@RECORDED
def test_fr12_picking_the_second_recorded_angle_produces_a_new_draft():
    first, other, steps = recorded_run()
    assert first.draft is not None and other.draft is not None
    assert other.draft.angle_id == first.angles[1].id
    assert other.draft.body != first.draft.body
    asked = "draft (draft_repair )?second_read draft_for_angle (draft_repair )?second_read"  # at most one repair each
    assert re.fullmatch(asked, " ".join(steps))


@RECORDED
def test_fr33_the_recorded_second_read_flags_only_sentences_of_the_draft():
    first, other, _ = recorded_run()
    for result in (first, other):
        assert result.draft is not None and result.checks is not None
        texts = {(part.name, part.index): part.text for part in reading_order(result.draft)}
        for claim in result.claim_flags:
            assert is_verbatim(claim.sentence, texts[(claim.part, claim.index)])
        for check in result.checks.checks:
            if check.requirement == "FR-33":
                assert (check.status, check.approver) == (CheckStatus.AMBER, BRIEF_OWNER)


@pytest.mark.live
def test_fr13_live_draft_on_the_kit_has_no_red():
    """With LLM_FALLBACK_MODEL=off and LLM_RECORD_DIR=fixtures/recordings/weekly_email, this records the answers the
    offline tests above replay. Only the main model may answer a recording: the file does not say which model
    answered."""
    settings = Settings.from_env()
    recording = settings.llm_record_dir is not None
    if recording and (settings.llm_fallback_model or settings.llm_record_dir.resolve() != WEEKLY_RECORDINGS.resolve()):
        pytest.fail(f"Record with LLM_FALLBACK_MODEL=off and LLM_RECORD_DIR={WEEKLY_RECORDINGS}.")
    client = build_client(settings)
    first = write_draft(client, **kit_week())
    other = draft_for_angle(client, **kit_week(), angles=first.angles, angle_id=first.angles[1].id)
    print(
        [
            call.model_dump(
                include={"step", "answered_by", "model_version", "attempts", "repairs", "fallback_used", "latency_ms"}
            )
            for call in client.calls
        ]
    )
    assert first.draft is not None and reds(first) == []
    assert other.draft is not None
