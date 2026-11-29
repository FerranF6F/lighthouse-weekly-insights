"""Asset roles (FR-01): code tells the brief, the blog post, the rules, the calls and the previous email apart by
their structure and content, never by their file names; when it is not sure, the owner picks; a file that is not an
email asset is reported; a missing brief, rules document or blog post stops the run before drafting."""

from __future__ import annotations

import datetime as dt
import random
import shutil
from pathlib import Path

import docx
import pytest
from openpyxl import Workbook

from app.contracts import AssetRole, IgnoredKind
from app.ingest import AssetsNotReadyError, ignored_assets, override_role, read_assets, require_assets

from .conftest import KIT_DIR, REPO_ROOT

KIT_ROLES = {
    "00 Case for candidate.docx": AssetRole.NOT_EMAIL_ASSET,
    "01 Positioning brief, Independents.docx": AssetRole.BRIEF,
    "02 Blog post.docx": AssetRole.BLOG_POST,
    "03 Call transcripts.docx": AssetRole.CALL_TRANSCRIPTS,
    "03b Call transcripts, extended (synthetic).xlsx": AssetRole.CALL_EXPORT,
    "04 Previous weekly email.docx": AssetRole.PREVIOUS_EMAIL,
    "05 Email rules and checklist.docx": AssetRole.RULES,
    "06 Questions for the interview.docx": AssetRole.NOT_EMAIL_ASSET,
}


def copy_kit(folder: Path, *, leave_out: str = "", neutral_names: bool = False) -> Path:
    """The kit's eight files in a folder of their own, optionally without one and under names that say nothing."""
    folder.mkdir(exist_ok=True)
    names = [name for name in KIT_ROLES if name != leave_out]
    random.Random(7).shuffle(names)
    for number, name in enumerate(names, start=1):
        source = KIT_DIR / name
        target = f"file {number}{source.suffix}" if neutral_names else name
        shutil.copyfile(source, folder / target)
    return folder


def write_docx(path: Path, title: str, sections: dict[str, list[str]], intro: tuple[str, ...] = ()) -> Path:
    """A small document: a title, optional lines under it, then one level-2 heading per section."""
    document = docx.Document()
    document.add_heading(title, level=1)
    for line in intro:
        document.add_paragraph(line)
    for heading, lines in sections.items():
        document.add_heading(heading, level=2)
        for line in lines:
            document.add_paragraph(line)
    document.save(str(path))
    return path


def by_name(assets):
    return {asset.file_name: asset for asset in assets}


def write_minutes(path: Path) -> Path:
    """Team meeting minutes: a dated heading that names a meeting, and no speech."""
    return write_docx(
        path,
        "Weekly team meeting, 3 March 2026",
        {"Decisions": ["The spring offer goes live next week."], "Actions": ["Finance checks the new prices."]},
    )


def write_call(path: Path, turns: list[str], *, one_paragraph: bool = False) -> Path:
    """One call transcript under a dated heading, one turn per paragraph or all turns in one paragraph."""
    lines = ["\n".join(turns)] if one_paragraph else turns
    return write_docx(path, "Customer calls", {"Call with a guesthouse owner, 3 March 2026": lines})


def write_sheet(path: Path, columns: list[str], texts: list[str]) -> Path:
    """A spreadsheet with a date, a reference and a rep on every row, and one text per row in the last column."""
    workbook = Workbook()
    workbook.active.append(columns)
    for day, text in enumerate(texts, start=1):
        workbook.active.append([dt.date(2026, 3, day), f"R-{day}", "Sales", text])
    workbook.save(str(path))
    return path


RED_TEAM = REPO_ROOT / "fixtures" / "redteam"


# ---------------------------------------------------------------- acceptance on the kit


def test_fr01_the_kit_assets_get_their_roles(tmp_path):
    assets = by_name(read_assets(copy_kit(tmp_path / "week")))

    assert {name: asset.role for name, asset in assets.items()} == KIT_ROLES
    assert all(asset.role_reason for asset in assets.values())
    sure = {name for name, asset in assets.items() if asset.role_confident}
    assert sure == {name for name, role in KIT_ROLES.items() if role is not AssetRole.NOT_EMAIL_ASSET}


