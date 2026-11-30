"""Every source with its owner and freshness, the call files and the previous email included (FR-04), and the
sources API the sources page reads (FR-28), task W4.2.

The kit runs once, offline, on the recorded model answers: the call files and the previous email are added by code
after the knowledge step, so the recorded requests do not change. The other tests build sources by hand.
"""

from __future__ import annotations

import datetime as dt
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.contracts import (
    Asset,
    AssetRole,
    Call,
    CheckStatus,
    ClaimsRegister,
    FormatRules,
    Freshness,
    Knowledge,
    ReviewPack,
    RunRecord,
    Section,
    SignalKind,
    SourceInfo,
)
from app.knowledge.sources import freshness, source_signals, with_every_source
from app.marketing_os.runs import save_pack
from app.marketing_os.sources import ATTENTION
from app.web.server import create_app
from app.web.sources import status_words
from app.weekly_email.pipeline import run_week

from .checks_kit import FILES
from .conftest import KIT_AS_OF, KIT_DIR, fast_settings
from .os_helpers import UNREADABLE_TEAMS, read_by, two_apps_settings

RULES_NOTE = "Synthetic document for interview purposes."  # the note the kit's rules make about themselves
RULES_TITLE = "Email writing rules and pre-send checklist: Weekly Insights (Independents)"
SOURCE_KINDS = {SignalKind.SOURCE_OVERDUE, SignalKind.SOURCE_WITHOUT_OWNER}
DAY = dt.date(2027, 3, 15)


@pytest.fixture(scope="module")
def kit_state(tmp_path_factory: pytest.TempPathFactory) -> tuple[ReviewPack, object]:
    """The kit's recorded run, stored in a state file of its own, and the settings that hold it."""
    folder = tmp_path_factory.mktemp("kit-sources")
    settings = fast_settings(data_dir=folder / "data", cache_dir=folder / "cache")
    return run_week(KIT_DIR, settings=settings), settings


@pytest.fixture(scope="module")
def kit(kit_state) -> ReviewPack:
    return kit_state[0]


@pytest.fixture(scope="module")
def page(kit_state) -> dict:
    """What the sources page reads after the kit's run."""
    return TestClient(create_app(kit_state[1])).get("/api/sources").json()


def by_role(sources: list[SourceInfo]) -> dict[AssetRole, SourceInfo]:
    return {source.role: source for source in sources}


def entry(page: dict, role: str) -> dict:
    return next(source for source in page["sources"] if source["role"] == role)


# ---------------------------------------------------------------- FR-04 on the kit


def test_fr04_the_kit_call_files_and_previous_email_are_sources_with_owner_and_freshness(kit):
    sources = by_role(kit.sources)
    expected = {  # role: (last update read from the file, owner from config/sources.toml)
        AssetRole.CALL_EXPORT: (dt.date(2026, 11, 11), "Sales enablement"),  # the newest row of the export
        AssetRole.CALL_TRANSCRIPTS: (dt.date(2026, 11, 12), "Sales enablement"),  # transcript 7
        AssetRole.PREVIOUS_EMAIL: (dt.date(2026, 10, 21), "Demand Generation"),  # "Sent 21 October 2026"
    }
    for role, (last_updated, owner) in expected.items():
        source = sources[role]
        assert (source.file_name, source.last_updated) == (FILES[role], last_updated)
        assert (source.owner, source.owner_from, source.review_rhythm) == (owner, "config", "weekly")
        assert source.status is Freshness.OVERDUE  # more than a week before the "as of" date, 27 November 2026
    assert kit.error == "" and kit.draft is not None  # the recorded requests still answer: none of them changed


def test_fr04_the_kit_rules_still_show_no_owner_and_their_own_note(kit):
    rules = by_role(kit.sources)[AssetRole.RULES]

    assert (rules.owner, rules.owner_from, rules.review_rhythm, rules.status) == ("", "none", "", Freshness.UNKNOWN)
    assert rules.notes == [RULES_NOTE]


def test_fr04_the_kit_rules_name_no_owner_so_they_are_a_signal(kit):  # D-41
    [unowned] = [signal for signal in kit.signals if signal.kind is SignalKind.SOURCE_WITHOUT_OWNER]

    assert (unowned.source_file, unowned.source_owner) == (FILES[AssetRole.RULES], "")
    assert unowned.title == f'"{RULES_TITLE}" names no owner: nobody is asked to keep it current.'


