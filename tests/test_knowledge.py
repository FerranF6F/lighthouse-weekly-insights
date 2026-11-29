"""Step 2 · Compile the knowledge: the claims register (FR-02), product facts (FR-31) and the cache (NFR-02).

The kit tests replay, in memory with `FakeProvider.record`, the main model's answer to the kit's request, recorded
once with the fallback model off (`KIT_ANSWER`, filed under the request's key so that the fake provider also replays
it for the pipeline). Answers the model would not give, such as a fabricated item, are that answer changed in memory.
The helpers here are shared with the other knowledge test files.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
from functools import cache

import pytest

from app.checks import check_draft
from app.config import Settings
from app.contracts import Asset, AssetRole, IgnoredKind, Knowledge, ProductFact, SignalKind, SourceText
from app.ingest import read_assets
from app.knowledge import Provenance, compile_knowledge, knowledge_provenance
from app.knowledge import answer as answer_module
from app.knowledge.answer import KnowledgeAnswer, ProductFactAnswer, ProofPointAnswer, build_request
from app.knowledge.compiler import CachedAnswer, cache_path
from app.knowledge.dates import start_date
from app.llm import FakeProvider, LLMClient, LLMProvider, LLMRequest, LLMResult, build_client
from app.llm.errors import LLMTransientError
from app.text import is_verbatim

from . import checks_kit
from .conftest import KIT_AS_OF, KIT_DIR, RECORDINGS_DIR, fast_settings

KIT_ANSWER = RECORDINGS_DIR / "knowledge-96587932cec46b67.json"
PP1_WORDING = "Hotels using Pricing Manager see an average 8% RevPAR uplift in the first six months."
PP1_QUALIFIER = "2025 customer study, hotels with 40+ rooms, n=310."
KIT_QUALIFIER = PP1_QUALIFIER.removesuffix(".")  # as recorded: the main model gave no label and no note this time
PP1_ELEMENTS = ["average", "in the first six months", "2025 customer study", "hotels with 40+ rooms", "n=310"]


# ---------------------------------------------------------------- helpers, shared with the other knowledge tests


@cache
def _assets(folder: str) -> dict[AssetRole, Asset]:
    return {asset.role: asset for asset in read_assets(KIT_DIR.parent / folder)}


def kit_assets() -> tuple[Asset, Asset, Asset]:
    """The kit's brief, rules and blog post, read and classified by step 1."""
    assets = _assets("kit")
    return assets[AssetRole.BRIEF], assets[AssetRole.RULES], assets[AssetRole.BLOG_POST]


def text_of(asset: Asset) -> str:
    return "\n".join(line for section in asset.sections for line in [section.heading, *section.lines])


@cache
def recorded_answer() -> KnowledgeAnswer:
    """The real model's answer on the kit. Tests change copies of it (`edited`), never the answer."""
    return KnowledgeAnswer.model_validate_json(KIT_ANSWER.read_text(encoding="utf-8"))


def settings_for(tmp_path, **overrides) -> Settings:
    """Offline settings with the cache in the test's own folder and no sources configuration unless given."""
    values = {"cache_dir": tmp_path / "cache", "sources_config": tmp_path / "no-sources.toml", **overrides}
    return fast_settings(**values)


def compile_kit(tmp_path, **overrides) -> Knowledge:
    """The knowledge of the kit from the real answer."""
    return compile_answer(tmp_path, recorded_answer(), **overrides)


def compile_answer(tmp_path, answer: KnowledgeAnswer, assets=None, **overrides) -> Knowledge:
    """The knowledge from a given answer, replayed in memory for exactly this request."""
    assets = assets or kit_assets()
    settings = settings_for(tmp_path, **overrides)
    provider = FakeProvider()
    provider.record(build_request(*assets), answer)
    return compile_knowledge(*assets, LLMClient(provider, None, settings), settings)


def edited(answer: KnowledgeAnswer, change) -> KnowledgeAnswer:
    """A deep copy of the answer, changed by `change`."""
    copy = answer.model_copy(deep=True)
    change(copy)
    return copy


APPROVAL = "approval mode"


def answer_fact(answer: KnowledgeAnswer, feature: str = APPROVAL) -> ProductFactAnswer:
    """The fact about this feature in the model's answer, wherever it stands in the list."""
    return next(fact for fact in answer.blog_post.product_facts if fact.feature.casefold() == feature)


def fact_named(knowledge: Knowledge, feature: str = APPROVAL) -> ProductFact | None:
    """The compiled fact about this feature, wherever it stands in the list."""
    return next((fact for fact in knowledge.product_facts if fact.feature.casefold() == feature), None)


def ignored_details(knowledge: Knowledge, kind: IgnoredKind | None = None) -> list[str]:
    """What the report says was left out or changed, of one kind or of every kind."""
    return [item.detail for item in knowledge.ignored if kind is None or item.kind is kind]


def with_line(asset: Asset, old: str, new: str) -> Asset:
    """A copy of the asset with a text replaced in its lines, as an edited file would read."""
    copy = asset.model_copy(deep=True)
    for section in copy.sections:
        section.lines = [line.replace(old, new) for line in section.lines]
    return copy