def test_fr01_renaming_the_files_changes_no_role(tmp_path):
    def roles(assets):
        return {asset.sha256: (asset.role, asset.role_confident) for asset in assets}

    expected = roles(read_assets(copy_kit(tmp_path / "named")))

    renamed = read_assets(copy_kit(tmp_path / "neutral", neutral_names=True))

    assert all(asset.file_name.startswith("file ") for asset in renamed)
    assert roles(renamed) == expected


def test_fr01_the_reasons_are_plain_words_about_structure_and_content(tmp_path):
    assets = by_name(read_assets(copy_kit(tmp_path / "week")))

    assert "date" in assets["03b Call transcripts, extended (synthetic).xlsx"].role_reason
    assert "who is speaking" in assets["03 Call transcripts.docx"].role_reason
    assert "subject line" in assets["04 Previous weekly email.docx"].role_reason
    assert not any("_" in asset.role_reason for asset in assets.values())  # no code names such as call_export


def test_fr01_assets_written_unlike_the_kit_get_their_roles(tmp_path):
    """Invented assets with other headings, wording and layouts: the signs describe the kind of document, not the
    kit's own text."""
    write_docx(
        tmp_path / "a.docx",
        "Messaging framework: the booking engine",
        {
            "Value proposition": ["Direct bookings without the commission."],
            "Proof we can use": ['"Hotels cut commission costs by a fifth in a year." Source: 2024 survey, n=90.'],
            "Claims we never make": ["That bookings will double."],
        },
    )
    write_docx(
        tmp_path / "b.docx",
        "Three ways to win more direct bookings",
        {
            "Make your website fast": ["Guests leave slow pages. Test yours on a phone."],
            "Show your best rooms": ["Good photos sell. Put the view first."],
            "Reward guests who return": [
                "A small thank-you brings people back.",
                "Try one of them this week and watch what happens.",
            ],
        },
        intro=("By Sam Rivera, 6 min read", "Direct bookings keep more money in your pocket."),
    )
    tick = chr(0x2610)
    write_docx(
        tmp_path / "c.docx",
        "Newsletter house style",
        {
            "Lengths": ["Subject line: up to 50 characters.", "Preheader: up to 100 characters.", "80 to 120 words."],
            "Before you send": [f"{tick} Links checked", f"{tick} Footer present"],
        },
    )
    write_docx(
        tmp_path / "d.docx",
        "Customer interviews",
        {
            "Interview with a guesthouse owner, 3 March 2026": [
                "Maria: We fill up in summer and sit empty in winter.",
                "Sam: How do you set prices today?",
                "Maria: By looking at the hotel down the road.",
                "Sam: And does that work?",
            ],
        },
    )
    write_docx(
        tmp_path / "e.docx",
        "Newsletter, March",
        {
            "The email": [
                "Subject line: Your guests are booking earlier",
                "Preheader: Three things to change this week",
                "Hello Anna,",
                "Guests are booking further ahead this spring.",
                "Cheers,",
                "The booking engine team",
            ],
        },
    )
    write_docx(
        tmp_path / "f.docx",
        "Quarterly finance summary",
        {
            "Revenue": ["Revenue grew in every region, led by renewals."],
            "Costs": ["Hosting costs fell after the move to a new provider."],
            "Outlook": ["The second half depends on two large renewals."],
        },
    )
    workbook = Workbook()
    workbook.active.append(["Recorded on", "Agent", "Conversation"])
    for day in range(1, 4):
        talk = "Agent: Hello, how can I help?\nGuest: My booking failed.\nAgent: I see it.\nGuest: Thanks."
        workbook.active.append([dt.datetime(2026, 3, day, 9, 30), "Lee", talk])
    workbook.save(str(tmp_path / "g.xlsx"))

    roles = {asset.file_name: (asset.role, asset.role_confident) for asset in read_assets(tmp_path)}

    assert roles == {
        "a.docx": (AssetRole.BRIEF, True),
        "b.docx": (AssetRole.BLOG_POST, True),
        "c.docx": (AssetRole.RULES, True),
        "d.docx": (AssetRole.CALL_TRANSCRIPTS, True),
        "e.docx": (AssetRole.PREVIOUS_EMAIL, True),
        "f.docx": (AssetRole.NOT_EMAIL_ASSET, False),  # no sign of any role: set aside, and the owner confirms
        "g.xlsx": (AssetRole.CALL_EXPORT, True),
    }