def test_fr04_the_kit_blog_post_has_its_owner_from_config_and_no_review_rhythm_so_no_signal(kit):  # D-41
    blog = by_role(kit.sources)[AssetRole.BLOG_POST]

    assert (blog.owner, blog.owner_from, blog.review_rhythm, blog.status) == (
        "Content",
        "config",
        "",
        Freshness.UNKNOWN,
    )
    assert not [
        signal for signal in kit.signals if signal.source_file == blog.file_name and signal.kind in SOURCE_KINDS
    ]


def test_fr04_every_overdue_kit_source_is_named_by_its_title_or_by_its_kind_and_file(kit):
    titles = {signal.source_file: signal.title for signal in kit.signals if signal.kind is SignalKind.SOURCE_OVERDUE}

    export = FILES[AssetRole.CALL_EXPORT]  # its rows give no title
    assert titles[export].startswith(f"The call export ({export}) is overdue for its weekly review")
    assert titles[FILES[AssetRole.BRIEF]].startswith('"Positioning brief: Independents, Pricing Manager" is overdue')


def test_fr04_every_overdue_kit_source_is_a_signal_to_the_owner_it_names(kit):
    overdue = {
        signal.source_file: signal.source_owner for signal in kit.signals if signal.kind is SignalKind.SOURCE_OVERDUE
    }

    assert overdue == {
        FILES[AssetRole.BRIEF]: "PMM Independents",
        FILES[AssetRole.CALL_EXPORT]: "Sales enablement",
        FILES[AssetRole.CALL_TRANSCRIPTS]: "Sales enablement",
        FILES[AssetRole.PREVIOUS_EMAIL]: "Demand Generation",
    }


def test_fr04_each_overdue_kit_source_is_a_warning_that_does_not_block(kit):
    warnings = [check for check in kit.checks.checks if check.requirement == "FR-04"]

    assert {check.status for check in warnings} == {CheckStatus.WARNING}
    named = {role for role, file in FILES.items() if any(file in check.reason for check in warnings)}
    assert named == {AssetRole.BRIEF, AssetRole.CALL_EXPORT, AssetRole.CALL_TRANSCRIPTS, AssetRole.PREVIOUS_EMAIL}
    assert not {check.id for check in kit.checks.blocking()} & {check.id for check in warnings}


def test_fr04_every_kit_source_is_read_by_the_email_app(kit):
    assert len(kit.sources) == 6 and {tuple(source.used_by) for source in kit.sources} == {("weekly_email",)}


# ---------------------------------------------------------------- FR-04 by hand


def calls_file(role: AssetRole = AssetRole.CALL_EXPORT, name: str = "calls.xlsx") -> Asset:
    return Asset(file_name=name, sha256="0" * 64, key="00000000", role=role, role_confident=True, role_reason="")


def call(n: int, day: dt.date | None, segment: str, file: str = "calls.xlsx") -> Call:
    return Call(id=f"c{n}", source_file=file, date=day, segment=segment)


def email(*lines: str, title: str = "Weekly email") -> Asset:
    return Asset(
        file_name="email.docx",
        sha256="1" * 64,
        key="11111111",
        role=AssetRole.PREVIOUS_EMAIL,
        role_confident=True,
        role_reason="",
        title=title,
        sections=[Section(id="11111111#1", heading=title, level=1, lines=list(lines))],
    )


def sources_settings(tmp_path: Path, config: str):
    path = tmp_path / "sources.toml"
    path.write_text(config, encoding="utf-8")
    return fast_settings(sources_config=path, as_of=DAY)


WEEKLY = '[call_export]\nowner = "Sales enablement"\nreview = "weekly"\n'
EMPTY = Knowledge(claims=ClaimsRegister(), rules=FormatRules())