# ---------------------------------------------------------------- FR-02 · the claims register


def test_fr02_kit_register_has_three_proof_points_in_the_briefs_order(tmp_path):
    claims = compile_kit(tmp_path).claims

    assert [(pp.id, pp.wording) for pp in claims.proof_points] == [
        ("PP1", PP1_WORDING),
        ("PP2", "Works with all major property management systems (PMS)."),
        ("PP3", "Rates update every night."),
    ]


def test_fr02_kit_8_percent_proof_point_keeps_every_limiting_element(tmp_path):
    pp1 = compile_kit(tmp_path).claims.proof_points[0]

    assert pp1.qualifier == KIT_QUALIFIER
    assert set(PP1_ELEMENTS) <= set(pp1.limiting_elements)


def test_fr02_a_label_before_a_qualifier_goes_and_a_usage_note_for_the_writer_stays(tmp_path):
    """D-35: an earlier answer gave the qualifier with its "Source:" label and the brief's note to writers."""
    noted = f"{PP1_QUALIFIER} Always include the qualifier."

    def labelled(answer: KnowledgeAnswer) -> None:
        answer.brief.proof_points[0].qualifier = f"Source: {noted}"

    pp1 = compile_answer(tmp_path, edited(recorded_answer(), labelled)).claims.proof_points[0]

    assert pp1.qualifier == noted and set(PP1_ELEMENTS) <= set(pp1.limiting_elements)


def test_fr02_a_label_before_a_qualifier_is_not_kept(tmp_path):
    def labelled(answer: KnowledgeAnswer) -> None:
        answer.brief.proof_points[0].qualifier = f"Source: {PP1_QUALIFIER}"

    pp1 = compile_answer(tmp_path, edited(recorded_answer(), labelled)).claims.proof_points[0]

    assert pp1.qualifier == PP1_QUALIFIER and pp1.limiting_elements == PP1_ELEMENTS


def test_fr02_a_label_that_is_a_limit_stays_in_the_qualifier(tmp_path):
    brief, rules, blog = kit_assets()
    scoped = "UK hotels only: 2025 customer study, n=310."
    scoped_brief = with_line(brief, "Source: 2025 customer study, hotels with 40+ rooms, n=310.", scoped)

    def without_sample(answer: KnowledgeAnswer) -> None:
        answer.brief.proof_points[0].qualifier = scoped
        answer.brief.proof_points[0].limiting_elements = ["average", "in the first six months", "2025 customer study"]

    answer = edited(recorded_answer(), without_sample)
    pp1 = compile_answer(tmp_path, answer, (scoped_brief, rules, blog)).claims.proof_points[0]

    assert pp1.qualifier == scoped
    assert scoped.removesuffix(".") in pp1.limiting_elements  # the D-33 net adds the whole qualifier, label included


def test_fr02_kit_register_items_are_verbatim_in_their_documents(tmp_path):
    brief, rules, _ = kit_assets()
    claims = compile_kit(tmp_path).claims
    texts = [rule.text for rule in claims.forbidden] + [message.text for message in claims.key_messages]
    texts += claims.use_words + claims.competitors + [claims.audience_segment, claims.brief_version]

    assert claims.audience_segment == "Independents"
    assert claims.brief_version == "2.3"
    assert [rule.kind.value for rule in claims.forbidden] == ["guarantee", "roadmap", "competitor"]
    assert [message.id for message in claims.key_messages] == ["KM1", "KM2", "KM3"]
    assert all(is_verbatim(text, text_of(brief)) for text in texts)
    for banned in claims.banned_words:
        assert is_verbatim(banned.word, text_of(brief if banned.source is AssetRole.BRIEF else rules))


def test_fr02_banned_words_are_the_union_of_the_briefs_and_the_rules_lists(tmp_path):
    banned = {(word.word, word.source) for word in compile_kit(tmp_path).claims.banned_words}

    assert {("yield", AssetRole.BRIEF), ("ADR", AssetRole.BRIEF), ("cutting-edge", AssetRole.RULES)} <= banned
    assert {("revolutionary", AssetRole.BRIEF), ("revolutionary", AssetRole.RULES)} <= banned


def test_fr02_fabricated_items_in_the_answer_are_dropped_and_reported(tmp_path):
    def fabricate(answer: KnowledgeAnswer) -> None:
        brief = answer.brief
        fake = brief.proof_points[0].model_copy(update={"wording": "Hotels using it see 30% more direct bookings."})
        brief.proof_points.append(fake)
        brief.key_messages.append("Twice the bookings in half the time.")
        brief.forbidden.append(brief.forbidden[0].model_copy(update={"text": "Any mention of discounts."}))
        brief.competitors.append("Acme Rates")
        brief.avoid_words.append("synergy")
        brief.proof_points[0].limiting_elements.append("in every market")

    knowledge = compile_answer(tmp_path, edited(recorded_answer(), fabricate))
    claims = knowledge.claims

    assert [pp.id for pp in claims.proof_points] == ["PP1", "PP2", "PP3"]
    assert "Twice the bookings in half the time." not in [message.text for message in claims.key_messages]
    assert len(claims.forbidden) == 3 and claims.competitors == []
    assert "synergy" not in [word.word for word in claims.banned_words]
    assert "in every market" not in claims.proof_points[0].limiting_elements
    details = ignored_details(knowledge)
    for fabricated in ["30% more direct bookings", "Twice the bookings", "discounts", "Acme Rates", "synergy"]:
        assert any(fabricated in detail for detail in details), fabricated
    assert "in every market" in details