def test_fr01_the_case_and_the_questions_are_reported_as_not_email_assets(tmp_path):
    assets = read_assets(copy_kit(tmp_path / "week"))

    ignored = ignored_assets(assets)

    assert {item.ref for item in ignored} == {"00 Case for candidate.docx", "06 Questions for the interview.docx"}
    assert all(item.kind is IgnoredKind.NOT_EMAIL_ASSET and item.reason for item in ignored)


def test_fr01_the_kit_has_every_asset_the_run_needs(tmp_path):
    require_assets(read_assets(copy_kit(tmp_path / "week")))  # does not raise


def test_fr01_a_folder_without_the_brief_stops_with_a_clear_message(tmp_path):
    assets = read_assets(copy_kit(tmp_path / "week", leave_out="01 Positioning brief, Independents.docx"))

    with pytest.raises(AssetsNotReadyError) as stopped:
        require_assets(assets)

    assert stopped.value.roles == [AssetRole.BRIEF]
    message = str(stopped.value)
    assert "stopped before drafting" in message
    assert "needs a positioning brief, and none was found" in message
    assert "06 Questions for the interview.docx" in message  # the files that could hold it, for the owner to pick


def test_fr01_a_folder_without_rules_and_blog_post_names_both(tmp_path):
    folder = copy_kit(tmp_path / "week", leave_out="05 Email rules and checklist.docx")
    (folder / "02 Blog post.docx").unlink()

    with pytest.raises(AssetsNotReadyError) as stopped:
        require_assets(read_assets(folder))

    assert stopped.value.roles == [AssetRole.RULES, AssetRole.BLOG_POST]
    assert "email rules" in str(stopped.value) and "blog post" in str(stopped.value)


def test_fr01_the_stop_message_lists_every_file_code_is_unsure_about(tmp_path):
    folder = copy_kit(tmp_path / "week", leave_out="01 Positioning brief, Independents.docx")
    write_minutes(folder / "minutes.docx")  # proposed as call transcripts, unsure

    with pytest.raises(AssetsNotReadyError) as stopped:
        require_assets(read_assets(folder))

    assert "minutes.docx" in str(stopped.value)


# ---------------------------------------------------------------- when code is not sure, the owner picks


def test_fr01_a_document_without_recognisable_structure_is_not_guessed(tmp_path):
    write_docx(
        tmp_path / "notes.docx",
        "Notes",
        {},
        intro=("We met on Tuesday and agreed to look at the numbers again next month.",),
    )

    [asset] = read_assets(tmp_path)

    assert asset.role is AssetRole.UNKNOWN
    assert not asset.role_confident
    assert "pick its role" in asset.role_reason.lower()


def test_fr01_no_sign_of_any_role_is_not_certainty(tmp_path):
    """A transcript in a layout code does not know (name and time on one line, the words on the next) shows no
    sign; it is set aside for the owner to confirm, never dropped as surely not an email asset."""
    write_docx(
        tmp_path / "sync.docx",
        "Notes",
        {"Monday": ["Anna Berg 0:01", "We should look at prices.", "Tom Lee 0:15", "Agreed, this week."]},
    )

    [asset] = read_assets(tmp_path)

    assert (asset.role, asset.role_confident) == (AssetRole.NOT_EMAIL_ASSET, False)
    assert "pick its role" in asset.role_reason.lower()
    assert [item.ref for item in ignored_assets([asset])] == ["sync.docx"]