def test_fr04_a_call_file_is_as_fresh_as_its_newest_call_whatever_its_segment(tmp_path):
    calls = [
        call(1, dt.date(2027, 3, 1), "Guesthouses"),
        call(2, dt.date(2027, 3, 10), "Hotel groups"),
        call(3, None, ""),
    ]

    knowledge = with_every_source(
        EMPTY, calls, [calls_file()], None, "weekly_email", sources_settings(tmp_path, WEEKLY)
    )

    [source] = knowledge.sources
    # Next review 17 March: a weekly source is due in the last half of its week, from 14 March (D-40).
    assert (source.last_updated, source.status) == (dt.date(2027, 3, 10), Freshness.DUE)
    assert knowledge.signals == []


@pytest.mark.parametrize(
    ("days", "expected"),
    [
        (0, Freshness.CURRENT),  # the day of the update
        (3, Freshness.CURRENT),
        (4, Freshness.DUE),  # 3 days before the next review, 15 March
        (7, Freshness.DUE),  # the day of the next review
        (8, Freshness.OVERDUE),
    ],
)
def test_fr04_a_weekly_source_is_current_most_of_its_week_and_due_in_its_last_half(days, expected):
    updated = dt.date(2027, 3, 8)

    assert freshness(updated, "weekly", updated + dt.timedelta(days=days)) is expected


@pytest.mark.parametrize(
    ("updated", "rhythm", "current", "due", "overdue"),
    [  # the last current day, the first due day (14 days before the next review), the first overdue day
        (dt.date(2026, 8, 14), "quarterly", dt.date(2026, 10, 30), dt.date(2026, 10, 31), dt.date(2026, 11, 15)),
        (dt.date(2027, 2, 1), "monthly", dt.date(2027, 2, 14), dt.date(2027, 2, 15), dt.date(2027, 3, 2)),  # 28 days
        (dt.date(2026, 1, 10), "yearly", dt.date(2026, 12, 26), dt.date(2026, 12, 27), dt.date(2027, 1, 11)),
    ],
)
def test_fr04_quarterly_monthly_and_yearly_sources_keep_the_14_day_window(updated, rhythm, current, due, overdue):
    statuses = [freshness(updated, rhythm, day) for day in (current, due, overdue)]

    assert statuses == [Freshness.CURRENT, Freshness.DUE, Freshness.OVERDUE]


def test_fr04_an_overdue_call_file_is_a_signal_to_its_configured_owner(tmp_path):
    calls = [call(1, dt.date(2027, 3, 1), "Guesthouses")]

    knowledge = with_every_source(
        EMPTY, calls, [calls_file()], None, "weekly_email", sources_settings(tmp_path, WEEKLY)
    )

    [signal] = knowledge.signals
    assert (signal.kind, signal.source_file, signal.source_owner) == (
        SignalKind.SOURCE_OVERDUE,
        "calls.xlsx",
        "Sales enablement",
    )
    assert "8 March 2027" in signal.title  # the next review: the newest call plus one week


def test_fr04_two_overdue_call_files_with_the_same_newest_date_are_two_signals(tmp_path):
    files = [calls_file(name="calls.xlsx"), calls_file(name="more-calls.xlsx")]
    calls = [call(1, dt.date(2027, 3, 1), "Guesthouses"), call(2, dt.date(2027, 3, 1), "", file="more-calls.xlsx")]

    knowledge = with_every_source(EMPTY, calls, files, None, "weekly_email", sources_settings(tmp_path, WEEKLY))

    assert [signal.source_file for signal in knowledge.signals] == ["calls.xlsx", "more-calls.xlsx"]
    assert len({signal.key for signal in knowledge.signals}) == 2


def test_fr04_a_call_file_without_a_dated_call_has_unknown_freshness(tmp_path):
    knowledge = with_every_source(
        EMPTY, [call(1, None, "")], [calls_file()], None, "weekly_email", sources_settings(tmp_path, WEEKLY)
    )

    assert (knowledge.sources[0].last_updated, knowledge.sources[0].status) == (None, Freshness.UNKNOWN)
    assert knowledge.signals == []


EMAIL_CONFIG = '[previous_email]\nowner = "Demand Generation"\nreview = "weekly"\n'
BODY = ["Subject: Your rates", "Hi {{first_name}},", "Pricing shouldn't take over your week.", "Replies received"]


def email_source(tmp_path: Path, sent: Asset) -> SourceInfo:
    [source] = with_every_source(EMPTY, [], [], sent, "weekly_email", sources_settings(tmp_path, EMAIL_CONFIG)).sources
    return source