def test_fr02_proof_point_with_a_qualifier_not_in_the_brief_is_dropped(tmp_path):
    def loosen(answer: KnowledgeAnswer) -> None:
        answer.brief.proof_points[0].qualifier = "2025 customer study, all hotels."

    knowledge = compile_answer(tmp_path, edited(recorded_answer(), loosen))

    assert PP1_WORDING not in [pp.wording for pp in knowledge.claims.proof_points]
    assert any("all hotels" in detail for detail in ignored_details(knowledge))


def test_fr02_missing_limiting_element_adds_the_whole_qualifier(tmp_path):
    def forget(answer: KnowledgeAnswer) -> None:
        answer.brief.proof_points[0].limiting_elements.remove("hotels with 40+ rooms")

    knowledge = compile_answer(tmp_path, edited(recorded_answer(), forget))
    pp1 = knowledge.claims.proof_points[0]

    assert "hotels with 40+ rooms" not in pp1.limiting_elements
    assert pp1.qualifier.removesuffix(".") in pp1.limiting_elements  # without its final period, as checks quote it
    assert [item.ref for item in knowledge.ignored] == ["PP1"]
    assert '"40"' in knowledge.ignored[0].detail


PP1_REST_OF_LINE = "Source: 2025 customer study, hotels with 40+ rooms, n=310. Always include the qualifier"


def line_net_reports(knowledge: Knowledge) -> list[str]:
    return [item.detail for item in knowledge.ignored if item.ref == "PP1" and "rest of the line" in item.reason]


def test_fr02_a_qualifier_left_out_gets_the_rest_of_the_line_added(tmp_path):
    def no_qualifier(answer: KnowledgeAnswer) -> None:  # left out of the limiting elements too
        answer.brief.proof_points[0].qualifier = ""
        answer.brief.proof_points[0].limiting_elements = ["average", "in the first six months"]

    def qualifier_in_elements(answer: KnowledgeAnswer) -> None:
        answer.brief.proof_points[0].qualifier = ""

    knowledge = compile_answer(tmp_path / "missing", edited(recorded_answer(), no_qualifier))
    listed = compile_answer(tmp_path / "listed", edited(recorded_answer(), qualifier_in_elements))
    pp1 = knowledge.claims.proof_points[0]

    assert pp1.qualifier == "" and PP1_REST_OF_LINE in pp1.limiting_elements
    assert line_net_reports(knowledge) == ['"2025", "40", "310"']
    # When the model still lists the qualifier's parts as limiting elements, its line holds them: kept and enough.
    assert listed.claims.proof_points[0].limiting_elements == PP1_ELEMENTS and line_net_reports(listed) == []


def test_fr02_a_wording_cut_short_gets_the_rest_of_the_line_added(tmp_path):
    cut = "Hotels using Pricing Manager see an average 8% RevPAR uplift"

    def cut_short(answer: KnowledgeAnswer) -> None:  # the cut part is also missing from the limiting elements
        answer.brief.proof_points[0].wording = cut
        answer.brief.proof_points[0].limiting_elements.remove("in the first six months")

    def cut_but_listed(answer: KnowledgeAnswer) -> None:
        answer.brief.proof_points[0].wording = cut

    knowledge = compile_answer(tmp_path / "missing", edited(recorded_answer(), cut_short))
    listed = compile_answer(tmp_path / "listed", edited(recorded_answer(), cut_but_listed))
    pp1 = knowledge.claims.proof_points[0]
    added = [element for element in pp1.limiting_elements if element.startswith("in the first six months")]

    assert pp1.wording == cut
    assert added == [f'in the first six months." {PP1_REST_OF_LINE}']
    assert line_net_reports(knowledge) == ['"six"']
    # When the model still lists the cut part as a limiting element, its line holds it, so it is kept and enough.
    assert listed.claims.proof_points[0].limiting_elements == PP1_ELEMENTS and line_net_reports(listed) == []


def test_fr02_a_wording_cut_at_its_start_keeps_the_limiting_elements_its_line_holds(tmp_path):
    def cut_start(answer: KnowledgeAnswer) -> None:
        answer.brief.proof_points[0].wording = "8% RevPAR uplift in the first six months."

    knowledge = compile_answer(tmp_path, edited(recorded_answer(), cut_start))

    assert knowledge.claims.proof_points[0].limiting_elements == PP1_ELEMENTS  # "average" is on the line
    assert knowledge.ignored == []


def test_fr02_the_line_net_runs_on_every_brief_line_that_holds_the_wording(tmp_path):
    brief, rules, blog = kit_assets()
    glance = brief.model_copy(deep=True)
    glance.sections[3].lines.append(f"At a glance: {PP1_WORDING}")  # before the proof points

    def bare(answer: KnowledgeAnswer) -> None:
        answer.brief.proof_points[0].qualifier = ""
        answer.brief.proof_points[0].limiting_elements = ["average", "in the first six months"]

    pp1 = compile_answer(tmp_path, edited(recorded_answer(), bare), (glance, rules, blog)).claims.proof_points[0]

    assert pp1.wording == PP1_WORDING and PP1_REST_OF_LINE in pp1.limiting_elements