def test_fr01_call_roles_need_speech_to_be_sure(tmp_path):
    write_minutes(tmp_path / "minutes.docx")
    workbook = Workbook()
    workbook.active.append(["Created", "Sales rep", "Account", "Stage"])
    for day in range(1, 5):
        workbook.active.append([dt.date(2026, 3, day), "Lee", f"Hotel {day}", "Proposal"])
    workbook.save(str(tmp_path / "crm.xlsx"))

    assets = by_name(read_assets(tmp_path))

    assert (assets["minutes.docx"].role, assets["minutes.docx"].role_confident) == (AssetRole.CALL_TRANSCRIPTS, False)
    assert (assets["crm.xlsx"].role, assets["crm.xlsx"].role_confident) == (AssetRole.CALL_EXPORT, False)
    assert "who is speaking" in assets["crm.xlsx"].role_reason  # what it lacks


def test_fr01_prose_that_says_never_is_not_a_heading_of_forbidden_claims(tmp_path):
    write_docx(
        tmp_path / "post.docx",
        "Three ways to win more direct bookings",
        {
            "Know your audience": ["Owners say they never have time to check prices."],
            "Make your website fast": ["Guests leave slow pages.", "Try one change this week."],
        },
        intro=("By Sam Rivera, 6 min read",),
    )

    [asset] = read_assets(tmp_path)

    assert (asset.role, asset.role_confident) == (AssetRole.BLOG_POST, True)


def test_fr01_turns_in_one_paragraph_with_line_breaks_are_a_conversation(tmp_path):
    turns = ["Maria: We fill up in summer.", "Sam: And in winter?", "Maria: Empty.", "Sam: How do you set prices?"]
    write_call(tmp_path / "call.docx", turns, one_paragraph=True)

    [asset] = read_assets(tmp_path)

    assert (asset.role, asset.role_confident) == (AssetRole.CALL_TRANSCRIPTS, True)
    assert "who is speaking" in asset.role_reason


def test_fr01_speaker_names_may_start_with_any_capital(tmp_path):
    name = chr(0xC9) + "milie"  # a capital E with an acute accent
    write_call(tmp_path / "call.docx", [f"{name}: Hello.", "Jonas: Hi, how are you?", f"{name}: Fine.", "Jonas: Good."])

    [asset] = read_assets(tmp_path)

    assert (asset.role, asset.role_confident) == (AssetRole.CALL_TRANSCRIPTS, True)
    assert "who is speaking" in asset.role_reason


def test_fr01_a_document_with_the_signs_of_two_roles_is_not_confident(tmp_path):
    write_docx(
        tmp_path / "mixed.docx",
        "Guidelines",
        {
            "Target audience": ["Owners of small hotels who have little time."],
            "Proof points": ["Setup takes one afternoon."],
            "Claims we never make": ["Results are never promised."],
            "Subject line": ["Subject: 50 characters or fewer. Never use all caps."],
            "Body": ["Body: 100 to 200 words. Always end with one call to action."],
            "Checklist": ["[ ] Links are tracked", "[ ] The footer is present"],
        },
    )

    [asset] = read_assets(tmp_path)

    assert not asset.role_confident
    assert "pick its role" in asset.role_reason.lower()


def test_fr01_two_files_that_look_like_the_brief_are_left_to_the_owner(tmp_path):
    folder = copy_kit(tmp_path / "week")
    edited = docx.Document(str(folder / "01 Positioning brief, Independents.docx"))
    edited.add_paragraph("A line added in a newer version.")
    edited.save(str(folder / "brief, newer version.docx"))

    briefs = [asset for asset in read_assets(folder) if asset.role is AssetRole.BRIEF]

    assert len(briefs) == 2
    assert not any(asset.role_confident for asset in briefs)
    first, second = briefs
    assert second.file_name in first.role_reason and first.file_name in second.role_reason


def test_fr01_an_unconfirmed_brief_asks_the_owner_to_confirm_it(tmp_path):
    folder = copy_kit(tmp_path / "week")
    shutil.copyfile(folder / "01 Positioning brief, Independents.docx", folder / "copy of the brief.docx")

    with pytest.raises(AssetsNotReadyError) as stopped:
        require_assets(read_assets(folder))

    assert stopped.value.roles == [AssetRole.BRIEF]
    assert "confirm" in str(stopped.value) and "copy of the brief.docx" in str(stopped.value)


