"""Step 2 · Compile the knowledge: every source shows its freshness and owner (FR-04).

Freshness is computed by code on the configured "as of" date; owner and rhythm come from the document, otherwise from
the sources configuration, otherwise there is no owner.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.contracts import AssetRole, Freshness, IgnoredKind, SignalKind
from app.knowledge.answer import KnowledgeAnswer
from app.knowledge.dates import next_review, read_date, read_rhythm
from app.knowledge.sources import freshness
from app.text import is_verbatim

from .test_knowledge import (
    compile_answer,
    compile_kit,
    edited,
    ignored_details,
    kit_assets,
    recorded_answer,
    text_of,
    with_line,
)
from .test_knowledge_rules import variant_answer, variant_assets

BRIEF_FILE = "01 Positioning brief, Independents.docx"


def overdue_signals(knowledge):
    return [signal for signal in knowledge.signals if signal.kind is SignalKind.SOURCE_OVERDUE]


def test_fr04_kit_brief_is_overdue_and_its_owner_gets_a_signal(tmp_path):
    knowledge = compile_kit(tmp_path)
    brief = knowledge.sources[0]

    assert (brief.role, brief.file_name, brief.version) == (AssetRole.BRIEF, BRIEF_FILE, "2.3")
    assert (brief.last_updated, brief.review_rhythm, brief.status) == (
        dt.date(2026, 8, 14),
        "quarterly",
        Freshness.OVERDUE,
    )
    assert (brief.owner, brief.owner_from) == ("PMM Independents", "asset")
    [signal] = overdue_signals(knowledge)
    assert (signal.source_file, signal.source_owner, signal.owner_team) == (BRIEF_FILE, "PMM Independents", "")
    assert "14 November 2026" in signal.title
    assert (signal.evidence[0].ref, signal.evidence[0].quote) == ("brief", "2026-08-14")  # the date code read


def test_fr04_kit_rules_show_no_owner_and_the_note_they_make_about_themselves(tmp_path):
    _, rules_asset, _ = kit_assets()
    rules = compile_kit(tmp_path).sources[1]

    assert rules.role is AssetRole.RULES and rules.last_updated == dt.date(2026, 6, 2)
    assert (rules.owner, rules.owner_from, rules.review_rhythm) == ("", "none", "")
    assert rules.status is Freshness.UNKNOWN
    assert rules.notes and all(is_verbatim(note, text_of(rules_asset)) for note in rules.notes)


def test_fr04_kit_brief_is_due_then_current_on_earlier_dates(tmp_path):
    due = compile_kit(tmp_path, as_of=dt.date(2026, 11, 5))
    current = compile_kit(tmp_path, as_of=dt.date(2026, 10, 30))

    assert due.sources[0].status is Freshness.DUE and overdue_signals(due) == []
    assert current.sources[0].status is Freshness.CURRENT and overdue_signals(current) == []


def test_fr04_owner_and_rhythm_come_from_the_sources_config_when_the_document_states_none(tmp_path):
    config = tmp_path / "sources.toml"
    config.write_text('[rules]\nowner = "Demand Generation"\nreview = "quarterly"\n', encoding="utf-8")

    knowledge = compile_kit(tmp_path, sources_config=config)
    rules = knowledge.sources[1]

    assert (rules.owner, rules.owner_from, rules.review_rhythm) == ("Demand Generation", "config", "quarterly")
    assert rules.status is Freshness.OVERDUE  # last edited 2 June 2026, next review 2 September 2026
    assert {signal.source_owner for signal in overdue_signals(knowledge)} == {"PMM Independents", "Demand Generation"}


def test_fr04_what_the_document_states_wins_over_the_config(tmp_path):
    config = tmp_path / "sources.toml"
    config.write_text('[brief]\nowner = "Someone else"\nreview = "yearly"\n', encoding="utf-8")

    brief = compile_kit(tmp_path, sources_config=config).sources[0]

    assert (brief.owner, brief.owner_from, brief.review_rhythm) == ("PMM Independents", "asset", "quarterly")


def test_fr04_owner_and_rhythm_stated_in_a_rules_variant_are_used(tmp_path):
    rules = compile_answer(tmp_path, variant_answer(), variant_assets(), as_of=dt.date(2027, 2, 5)).sources[1]

    assert (rules.owner, rules.owner_from, rules.review_rhythm) == (
        "Demand Generation (email owner)",
        "asset",
        "quarterly",
    )
    assert rules.last_updated == dt.date(2026, 12, 9) and rules.status is Freshness.CURRENT  # due from 23 February


def test_fr04_a_date_code_cannot_read_leaves_freshness_unknown_and_is_reported(tmp_path):
    def not_a_date(answer: KnowledgeAnswer) -> None:
        answer.brief.about.date = "Review rhythm: quarterly"

    knowledge = compile_answer(tmp_path, edited(recorded_answer(), not_a_date))

    assert knowledge.sources[0].last_updated is None and knowledge.sources[0].status is Freshness.UNKNOWN
    assert "Review rhythm: quarterly" in ignored_details(knowledge) and overdue_signals(knowledge) == []


def test_fr04_an_owner_not_in_the_document_is_dropped_and_never_guessed(tmp_path):
    def guess(answer: KnowledgeAnswer) -> None:
        answer.rules.about.owner = "Email team"

    knowledge = compile_answer(tmp_path, edited(recorded_answer(), guess))

    assert (knowledge.sources[1].owner, knowledge.sources[1].owner_from) == ("", "none")
    assert "Email team" in ignored_details(knowledge)


def test_fr04_an_owner_without_an_owner_label_is_not_the_owner(tmp_path):
    def unlabelled(answer: KnowledgeAnswer) -> None:
        answer.blog_post.about.owner = "Lighthouse Content team"  # a byline
        answer.rules.about.owner = "Demand Generation"  # named in a roles table, for another task

    knowledge = compile_answer(tmp_path, edited(recorded_answer(), unlabelled))

    for source in knowledge.sources[1:]:
        assert (source.owner, source.owner_from) == ("", "none")
    undecided = ignored_details(knowledge, IgnoredKind.UNDECIDED)
    assert "Lighthouse Content team" in undecided and "Demand Generation" in undecided


def test_fr04_a_rhythm_code_cannot_map_exactly_is_reported_and_the_config_applies(tmp_path):
    brief, rules, blog = kit_assets()
    assets = (with_line(brief, "Review rhythm: quarterly", "Review rhythm: twice a year"), rules, blog)

    def six_monthly(answer: KnowledgeAnswer) -> None:
        answer.brief.about.review_rhythm = "twice a year"

    config = tmp_path / "sources.toml"
    config.write_text('[brief]\nreview = "monthly"\n', encoding="utf-8")
    unknown = compile_answer(tmp_path / "a", edited(recorded_answer(), six_monthly), assets)
    configured = compile_answer(tmp_path / "b", edited(recorded_answer(), six_monthly), assets, sources_config=config)

    assert (unknown.sources[0].review_rhythm, unknown.sources[0].status) == ("", Freshness.UNKNOWN)
    assert ignored_details(unknown, IgnoredKind.UNDECIDED) == ["twice a year"]
    assert (configured.sources[0].review_rhythm, configured.sources[0].status) == ("monthly", Freshness.OVERDUE)


def test_fr04_a_last_update_after_the_as_of_date_leaves_freshness_unknown(tmp_path):
    knowledge = compile_kit(tmp_path, as_of=dt.date(2026, 8, 1))

    assert knowledge.sources[0].status is Freshness.UNKNOWN
    assert "14 August 2026" in ignored_details(knowledge, IgnoredKind.UNDECIDED)


def test_fr04_the_overdue_signal_is_the_same_signal_a_week_later(tmp_path):
    first = overdue_signals(compile_kit(tmp_path))
    later = overdue_signals(compile_kit(tmp_path, as_of=dt.date(2026, 12, 4)))

    assert [signal.key for signal in first] == [signal.key for signal in later]


def test_fr04_the_overdue_signal_is_the_same_when_the_brief_is_saved_again(tmp_path):
    brief, rules, blog = kit_assets()
    saved_again = brief.model_copy(deep=True, update={"file_name": "brief-copy.docx", "key": "0badc0de"})
    for section in saved_again.sections:
        section.id = section.id.replace(brief.key, "0badc0de")

    first = overdue_signals(compile_kit(tmp_path))
    again = overdue_signals(compile_answer(tmp_path / "again", recorded_answer(), (saved_again, rules, blog)))

    assert [signal.key for signal in first] == [signal.key for signal in again]


@pytest.mark.parametrize(
    ("as_of", "expected"),
    [
        (dt.date(2026, 10, 30), Freshness.CURRENT),
        (dt.date(2026, 10, 31), Freshness.DUE),  # 14 days before the next review, 14 November
        (dt.date(2026, 11, 14), Freshness.DUE),
        (dt.date(2026, 11, 15), Freshness.OVERDUE),
    ],
)
def test_fr04_due_in_the_14_days_before_the_next_review_and_overdue_after_it(as_of, expected):
    assert freshness(dt.date(2026, 8, 14), "quarterly", as_of) is expected


def test_fr04_freshness_is_unknown_without_a_date_or_a_rhythm():
    assert freshness(None, "quarterly", dt.date(2026, 11, 27)) is Freshness.UNKNOWN
    assert freshness(dt.date(2026, 8, 14), "", dt.date(2026, 11, 27)) is Freshness.UNKNOWN


@pytest.mark.parametrize(
    ("last", "rhythm", "expected"),
    [
        (dt.date(2026, 8, 14), "weekly", dt.date(2026, 8, 21)),
        (dt.date(2026, 1, 31), "monthly", dt.date(2026, 2, 28)),
        (dt.date(2026, 11, 30), "quarterly", dt.date(2027, 2, 28)),
        (dt.date(2026, 2, 28), "yearly", dt.date(2027, 2, 28)),
    ],
)
def test_fr04_next_review_is_the_last_update_plus_one_rhythm_period(last, rhythm, expected):
    assert next_review(last, rhythm) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("14 August 2026", dt.date(2026, 8, 14)),
        ("Last updated 14 Aug 2026", dt.date(2026, 8, 14)),
        ("February 1, 2027", dt.date(2027, 2, 1)),
        ("2026-11-10", dt.date(2026, 11, 10)),
        ("1st March 2026", dt.date(2026, 3, 1)),
        ("31 June 2026", None),
        ("quarterly", None),
    ],
)
def test_fr04_dates_are_read_as_english_writes_them(text, expected):
    assert read_date(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("quarterly", "quarterly"),
        ("Reviewed every quarter", "quarterly"),
        ("Monthly", "monthly"),
        ("Review rhythm: quarterly", "quarterly"),
        ("Annual review", "yearly"),
        ("when needed", ""),
        # Nothing code cannot map exactly: never a guess, so a six-monthly review never reads as yearly.
        ("twice a year", ""),
        ("half-yearly", ""),
        ("semi-annually", ""),
        ("biannual", ""),
        ("every two weeks", ""),
        ("6-monthly", ""),
        ("3-monthly", ""),
        ("2-yearly", ""),
    ],
)
def test_fr04_rhythms_are_read_from_the_documents_words(text, expected):
    assert read_rhythm(text) == expected