def test_fr02_the_rest_of_a_line_stops_at_another_proof_points_claim(tmp_path):
    brief, rules, blog = kit_assets()
    second = '"Direct bookings rise 5% in the first month." Source: 2026 pilot, n=40.'
    shared = with_line(brief, "Always include the qualifier.", f"Always include the qualifier. {second}")

    def two_on_one_line(answer: KnowledgeAnswer) -> None:
        pp = answer.brief.proof_points[0].model_copy(
            update={
                "wording": "Direct bookings rise 5% in the first month.",
                "qualifier": "2026 pilot, n=40.",
                "limiting_elements": ["in the first month", "2026 pilot", "n=40"],
            }
        )
        answer.brief.proof_points.insert(1, pp)

    knowledge = compile_answer(tmp_path, edited(recorded_answer(), two_on_one_line), (shared, rules, blog))
    pp1, pp2 = knowledge.claims.proof_points[:2]

    assert pp1.limiting_elements == PP1_ELEMENTS
    assert pp2.limiting_elements == ["in the first month", "2026 pilot", "n=40"]
    assert knowledge.ignored == []


W2 = "Hotels fill 12 more nights a year."
Q2 = "2024 guest survey, n=95."
W3 = "Setup takes 15 minutes."
Q3 = "2026 onboarding log, n=40."


def on_pp1_line(new_line: str) -> tuple[Asset, Asset, Asset]:
    """The kit with the brief's line of the 8% proof point replaced by another line."""
    brief, rules, blog = kit_assets()
    changed = brief.model_copy(deep=True)
    for section in changed.sections:
        section.lines = [new_line if line.startswith('"Hotels using') else line for line in section.lines]
    return changed, rules, blog


def with_proof_points(pp1_qualifier: str, pp1_elements: list[str], *more: ProofPointAnswer) -> KnowledgeAnswer:
    def change(answer: KnowledgeAnswer) -> None:
        answer.brief.proof_points[0].qualifier = pp1_qualifier
        answer.brief.proof_points[0].limiting_elements = pp1_elements
        answer.brief.proof_points.extend(more)

    return edited(recorded_answer(), change)


def fr16(knowledge: Knowledge, sentence: str, wording: str) -> set[str]:
    """The checker's verdicts (FR-16) on a body sentence that uses the proof point with this wording."""
    pp = next(pp for pp in knowledge.claims.proof_points if pp.wording == wording)
    texts = [text for text in checks_kit.kit_source_texts() if text.kind != "proof_point"]
    texts += [
        SourceText(id=p.id, kind="proof_point", text=f"{p.wording} {p.qualifier}".strip())
        for p in knowledge.claims.proof_points
    ]
    draft, index = checks_kit.with_sentence(sentence, proof_point_ids=(pp.id,))
    result = check_draft(draft, knowledge, texts, checks_kit.COMPETITORS)
    return {check.status.value for check in checks_kit.checks_of(result, "FR-16", index=index)}


def full(wording: str, qualifier: str) -> str:
    return f"{wording.removesuffix('.')} ({qualifier.removesuffix('.')})."


def test_fr02_a_shared_qualifier_after_two_wordings_still_limits_a_proof_point_without_one(tmp_path):
    line = f'"{PP1_WORDING}" "{W2}" Source: {PP1_QUALIFIER}'
    pp2 = ProofPointAnswer(
        wording=W2, qualifier=PP1_QUALIFIER, limiting_elements=["a year", "2025 customer study", "n=310"]
    )
    answer = with_proof_points("", ["average", "in the first six months"], pp2)

    knowledge = compile_answer(tmp_path, answer, on_pp1_line(line))

    assert "green" not in fr16(knowledge, PP1_WORDING, PP1_WORDING)  # the bare claim, without its qualifier


def test_fr02_a_qualifier_given_to_another_proof_point_still_limits_its_own(tmp_path):
    line = f'"{PP1_WORDING}" Source: {PP1_QUALIFIER} "{W2}" Source: {Q2}'
    pp2 = ProofPointAnswer(wording=W2, qualifier=PP1_QUALIFIER, limiting_elements=["2025 customer study", "n=310"])
    answer = with_proof_points("", ["average", "in the first six months"], pp2)

    knowledge = compile_answer(tmp_path, answer, on_pp1_line(line))

    assert "green" not in fr16(knowledge, PP1_WORDING, PP1_WORDING)