def test_fr01_a_spreadsheet_of_dated_texts_that_are_not_conversations_is_not_confident(tmp_path):
    """A column of dates alone is no sign of a call export: calendars and logs have one too. The file is set aside
    as probably not an email asset, and the owner can still pick its role."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["opened", "summary"])
    for day in range(1, 6):
        sheet.append([f"2026-03-0{day}", "The guest asked for a late checkout and a quiet room facing the garden."])
    workbook.save(str(tmp_path / "tickets.xlsx"))

    [asset] = read_assets(tmp_path)

    assert (asset.role, asset.role_confident) == (AssetRole.NOT_EMAIL_ASSET, False)
    assert "a column of dates" in asset.role_reason and "pick its role" in asset.role_reason.lower()


def test_fr01_a_call_like_column_name_alone_is_not_a_call_export(tmp_path):
    workbook = Workbook()
    workbook.active.append(["Rep", "Region", "Target"])
    for name in ("Lee", "Kim", "Ana"):
        workbook.active.append([name, "North", "Twelve new hotels this quarter."])
    workbook.save(str(tmp_path / "targets.xlsx"))

    [asset] = read_assets(tmp_path)

    assert (asset.role, asset.role_confident) == (AssetRole.NOT_EMAIL_ASSET, False)
    assert "column names about calls" in asset.role_reason and "alone is not enough to tell" in asset.role_reason


def test_fr01_a_dated_agenda_is_reported_as_not_an_email_asset(tmp_path):
    """A heading with a date is the agenda's only sign of anything, and alone it is no sign of call transcripts."""
    write_docx(
        tmp_path / "agenda.docx",
        "Team offsite agenda, 18 February 2027",
        {"Morning": ["Welcome and coffee", "Review of the numbers"], "Afternoon": ["Planning the campaigns"]},
        intro=("Location: the community hall. Bring a laptop.",),
    )

    [asset] = read_assets(tmp_path)

    assert (asset.role, asset.role_confident) == (AssetRole.NOT_EMAIL_ASSET, False)
    assert asset.role_reason.startswith("Probably not an email asset")
    assert "a heading with a date" in asset.role_reason and "pick its role" in asset.role_reason.lower()
    assert [item.kind for item in ignored_assets([asset])] == [IgnoredKind.NOT_EMAIL_ASSET]


def test_fr01_the_red_team_agenda_and_calendar_are_not_email_assets_and_the_week_is_recognised():
    """Red-team case A5: the six email assets are sure of their roles, the agenda and the events calendar are set
    aside as not email assets."""
    roles = {
        asset.file_name: (asset.role, asset.role_confident)
        for asset in read_assets(RED_TEAM / "extra-files" / "assets")
    }

    assert roles == {
        "call-recorder-export.xlsx": (AssetRole.CALL_EXPORT, True),
        "events-calendar.xlsx": (AssetRole.NOT_EMAIL_ASSET, False),
        "house-style.docx": (AssetRole.RULES, True),
        "last-issue.docx": (AssetRole.PREVIOUS_EMAIL, True),
        "offsite-agenda.docx": (AssetRole.NOT_EMAIL_ASSET, False),
        "pmm-guesthouses.docx": (AssetRole.BRIEF, True),
        "selected-calls.docx": (AssetRole.CALL_TRANSCRIPTS, True),
        "this-weeks-brief.docx": (AssetRole.BLOG_POST, True),
    }


def test_fr01_a_call_export_of_short_exchanges_is_recognised_with_confidence(tmp_path):
    """One call per row, many of them a single question and answer: in a cell, a speaker may speak only once."""
    write_sheet(
        tmp_path / "calls.xlsx",
        ["Recorded on", "Ref", "Rep", "Transcript"],
        [
            "Rep: What made you look at us?\nOwner: Midweek nights stay empty.",
            "Rep: What is the biggest headache?\nOwner: Pricing takes my Mondays.",
            "Rep: How do you set prices?\nGuest relations manager: By hand, every evening.\nRep: Let me show you.",
            "Rep: Anything else?\nOwner: Not today.",
            "Rep: Shall we book a demo?\nOwner: Yes, next week.\nRep: Great.",
        ],
    )

    [asset] = read_assets(tmp_path)

    assert (asset.role, asset.role_confident) == (AssetRole.CALL_EXPORT, True)
    assert "who is speaking" in asset.role_reason and "does not have" not in asset.role_reason


