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
from app.ingest import MissingAssetsError, ignored_assets, override_role, read_assets, require_assets

from .conftest import KIT_DIR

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


# ---------------------------------------------------------------- acceptance on the kit


def test_fr01_the_kit_assets_get_their_roles_with_confidence(tmp_path):
    assets = by_name(read_assets(copy_kit(tmp_path / "week")))

    assert {name: asset.role for name, asset in assets.items()} == KIT_ROLES
    assert all(asset.role_confident for asset in assets.values())
    assert all(asset.role_reason for asset in assets.values())


def test_fr01_renaming_the_files_changes_no_role(tmp_path):
    expected = {asset.sha256: asset.role for asset in read_assets(copy_kit(tmp_path / "named"))}

    renamed = read_assets(copy_kit(tmp_path / "neutral", neutral_names=True))

    assert all(asset.file_name.startswith("file ") for asset in renamed)
    assert {asset.sha256: asset.role for asset in renamed} == expected
    assert all(asset.role_confident for asset in renamed)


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
        "f.docx": (AssetRole.NOT_EMAIL_ASSET, True),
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

    with pytest.raises(MissingAssetsError) as stopped:
        require_assets(assets)

    assert stopped.value.roles == [AssetRole.BRIEF]
    message = str(stopped.value)
    assert "stopped before drafting" in message
    assert "needs a positioning brief, and none was found" in message
    assert "06 Questions for the interview.docx" in message  # the files that could hold it, for the owner to pick


def test_fr01_a_folder_without_rules_and_blog_post_names_both(tmp_path):
    folder = copy_kit(tmp_path / "week", leave_out="05 Email rules and checklist.docx")
    (folder / "02 Blog post.docx").unlink()

    with pytest.raises(MissingAssetsError) as stopped:
        require_assets(read_assets(folder))

    assert stopped.value.roles == [AssetRole.RULES, AssetRole.BLOG_POST]
    assert "email rules" in str(stopped.value) and "blog post" in str(stopped.value)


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

    with pytest.raises(MissingAssetsError) as stopped:
        require_assets(read_assets(folder))

    assert stopped.value.roles == [AssetRole.BRIEF]
    assert "confirm" in str(stopped.value) and "copy of the brief.docx" in str(stopped.value)


def test_fr01_a_spreadsheet_of_dated_texts_that_are_not_conversations_is_not_confident(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["opened", "summary"])
    for day in range(1, 6):
        sheet.append([f"2026-03-0{day}", "The guest asked for a late checkout and a quiet room facing the garden."])
    workbook.save(str(tmp_path / "tickets.xlsx"))

    [asset] = read_assets(tmp_path)

    assert asset.role is AssetRole.CALL_EXPORT
    assert not asset.role_confident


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
    assert {"damaged.docx", "damaged.xlsx"} <= {item.ref for item in ignored_assets(list(assets.values()))}
    require_assets(list(assets.values()))  # the other files are still enough to draft


def test_fr01_a_damaged_brief_is_named_when_the_brief_is_missing(tmp_path):
    folder = copy_kit(tmp_path / "week", leave_out="01 Positioning brief, Independents.docx")
    (folder / "brief.docx").write_bytes(b"truncated")

    with pytest.raises(MissingAssetsError) as stopped:
        require_assets(read_assets(folder))

    assert "brief.docx" in str(stopped.value)


def test_fr01_subfolders_are_not_read(tmp_path):
    folder = copy_kit(tmp_path / "week")
    (folder / "old").mkdir()
    shutil.copyfile(KIT_DIR / "02 Blog post.docx", folder / "old" / "last week.docx")

    assert {asset.file_name for asset in read_assets(folder)} == set(KIT_ROLES)