def test_fr02_three_proof_points_on_one_line_each_keep_only_their_own_limits(tmp_path):
    line = f'"{PP1_WORDING}" Source: {PP1_QUALIFIER} "{W2}" Source: {Q2} "{W3}" Source: {Q3}'
    pp2 = ProofPointAnswer(wording=W2, qualifier=Q2, limiting_elements=["a year", "2024 guest survey", "n=95"])
    pp3 = ProofPointAnswer(wording=W3, qualifier=Q3, limiting_elements=["2026 onboarding log", "n=40"])

    knowledge = compile_answer(tmp_path, with_proof_points(PP1_QUALIFIER, PP1_ELEMENTS, pp2, pp3), on_pp1_line(line))

    assert knowledge.ignored == []
    for wording, qualifier in [(PP1_WORDING, PP1_QUALIFIER), (W2, Q2), (W3, Q3)]:
        assert fr16(knowledge, full(wording, qualifier), wording) == {"green"}
    assert "green" not in fr16(knowledge, W2, W2)


def test_fr02_limiting_elements_that_are_bare_numbers_limit_nothing(tmp_path):
    answer = with_proof_points("", ["average", "in the first six months", "2025", "40", "310"])

    knowledge = compile_answer(tmp_path, answer)

    assert PP1_REST_OF_LINE in knowledge.claims.proof_points[0].limiting_elements
    sentence = f"{PP1_WORDING.removesuffix('.')} (2025 data, 40 hotels, 310 nights)."
    assert "green" not in fr16(knowledge, sentence, PP1_WORDING)


def test_fr02_two_entries_for_one_proof_point_are_merged_never_the_weaker_kept(tmp_path):
    def weaker_first(answer: KnowledgeAnswer) -> None:
        full = answer.brief.proof_points[0]
        weak = full.model_copy(update={"qualifier": "", "limiting_elements": ["average"]})
        answer.brief.proof_points.insert(0, weak)

    knowledge = compile_answer(tmp_path, edited(recorded_answer(), weaker_first))
    pp1 = knowledge.claims.proof_points[0]

    assert len(knowledge.claims.proof_points) == 3
    assert pp1.qualifier == KIT_QUALIFIER and pp1.limiting_elements == PP1_ELEMENTS
    assert ignored_details(knowledge, IgnoredKind.DUPLICATE) == [PP1_WORDING]


def test_fr02_a_different_second_qualifier_becomes_a_limiting_element(tmp_path):
    def second(answer: KnowledgeAnswer) -> None:
        other = answer.brief.proof_points[0].model_copy(update={"qualifier": "hotels with 40+ rooms, n=310."})
        answer.brief.proof_points.append(other)

    pp1 = compile_answer(tmp_path, edited(recorded_answer(), second)).claims.proof_points[0]

    assert pp1.qualifier == KIT_QUALIFIER
    assert pp1.limiting_elements == [*PP1_ELEMENTS, "hotels with 40+ rooms, n=310"]


def test_fr02_a_text_stitched_across_two_sections_is_not_verbatim(tmp_path):
    def stitched(answer: KnowledgeAnswer) -> None:
        answer.brief.key_messages.append("when your town is busy. Approved proof points")

    knowledge = compile_answer(tmp_path, edited(recorded_answer(), stitched))

    assert len(knowledge.claims.key_messages) == 3
    assert "when your town is busy. Approved proof points" in ignored_details(knowledge)


def test_fr02_a_competitor_name_needs_a_capital_letter_in_the_brief(tmp_path):
    def names(answer: KnowledgeAnswer) -> None:
        answer.brief.competitors = ["a", "competitors", "the", "Pricing Manager"]

    knowledge = compile_answer(tmp_path, edited(recorded_answer(), names))

    assert knowledge.claims.competitors == ["Pricing Manager"]
    assert ignored_details(knowledge, IgnoredKind.UNDECIDED) == ["a", "competitors", "the"]


def test_fr02_qualifier_is_not_added_when_every_number_is_covered(tmp_path):
    knowledge = compile_kit(tmp_path)

    assert knowledge.claims.proof_points[0].limiting_elements == PP1_ELEMENTS
    assert knowledge.ignored == []


def test_fr02_ids_follow_the_briefs_order_not_the_answers(tmp_path):
    def reverse(answer: KnowledgeAnswer) -> None:
        answer.brief.proof_points.reverse()
        answer.brief.forbidden.reverse()

    claims = compile_answer(tmp_path, edited(recorded_answer(), reverse)).claims

    assert claims.proof_points[0].id == "PP1" and claims.proof_points[0].wording == PP1_WORDING
    assert claims.forbidden[0].id == "F1" and claims.forbidden[0].kind.value == "guarantee"


def test_fr02_quotation_marks_around_a_wording_are_not_kept(tmp_path):
    def quote(answer: KnowledgeAnswer) -> None:
        answer.brief.proof_points[0].wording = f'"{PP1_WORDING}"'

    assert compile_answer(tmp_path, edited(recorded_answer(), quote)).claims.proof_points[0].wording == PP1_WORDING


def test_fr02_a_note_in_brackets_after_a_banned_or_use_word_is_not_kept(tmp_path):
    def noted(answer: KnowledgeAnswer) -> None:
        answer.brief.avoid_words = ["AI-powered (unless Product confirms)"]
        answer.brief.use_words = ["property management systems (PMS)"]

    claims = compile_answer(tmp_path, edited(recorded_answer(), noted)).claims

    assert [word.word for word in claims.banned_words if word.source is AssetRole.BRIEF] == ["AI-powered"]
    assert claims.use_words == ["property management systems"]