def test_fr04_the_previous_email_is_dated_by_the_date_at_its_top(tmp_path):
    sent = email("Sent 2 March 2027", *BODY, '"Back on 14 March 2027."')

    knowledge = with_every_source(EMPTY, [], [], sent, "weekly_email", sources_settings(tmp_path, EMAIL_CONFIG))

    [source] = knowledge.sources
    assert (source.role, source.last_updated, source.owner) == (
        AssetRole.PREVIOUS_EMAIL,
        dt.date(2027, 3, 2),
        "Demand Generation",
    )
    assert source.status is Freshness.OVERDUE
    assert [signal.source_owner for signal in knowledge.signals] == ["Demand Generation"]
    titled = email(*BODY, title="Weekly Insights, issue of 9 March 2027")
    assert email_source(tmp_path, titled).last_updated == dt.date(2027, 3, 9)  # the title is the top too


def test_fr04_an_email_with_no_date_at_its_top_is_unknown_even_with_a_dated_reply_below(tmp_path):
    sent = email(*BODY, '"Out of office until 13 March 2027."')  # a reply's date, two days before the "as of" date

    source = email_source(tmp_path, sent)

    assert (source.last_updated, source.status) == (None, Freshness.UNKNOWN)


def test_fr04_an_unreadable_sent_date_is_unknown_even_with_a_dated_reply_below(tmp_path):
    sent = email("Sent 31 June 2026", *BODY, '"Is it still on? 12 March 2027"')

    source = email_source(tmp_path, sent)

    assert (source.last_updated, source.status) == (None, Freshness.UNKNOWN)


def test_fr04_a_file_the_sources_config_leaves_out_shows_no_owner_even_with_an_owner_label_inside(tmp_path):
    transcripts = calls_file(AssetRole.CALL_TRANSCRIPTS, "transcripts.docx")
    calls = [call(1, dt.date(2027, 3, 14), "Guesthouses", file="transcripts.docx")]  # "Owner:" there is a speaker

    knowledge = with_every_source(
        EMPTY, calls, [transcripts], email("Owner: the sender"), "weekly_email", sources_settings(tmp_path, WEEKLY)
    )

    for source in knowledge.sources:
        assert (source.owner, source.owner_from, source.review_rhythm) == ("", "none", "")
        assert source.status is Freshness.UNKNOWN  # no rhythm: code never guesses one
    assert [signal.kind for signal in knowledge.signals] == [SignalKind.SOURCE_WITHOUT_OWNER] * 2  # D-41: one each


@pytest.mark.parametrize(
    ("role", "title", "named"),
    [
        (AssetRole.CALL_EXPORT, "", "The call export (week.xlsx)"),
        (AssetRole.CALL_TRANSCRIPTS, "", "The call transcripts file (week.xlsx)"),
        (AssetRole.RULES, "", "The email rules document (week.xlsx)"),
        (AssetRole.CALL_EXPORT, "Calls of the week", '"Calls of the week"'),
    ],
)
def test_fr04_a_source_signal_names_its_source_by_its_title_or_else_by_its_kind_and_file(role, title, named):
    updated = DAY - dt.timedelta(days=30)
    source = SourceInfo(
        role=role,
        file_name="week.xlsx",
        title=title,
        last_updated=updated,
        review_rhythm="weekly",
        status=Freshness.OVERDUE,
    )

    overdue, unowned = source_signals(source)  # overdue, and naming no owner: two signals

    assert overdue.kind is SignalKind.SOURCE_OVERDUE and overdue.title.startswith(f"{named} is overdue for its weekly")
    assert unowned.kind is SignalKind.SOURCE_WITHOUT_OWNER
    assert unowned.title == f"{named} names no owner: nobody is asked to keep it current."


def test_fr04_a_source_without_owner_is_the_same_signal_next_week_until_someone_owns_it():  # D-41, FR-29
    this_week = SourceInfo(role=AssetRole.RULES, file_name="rules.docx", title="Rules")
    next_week = SourceInfo(role=AssetRole.RULES, file_name="rules v2.docx", title="Rules, revised", last_updated=DAY)
    owned = next_week.model_copy(update={"owner": "Brand", "owner_from": "config"})

    [first], [again] = source_signals(this_week), source_signals(next_week)

    assert first.key == again.key and first.source_file == "rules.docx" and again.source_file == "rules v2.docx"
    assert source_signals(owned) == []