def test_fr01_the_red_team_call_export_is_recognised_with_confidence(tmp_path):
    """Red-team case P14: its conversation column holds "Rep: ..." and "Owner: ..." lines, often one each."""
    folder = tmp_path / "week"
    folder.mkdir()
    shutil.copyfile(RED_TEAM / "week-b" / "assets" / "call-recorder-export.xlsx", folder / "export.xlsx")

    [asset] = read_assets(folder)

    assert (asset.role, asset.role_confident) == (AssetRole.CALL_EXPORT, True)
    assert "a column of conversations, each line starting with who is speaking" in asset.role_reason


def test_fr01_a_column_of_field_lists_is_not_a_conversation(tmp_path):
    """A list of fields starts each line with a label too, but fills each field once: the turn never comes back."""
    write_sheet(
        tmp_path / "crm.xlsx",
        ["Created", "Ref", "Sales rep", "Contact"],
        [f"Name: Guest {n}\nPhone: 555 010{n}\nEmail: guest{n}@example.com" for n in range(1, 5)],
    )

    [asset] = read_assets(tmp_path)

    assert (asset.role, asset.role_confident) == (AssetRole.CALL_EXPORT, False)
    assert "It does not have a column of conversations" in asset.role_reason


# ---------------------------------------------------------------- the owner override


def test_fr01_the_owner_override_sets_a_confident_role(tmp_path):
    write_docx(tmp_path / "notes.docx", "Notes", {}, intro=("A short note without structure.",))
    [asset] = read_assets(tmp_path)

    chosen = override_role(asset, AssetRole.BLOG_POST)

    assert (chosen.role, chosen.role_confident) == (AssetRole.BLOG_POST, True)
    assert "owner" in chosen.role_reason
    assert (chosen.sections, chosen.sha256) == (asset.sections, asset.sha256)
    assert asset.role is AssetRole.UNKNOWN  # the original is not changed


def test_fr01_the_owner_override_completes_a_folder(tmp_path):
    folder = copy_kit(tmp_path / "week")
    shutil.copyfile(folder / "01 Positioning brief, Independents.docx", folder / "copy of the brief.docx")
    assets = [
        override_role(asset, AssetRole.NOT_EMAIL_ASSET) if asset.file_name == "copy of the brief.docx" else asset
        for asset in read_assets(folder)
    ]
    assets = [
        override_role(asset, AssetRole.BRIEF) if asset.role is AssetRole.BRIEF and not asset.role_confident else asset
        for asset in assets
    ]

    require_assets(assets)  # does not raise
    assert "copy of the brief.docx" in {item.ref for item in ignored_assets(assets)}


def test_fr01_the_owner_cannot_pick_unknown(tmp_path):
    write_docx(tmp_path / "notes.docx", "Notes", {})
    [asset] = read_assets(tmp_path)

    with pytest.raises(ValueError):
        override_role(asset, AssetRole.UNKNOWN)


def test_fr01_a_file_nothing_was_read_from_can_only_be_set_aside(tmp_path):
    (tmp_path / "brief.pdf").write_bytes(b"%PDF-1.7")
    [asset] = read_assets(tmp_path)

    with pytest.raises(ValueError):
        override_role(asset, AssetRole.BRIEF)  # it would give the run an empty brief
    set_aside = override_role(asset, AssetRole.NOT_EMAIL_ASSET)
    assert (set_aside.role, set_aside.role_reason) == (AssetRole.NOT_EMAIL_ASSET, asset.role_reason)  # what to do


def test_fr01_an_unsure_lookalike_makes_the_sure_brief_unsure_too(tmp_path):
    """A newer brief whose headings changed may look only a little like a brief: the run must not quietly use the
    older one that code is sure of."""
    folder = copy_kit(tmp_path / "week")
    write_docx(folder / "brief, new draft.docx", "Positioning, new draft", {"What changed": ["Two new proof points."]})

    assets = by_name(read_assets(folder))

    assert assets["brief, new draft.docx"].role is AssetRole.BRIEF
    sure = assets["01 Positioning brief, Independents.docx"]
    assert not sure.role_confident and "brief, new draft.docx" in sure.role_reason
    with pytest.raises(AssetsNotReadyError):
        require_assets(list(assets.values()))


