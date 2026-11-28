"""Reading files into Assets (FR-01): documents keep their headings, lines and tables in order; spreadsheets keep
their header and every record as text. Deciding what each file is for is tested with role detection."""

from __future__ import annotations

from app.contracts import AssetRole
from app.ingest.readers import read_asset

from .conftest import KIT_DIR


def test_fr01_a_document_becomes_sections_with_headings_lines_and_tables():
    asset = read_asset(KIT_DIR / "01 Positioning brief, Independents.docx")

    assert (asset.role, asset.role_confident, asset.key) == (AssetRole.UNKNOWN, False, asset.sha256[:8])
    assert asset.title.startswith("Positioning brief")
    assert [section.id for section in asset.sections] == [f"{asset.key}#{n}" for n in range(1, len(asset.sections) + 1)]
    assert "Approved proof points" in [section.heading for section in asset.sections]
    change_log = next(section for section in asset.sections if section.heading == "Change log")
    assert any(" | " in line for line in change_log.lines)  # the table, one line per row


def test_fr01_a_section_includes_its_heading():
    blog = read_asset(KIT_DIR / "02 Blog post.docx")

    first_check = next(section for section in blog.sections if section.heading.startswith("1."))

    assert "14 days" in first_check.heading and first_check.lines


def test_fr01_a_spreadsheet_becomes_its_header_and_text_records():
    export = read_asset(KIT_DIR / "03b Call transcripts, extended (synthetic).xlsx")

    assert export.columns[:3] == ["id", "date", "segment"]
    assert len(export.rows) == 52
    assert (export.rows[0]["date"], export.rows[0]["rooms"]) == ("2026-08-10", "11")
    assert all(isinstance(value, str) for row in export.rows for value in row.values())


def test_fr01_an_unsupported_file_is_not_read_and_says_why(tmp_path):
    path = tmp_path / "notes.pdf"
    path.write_bytes(b"%PDF-1.7")

    asset = read_asset(path)

    assert (asset.sections, asset.rows) == ([], [])
    assert (asset.role, asset.role_confident) == (AssetRole.NOT_EMAIL_ASSET, True)
    assert "not a supported file type" in asset.role_reason
    assert "save it as .docx or .xlsx and add it again" in asset.role_reason  # what to do


def test_fr01_a_damaged_document_is_not_read_and_says_why(tmp_path):
    path = tmp_path / "brief.docx"
    path.write_bytes(b"PK this was cut off")

    asset = read_asset(path)

    assert (asset.sections, asset.role, asset.role_confident) == ([], AssetRole.NOT_EMAIL_ASSET, True)
    assert "could not be read as .docx (PackageNotFoundError)" in asset.role_reason  # the error, for whoever fixes it
    assert "may be damaged" in asset.role_reason
    assert "save it as .docx or .xlsx and add it again" in asset.role_reason  # what to do


def test_fr01_an_office_lock_file_is_explained(tmp_path):
    path = tmp_path / "~$brief.docx"
    path.write_bytes(b"\x08user name" + bytes(150))

    asset = read_asset(path)

    assert asset.role is AssetRole.NOT_EMAIL_ASSET
    assert "the small file Word or Excel keeps while a document is open" in asset.role_reason