def test_fr04_a_call_file_with_no_owner_keeps_its_signal_when_renamed_every_week():  # D-41, FR-29
    this_week = SourceInfo(role=AssetRole.CALL_EXPORT, file_name="calls 2027-03-08.xlsx")
    next_week = SourceInfo(role=AssetRole.CALL_EXPORT, file_name="calls 2027-03-15.xlsx")

    [first], [again] = source_signals(this_week), source_signals(next_week)

    assert first.key == again.key  # the owner is configured per role: counted again, not duplicated
    assert (first.source_file, again.source_file) == ("calls 2027-03-08.xlsx", "calls 2027-03-15.xlsx")
    assert [evidence.ref for evidence in first.evidence] == ["call_export"]


def test_fr04_two_call_files_of_one_role_that_name_no_owner_are_one_signal(tmp_path):  # D-41
    files = [calls_file(name="calls a.xlsx"), calls_file(name="calls b.xlsx")]

    knowledge = with_every_source(EMPTY, [], files, None, "weekly_email", sources_settings(tmp_path, ""))

    [unowned] = knowledge.signals
    assert (unowned.kind, unowned.source_file) == (SignalKind.SOURCE_WITHOUT_OWNER, "calls a.xlsx")
    assert [source.owner_from for source in knowledge.sources] == ["none", "none"]  # each file still shows it


def test_fr04_a_source_with_an_owner_and_no_review_rhythm_is_unknown_and_raises_no_signal():  # D-41: a blog post
    updated = DAY - dt.timedelta(days=400)
    blog = SourceInfo(
        role=AssetRole.BLOG_POST,
        file_name="blog.docx",
        last_updated=updated,
        owner="Content",
        owner_from="config",
        status=freshness(updated, "", DAY),
    )

    assert blog.status is Freshness.UNKNOWN and source_signals(blog) == []
    assert status_words(blog, None) == "Unknown: no review rhythm is stated or configured."


def test_fr04_the_sources_the_knowledge_step_compiled_are_kept_and_marked_as_read_by_the_app(tmp_path):
    brief = SourceInfo(role=AssetRole.BRIEF, file_name="brief.docx", owner="PMM", owner_from="asset")
    knowledge = EMPTY.model_copy(update={"sources": [brief]})

    added = with_every_source(knowledge, [], [calls_file()], None, "weekly_email", sources_settings(tmp_path, WEEKLY))

    assert [source.file_name for source in added.sources] == ["brief.docx", "calls.xlsx"]
    assert added.sources[0] == brief.model_copy(update={"used_by": ["weekly_email"]})
    again = with_every_source(added, [], [], None, "weekly_email", sources_settings(tmp_path, WEEKLY))
    assert again.sources[0].used_by == ["weekly_email"]  # an app reads a source once


# ---------------------------------------------------------------- FR-28 · the sources page


def test_fr28_the_sources_page_lists_every_source_of_the_latest_run(kit, page):
    assert page["as_of"] == KIT_AS_OF.isoformat()
    assert sorted(source["file_name"] for source in page["sources"]) == sorted(FILES.values())
    assert {source["run_id"] for source in page["sources"]} == {kit.run.run_id}


def test_fr28_every_source_has_the_fields_agreed_with_the_page(page):
    agreed = {
        "role", "file_name", "title", "version", "last_updated", "owner", "owner_team", "owner_team_name",
        "owner_from", "review_rhythm", "status", "status_words", "next_review", "notes", "run_id",
        "apps", "own", "own_words",  # the apps that use it, and whether it is the team's (D-48)
    }  # fmt: skip

    assert set(page) == {"as_of", "sources"}
    assert all(set(source) == agreed for source in page["sources"])


def test_fr28_the_brief_is_overdue_and_used_by_weekly_insights(page):
    brief = entry(page, "brief")

    assert (brief["status"], brief["next_review"], brief["last_updated"]) == ("overdue", "2026-11-14", "2026-08-14")
    assert brief["status_words"] == "Overdue: its quarterly review was due on 14 November 2026."
    assert brief["apps"] == [{"id": "weekly_email", "name": "Weekly Insights"}]
    assert (brief["owner"], brief["owner_from"], brief["version"]) == ("PMM Independents", "asset", "2.3")
    assert (brief["owner_team"], brief["owner_team_name"]) == ("product_marketing", "Product Marketing")