def test_fr02_words_quoted_inside_a_bracket_note_are_still_banned(tmp_path):
    brief, rules, blog = kit_assets()
    phrase = 'jargon (for example "synergy" and "leverage")'
    noted = with_line(brief, 'jargon like "yield" and "ADR"', phrase)

    def quoted_in_note(answer: KnowledgeAnswer) -> None:
        answer.brief.avoid_words = [phrase]

    claims = compile_answer(tmp_path, edited(recorded_answer(), quoted_in_note), (noted, rules, blog)).claims

    banned = [word.word for word in claims.banned_words if word.source is AssetRole.BRIEF]
    assert set(banned) == {"jargon", "synergy", "leverage"}


def test_fr02_words_quoted_inside_a_banned_phrase_are_banned_too(tmp_path):
    def phrase(answer: KnowledgeAnswer) -> None:
        answer.brief.avoid_words = ['jargon like "yield" and "ADR"']

    banned = [word.word for word in compile_answer(tmp_path, edited(recorded_answer(), phrase)).claims.banned_words]

    assert {"yield", "ADR"} <= set(banned)


def test_fr02_a_version_word_before_the_number_is_not_kept(tmp_path):
    def labelled(answer: KnowledgeAnswer) -> None:
        answer.brief.about.version = "Version 2.3"

    knowledge = compile_answer(tmp_path, edited(recorded_answer(), labelled))

    assert knowledge.claims.brief_version == "2.3"
    assert "not in brief v2.3" in knowledge.signals[-1].title


def test_fr02_a_version_word_with_a_colon_is_not_kept(tmp_path):
    brief, rules, blog = kit_assets()

    def labelled(answer: KnowledgeAnswer) -> None:
        answer.brief.about.version = "Version: 2.3"

    knowledge = compile_answer(
        tmp_path, edited(recorded_answer(), labelled), (with_line(brief, "Version 2.3", "Version: 2.3"), rules, blog)
    )

    assert knowledge.claims.brief_version == "2.3"


@pytest.mark.live
def test_fr02_live_kit_register_from_the_real_model(tmp_path):
    """Only the main model may answer: no fallback. With LLM_RECORD_DIR=fixtures/recordings it records the answer."""
    settings = dataclasses.replace(
        Settings.from_env(), as_of=KIT_AS_OF, cache_dir=tmp_path / "cache", llm_fallback_model=None
    )
    knowledge = compile_knowledge(*kit_assets(), build_client(settings), settings)

    assert len(knowledge.claims.proof_points) == 3
    assert set(PP1_ELEMENTS) <= set(knowledge.claims.proof_points[0].limiting_elements)


# ---------------------------------------------------------------- FR-31 · product facts


def test_fr31_kit_approval_mode_is_a_product_fact_not_in_the_brief(tmp_path):
    _, _, blog = kit_assets()
    facts = compile_kit(tmp_path).product_facts
    fact = next(fact for fact in facts if fact.feature.casefold() == "approval mode")
    section = next(section for section in blog.sections if section.id == fact.source_id)

    assert fact.id.startswith("PF") and fact.in_brief is False
    assert fact.introduced_on == dt.date(2026, 10, 1)
    assert section.heading.startswith("4. Use guardrails")
    assert is_verbatim(fact.quote, "\n".join(section.lines)) and is_verbatim(fact.introduced, fact.quote)


def test_fr31_kit_fact_not_in_the_brief_raises_a_signal_naming_the_briefs_version(tmp_path):
    knowledge = compile_kit(tmp_path)
    fact = next(fact for fact in knowledge.product_facts if fact.feature.casefold() == "approval mode")
    signals = [s for s in knowledge.signals if s.kind is SignalKind.PRODUCT_FACT_NOT_IN_BRIEF]

    assert len(signals) == len([f for f in knowledge.product_facts if not f.in_brief])
    signal = next(s for s in signals if s.evidence[0].quote == fact.quote)
    assert "not in brief v2.3" in signal.title and "approval mode" in signal.title
    assert signal.source_owner == "PMM Independents"
    assert signal.source_file == "01 Positioning brief, Independents.docx"
    assert signal.evidence[0].ref == fact.source_id and signal.owner_team == ""
    assert signal.evidence[1].quote == fact.feature


def test_fr31_a_fact_whose_quote_is_not_in_the_post_is_dropped(tmp_path):
    def invent(answer: KnowledgeAnswer) -> None:
        fact = answer_fact(answer)
        answer.blog_post.product_facts.append(
            fact.model_copy(update={"feature": "voice booking", "quote": "We added voice booking in May."})
        )

    knowledge = compile_answer(tmp_path, edited(recorded_answer(), invent))

    assert "voice booking" not in [fact.feature for fact in knowledge.product_facts]
    assert any("voice booking" in detail for detail in ignored_details(knowledge))


def test_fr31_a_date_not_in_the_post_is_cleared_and_the_fact_kept(tmp_path):
    def rewrite(answer: KnowledgeAnswer) -> None:
        answer_fact(answer).introduced = "early autumn 2026"

    knowledge = compile_answer(tmp_path, edited(recorded_answer(), rewrite))
    fact = fact_named(knowledge)

    assert fact.introduced == "" and fact.introduced_on is None
    assert "early autumn 2026" in ignored_details(knowledge)
    assert any(signal.kind is SignalKind.PRODUCT_FACT_NOT_IN_BRIEF for signal in knowledge.signals)