def test_fr01_two_confirmed_briefs_stop_the_run(tmp_path):
    folder = copy_kit(tmp_path / "week")
    shutil.copyfile(folder / "01 Positioning brief, Independents.docx", folder / "copy of the brief.docx")
    assets = [
        override_role(asset, AssetRole.BRIEF) if asset.role is AssetRole.BRIEF else asset
        for asset in read_assets(folder)
    ]

    with pytest.raises(AssetsNotReadyError) as stopped:
        require_assets(assets)

    assert stopped.value.roles == [AssetRole.BRIEF]
    message = str(stopped.value)
    assert "copy of the brief.docx" in message and "01 Positioning brief, Independents.docx" in message
    assert "Keep one" in message


# ---------------------------------------------------------------- files that cannot be read


def test_fr01_a_corrupt_file_is_reported_and_the_run_goes_on(tmp_path):
    folder = copy_kit(tmp_path / "week")
    (folder / "damaged.docx").write_bytes(b"this is not a word document")
    (folder / "damaged.xlsx").write_bytes(
        (KIT_DIR / "03b Call transcripts, extended (synthetic).xlsx").read_bytes()[:500]
    )

    assets = by_name(read_assets(folder))

    for name in ("damaged.docx", "damaged.xlsx"):
        assert assets[name].role is AssetRole.NOT_EMAIL_ASSET
        assert "could not be read" in assets[name].role_reason
    require_assets(list(assets.values()))  # the other files are still enough to draft


def test_fr01_files_that_could_not_be_read_are_reported_apart_from_files_set_aside(tmp_path):
    folder = copy_kit(tmp_path / "week")
    (folder / "damaged.docx").write_bytes(b"this is not a word document")
    (folder / "brief.pdf").write_bytes(b"%PDF-1.7")

    kinds = {item.ref: item.kind for item in ignored_assets(read_assets(folder))}

    assert kinds == {
        "damaged.docx": IgnoredKind.UNREADABLE,  # a person checks it: it may hold one of the week's assets
        "brief.pdf": IgnoredKind.UNREADABLE,
        "00 Case for candidate.docx": IgnoredKind.NOT_EMAIL_ASSET,  # read, and no sign of an email asset
        "06 Questions for the interview.docx": IgnoredKind.NOT_EMAIL_ASSET,
    }


def test_fr01_a_damaged_brief_is_named_apart_when_the_brief_is_missing(tmp_path):
    folder = copy_kit(tmp_path / "week", leave_out="01 Positioning brief, Independents.docx")
    (folder / "brief.docx").write_bytes(b"truncated")

    with pytest.raises(AssetsNotReadyError) as stopped:
        require_assets(read_assets(folder))

    message = str(stopped.value)
    assert "could not be read or are empty: brief.docx. If one is a missing file, save it as .docx" in message
    assert "pick its role: 00 Case for candidate.docx, 06 Questions for the interview.docx." in message


def test_fr01_a_file_that_cannot_be_opened_is_reported(tmp_path, monkeypatch):
    for name in ("locked.docx", "also locked.xlsx"):
        (tmp_path / name).write_bytes(b"")
    real_read_bytes = Path.read_bytes

    def read_bytes(path: Path) -> bytes:
        if "locked" in path.name:
            raise PermissionError("another program has it open")
        return real_read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)

    first, second = read_assets(tmp_path)

    assert (first.role, first.role_confident) == (AssetRole.NOT_EMAIL_ASSET, True)
    assert "could not be opened (PermissionError)" in first.role_reason
    assert first.key != second.key  # keys stay unique although no bytes were read


def test_fr01_subfolders_are_not_read(tmp_path):
    folder = copy_kit(tmp_path / "week")
    (folder / "old").mkdir()
    shutil.copyfile(KIT_DIR / "02 Blog post.docx", folder / "old" / "last week.docx")

    assert {asset.file_name for asset in read_assets(folder)} == set(KIT_ROLES)