def test_fr28_the_rules_show_no_owner_and_their_own_note(page):
    rules = entry(page, "rules")

    assert (rules["owner"], rules["owner_team"], rules["owner_team_name"], rules["owner_from"]) == ("", "", "", "none")
    assert (rules["status"], rules["next_review"]) == ("unknown", None)
    assert rules["status_words"] == "Unknown: no review rhythm is stated or configured."
    assert rules["notes"] == [RULES_NOTE]


def test_fr28_the_blog_post_shows_its_owner_from_config_and_why_its_freshness_is_unknown(page):  # D-41
    blog = entry(page, "blog_post")

    assert (blog["owner"], blog["owner_from"]) == ("Content", "config")
    assert (blog["owner_team"], blog["owner_team_name"]) == ("", "")  # "Content" matches no team since D-42
    assert (blog["status"], blog["next_review"]) == ("unknown", None)
    assert blog["status_words"] == "Unknown: no review rhythm is stated or configured."


def test_fr28_the_call_files_and_the_previous_email_show_their_configured_owners(page):
    owners = {source["role"]: (source["owner_team_name"], source["owner_from"]) for source in page["sources"]}

    assert owners["call_export"] == owners["call_transcripts"] == ("Product Marketing", "config")  # D-42
    assert owners["previous_email"] == ("Demand Generation", "config")
    assert entry(page, "call_export")["status_words"] == "Overdue: its weekly review was due on 18 November 2026."


def test_fr28_sources_that_need_attention_come_first(page):
    for own in (True, False):  # in the team's own and in the others (D-48)
        statuses = [Freshness(source["status"]) for source in page["sources"] if source["own"] is own]
        assert statuses == sorted(statuses, key=ATTENTION.index)


def test_fr28_the_team_s_own_sources_come_first_and_each_says_which_apps_use_it(kit_state):
    client = TestClient(create_app(kit_state[1]))

    def listed(team: str) -> list[dict]:
        return client.get("/api/sources", params={"team": team}).json()["sources"]

    pmm, demand = listed("product_marketing"), listed("demand_generation")

    assert [source["own"] for source in pmm] == sorted((source["own"] for source in pmm), reverse=True)  # own first
    assert {source["role"] for source in pmm if source["own"]} == {"brief", "call_export", "call_transcripts"}
    assert pmm[0]["role"] == "brief"  # the brief is Product Marketing's, listed first
    assert [source["own"] for source in demand] == sorted((source["own"] for source in demand), reverse=True)
    assert [source["role"] for source in demand if source["own"]][0] == "previous_email"  # its own
    routed = {source["role"]: source["own_words"] for source in demand if source["own"] and not source["owner_team"]}
    assert routed == {
        "rules": "It names no owner, so it comes to Demand Generation, which runs Weekly Insights.",
        "blog_post": "Content matches no team, so it comes to Demand Generation, which runs Weekly Insights.",
    }  # as a signal about such a source goes to the app's owner (FR-29)
    assert all(source["apps"] == [{"id": "weekly_email", "name": "Weekly Insights"}] for source in pmm)


def test_fr28_a_run_that_stopped_before_reading_its_sources_leaves_the_list_as_it_was(kit, kit_state, tmp_path):
    settings = fast_settings(data_dir=tmp_path / "data")
    save_pack(kit, settings)
    later = kit.run.started_at + dt.timedelta(hours=1)
    save_pack(
        ReviewPack(run=RunRecord(run_id="no-brief", started_at=later, as_of=KIT_AS_OF), error="No brief."), settings
    )

    page = TestClient(create_app(settings)).get("/api/sources").json()

    assert {source["run_id"] for source in page["sources"]} == {kit.run.run_id}


def test_fr28_before_any_run_the_list_is_empty(tmp_path):
    page = TestClient(create_app(fast_settings(data_dir=tmp_path / "data"))).get("/api/sources").json()

    assert page == {"as_of": KIT_AS_OF.isoformat(), "sources": []}