def test_fr31_a_feature_the_brief_mentions_is_in_the_brief_and_raises_no_signal(tmp_path):
    def named(answer: KnowledgeAnswer) -> None:
        answer_fact(answer).feature = "Pricing Manager"

    knowledge = compile_answer(tmp_path, edited(recorded_answer(), named))

    assert fact_named(knowledge, "pricing manager").in_brief is True
    fact_signals = [s for s in knowledge.signals if s.kind is SignalKind.PRODUCT_FACT_NOT_IN_BRIEF]
    assert not any(signal.evidence[1].quote == "Pricing Manager" for signal in fact_signals)


def test_fr31_a_month_without_a_year_takes_its_year_from_the_posts_own_date(tmp_path):
    brief, rules, blog = kit_assets()
    january = blog.model_copy(deep=True)
    january.sections[0].lines = [line.replace("10 November 2026", "12 January 2027") for line in blog.sections[0].lines]

    def dated(answer: KnowledgeAnswer) -> None:
        answer.blog_post.about.date = "12 January 2027"

    def undated(answer: KnowledgeAnswer) -> None:
        answer.blog_post.about.date = ""

    later = compile_answer(tmp_path / "later", edited(recorded_answer(), dated), (brief, rules, january))
    no_date = compile_answer(tmp_path / "no-date", edited(recorded_answer(), undated))

    assert later.sources[2].last_updated == dt.date(2027, 1, 12) and "October" in fact_named(later).introduced
    assert fact_named(later).introduced_on == dt.date(2026, 10, 1)
    assert "October" in fact_named(no_date).introduced and fact_named(no_date).introduced_on is None
    # a date code cannot resolve is reported
    assert ignored_details(no_date, IgnoredKind.UNDECIDED) == [fact_named(no_date).introduced]


def test_fr31_a_description_from_another_section_of_the_post_is_cleared(tmp_path):
    def elsewhere(answer: KnowledgeAnswer) -> None:
        answer_fact(answer).description = "Scan them first."  # from check 1, not the fact's section

    knowledge = compile_answer(tmp_path, edited(recorded_answer(), elsewhere))

    assert fact_named(knowledge).description == ""
    assert "Scan them first." in ignored_details(knowledge, IgnoredKind.UNVERIFIED_EXTRACTION)


def test_fr31_a_second_fact_about_the_same_feature_is_reported(tmp_path):
    def twice(answer: KnowledgeAnswer) -> None:
        fact = answer_fact(answer)
        quote = "Pricing Manager suggests a change and shows the reason"
        answer.blog_post.product_facts.append(fact.model_copy(update={"quote": quote, "introduced": ""}))

    knowledge = compile_answer(tmp_path, edited(recorded_answer(), twice))

    assert [fact.feature.casefold() for fact in knowledge.product_facts].count(APPROVAL) == 1
    assert ignored_details(knowledge, IgnoredKind.DUPLICATE) == [
        "Pricing Manager suggests a change and shows the reason"
    ]


def test_fr31_two_facts_quoted_from_one_sentence_give_two_signals(tmp_path):
    def two(answer: KnowledgeAnswer) -> None:
        fact = answer_fact(answer)
        answer.blog_post.product_facts.append(fact.model_copy(update={"feature": "one click", "introduced": ""}))

    knowledge = compile_answer(tmp_path, edited(recorded_answer(), two))
    key_of = {s.evidence[1].quote: s.key for s in knowledge.signals if s.kind is SignalKind.PRODUCT_FACT_NOT_IN_BRIEF}

    assert fact_named(knowledge, "one click") is not None
    assert key_of[fact_named(knowledge).feature] != key_of["one click"]


@pytest.mark.parametrize(
    ("text", "reference", "expected"),
    [
        ("December 2026", None, dt.date(2026, 12, 1)),
        ("in Sept. 2025", None, dt.date(2025, 9, 1)),
        ("3 March 2026", None, dt.date(2026, 3, 3)),
        ("October", dt.date(2026, 11, 10), dt.date(2026, 10, 1)),  # the post's year
        ("in October", dt.date(2027, 1, 15), dt.date(2026, 10, 1)),  # a January post: October of the year before
        ("in December", dt.date(2026, 11, 10), dt.date(2025, 12, 1)),  # the latest December not after the post
        ("October", None, None),  # no year and no date to take it from
        ("November 2026", dt.date(2026, 11, 10), dt.date(2026, 11, 1)),
        ("December 2026", dt.date(2026, 11, 10), None),  # after the post's date: not resolvable
        ("15 November 2026", dt.date(2026, 11, 10), None),
        ("last spring", dt.date(2026, 11, 10), None),
        ("between May and June", dt.date(2026, 11, 10), None),
        ("in May", dt.date(2026, 11, 10), None),  # alone, "may" could be the verb
        ("May 2026", None, dt.date(2026, 5, 1)),  # next to a year it is the month
        ("12 May 2026", None, dt.date(2026, 5, 12)),
    ],
)
def test_fr31_introduction_dates_are_read_by_code(text, reference, expected):
    assert start_date(text, reference) == expected


# ---------------------------------------------------------------- NFR-02 · the cache


class CountingProvider(LLMProvider):
    """Answers every request with the same answer and counts the requests."""

    name = "counting"
    model = "counting"

    def __init__(self, answer: KnowledgeAnswer) -> None:
        self.answer = answer
        self.requests: list[LLMRequest] = []

    def complete(self, request: LLMRequest) -> LLMResult:
        self.requests.append(request)
        return LLMResult(text=self.answer.model_dump_json(), finish_reason="stop")


def run_counted(settings: Settings, assets=None) -> tuple[Knowledge, int]:
    """The knowledge, and how many requests the model got."""
    provider = CountingProvider(recorded_answer())
    knowledge = compile_knowledge(*(assets or kit_assets()), LLMClient(provider, None, settings), settings)
    return knowledge, len(provider.requests)


def test_nfr02_second_run_on_the_same_files_makes_no_model_request(tmp_path):
    settings = settings_for(tmp_path)

    first, first_requests = run_counted(settings)
    second, second_requests = run_counted(settings)

    assert (first_requests, second_requests) == (1, 0)
    assert second == first


def test_nfr02_a_prompt_change_asks_the_model_again(tmp_path, monkeypatch):
    settings = settings_for(tmp_path)
    run_counted(settings)

    monkeypatch.setattr(answer_module, "SYSTEM", answer_module.SYSTEM + "\nOne more instruction.")

    assert run_counted(settings)[1] == 1


def test_nfr02_another_model_or_changed_files_ask_the_model_again(tmp_path):
    brief, rules, blog = kit_assets()
    changed_blog = blog.model_copy(deep=True)
    changed_blog.sections[-1].lines.append("One more line.")
    run_counted(settings_for(tmp_path))

    assert run_counted(settings_for(tmp_path, llm_model="another-model"))[1] == 1
    assert run_counted(settings_for(tmp_path, llm_provider="gemini"))[1] == 1
    assert run_counted(settings_for(tmp_path), (brief, rules, changed_blog))[1] == 1


def test_nfr02_the_cache_keeps_which_model_answered(tmp_path):
    settings = settings_for(tmp_path)
    run_counted(settings)

    cached = CachedAnswer.model_validate_json(cache_path(build_request(*kit_assets()), settings).read_text("utf-8"))

    assert cached.answered_by == "counting" and cached.answer == recorded_answer()


def test_nfr02_provenance_says_whether_the_knowledge_came_from_the_cache_and_which_model(tmp_path):
    settings = settings_for(tmp_path)
    provider = CountingProvider(recorded_answer())
    first, second = LLMClient(provider, None, settings), LLMClient(provider, None, settings)

    compile_knowledge(*kit_assets(), first, settings)
    compile_knowledge(*kit_assets(), second, settings)

    assert knowledge_provenance(*kit_assets(), first, settings) == Provenance(False, "counting", "")
    assert knowledge_provenance(*kit_assets(), second, settings) == Provenance(True, "counting", "")
    empty = settings_for(tmp_path / "empty")
    assert knowledge_provenance(*kit_assets(), LLMClient(provider, None, empty), empty) is None


class DownProvider(LLMProvider):
    """The main model, unavailable."""

    name = "down"
    model = "main-model"

    def complete(self, request: LLMRequest) -> LLMResult:
        raise LLMTransientError("503 high demand")


def test_nfr02_an_answer_from_the_fallback_model_is_not_cached(tmp_path):
    settings = settings_for(tmp_path)
    fallback = CountingProvider(recorded_answer())

    for _ in range(2):
        knowledge = compile_knowledge(*kit_assets(), LLMClient(DownProvider(), fallback, settings), settings)

    assert len(fallback.requests) == 2  # the second run tried the main model again
    assert not cache_path(build_request(*kit_assets()), settings).exists()
    assert len(knowledge.claims.proof_points) == 3


def test_nfr02_a_cache_that_cannot_be_written_does_not_stop_the_run(tmp_path):
    blocked = tmp_path / "a-file-where-the-cache-folder-should-be"
    blocked.write_text("", encoding="utf-8")

    knowledge, requests = run_counted(settings_for(tmp_path, cache_dir=blocked))

    assert requests == 1 and len(knowledge.claims.proof_points) == 3


def test_nfr02_an_unreadable_cache_file_asks_the_model_again(tmp_path):
    settings = settings_for(tmp_path)
    path = cache_path(build_request(*kit_assets()), settings)
    path.parent.mkdir(parents=True)
    path.write_text("not json", encoding="utf-8")

    assert run_counted(settings)[1] == 1


def test_nfr02_a_cached_run_computes_freshness_on_its_own_date(tmp_path):
    overdue, _ = run_counted(settings_for(tmp_path))
    current, requests = run_counted(settings_for(tmp_path, as_of=dt.date(2026, 9, 1)))

    assert requests == 0
    assert overdue.sources[0].status.value == "overdue" and current.sources[0].status.value == "current"
    assert not any(signal.kind is SignalKind.SOURCE_OVERDUE for signal in current.signals)