def test_fr28_an_unknown_team_is_refused_in_plain_words(kit_state):
    response = TestClient(create_app(kit_state[1])).get("/api/sources", params={"team": "nobody"})

    assert response.status_code == 404
    assert response.json() == {"detail": 'There is no team "nobody". Pick a team from the "View as" list.'}


@pytest.mark.parametrize(
    ("last_updated", "rhythm", "status", "review", "words"),
    [
        (dt.date(2027, 3, 1), "monthly", "due", dt.date(2027, 4, 1), "Due: its monthly review is due on 1 April 2027."),
        (dt.date(2027, 3, 1), "yearly", "current", dt.date(2028, 3, 1),
         "Current: its next yearly review is on 1 March 2028."),
        (None, "weekly", "unknown", None, "Unknown: no date of its last update could be read."),
        (None, "", "unknown", None,
         "Unknown: no date of its last update could be read and no review rhythm is stated or configured."),
        (dt.date(2027, 4, 1), "weekly", "unknown", None,
         "Unknown: its last update is later than the date the app checks against."),
    ],
)  # fmt: skip
def test_fr28_status_words_say_when_the_review_is_due_or_why_code_cannot_tell(
    last_updated, rhythm, status, review, words
):
    source = SourceInfo(
        role=AssetRole.BRIEF, file_name="b.docx", last_updated=last_updated, review_rhythm=rhythm, status=status
    )

    assert status_words(source, review) == words


def listed_after(settings, runs: list[tuple[str, int, list[SourceInfo]]]) -> dict:
    """What the sources page reads once the runs, each a run id, the hour it started and its sources, are stored."""
    for run_id, hour, sources in runs:
        started = dt.datetime(2027, 3, 15, hour, tzinfo=dt.UTC)
        save_pack(ReviewPack(run=RunRecord(run_id=run_id, started_at=started, as_of=DAY), sources=sources), settings)
    return TestClient(create_app(settings)).get("/api/sources").json()


def test_fr28_the_list_holds_the_latest_run_of_each_app_and_every_app_that_reads_a_source(tmp_path):
    runs = [  # the newsletter's run is the newest; the email's older run is replaced by its newer one
        ("email-old", 8, [read_by("old.docx", "weekly_email")]),
        ("email", 9, [read_by("brief.docx", "weekly_email"), read_by("calls.xlsx", "weekly_email")]),
        ("newsletter", 10, [read_by("brief.docx", "newsletter")]),
        ("handbook", 11, [read_by("guide.docx", "handbook")]),  # an app the teams configuration does not name
    ]

    page = listed_after(two_apps_settings(tmp_path), runs)

    listed = {
        source["file_name"]: ([app["name"] for app in source["apps"]], source["run_id"]) for source in page["sources"]
    }
    assert listed == {
        "guide.docx": (["handbook (an app the teams configuration does not name)"], "handbook"),
        "brief.docx": (["Newsletter", "Weekly Insights"], "newsletter"),  # one entry, as the newest run saw it
        "calls.xlsx": (["Weekly Insights"], "email"),
    }
    # Demand Generation's first (the sources Weekly Insights reads, which name no owner), then the others; each
    # group newest run first
    assert [source["file_name"] for source in page["sources"]] == ["brief.docx", "calls.xlsx", "guide.docx"]


def test_fr28_a_run_stored_before_sources_named_their_apps_is_left_out(tmp_path):
    runs = [("email", 9, [read_by("brief.docx", "weekly_email")]), ("before-wave-4", 10, [read_by("stale.docx")])]

    page = listed_after(two_apps_settings(tmp_path), runs)

    assert [(source["file_name"], source["run_id"]) for source in page["sources"]] == [("brief.docx", "email")]


def test_fr28_a_teams_configuration_that_cannot_be_read_is_a_500_in_plain_words(tmp_path, caplog):
    missing = tmp_path / "missing.toml"
    client = TestClient(create_app(fast_settings(data_dir=tmp_path / "data", teams_config=missing)))

    with caplog.at_level(logging.ERROR):
        response = client.get("/api/sources")

    assert (response.status_code, response.json()) == (500, {"detail": UNREADABLE_TEAMS})
    assert str(missing) in caplog.text
