"""The review screen and its API (FR-01, FR-05, FR-12, FR-20, FR-22, FR-23, FR-24, FR-33, FR-34), task W3.2, and the
approvals inbox (FR-24, FR-30), task W4.3.

The routes run through FastAPI's test client. The pipeline and the run records are W3.1's; here they are stand-ins
that return review packs built by hand from the kit's reference draft (`tests/checks_kit.py`). The re-check is the
real checker, so editing a sentence gives the checks the app would give. A few tests run the real pipeline instead:
on a pack stored by hand (a restart), or on the kit with the recorded model answers.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.checks import check_draft, make_check, reading_order
from app.contracts import (
    Angle,
    AssetRole,
    AssetSummary,
    Check,
    ChecklistItem,
    CheckResult,
    CheckStatus,
    ClaimFlag,
    Draft,
    IgnoredItem,
    IgnoredKind,
    OwnerEdit,
    Quote,
    ReviewPack,
    RunRecord,
    Theme,
    VoiceOfCustomer,
)
from app.ingest.readers import read_asset
from app.llm.errors import LLMNotConfiguredError, LLMUnavailableError
from app.marketing_os import approvals, reads, runs
from app.web import folders
from app.web.edits import DraftTexts, draft_texts, owner_edits
from app.web.emails import week_of
from app.web.export import hubspot_export
from app.web.server import create_app
from app.web.view import evidence_words
from app.weekly_email import pipeline

from .checks_kit import (
    APPROVAL_MODE_INDEX,
    BLOG_CHECK_1,
    BLOG_CHECK_4,
    BRIEF_OWNER,
    COMPETITORS,
    FILES,
    PP1_INDEX,
    PP1_SENTENCE,
    blog,
    example_draft,
    kit_knowledge,
    kit_source_texts,
    transcript_id,
)
from .conftest import KIT_AS_OF, KIT_DIR, fast_settings
from .os_helpers import stored_before_d49, teams_where_the_writer_owns_the_brief, teams_without_the_brief_owner

DRAFT_READY = dt.datetime(2026, 11, 27, 9, 0, tzinfo=dt.UTC)
SECOND_READ_SENTENCE = "Your bookings will go up."
LINK = "https://example.com/blog/five-weekly-checks"


def kit_pack(run_id: str = "run-1", **changes: Any) -> ReviewPack:
    """A review pack for the kit's reference draft, as a run on the kit would give it."""
    draft = example_draft()
    knowledge = kit_knowledge(
        checklist=[
            ChecklistItem(text="Unengaged-contacts toggle", checked_by_app=False),
            ChecklistItem(text="Subject length", checked_by_app=True),
        ],
        audience_rules=["Exclude contacts in an active sales sequence."],
    )
    theme = Theme(
        id="T1",
        label="See changes before they go live",
        call_ids=["call_005", "call_018"],
        by_language={"nl": 1, "en": 1},
        quotes=[Quote(call_id="call_005", text="Ik wil het eerst zien.", language="nl", english="I want to see it.")],
    )
    pack = ReviewPack(
        run=RunRecord(run_id=run_id, started_at=DRAFT_READY, as_of=KIT_AS_OF, draft_ready_at=DRAFT_READY),
        assets=[
            AssetSummary(file_name=name, role=role, role_confident=True, role_reason="Its structure says so.")
            for role, name in FILES.items()
        ],
        audience="Independents",
        cta_url=LINK,
        knowledge=knowledge,
        blog_sections=read_asset(KIT_DIR / FILES[AssetRole.BLOG_POST]).sections,
        source_texts=kit_source_texts(),
        sources=knowledge.sources,
        banners=["The brief is overdue for its quarterly review."],
        ignored=[
            IgnoredItem(kind=IgnoredKind.OTHER_SEGMENT, ref="call_002", reason="Its segment is Chain."),
            IgnoredItem(kind=IgnoredKind.OTHER_SEGMENT, ref="call_003", reason="Its segment is Chain."),
            IgnoredItem(kind=IgnoredKind.QUARANTINED_LINE, ref="call_004", reason="It addresses an AI system."),
        ],
        voc=VoiceOfCustomer(themes=[theme], competitor_names=COMPETITORS),
        angles=[
            Angle(
                id="A1",
                title="See changes before they go live",
                rationale="Customers ask for it.",
                blog_section_id=blog(BLOG_CHECK_4),
                theme_id="T1",
                evidence_calls=2,
                evidence_by_language={"nl": 1, "en": 1},
            ),
            Angle(
                id="A2", title="Start with the next 14 days", rationale="A habit.", blog_section_id=blog(BLOG_CHECK_1)
            ),
        ],
        draft=draft,
        checks=code_checks(draft),
    )
    return pack.model_copy(update=changes)


def code_checks(draft: Draft) -> CheckResult:
    return check_draft(draft, kit_knowledge(), kit_source_texts(), COMPETITORS)


@dataclass
class Backend:
    """Stand-ins for the pipeline and the run records (W3.1), with what the screen asked of them. They behave as
    W3.1's interface says: `run_week` and `choose_angle` store the pack, `read_for_approval` adds its new flags to
    the stored pack, and `recheck` keeps a flag while its sentence is still in a part of the same name. Like the
    `fake` provider, `choose_angle` writes an angle's draft with the same texts every time, and, like the pipeline,
    gives every new draft its own `draft_ready_at`."""

    packs: dict[str, ReviewPack] = field(default_factory=dict)
    next_pack: ReviewPack | None = None
    run_calls: list[dict[str, Any]] = field(default_factory=list)
    approval_drafts: list[Draft] = field(default_factory=list)
    approvals: list[tuple[str, list[OwnerEdit], dt.datetime]] = field(default_factory=list)
    saved: list[str] = field(default_factory=list)  # packs the screen wrote back: must stay empty
    angle_fails: bool = False
    second_read_error: Exception | None = None
    during_read: Any = None  # what another tab does while the approval read runs
    first_drafts: dict[str, Draft] = field(default_factory=dict)  # each run's draft as the run wrote it

    def run_week(self, folder: Path, *, settings, audience="", roles=None, cta_url="", fault=None) -> ReviewPack:
        self.run_calls.append({"folder": folder, "audience": audience, "roles": roles, "cta_url": cta_url})
        pack = self.next_pack or kit_pack()
        missing = sorted(set(roles or {}) - {asset.file_name for asset in pack.assets})
        if missing:
            raise ValueError(f"A role was picked for {missing[0]}, which is not one of this week's files.")
        self.packs[pack.run.run_id] = pack
        return pack

    def choose_angle(self, pack: ReviewPack, angle_id: str, *, settings, fault=None) -> ReviewPack:
        if angle_id not in {angle.id for angle in pack.angles}:
            raise ValueError(angle_id)
        if self.angle_fails:
            raise LLMUnavailableError("The model did not answer, and neither did the fallback model.")
        first = self.first_drafts.setdefault(pack.run.run_id, pack.draft)
        draft = first.model_copy(update={"angle_id": angle_id})
        if angle_id != first.angle_id:
            draft.subject = draft.subject.model_copy(update={"text": "Start with the next two weeks"})
        run = pack.run.model_copy(update={"draft_ready_at": pack.run.draft_ready_at + dt.timedelta(seconds=1)})
        chosen = pack.model_copy(update={"run": run, "draft": draft, "checks": code_checks(draft), "claim_flags": []})
        self.packs[pack.run.run_id] = chosen
        return chosen

    def recheck(self, pack: ReviewPack, draft: Draft) -> CheckResult:
        result = code_checks(draft)
        for part in reading_order(draft):
            for flag in pack.claim_flags:
                if flag.part == part.name and flag.sentence in part.text:
                    result.checks.append(second_read_check(part, flag.sentence))
        return result

    def read_for_approval(self, pack: ReviewPack, draft: Draft, *, settings, fault=None):
        """The code checks, and a second read that flags one paraphrased promise when the owner wrote it."""
        self.approval_drafts.append(draft)
        if self.during_read:
            self.during_read()
        if self.second_read_error:
            raise self.second_read_error
        flags = [
            ClaimFlag(
                part=part.name, index=part.index, sentence=SECOND_READ_SENTENCE, kind="promise", reason="A promise."
            )
            for part in reading_order(draft)
            if SECOND_READ_SENTENCE in part.text and draft != pack.draft
        ]
        stored = self.packs[pack.run.run_id]
        self.packs[pack.run.run_id] = stored.model_copy(update={"claim_flags": [*stored.claim_flags, *flags]})
        return self.recheck(self.packs[pack.run.run_id], draft), flags

    def save_pack(self, pack: ReviewPack, settings) -> None:
        self.saved.append(pack.run.run_id)
        self.packs[pack.run.run_id] = pack

    def load_pack(self, run_id: str, settings) -> ReviewPack | None:
        return self.packs.get(run_id)

    def record_approval(self, run_id: str, edits: list[OwnerEdit], approved_at: dt.datetime, settings) -> RunRecord:
        self.approvals.append((run_id, edits, approved_at))
        run = self.packs[run_id].run
        minutes = (approved_at - run.draft_ready_at).total_seconds() / 60
        record = run.model_copy(
            update={"owner_edits": edits, "approved_at": approved_at, "minutes_to_approval": minutes}
        )
        self.packs[run_id] = self.packs[run_id].model_copy(update={"run": record})  # the record is stored
        return record


def second_read_check(part, sentence: str) -> Check:
    reason = "The AI flags this sentence: it states a promise the brief does not cover."
    next_step = f"Ask {BRIEF_OWNER} to approve this sentence, or rewrite it."
    return make_check(part, "FR-33", "second read", CheckStatus.AMBER, sentence, reason, next_step, BRIEF_OWNER)


@pytest.fixture
def backend(monkeypatch) -> Backend:
    stand_in = Backend()
    for name in ("run_week", "choose_angle", "recheck", "read_for_approval"):
        monkeypatch.setattr(pipeline, name, getattr(stand_in, name))
    for name in ("save_pack", "load_pack", "record_approval"):
        monkeypatch.setattr(runs, name, getattr(stand_in, name))
    return stand_in


@pytest.fixture
def settings(tmp_path):
    week = tmp_path / "week"
    week.mkdir()
    return fast_settings(data_dir=tmp_path / "data", sample_folders=(week,), cta_url=LINK)


@pytest.fixture
def client(backend, settings) -> TestClient:
    return TestClient(create_app(settings))


def start(client: TestClient, **form: str) -> dict[str, Any]:
    response = client.post("/api/runs", data={"folder": "sample:week", **form})
    assert response.status_code == 200, response.text
    return response.json()


def texts(**changes: Any) -> dict[str, Any]:
    """The texts of the reference draft as the screen sends them; `body={index: text}` edits sentences."""
    sent = draft_texts(example_draft()).model_dump()
    for index, text in changes.pop("body", {}).items():
        sent["body"][index] = text
    return {**sent, **changes}


def approve_all(settings, run_id: str = "run-1") -> None:
    """The owner approves every pending request of the run, as the inbox does."""
    for request in approvals.requests_for_run(run_id, settings):
        if request.status == "pending":
            approvals.decide(request.id, "approved", settings)


def amber_id(checks: dict[str, Any]) -> str:
    return next(check["id"] for check in checks["checks"] if check["status"] == "amber" and check["blocks"])


# ---------------------------------------------------------------- the pack (FR-22)


def test_fr22_a_transcript_source_is_named_by_its_number_not_its_id(client, backend):
    draft = example_draft()
    draft.body[6] = draft.body[6].model_copy(update={"source_ids": [transcript_id(2)]})
    backend.next_pack = kit_pack(draft=draft, checks=code_checks(draft))

    (source,) = start(client)["pack"]["draft"]["body"][6]["sources"]

    assert (source["id"], source["label"]) == (transcript_id(2), "call transcript 2") and source["text"]


def test_fr22_changing_the_files_starts_a_new_run_on_a_new_folder_and_the_earlier_one_keeps_its_own(
    client, backend, settings
):
    week = settings.sample_folders[0]
    (week / "brief.docx").write_bytes(b"brief")
    (week / "calls.xlsx").write_bytes(b"calls")
    changed = {"folder": "sample:week", "leave_out": json.dumps(["calls.xlsx"]), "cta_url": LINK}

    answer = client.post("/api/runs", data=changed, files=[("files", ("more-calls.xlsx", b"more"))])

    assert answer.status_code == 200 and answer.json()["folder"].startswith("upload:")
    used = backend.run_calls[-1]["folder"]
    assert sorted(path.name for path in used.iterdir()) == ["brief.docx", "more-calls.xlsx"]
    assert sorted(path.name for path in week.iterdir()) == ["brief.docx", "calls.xlsx"]  # the base is untouched
    unknown = client.post("/api/runs", data={**changed, "leave_out": json.dumps(["nothing.docx"])})
    assert unknown.status_code == 400 and "not one of these files" in unknown.json()["detail"]
    many = [("files", (f"f{n}.docx", b"x")) for n in range(folders.MAX_FILES)]  # with the base's one file: too many
    assert client.post("/api/runs", data=changed, files=many).status_code == 413
    setup = client.get("/api/setup").json()["samples"]
    assert setup[0]["files"] == ["brief.docx", "calls.xlsx"]  # the start form lists them


def test_fr22_the_page_holds_every_part_of_the_review_screen(client):
    page = client.get("/").text

    for part in ("start-form", "files", "sample", "cta-url", "audience", "assets", "angles", "draft", "checks", "why",
                 "ignored", "manual", "sources", "approve", "export"):  # fmt: skip
        assert f'id="{part}"' in page
    assert "innerHTML" not in page  # the run's texts are inserted as text, never as HTML


def test_fr22_the_page_counts_like_the_checker_and_the_download_declares_its_encoding(client):
    script = client.get("/").text.split("<script>", 1)[1]

    assert "[...text].length" in script and "[...textarea.value].length" in script  # characters, not UTF-16 units
    assert ".value.length" not in script and "text.length" not in script.replace("[...text].length", "")
    assert '<meta charset="utf-8">' in script  # the downloaded HTML file says it is UTF-8


def test_fr22_a_run_on_a_sample_folder_shows_the_whole_pack(client, backend, settings):
    screen = start(client)
    pack, checks = screen["pack"], screen["checks"]

    assert backend.run_calls[0]["folder"] == settings.sample_folders[0] and screen["folder"] == "sample:week"
    assert pack["draft"]["body"][APPROVAL_MODE_INDEX]["sources"][0]["label"].startswith("blog post: 4.")
    assert pack["draft"]["body"][PP1_INDEX]["sources"] == [
        {
            "id": "PP1",
            "label": "positioning brief: proof point 1",
            "text": next(t.text for t in kit_source_texts() if t.id == "PP1"),
        }
    ]
    labels = [source["label"] for source in pack["draft"]["body"][6]["sources"]]
    assert labels == ["call_005 (call export)", "call_018 (call export)"]
    assert pack["why_angle"]["title"] == "See changes before they go live"
    assert pack["why_angle"]["evidence"] == "2 calls ask about this (1 in Dutch, 1 in English)."
    assert pack["why_angle"]["quotes"][0]["english"] == "I want to see it."
    assert [group["title"] for group in pack["ignored"]["groups"]] == [
        "2 calls from other segments (the audience is Independents)",
        "1 line addressed to AI systems (quarantined)",
    ]
    assert pack["manual"] == {
        "checklist": ["Unengaged-contacts toggle"],
        "required_parts": ["One hook sentence", "one insight", "one proof point", "one call to action"],
        "audience_rules": ["Exclude contacts in an active sales sequence."],
    }
    assert pack["banners"] == ["The brief is overdue for its quarterly review."]
    assert "Overdue for its quarterly review" in pack["sources"][0]["note"]
    assert [row["state"] for row in checks["rows"]] == ["needs_approval"] and checks["blocked"]


def test_fr22_the_evidence_names_languages_and_keeps_a_code_it_does_not_know():
    angle = Angle(id="A1", title="t", rationale="r", blog_section_id="s", evidence_calls=4)

    words = evidence_words(angle.model_copy(update={"evidence_by_language": {"NL": 2, "xx": 1, "de": 1}}))

    assert words == "4 calls ask about this (2 in Dutch, 1 in German, 1 in xx)."
    assert evidence_words(angle.model_copy(update={"evidence_calls": 0})).endswith("on the blog post alone.")
    one = angle.model_copy(update={"evidence_calls": 1, "evidence_by_language": {"en": 1}})
    assert evidence_words(one) == "1 call asks about this (1 in English)."


def test_fr22_every_red_and_amber_says_what_is_wrong_and_what_to_do(client):
    run_id = start(client)["pack"]["run_id"]

    checks = client.post(f"/api/runs/{run_id}/check", json=texts(body={0: "A revolutionary way to win."})).json()

    serious = [check for check in checks["checks"] if check["status"] in ("red", "amber")]
    assert {check["status"] for check in serious} == {"red", "amber"}
    assert all(check["reason"] and check["next_step"] and check["part_label"] for check in serious)
    assert checks["checks"][0]["status"] == "red"  # most serious first


def test_fr22_without_a_draft_the_pack_says_why_in_plain_words(client, backend):
    error = "The brief is missing. Add it and run again."
    backend.next_pack = kit_pack(draft=None, checks=None, angles=[], error=error)

    screen = start(client)

    assert screen["pack"]["error"] == error and screen["pack"]["draft"] is None
    assert screen["pack"]["ignored"]["groups"]  # the evidence is still shown
    assert screen["pack"]["cta_url"] == LINK  # and the link the button will open
    response = client.post(f"/api/runs/{screen['pack']['run_id']}/approve", json=texts())
    assert response.status_code == 409 and response.json()["detail"] == error


def test_fr22_uploads_are_saved_under_the_data_folder(client, backend, settings):
    files = [("files", ("../../brief.docx", b"brief")), ("files", (r"..\..\calls.xlsx", b"calls"))]

    screen = client.post("/api/runs", files=files, data={"cta_url": LINK}).json()

    folder = backend.run_calls[0]["folder"]
    assert folder.parent == settings.data_dir / "uploads" and screen["folder"] == f"upload:{folder.name}"
    assert sorted(path.name for path in folder.iterdir()) == ["brief.docx", "calls.xlsx"]
    assert backend.run_calls[0]["cta_url"] == LINK


@pytest.mark.parametrize("name", ["C:.env", "D:x.docx", "brief?.docx", "notes|old.docx"])
def test_fr22_an_upload_name_windows_could_place_elsewhere_is_refused(
    client, backend, settings, tmp_path, monkeypatch, name
):
    monkeypatch.chdir(tmp_path)  # where a drive-relative name would land on Windows

    response = client.post("/api/runs", files=[("files", (name, b"x"))], data={"cta_url": LINK})

    assert response.status_code == 400 and name in response.json()["detail"]
    assert [path.name for path in tmp_path.iterdir()] == ["week"]  # nothing written, here or under data
    assert not (settings.data_dir / "uploads").exists() and backend.run_calls == []


@pytest.mark.parametrize("name", ["NUL", "con.docx", "Lpt1.xlsx", "aux .txt", "...", " "])
def test_fr22_an_upload_name_windows_would_change_is_refused(client, backend, settings, tmp_path, monkeypatch, name):
    monkeypatch.chdir(tmp_path)

    response = client.post("/api/runs", files=[("files", (name, b"x"))], data={"cta_url": LINK})

    assert response.status_code == 400 and f'"{name}"' in response.json()["detail"]
    assert not (settings.data_dir / "uploads").exists() and backend.run_calls == []


@pytest.mark.parametrize("twin", ["brief.docx.", "brief.docx ", "brief.docx. ."])
def test_fr22_a_name_windows_writes_as_another_is_a_repeated_name(client, backend, settings, twin):
    files = [("files", ("brief.docx", b"one")), ("files", (twin, b"two"))]

    response = client.post("/api/runs", files=files, data={"cta_url": LINK})

    assert response.status_code == 400 and '"brief.docx"' in response.json()["detail"]
    assert not (settings.data_dir / "uploads").exists() and backend.run_calls == []


def test_fr22_a_file_already_written_is_never_replaced(tmp_path, settings, monkeypatch):
    existing = tmp_path / "brief.docx"
    existing.write_bytes(b"first")

    with pytest.raises(ValueError, match='"brief.docx"'):
        folders._write_new(existing, b"second")
    assert existing.read_bytes() == b"first"

    def collide(path, content):  # as if Windows read the second name as the first file
        if path.name == "notes.docx":
            raise ValueError('Two of the uploaded files would be saved as "brief.docx".')
        path.write_bytes(content)

    monkeypatch.setattr(folders, "_write_new", collide)
    with pytest.raises(ValueError):
        folders.save_upload([("brief.docx", b"one"), ("notes.docx", b"two")], settings)
    assert list((settings.data_dir / "uploads").iterdir()) == []  # the half-written upload is removed


def test_fr22_two_uploaded_files_with_the_same_name_are_refused_by_name(client, backend, settings):
    files = [
        ("files", ("brief.docx", b"one")),
        ("files", ("calls.xlsx", b"calls")),
        ("files", ("x/Brief.docx", b"two")),
    ]

    response = client.post("/api/runs", files=files, data={"cta_url": LINK})

    assert response.status_code == 400 and '"Brief.docx"' in response.json()["detail"]
    assert not (settings.data_dir / "uploads").exists() and backend.run_calls == []


def test_fr22_an_upload_over_the_limits_is_refused_with_413(client, backend, settings, monkeypatch):
    too_many = [("files", (f"file{number}.docx", b"x")) for number in range(folders.MAX_FILES + 1)]
    monkeypatch.setattr(folders, "MAX_FILE_BYTES", 10)  # the real limit is 20 MB
    too_big = [("files", ("calls.xlsx", b"x" * 11))]

    many = client.post("/api/runs", files=too_many, data={"cta_url": LINK})
    big = client.post("/api/runs", files=too_big, data={"cta_url": LINK})

    assert many.status_code == 413 and "at most 30 files" in many.json()["detail"]
    assert big.status_code == 413 and '"calls.xlsx"' in big.json()["detail"]
    assert not (settings.data_dir / "uploads").exists() and backend.run_calls == []


def test_fr22_too_many_files_are_refused_before_any_is_read(client, backend, monkeypatch):
    def must_not_run(*_args, **_kwargs):
        raise AssertionError("the files were read")

    monkeypatch.setattr(folders, "save_upload", must_not_run)
    too_many = [("files", (f"file{number}.docx", b"x")) for number in range(folders.MAX_FILES + 1)]

    response = client.post("/api/runs", files=too_many, data={"cta_url": LINK})

    assert response.status_code == 413 and "at most 30 files" in response.json()["detail"]


def test_fr22_the_upload_limits_are_thirty_files_of_twenty_megabytes():
    assert (folders.MAX_FILES, folders.MAX_FILE_BYTES) == (30, 20 * 1024 * 1024)


def test_fr22_only_a_sample_folder_or_an_upload_can_be_named(client, backend):
    for folder in ("../app", "sample:other", "upload:../../app", ""):
        assert client.post("/api/runs", data={"folder": folder}).status_code == 400
    assert backend.run_calls == []


def test_fr01_a_very_long_file_name_is_refused_in_plain_words_and_nothing_is_kept(client, backend, settings):
    name = "a" * 295 + ".docx"  # 300 characters, as the red team sent (F10)

    response = client.post("/api/runs", files=[("files", (name, b"x"))], data={"cta_url": LINK})

    detail = response.json()["detail"]
    assert response.status_code == 400 and f"may have at most {folders.MAX_NAME}" in detail and "shorter name" in detail
    assert name not in detail  # the name is cut, so the message stays readable
    assert not (settings.data_dir / "uploads").exists() and backend.run_calls == []


def test_fr01_a_file_the_server_cannot_store_is_refused_and_leaves_no_half_written_folder(
    client, backend, settings, monkeypatch
):
    write = folders._write_new

    def disk_refuses(path, content):  # the first file is written, the disk refuses the second
        if path.name == "calls.xlsx":
            raise OSError(36, "File name too long")
        write(path, content)

    monkeypatch.setattr(folders, "_write_new", disk_refuses)
    files = [("files", ("brief.docx", b"brief")), ("files", ("calls.xlsx", b"calls"))]

    response = client.post("/api/runs", files=files, data={"cta_url": LINK})

    assert response.status_code == 400
    assert response.json()["detail"].startswith('The file "calls.xlsx" could not be saved on the server. Give the')
    assert list((settings.data_dir / "uploads").iterdir()) == [] and backend.run_calls == []


def test_fr01_two_sample_folders_with_the_same_name_are_told_apart_by_their_path(backend, tmp_path):
    week_b, week_c, kit = tmp_path / "week-b" / "assets", tmp_path / "week-c" / "assets", tmp_path / "kit"
    for folder in (week_b, week_c, kit):
        folder.mkdir(parents=True)
    settings = fast_settings(data_dir=tmp_path / "data", sample_folders=(week_b, week_c, kit, week_b), cta_url=LINK)
    client = TestClient(create_app(settings))

    samples = client.get("/api/setup").json()["samples"]
    chosen = client.post("/api/runs", data={"folder": "sample:week-c/assets"})

    assert [sample["name"] for sample in samples] == ["week-b/assets", "week-c/assets", "kit"]  # each listed once
    assert [sample["ref"] for sample in samples] == ["sample:week-b/assets", "sample:week-c/assets", "sample:kit"]
    assert chosen.status_code == 200 and backend.run_calls[0]["folder"] == week_c
    assert client.post("/api/runs", data={"folder": "sample:assets"}).status_code == 400  # no longer ambiguous


def test_fr21_only_a_web_link_is_taken_for_the_button(client, backend):
    for link in ("javascript:alert(1)", "ftp://example.com/file", "example.com/blog", "https://", "http://["):
        response = client.post("/api/runs", data={"folder": "sample:week", "cta_url": link})
        assert response.status_code == 400 and "must be a web address" in response.json()["detail"]
    assert backend.run_calls == []

    start(client, cta_url=" http://example.com/a ")
    start(client, cta_url="")

    assert [call["cta_url"] for call in backend.run_calls] == ["http://example.com/a", ""]  # "": the configured link


# ---------------------------------------------------------------- roles and audience (FR-01, FR-05)


def test_fr01_a_role_code_is_unsure_of_is_left_to_the_owner_and_runs_again_with_it(client, backend):
    unsure = AssetSummary(file_name="notes.docx", role=AssetRole.UNKNOWN, role_confident=False, role_reason="Tie.")
    backend.next_pack = kit_pack(assets=[unsure])

    pack = start(client)["pack"]
    start(client, roles='{"notes.docx": "brief"}')

    assert pack["assets"] == [
        {"file_name": "notes.docx", "role": "unknown", "role_label": "not sure", "confident": False, "reason": "Tie."}
    ]
    assert "unknown" not in {choice["value"] for choice in pack["role_choices"]}
    assert backend.run_calls[0]["roles"] is None
    assert backend.run_calls[1]["roles"] == {"notes.docx": AssetRole.BRIEF}


def test_fr01_a_role_that_does_not_exist_is_refused(client, backend):
    for roles in ('{"notes.docx": "unknown"}', '{"notes.docx": "poem"}', "not json", '["brief"]'):
        assert client.post("/api/runs", data={"folder": "sample:week", "roles": roles}).status_code == 400
    assert backend.run_calls == []


def test_fr01_a_role_the_pipeline_refuses_is_shown_in_plain_words(client, backend):
    response = client.post("/api/runs", data={"folder": "sample:week", "roles": '{"other.docx": "brief"}'})

    assert response.status_code == 400
    assert response.json()["detail"] == "A role was picked for other.docx, which is not one of this week's files."


def test_fr05_the_audience_the_owner_gives_reaches_the_run(client, backend):
    backend.next_pack = kit_pack(audience="")

    pack = start(client)["pack"]
    start(client, audience=" Guest houses ")

    assert pack["audience"] == ""
    assert [call["audience"] for call in backend.run_calls] == ["", "Guest houses"]


# ---------------------------------------------------------------- angle choice (FR-12)


def test_fr12_picking_another_angle_drafts_it_and_keeps_it(client, backend):
    run_id = start(client)["pack"]["run_id"]

    screen = client.post(f"/api/runs/{run_id}/angle", json={"angle_id": "A2"}).json()

    assert screen["pack"]["draft"]["angle_id"] == "A2"
    assert [angle["chosen"] for angle in screen["pack"]["angles"]] == [False, True]
    assert screen["pack"]["draft"]["subject"]["text"] == "Start with the next two weeks"
    assert backend.packs[run_id].draft.angle_id == "A2"  # stored by the pipeline
    assert backend.saved == []  # the screen never writes a pack back


def test_fr12_an_angle_the_run_does_not_hold_is_refused(client, backend):
    run_id = start(client)["pack"]["run_id"]

    response = client.post(f"/api/runs/{run_id}/angle", json={"angle_id": "A9"})

    assert response.status_code == 400 and backend.packs[run_id].draft.angle_id == "A1"


def test_fr12_when_the_model_fails_the_current_draft_stays_and_the_reason_is_shown(client, backend):
    run_id = start(client)["pack"]["run_id"]
    backend.angle_fails = True

    response = client.post(f"/api/runs/{run_id}/angle", json={"angle_id": "A2"})

    assert response.status_code == 503
    assert response.json()["detail"].startswith("The draft for this angle could not be written, so the current draft")
    assert "neither did the fallback model" in response.json()["detail"]
    assert client.get(f"/api/runs/{run_id}").json()["pack"]["draft"]["angle_id"] == "A1"


# ---------------------------------------------------------------- edit, re-check and blocking (FR-20)


def test_fr20_each_edit_is_checked_again(client):
    run_id = start(client)["pack"]["run_id"]

    checks = client.post(f"/api/runs/{run_id}/check", json=texts(body={0: "A revolutionary way to price."})).json()

    red = [check for check in checks["checks"] if check["status"] == "red"]
    assert [(check["requirement"], check["part_label"]) for check in red] == [("FR-19", "Sentence 1")]
    assert checks["blocked"] and checks["approve_label"].startswith("Approve and export: blocked, 1 red check to fix")


def test_fr20_a_red_check_blocks_approval_on_the_server(client, backend, settings):
    run_id = start(client)["pack"]["run_id"]
    client.post(f"/api/runs/{run_id}/ask", json={"check_id": amber_id(start(client)["checks"]), "texts": texts()})
    approve_all(settings)  # the amber claim is approved: only the red one is left

    response = client.post(f"/api/runs/{run_id}/approve", json=texts(body={0: "A revolutionary way to price."}))

    assert response.status_code == 409 and response.json()["approved"] is False
    assert "1 red check to fix" in response.json()["message"] and backend.approvals == []


def test_fr20_an_amber_claim_its_owner_has_not_approved_blocks_approval(client, backend):
    screen = start(client)

    response = client.post(f"/api/runs/{screen['pack']['run_id']}/approve", json=texts())

    assert response.status_code == 409
    assert response.json()["message"] == "Approve and export: blocked, 1 sentence to send for approval or rewrite"
    assert backend.approvals == []


def test_fr20_an_approved_claim_no_longer_blocks(client, backend, settings):
    screen = start(client)
    run_id = screen["pack"]["run_id"]
    client.post(f"/api/runs/{run_id}/ask", json={"check_id": amber_id(screen["checks"]), "texts": texts()})
    approve_all(settings)

    response = client.post(f"/api/runs/{run_id}/approve", json=texts())

    assert response.status_code == 200 and response.json()["approved"] is True
    checks = response.json()["checks"]
    claim = next(check for check in checks["checks"] if check["requirement"] == "FR-18")
    assert (claim["status"], claim["blocks"]) == ("green", False)
    assert claim["id"] in {check["id"] for check in checks["passed"]}  # the page lists it as passed


def test_fr20_a_refused_approval_names_the_part_the_final_read_newly_flagged_and_what_to_do(client, backend, settings):
    draft = example_draft()
    draft.preview = draft.preview.model_copy(update={"text": SECOND_READ_SENTENCE})  # as the run wrote it
    backend.next_pack = kit_pack(draft=draft, checks=code_checks(draft))
    screen = start(client)
    shown = screen["pack"]["draft"]
    client.post("/api/runs/run-1/ask", json={"check_id": amber_id(screen["checks"]), "texts": texts_of(shown)})
    approve_all(settings)

    refused = client.post("/api/runs/run-1/approve", json=texts_of(shown, body={9: "Try it."}))  # preview untouched

    assert refused.status_code == 409 and backend.approvals == []
    assert refused.json()["message"] == (
        f"The AI's final read found a new claim in the preview text. Ask {BRIEF_OWNER} to approve it, then approve "
        "again."
    )
    unchanged = client.post("/api/runs/run-1/approve", json=texts_of(shown, body={9: "Try it."}))  # read nothing new
    assert unchanged.json()["message"] == "Approve and export: blocked, 1 sentence to send for approval or rewrite"


def test_fr24_a_reloaded_approved_run_shows_the_draft_as_approved_and_its_sentences_as_decided(client, settings):
    screen = start(client)
    sentence = example_draft().body[APPROVAL_MODE_INDEX].text
    rejected = ask_owner(client, "run-1", amber_id(screen["checks"]))
    decide(client, rejected["id"], "rejected")
    rewrite = sentence.replace("one click", "a single click")  # edited before it was sent
    edited = texts(body={APPROVAL_MODE_INDEX: rewrite})
    claim = amber_id(client.post("/api/runs/run-1/check", json=edited).json())
    decide(client, ask_owner(client, "run-1", claim, edited)["id"], "approved")
    assert client.post("/api/runs/run-1/approve", json=edited).status_code == 200

    reloaded = client.get("/api/runs/run-1").json()

    shown = [part["text"] for part in reloaded["pack"]["draft"]["body"]]
    assert shown[APPROVAL_MODE_INDEX] == rewrite and sentence not in shown  # the email as approved, not as generated
    decided = {request["sentence"]: request["status"] for request in inbox(client, decided="true")["requests"]}
    assert decided == {sentence: "rejected", rewrite: "approved"}  # step 3: the rewrite stands, the rejected is gone
    (approved,) = [check for check in reloaded["checks"]["checks"] if check["index"] == APPROVAL_MODE_INDEX]
    assert (approved["status"], approved["approved_by"]) == ("green", BRIEF_OWNER) and reloaded["checks"]["rows"] == []
    assert reloaded["pack"]["draft"]["key"] == texts()["draft_key"]  # the texts still name the draft the run wrote


def test_fr20_editing_an_approved_sentence_opens_it_again(client, backend, settings):
    screen = start(client)
    run_id = screen["pack"]["run_id"]
    client.post(f"/api/runs/{run_id}/ask", json={"check_id": amber_id(screen["checks"]), "texts": texts()})
    approve_all(settings)
    sentence = example_draft().body[APPROVAL_MODE_INDEX].text
    edited = texts(body={APPROVAL_MODE_INDEX: sentence.replace("one click", "a single click")})

    checks = client.post(f"/api/runs/{run_id}/check", json=edited).json()
    response = client.post(f"/api/runs/{run_id}/approve", json=edited)

    open_claim = next(check for check in checks["checks"] if check["status"] == "amber")
    assert open_claim["blocks"] and open_claim["can_ask"] and open_claim["request"] is None
    assert response.status_code == 409 and backend.approvals == []


def test_fr20_the_browser_sends_only_texts_and_cannot_change_sources_or_sentences(client):
    run_id = start(client)["pack"]["run_id"]
    longer = texts()
    longer["body"].append("One more sentence.")

    assert client.post(f"/api/runs/{run_id}/check", json=longer).status_code == 400
    assert client.post(f"/api/runs/{run_id}/check", json={**texts(), "source_ids": ["PP1"]}).status_code == 422
    assert client.post("/api/runs/no-such-run/check", json=texts()).status_code == 404


def test_fr20_texts_written_on_another_draft_of_the_run_are_refused(client, backend):
    run_id = start(client)["pack"]["run_id"]
    written_on_first = texts()
    client.post(f"/api/runs/{run_id}/angle", json={"angle_id": "A2"})  # another tab, or a slow angle choice

    checked = client.post(f"/api/runs/{run_id}/check", json=written_on_first)
    asked = client.post(f"/api/runs/{run_id}/ask", json={"check_id": "any", "texts": written_on_first})
    approved = client.post(f"/api/runs/{run_id}/approve", json=written_on_first)

    assert {checked.status_code, asked.status_code, approved.status_code} == {409}
    assert checked.json()["detail"].startswith("This draft changed since the page showed it")
    assert backend.approvals == [] and backend.approval_drafts == []


def test_fr20_texts_for_the_same_angle_drafted_again_are_refused(client, backend):
    run_id = start(client)["pack"]["run_id"]
    stored = backend.packs[run_id]
    redrafted = stored.draft.model_copy(update={"greeting": "Hello {{first_name}},"})  # the same angle, a new draft
    backend.packs[run_id] = stored.model_copy(update={"draft": redrafted})

    response = client.post(f"/api/runs/{run_id}/check", json=texts())

    assert response.status_code == 409
    assert client.post(f"/api/runs/{run_id}/check", json={**texts(), "angle_id": None}).status_code == 422


# ---------------------------------------------------------------- Ask PMM (FR-24)


def test_fr24_ask_pmm_stores_the_claim_the_sentence_and_its_sources(client, settings):
    screen = start(client)
    run_id = screen["pack"]["run_id"]
    sentence = example_draft().body[APPROVAL_MODE_INDEX]

    answer = client.post(f"/api/runs/{run_id}/ask", json={"check_id": amber_id(screen["checks"]), "texts": texts()})

    request = answer.json()["request"]
    assert (request["claim"], request["sentence"], request["source_ids"]) == (
        "Approval mode",
        sentence.text,
        [blog(BLOG_CHECK_4)],
    )
    assert (request["owner_team"], request["requested_by"], request["status"]) == (
        BRIEF_OWNER,
        "weekly_email",
        "pending",
    )
    assert [stored.id for stored in approvals.requests_for_run(run_id, settings)] == [request["id"]]
    amber = next(check for check in answer.json()["checks"]["checks"] if check["status"] == "amber")
    assert amber["request"]["status"] == "pending" and not amber["can_ask"]
    row = row_of(answer.json()["checks"], amber)
    assert (row["state"], row["state_words"], row["action"]) == ("waiting", f"Waiting on {BRIEF_OWNER}", "")
    assert (
        answer.json()["checks"]["approve_label"] == f"Approve and export: blocked, 1 sentence waiting on {BRIEF_OWNER}"
    )


def test_fr24_only_an_amber_claim_of_the_current_draft_can_be_sent(client, settings):
    screen = start(client)
    run_id = screen["pack"]["run_id"]
    green = next(check["id"] for check in screen["checks"]["checks"] if check["status"] == "green")
    sentence = example_draft().body[APPROVAL_MODE_INDEX].text
    edited = texts(body={APPROVAL_MODE_INDEX: sentence + " Really."})

    assert client.post(f"/api/runs/{run_id}/ask", json={"check_id": green, "texts": texts()}).status_code == 409
    stale = client.post(f"/api/runs/{run_id}/ask", json={"check_id": amber_id(screen["checks"]), "texts": edited})
    assert stale.status_code == 409 and "no longer in the draft" in stale.json()["detail"]
    assert approvals.requests_for_run(run_id, settings) == []


# ---------------------------------------------------------------- the approvals inbox (FR-24, FR-30)


def ask_owner(client: TestClient, run_id: str, check_id: str, sent: dict[str, Any] | None = None) -> dict[str, Any]:
    """Ask PMM from the review screen, as the owner does, and return the request."""
    response = client.post(f"/api/runs/{run_id}/ask", json={"check_id": check_id, "texts": sent or texts()})
    assert response.status_code == 200, response.text
    return response.json()["request"]


def inbox(client: TestClient, **params: Any) -> dict[str, Any]:
    response = client.get("/api/approvals", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def decide(client: TestClient, request_id: str, status: str):
    return client.post(f"/api/approvals/{request_id}/decision", json={"status": status})


def claim_of(checks: dict[str, Any], check_id: str) -> dict[str, Any]:
    return next(check for check in checks["checks"] if check["id"] == check_id)


def row_of(checks: dict[str, Any], claim: dict[str, Any]) -> dict[str, Any]:
    """The row the page shows for the claim's sentence, before approval."""
    return next(row for row in checks["rows"] if (row["part"], row["index"]) == (claim["part"], claim["index"]))


def test_fr24_the_request_reaches_the_inbox_with_the_claim_the_sentence_and_its_sources(client):
    screen = start(client)
    request = ask_owner(client, "run-1", amber_id(screen["checks"]))

    (item,) = inbox(client)["requests"]

    assert (item["id"], item["claim"], item["sentence"]) == (
        request["id"],
        "Approval mode",
        example_draft().body[APPROVAL_MODE_INDEX].text,
    )
    (source,) = item["sources"]
    assert source["id"] == blog(BLOG_CHECK_4) and source["label"].startswith("blog post: 4.") and source["text"]


def test_fr30_the_inbox_says_who_asked_for_which_run_and_when(client):
    screen = start(client)
    ask_owner(client, "run-1", amber_id(screen["checks"]))

    listed = inbox(client)
    (item,) = listed["requests"]

    assert (item["status"], item["owner"], item["asked_by"], item["decided"]) == (
        "pending",
        BRIEF_OWNER,
        "Weekly Insights",
        "",
    )
    assert item["run"] == {
        "id": "run-1",
        "found": True,
        "note": "",
        "as_of": KIT_AS_OF.isoformat(),
        "subject": example_draft().subject.text,
    }  # no link: the team that decides here does not use the email app (D-48)
    assert re.fullmatch(r"\d{1,2} [A-Z][a-z]+ \d{4} at \d\d:\d\d UTC", item["asked"])
    assert listed["owners"] == [BRIEF_OWNER]


def test_fr27_each_request_gives_when_it_was_asked_and_decided_in_utc_for_recent_activity(client):
    screen = start(client)
    request = ask_owner(client, "run-1", amber_id(screen["checks"]))
    (pending,) = inbox(client)["requests"]

    decide(client, request["id"], "approved")

    (decided,) = inbox(client, decided="true")["requests"]
    asked = dt.datetime.fromisoformat(pending["asked_at"])
    assert asked.utcoffset() == dt.timedelta(0) and pending["decided_at"] is None  # nothing decided yet
    assert pending["team"] == decided["team"] == "product_marketing"  # the team it was sent to (D-52)
    assert decided["asked_at"] == pending["asked_at"]
    assert dt.datetime.fromisoformat(decided["decided_at"]) >= asked


def test_fr30_the_inbox_keeps_an_owners_requests_and_shows_decided_ones_on_request(client):
    screen = start(client)
    request = ask_owner(client, "run-1", amber_id(screen["checks"]))

    for_pmm = inbox(client, owner="PMM")["requests"]
    for_sales = inbox(client, owner="Lifecycle Marketing")["requests"]
    for_either = inbox(client, owner=["Lifecycle Marketing", "pmm"])["requests"]
    decide(client, request["id"], "approved")

    assert [item["id"] for item in for_pmm] == [item["id"] for item in for_either] == [request["id"]]
    assert for_sales == [] and inbox(client)["requests"] == []
    (decided,) = inbox(client, decided="true")["requests"]
    assert decided["status"] == "approved"
    assert decided["decided"].startswith(f"{BRIEF_OWNER} approved this sentence on ")


def test_fr30_once_pmm_approves_the_claim_is_green_and_the_draft_can_be_approved(client, backend):
    screen = start(client)
    request = ask_owner(client, "run-1", amber_id(screen["checks"]))

    decided = decide(client, request["id"], "approved")
    reloaded = client.get("/api/runs/run-1").json()["checks"]  # the owner reloads the review
    answer = client.post("/api/runs/run-1/approve", json=texts())

    assert decided.status_code == 200 and decided.json()["request"]["status"] == "approved"
    claim = claim_of(reloaded, request["check_id"])
    assert (claim["status"], claim["blocks"], claim["request"]["status"]) == ("green", False, "approved")
    assert claim["id"] in {check["id"] for check in reloaded["passed"]}  # the page lists it as passed...
    assert claim["next_step"] == "" and claim["reason"]  # ...with nothing left to do, and still why it needed approval
    assert claim["approved_by"] == BRIEF_OWNER  # ...and who approved it, first
    assert {check["approved_by"] for check in reloaded["checks"] if check["id"] != claim["id"]} == {""}
    assert (len(reloaded["rows"]), reloaded["blocked"], reloaded["approve_label"]) == (
        0,
        False,
        "Approve and export",
    )
    assert answer.status_code == 200 and answer.json()["approved"] is True and len(backend.approvals) == 1


def test_fr30_a_rejection_keeps_approval_blocked_and_tells_the_owner_to_rewrite(client, backend):
    screen = start(client)
    request = ask_owner(client, "run-1", amber_id(screen["checks"]))

    decide(client, request["id"], "rejected")
    reloaded = client.get("/api/runs/run-1").json()["checks"]
    answer = client.post("/api/runs/run-1/approve", json=texts())

    claim = claim_of(reloaded, request["check_id"])
    assert (claim["status"], claim["blocks"], claim["can_ask"]) == ("amber", True, False)
    row = row_of(reloaded, claim)
    assert (row["state"], row["state_words"], row["action"]) == ("rejected", f"Rejected by {BRIEF_OWNER}", "show")
    assert any(line["next_step"].startswith("Rewrite or remove this sentence") for line in row["findings"])
    assert reloaded["approve_label"] == f"Approve and export: blocked, 1 sentence rejected by {BRIEF_OWNER}: rewrite it"
    assert answer.status_code == 409 and answer.json()["message"] == reloaded["approve_label"]
    assert backend.approvals == []


def test_fr30_asking_again_after_a_rejection_reopens_nothing(client, settings):
    screen = start(client)
    request = ask_owner(client, "run-1", amber_id(screen["checks"]))
    decide(client, request["id"], "rejected")

    again = client.post("/api/runs/run-1/ask", json={"check_id": request["check_id"], "texts": texts()})

    assert again.status_code == 409
    assert again.json()["detail"].startswith(f"{BRIEF_OWNER} rejected this sentence on ")
    assert [stored.status for stored in approvals.requests_for_run("run-1", settings)] == ["rejected"]
    assert inbox(client)["requests"] == []


def test_fr30_a_rejected_sentence_moved_in_the_draft_shows_as_rejected_at_once(client):
    screen = start(client)
    request = ask_owner(client, "run-1", amber_id(screen["checks"]))
    decide(client, request["id"], "rejected")
    body = texts()["body"]
    moved = APPROVAL_MODE_INDEX - 1  # swap the rejected sentence with the one before it
    body[moved], body[APPROVAL_MODE_INDEX] = body[APPROVAL_MODE_INDEX], body[moved]

    checks = client.post("/api/runs/run-1/check", json=texts(body=dict(enumerate(body)))).json()

    claim = next(check for check in checks["checks"] if check["requirement"] == "FR-18")
    assert (claim["index"], claim["id"] != request["check_id"]) == (moved, True)  # another place, another check id
    assert (claim["can_ask"], claim["blocks"]) == (False, True)
    assert (row_of(checks, claim)["state"], row_of(checks, claim)["state_words"]) == (
        "rejected",
        f"Rejected by {BRIEF_OWNER}",
    )
    assert checks["approve_label"] == f"Approve and export: blocked, 1 sentence rejected by {BRIEF_OWNER}: rewrite it"


def test_fr30_a_rewritten_sentence_is_a_new_claim_and_the_rejected_words_stay_rejected(client):
    screen = start(client)
    request = ask_owner(client, "run-1", amber_id(screen["checks"]))
    decide(client, request["id"], "rejected")
    sentence = example_draft().body[APPROVAL_MODE_INDEX].text
    rewritten = texts(body={APPROVAL_MODE_INDEX: sentence.replace("one click", "a single click")})

    after_rewrite = client.post("/api/runs/run-1/check", json=rewritten).json()
    written_back = client.post("/api/runs/run-1/check", json=texts()).json()

    new_claim = next(check for check in after_rewrite["checks"] if check["requirement"] == "FR-18")
    assert new_claim["can_ask"] and new_claim["request"] is None and new_claim["id"] != request["check_id"]
    assert row_of(written_back, claim_of(written_back, request["check_id"]))["state"] == "rejected"
    assert written_back["blocked"]


def test_fr30_an_approval_for_an_edited_sentence_shows_when_the_owner_checks_again(client, backend):
    start(client)
    sentence = example_draft().body[APPROVAL_MODE_INDEX].text
    edited = texts(body={APPROVAL_MODE_INDEX: sentence.replace("one click", "a single click")})
    checks = client.post("/api/runs/run-1/check", json=edited).json()
    new_claim = next(check for check in checks["checks"] if check["requirement"] == "FR-18")
    request = ask_owner(client, "run-1", new_claim["id"], edited)

    decide(client, request["id"], "approved")
    back = client.post("/api/runs/run-1/check", json=edited).json()  # what the review tab does when shown again
    answer = client.post("/api/runs/run-1/approve", json=edited)

    assert (request["run_id"], request["sentence"]) == ("run-1", edited["body"][APPROVAL_MODE_INDEX])
    assert claim_of(back, new_claim["id"])["status"] == "green" and not back["blocked"]
    assert answer.status_code == 200 and [edit.part for edit in backend.approvals[0][1]] == ["body"]


def test_fr30_a_request_of_a_run_approved_without_it_is_closed(client, backend, settings):
    screen = start(client)
    request = ask_owner(client, "run-1", amber_id(screen["checks"]))
    backend.record_approval("run-1", [], dt.datetime.now(dt.UTC), settings)  # for example, the sentence was removed

    waiting = inbox(client)["requests"]
    (closed,) = inbox(client, decided="true")["requests"]
    answer = decide(client, request["id"], "approved")

    assert waiting == [] and closed["status"] == "closed"
    assert closed["decided"] == "Closed: the run was approved without this sentence, so nothing waits on this decision."
    assert answer.status_code == 409 and answer.json()["detail"].startswith("Closed: the run was approved without")
    assert [stored.status for stored in approvals.requests_for_run("run-1", settings)] == ["pending"]  # not decided


def test_fr30_a_request_whose_run_is_gone_says_so_once(client, backend):
    screen = start(client)
    ask_owner(client, "run-1", amber_id(screen["checks"]))
    del backend.packs["run-1"]

    (item,) = inbox(client)["requests"]

    assert (item["status"], item["sources"], item["run"]["found"]) == ("pending", [], False)
    assert item["run"]["note"] == "The run that asked for this approval was not found, so its sources cannot be shown."


def test_fr30_a_decision_on_an_unknown_decided_or_malformed_request_is_refused_in_plain_words(client):
    screen = start(client)
    request = ask_owner(client, "run-1", amber_id(screen["checks"]))
    url = f"/api/approvals/{request['id']}/decision"

    unknown = decide(client, "no-such-request", "approved")
    malformed = [
        *(client.post(url, json=body) for body in ({"status": "maybe"}, {"status": "approved", "by": "x"}, {}, [1])),
        client.post(url),
    ]
    first = decide(client, request["id"], "approved")
    second = decide(client, request["id"], "rejected")

    assert unknown.status_code == 404 and unknown.json()["detail"].startswith("There is no approval request")
    assert [response.status_code for response in malformed] == [422] * 5
    details = [response.json()["detail"] for response in malformed]
    assert all(detail.startswith("The server could not read what was sent (") for detail in details), details
    assert "status: Input should be 'approved' or 'rejected'" in details[0] and "by: " in details[1]
    assert first.status_code == 200 and second.status_code == 409
    assert second.json()["detail"].startswith(f"This request was already decided: {BRIEF_OWNER} approved this")


def test_fr30_input_no_route_can_read_is_refused_in_plain_words(client):
    start(client)

    extra = client.post("/api/runs/run-1/check", json={**texts(), "source_ids": ["PP1"]})
    not_json = client.post("/api/runs/run-1/check", content=b"{oops", headers={"Content-Type": "application/json"})
    not_a_flag = client.get("/api/approvals", params={"decided": "maybe"})

    for response in (extra, not_json, not_a_flag):
        assert response.status_code == 422 and isinstance(response.json()["detail"], str)
        assert response.json()["detail"].endswith("Reload the page and try again.")
    assert "source_ids: Extra inputs are not permitted" in extra.json()["detail"]
    assert "it is not valid JSON" in not_json.json()["detail"] and "decided: " in not_a_flag.json()["detail"]


def test_fr30_the_inbox_page_shows_every_text_from_a_request_as_text(client):
    page = client.get("/inbox")
    common = client.get("/assets/common.js")

    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    for part in ("owner", "decided", "requests", "status"):
        assert f'id="{part}"' in page.text
    for markup in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "srcdoc"):
        assert markup not in page.text and markup not in common.text  # claims and sentences come from the files
    script = page.text.split("<script>", 1)[1]
    assert "/api/approvals" in script and "/decision" in script


def test_fr30_both_pages_share_one_script_and_one_style_sheet(client):
    script, style = client.get("/assets/common.js"), client.get("/assets/common.css")

    assert script.status_code == 200 and script.headers["content-type"].startswith("text/javascript")
    assert style.status_code == 200 and style.headers["content-type"].startswith("text/css")
    for page in (client.get("/").text, client.get("/inbox").text):
        assert '<script src="/assets/common.js"></script>' in page and 'href="/assets/common.css"' in page
    for name in ("page.html", "inbox.py", "..%2Fserver.py", "common.jsx"):
        assert client.get(f"/assets/{name}").status_code == 404  # only the shared files are served


class Links(HTMLParser):
    """The links of a page, with their attributes."""

    def __init__(self, page: str) -> None:
        super().__init__()
        self.links: list[dict[str, str | None]] = []
        self.feed(page)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self.links.append(dict(attrs))


def test_fr27_the_review_page_links_to_no_app_its_team_does_not_use(client):
    links = [link.get("href") for link in Links(client.get("/").text).links]

    assert "/inbox" not in links  # the team that writes the email does not use Approvals (D-48)


def test_fr30_the_review_tab_checks_again_when_shown_and_keeps_edits_by_run_and_draft(client):
    """A static guard for the page's half of the round trip, which only a browser can run: the tab re-checks when it
    is shown again, and the kept edits are keyed by both the run and the draft."""
    script = client.get("/").text.split("<script>", 1)[1]
    key = re.search(r"function editsKey\(runId, draftKey\) \{ return `([^`]*)`; \}", script)

    assert re.search(r'document\.addEventListener\("visibilitychange", [^\n]*\n[^\n]*recheck\(\)', script)
    assert key and "${runId}" in key.group(1) and "${draftKey}" in key.group(1)
    assert (
        "editsKey(state.pack.run_id, state.texts.draft_key)" in script
        and "editsKey(pack.run_id, pack.draft.key)" in script
    )


def test_fr30_a_request_and_its_decision_survive_a_restart(settings):
    runs.save_pack(kit_pack(), settings)  # the real run records and pipeline: nothing held in memory
    before = TestClient(create_app(settings))
    request = ask_owner(before, "run-1", amber_id(before.get("/api/runs/run-1").json()["checks"]))

    restarted = TestClient(create_app(settings))  # a new server on the same data folder
    (item,) = inbox(restarted)["requests"]
    decided = decide(restarted, item["id"], "approved")

    again = TestClient(create_app(settings))
    reloaded = again.get("/api/runs/run-1").json()["checks"]
    answer = again.post("/api/runs/run-1/approve", json=texts())

    assert item["id"] == request["id"] and decided.status_code == 200
    assert claim_of(reloaded, request["check_id"])["status"] == "green" and not reloaded["blocked"]
    assert answer.status_code == 200, answer.text
    assert runs.load_pack("run-1", settings).run.approved_at is not None


# ---------------------------------------------------------------- the second read at approval (FR-33)


CHANGED = "Changed: the AI reads it again when you continue."


def part_checks(checks: dict[str, Any], index: int) -> list[dict[str, Any]]:
    return [check for check in checks["checks"] if check["part"] == "body" and check["index"] == index]


def test_fr20_an_edited_sentence_the_second_read_flagged_shows_as_changed_and_not_yet_read(client, backend):
    start(client)
    client.post("/api/runs/run-1/read", json=texts(body={9: SECOND_READ_SENTENCE}))  # the read flags it: amber

    edited = client.post("/api/runs/run-1/check", json=texts(body={9: "Your bookings may go up a little."})).json()

    sentence = part_checks(edited, 9)
    assert [check["status"] for check in sentence if check["reason"] == CHANGED] == ["warning"]  # changed, not read
    assert "amber" not in {check["status"] for check in sentence}  # its flag went with the old words...
    assert {check["status"] for check in sentence} != {"green"}  # ...but it never shows as passing on code alone
    changed = next(check for check in sentence if check["reason"] == CHANGED)
    assert edited["changed"] == 1 and changed["blocks"] is False  # a warning blocks nothing; moving on reads it


def test_fr33_moving_on_from_the_draft_reads_the_changed_sentences_and_their_flag_becomes_amber(client, backend):
    start(client)
    edited = texts(body={9: SECOND_READ_SENTENCE})
    before = client.post("/api/runs/run-1/check", json=edited).json()

    answer = client.post("/api/runs/run-1/read", json=edited)

    assert before["changed"] == 1 and CHANGED in {check["reason"] for check in part_checks(before, 9)}
    assert answer.status_code == 200 and answer.json()["read"] is True
    read = answer.json()["checks"]
    assert [check["status"] for check in part_checks(read, 9) if check["span"] == SECOND_READ_SENTENCE] == ["amber"]
    assert read["changed"] == 0 and read["blocked"]  # read now, and its claim waits on its owner
    assert backend.approvals == []  # moving on approves nothing
    again = client.post("/api/runs/run-1/check", json=edited).json()  # the flag and the read are kept
    assert "amber" in {check["status"] for check in part_checks(again, 9)} and again["changed"] == 0


def test_fr33_a_read_on_moving_on_that_cannot_run_says_so_and_keeps_the_sentence_not_yet_read(client, backend):
    start(client)
    backend.second_read_error = LLMUnavailableError("The model did not answer, and neither did the fallback model.")

    answer = client.post("/api/runs/run-1/read", json=texts(body={9: "Bookings rise."}))

    assert answer.status_code == 503 and answer.json()["read"] is False
    assert "could not read your changed sentences" in answer.json()["message"]
    assert answer.json()["checks"]["changed"] == 1  # still not yet read: the page stays on the draft


def test_fr33_a_sentence_read_on_another_angles_draft_is_changed_again_on_the_new_draft(client, backend):
    start(client)
    rewritten = "Bookings rise by a fifth in a month."
    first = client.post("/api/runs/run-1/read", json=texts(body={3: rewritten})).json()  # read under angle A1
    drafted = client.post("/api/runs/run-1/angle", json={"angle_id": "A2"}).json()["pack"]["draft"]

    again = client.post("/api/runs/run-1/check", json=texts_of(drafted, body={3: rewritten})).json()

    assert first["read"] is True and first["checks"]["changed"] == 0
    assert again["changed"] == 1 and CHANGED in {check["reason"] for check in part_checks(again, 3)}  # not yet read
    assert backend.packs["run-1"].claim_flags == []  # the new draft has no flags of its own: only a read can tell


def test_fr33_a_sentence_read_on_a_draft_written_again_with_the_same_texts_is_changed_again(client, backend):
    start(client)
    first = client.post("/api/runs/run-1/read", json=texts(body={9: SECOND_READ_SENTENCE})).json()  # flagged: amber
    client.post("/api/runs/run-1/angle", json={"angle_id": "A2"})
    back = client.post("/api/runs/run-1/angle", json={"angle_id": "A1"}).json()["pack"]["draft"]

    again = client.post("/api/runs/run-1/check", json=texts_of(back, body={9: SECOND_READ_SENTENCE})).json()

    assert back["key"] == texts()["draft_key"]  # the same texts as the draft first read...
    assert "amber" in {check["status"] for check in part_checks(first["checks"], 9)}
    assert again["changed"] == 1 and CHANGED in {check["reason"] for check in part_checks(again, 9)}  # ...not read
    assert "green" not in {check["status"] for check in part_checks(again, 9)}  # and never passing on code alone


def test_fr33_a_state_file_with_the_earlier_table_of_reads_keyed_by_run_alone_keeps_working(settings):
    from contextlib import closing  # noqa: PLC0415 - only this test writes the old table by hand

    from app.marketing_os.store import connect  # noqa: PLC0415

    with closing(connect(settings)) as connection, connection:
        connection.execute(
            "CREATE TABLE second_reads (run_id TEXT NOT NULL, part TEXT NOT NULL, text TEXT NOT NULL, "
            "PRIMARY KEY (run_id, part, text))"
        )
        connection.execute("INSERT INTO second_reads VALUES ('run-1', 'body-3', 'Words read on some draft.')")

    reads.record_read("run-1", "draft-a", {"body-3": "Words read on draft a."}, settings)

    assert reads.read_texts("run-1", "draft-a", settings) == {"body-3": {"Words read on draft a."}}
    assert reads.read_texts("run-1", "draft-b", settings) == {}  # the old rows name no draft: they count for none


@pytest.mark.parametrize("route", ["read", "approve"])
def test_fr33_a_read_whose_draft_another_tab_replaced_meanwhile_records_nothing(client, backend, settings, route):
    start(client)
    approve_all(settings)
    edited = texts(body={3: "Bookings rise by a fifth in a month."})
    backend.during_read = lambda: backend.choose_angle(backend.packs["run-1"], "A2", settings=settings)

    response = client.post(f"/api/runs/run-1/{route}", json=edited)

    assert response.status_code == 409 and response.json()["detail"].startswith("This draft changed since")
    assert reads.read_texts("run-1", edited["draft_key"], settings) == {}  # nothing counts as read for either draft
    assert backend.approvals == []


def test_fr33_approval_reads_a_changed_draft_again_even_when_moving_on_read_the_same_words(client, backend, settings):
    screen = start(client)
    client.post("/api/runs/run-1/ask", json={"check_id": amber_id(screen["checks"]), "texts": texts()})
    approve_all(settings)
    edited = texts(body={9: "A short habit adds up."})
    moved_on = client.post("/api/runs/run-1/read", json=edited).json()
    read_so_far = len(backend.approval_drafts)
    backend.second_read_error = LLMUnavailableError("The model did not answer, and neither did the fallback model.")

    blocked = client.post("/api/runs/run-1/approve", json=edited)
    backend.second_read_error = None
    approved = client.post("/api/runs/run-1/approve", json=edited)

    assert moved_on["read"] is True and moved_on["checks"]["changed"] == 0
    assert blocked.status_code == 503 and blocked.json()["approved"] is False  # no read, no approval
    assert approved.status_code == 200 and approved.json()["approved"] is True
    assert len(backend.approval_drafts) == read_so_far + 2  # read again each time, the same words or not


@pytest.fixture
def unowned(backend, tmp_path) -> tuple[TestClient, Any]:
    """The review screen on teams in which the brief's owner matches no team (D-49), and its settings."""
    week = tmp_path / "week"
    week.mkdir()
    teams = teams_without_the_brief_owner(tmp_path)
    settings = fast_settings(data_dir=tmp_path / "data", sample_folders=(week,), cta_url=LINK, teams_config=teams)
    return TestClient(create_app(settings)), settings


def test_fr24_one_ask_sends_every_unsent_amber_of_its_sentence_and_owner_and_counts_in_sentences(client, backend):
    start(client)
    sentence = f"{example_draft().body[APPROVAL_MODE_INDEX].text} {SECOND_READ_SENTENCE}"  # a product fact, a promise
    edited = texts(body={APPROVAL_MODE_INDEX: sentence})
    read = client.post("/api/runs/run-1/read", json=edited).json()["checks"]
    (group,) = read["rows"]

    asked = client.post("/api/runs/run-1/ask", json={"check_id": group["check_ids"][0], "texts": edited}).json()

    assert (group["part_label"], group["owner"], len(group["check_ids"])) == (
        f"Sentence {APPROVAL_MODE_INDEX + 1}",
        BRIEF_OWNER,
        2,  # two claims, one sentence, one owner: one Ask
    )
    assert "1 sentence to send for approval or rewrite" in read["blocking_reasons"]  # counted in sentences
    assert sum(check["status"] == "amber" for check in read["checks"]) == 2 and len(read["rows"]) == 1
    assert {request["check_id"] for request in asked["requests"]} == set(group["check_ids"])
    assert [row["action"] for row in asked["checks"]["rows"]] == [""]  # sent: it waits
    assert "1 sentence waiting on" in asked["checks"]["approve_label"]
    assert {request["sentence"] for request in inbox(client)["requests"]} == {sentence}  # one card in the inbox


def test_fr24_each_sentence_before_approval_is_one_row_with_its_findings_by_who_found_them_and_one_action(client):
    start(client)
    sentence = f"{example_draft().body[APPROVAL_MODE_INDEX].text} {SECOND_READ_SENTENCE}"  # a product fact, a promise
    edited = texts(body={APPROVAL_MODE_INDEX: sentence})
    read = client.post("/api/runs/run-1/read", json=edited).json()["checks"]
    (row,) = read["rows"]

    asked = client.post("/api/runs/run-1/ask", json={"check_id": row["check_ids"][0], "texts": edited}).json()

    assert (row["part_label"], row["state"], row["action"]) == (
        f"Sentence {APPROVAL_MODE_INDEX + 1}",
        "needs_approval",
        "ask",  # one action for the sentence: one Ask sends both claims
    )
    assert row["state_words"] == f"Needs {BRIEF_OWNER}' approval" and len(row["check_ids"]) == 2
    assert [line["by"] for line in row["findings"]] == ["Code", "AI"]  # who found each, in one line each
    (waiting,) = asked["checks"]["rows"]
    assert (waiting["state"], waiting["state_words"], waiting["action"]) == ("waiting", f"Waiting on {BRIEF_OWNER}", "")


def test_fr24_two_numbers_of_one_proof_point_missing_the_same_element_are_one_line(client):
    start(client)
    kept = texts(body={PP1_INDEX: PP1_SENTENCE.replace("n=310", "a sample of 310 hotels")})
    dropped = texts(body={PP1_INDEX: PP1_SENTENCE.replace(", n=310", "")})

    other_words = client.post("/api/runs/run-1/check", json=kept).json()
    missing = client.post("/api/runs/run-1/check", json=dropped).json()

    (amber,) = [row for row in other_words["rows"] if row["index"] == PP1_INDEX]
    (red,) = [row for row in missing["rows"] if row["index"] == PP1_INDEX]
    (line,) = amber["findings"]
    assert (line["by"], line["spans"]) == ("Code", ["8%", "six"]) and line["words"].startswith('"n=310" of the brief')
    assert (amber["state"], amber["action"], len(amber["check_ids"])) == ("needs_approval", "ask", 2)
    assert (red["state"], red["state_words"], red["action"]) == ("must_change", "Must change", "show")
    assert [line["spans"] for line in red["findings"]] == [["8%", "six"]]  # one line for both numbers
    # and each says what to do (FR-22)
    assert line["next_step"] == f'Ask {BRIEF_OWNER} to approve this wording, or use the brief\'s words, "n=310".'
    assert [line["next_step"] for line in red["findings"]] == ["Add what is missing, or remove the number."]


def test_fr22_the_used_tab_lists_what_the_draft_uses_and_where(client):
    used = start(client)["pack"]["used"]

    proof_point = next(item for item in used if item["group"] == "Proof points")
    assert proof_point["label"] == "Positioning brief: proof point 1" and proof_point["file"] == FILES[AssetRole.BRIEF]
    assert f"Sentence {PP1_INDEX + 1}" in proof_point["used_in"] and proof_point["quote"]
    groups = [item["group"] for item in used]
    assert groups == sorted(
        groups, key=["Proof points", "Key messages", "Brief sections", "Blog sections", "Other sections", "Calls"].index
    )
    places = {where for item in used for where in item["used_in"]}
    assert {"Subject", "Preview text"} <= places  # every cited part, by the name the draft gives it
    calls = [item["label"] for item in used if item["group"] == "Calls"]
    assert any(label.startswith("call_") for label in calls)  # a call id as written, never "Call_…"
    for item in used:
        if item["group"].endswith("sections"):  # the excerpt is the section's text, its heading is the label
            heading = item["label"].split(": ", 1)[1]
            assert not item["quote"].startswith(heading.rstrip("…")), item


def test_fr33_the_checks_view_marks_what_the_ai_found_and_what_changed_since_it_read(client):
    start(client)
    changed = client.post("/api/runs/run-1/check", json=texts(body={9: "Bookings rise in a month."})).json()
    read = client.post("/api/runs/run-1/read", json=texts(body={9: SECOND_READ_SENTENCE})).json()["checks"]

    assert any(check["changed"] for check in changed["checks"] if check["part"] == "body" and check["index"] == 9)
    assert not [check for check in changed["worth_a_look"] if check["changed"]]  # the AI check's state says it
    assert any(
        check["by"] == "AI" and check["reason"].startswith("The AI flags this sentence: ") for check in read["checks"]
    )


@pytest.mark.parametrize(("refusal", "status"), [(approvals.RejectedClaimError, 200), (ValueError, 409)])
def test_fr24_an_ask_skips_only_a_claim_of_its_sentence_already_rejected(client, backend, monkeypatch, refusal, status):
    start(client)
    edited = texts(
        body={APPROVAL_MODE_INDEX: f"{example_draft().body[APPROVAL_MODE_INDEX].text} {SECOND_READ_SENTENCE}"}
    )
    (group,) = client.post("/api/runs/run-1/read", json=edited).json()["checks"]["rows"]
    asked, other = group["check_ids"]
    real = approvals.request_approval

    def refusing(run_id, check, *args, **kwargs):
        if check.id == other:
            raise refusal("Refused for this test.")
        return real(run_id, check, *args, **kwargs)

    monkeypatch.setattr(approvals, "request_approval", refusing)
    response = client.post("/api/runs/run-1/ask", json={"check_id": asked, "texts": edited})

    assert response.status_code == status
    if status == 200:  # the rejected claim waits for a rewrite; the other is sent
        assert [request["check_id"] for request in response.json()["requests"]] == [asked]
    else:  # any other refusal is shown, never hidden
        assert response.json()["detail"] == "Refused for this test."


def test_fr24_a_claim_whose_owner_matches_no_team_stays_amber_offers_no_ask_and_cannot_be_sent(unowned):
    client, settings = unowned
    screen = start(client)
    claim = next(check for check in screen["checks"]["checks"] if check["status"] == "amber" and check["blocks"])

    asked = client.post("/api/runs/run-1/ask", json={"check_id": claim["id"], "texts": texts()})
    after = client.post("/api/runs/run-1/check", json=texts()).json()

    reason = f"No team can approve this: the brief's owner, {BRIEF_OWNER}, matches no team. Rewrite the sentence"
    assert claim["approver"] == BRIEF_OWNER and (claim["can_ask"], claim["no_team"]) == (False, True)  # no Ask
    assert claim["next_step"].startswith(reason)  # rewrite it, or name the owner
    assert asked.status_code == 409 and asked.json()["detail"].startswith(reason)  # the server refuses one
    still = next(check for check in after["checks"] if check["id"] == claim["id"])
    assert (still["status"], still["can_ask"], still["request"]) == ("amber", False, None)  # it stays amber
    assert after["blocked"] and any("no team can approve: rewrite" in why for why in after["blocking_reasons"])
    assert approvals.inbox(settings) == []


def test_fr24_a_request_stored_before_d49_whose_owner_is_no_team_asks_for_a_rewrite(unowned, monkeypatch):
    client, _settings = unowned
    screen = start(client)
    claim_id = amber_id(screen["checks"])
    with stored_before_d49(monkeypatch):  # what an older state file may hold
        ask_owner(client, "run-1", claim_id)

    checks = client.get("/api/runs/run-1").json()["checks"]
    (request,) = inbox(client, decided="true")["requests"]

    claim = next(check for check in checks["checks"] if check["id"] == claim_id)
    assert (claim["status"], claim["no_team"], claim["request"]["status"]) == ("amber", True, "pending")
    row = row_of(checks, claim)
    assert (row["state"], row["state_words"], row["action"]) == ("no_team", "No team can approve this", "show")
    assert row["why"].startswith("No team can approve this:") and "Rewrite the sentence" in row["why"]
    assert request["no_team"] is True  # the approvals step shows it as one to rewrite, waiting on no one


def test_fr24_deciding_a_request_stored_before_d49_that_no_team_may_decide_is_refused(unowned, monkeypatch):
    client, _settings = unowned
    screen = start(client)
    claim_id = amber_id(screen["checks"])
    with stored_before_d49(monkeypatch):  # what an older state file may hold
        request = ask_owner(client, "run-1", claim_id)

    response = client.post(f"/api/approvals/{request['id']}/decision", json={"status": "approved"})

    claim = claim_of(client.get("/api/runs/run-1").json()["checks"], claim_id)
    assert response.status_code == 409 and response.json()["detail"].startswith("No team can approve this: ")
    assert (claim["status"], claim["blocks"], claim["no_team"]) == ("amber", True, True)  # it stays amber


def test_fr24_a_claim_whose_owner_is_the_team_that_writes_the_email_can_be_neither_sent_nor_decided(
    backend, tmp_path, monkeypatch
):
    week = tmp_path / "week"
    week.mkdir()
    teams = teams_where_the_writer_owns_the_brief(tmp_path)
    settings = fast_settings(data_dir=tmp_path / "data", sample_folders=(week,), cta_url=LINK, teams_config=teams)
    client = TestClient(create_app(settings))
    screen = start(client)
    claim = next(check for check in screen["checks"]["checks"] if check["status"] == "amber" and check["blocks"])

    asked = client.post("/api/runs/run-1/ask", json={"check_id": claim["id"], "texts": texts()})
    with stored_before_d49(monkeypatch):
        stored = ask_owner(client, "run-1", claim["id"])
    decided = client.post(f"/api/approvals/{stored['id']}/decision", json={"status": "approved"})

    reason = (
        "No team can approve this: the brief names Demand Generation, the team that writes this email, as its owner"
    )
    assert (claim["can_ask"], claim["no_team"]) == (False, True) and claim["next_step"].startswith(reason)
    assert claim["next_step"].endswith("or name a different owner for the brief.")
    assert asked.status_code == 409 and asked.json()["detail"].startswith(reason)  # no ask
    assert decided.status_code == 409 and decided.json()["detail"].startswith(reason)  # and no decision


def test_fr30_a_rejection_with_a_note_shows_the_note_to_the_email_owner_with_the_sentence(client):
    screen = start(client)
    request = ask_owner(client, "run-1", amber_id(screen["checks"]))
    note = "Say 'review each change' instead of 'one click'."

    decided = client.post(f"/api/approvals/{request['id']}/decision", json={"status": "rejected", "note": note})

    assert decided.status_code == 200 and decided.json()["request"]["note"] == note
    checks = client.get("/api/runs/run-1").json()["checks"]
    row = row_of(checks, claim_of(checks, request["check_id"]))
    assert (row["state"], row["why"]) == ("rejected", note)  # the row shows the note...
    assert texts()["body"][row["index"]] == request["sentence"]  # ...with the rejected sentence, in the draft
    (listed,) = inbox(client, decided="true")["requests"]
    assert (listed["note"], listed["sentence"]) == (note, request["sentence"])  # and in the approvals step


def test_fr30_a_note_is_one_line_and_short(client):
    screen = start(client)
    request = ask_owner(client, "run-1", amber_id(screen["checks"]))

    too_long = client.post(f"/api/approvals/{request['id']}/decision", json={"status": "rejected", "note": "x" * 201})
    decided = client.post(
        f"/api/approvals/{request['id']}/decision", json={"status": "rejected", "note": "Too\n  strong."}
    )

    assert too_long.status_code == 422 and decided.json()["request"]["note"] == "Too strong."


def test_fr33_approval_reads_the_owners_draft_and_a_new_claim_blocks_and_can_be_sent(client, backend, settings):
    screen = start(client)
    run_id = screen["pack"]["run_id"]
    client.post(f"/api/runs/{run_id}/ask", json={"check_id": amber_id(screen["checks"]), "texts": texts()})
    approve_all(settings)
    edited = texts(body={9: SECOND_READ_SENTENCE})

    blocked = client.post(f"/api/runs/{run_id}/approve", json=edited)
    new_claim = next(check for check in blocked.json()["checks"]["checks"] if check["requirement"] == "FR-33")
    asked = client.post(f"/api/runs/{run_id}/ask", json={"check_id": new_claim["id"], "texts": edited})

    assert backend.approval_drafts[-1].body[9].text == SECOND_READ_SENTENCE
    assert blocked.status_code == 409 and new_claim["blocks"] and new_claim["part_label"] == "Sentence 10"
    assert asked.status_code == 200 and asked.json()["request"]["sentence"] == SECOND_READ_SENTENCE
    assert backend.approvals == []


def test_fr33_a_claim_found_at_approval_stays_after_an_edit_elsewhere(client, backend, settings):
    screen = start(client)
    run_id = screen["pack"]["run_id"]
    client.post(f"/api/runs/{run_id}/ask", json={"check_id": amber_id(screen["checks"]), "texts": texts()})
    approve_all(settings)
    client.post(f"/api/runs/{run_id}/approve", json=texts(body={9: SECOND_READ_SENTENCE}))

    checks = client.post(f"/api/runs/{run_id}/check", json=texts(subject="A habit", body={9: SECOND_READ_SENTENCE}))

    claim = next(check for check in checks.json()["checks"] if check["requirement"] == "FR-33")
    assert claim["blocks"] and claim["span"] == SECOND_READ_SENTENCE and checks.json()["blocked"]
    assert backend.saved == []


def test_fr33_a_flag_an_approval_read_stored_shows_after_a_reload(client, backend):
    run_id = start(client)["pack"]["run_id"]
    unchanged = example_draft().body[3].text  # a sentence the owner did not edit, flagged by a live approval read
    flag = ClaimFlag(part="body", index=3, sentence=unchanged, kind="promise", reason="A promise.")
    stored = backend.packs[run_id]
    backend.packs[run_id] = stored.model_copy(update={"claim_flags": [*stored.claim_flags, flag]})

    checks = client.get(f"/api/runs/{run_id}").json()["checks"]

    claim = next(check for check in checks["checks"] if check["requirement"] == "FR-33")
    assert (claim["status"], claim["part_label"], claim["blocks"]) == ("amber", "Sentence 4", True)
    assert checks["blocked"] and checks["approve_label"] != "Approve and export"


def test_fr20_a_draft_changed_by_another_tab_during_the_approval_read_is_not_approved(client, backend, settings):
    screen = start(client)
    run_id = screen["pack"]["run_id"]
    client.post(f"/api/runs/{run_id}/ask", json={"check_id": amber_id(screen["checks"]), "texts": texts()})
    approve_all(settings)
    backend.during_read = lambda: backend.choose_angle(backend.packs[run_id], "A2", settings=settings)

    response = client.post(f"/api/runs/{run_id}/approve", json=texts(body={9: "A short habit adds up."}))

    assert response.status_code == 409 and response.json()["detail"].startswith("This draft changed since")
    assert backend.approvals == []


def test_fr33_a_second_read_that_cannot_run_keeps_the_draft_blocked(client, backend, settings):
    screen = start(client)
    run_id = screen["pack"]["run_id"]
    client.post(f"/api/runs/{run_id}/ask", json={"check_id": amber_id(screen["checks"]), "texts": texts()})
    approve_all(settings)
    backend.second_read_error = LLMUnavailableError("The model did not answer, and neither did the fallback model.")

    response = client.post(f"/api/runs/{run_id}/approve", json=texts(body={9: "A short habit adds up."}))

    assert response.status_code == 503 and response.json()["approved"] is False
    assert response.json()["message"].startswith(
        "Approval stays blocked: the AI model could not read your edited draft"
    )
    assert response.json()["message"].endswith("neither did the fallback model. Try again in a minute.")
    assert backend.approvals == []


def test_fr33_without_a_model_approval_stays_blocked_without_asking_to_wait(client, backend, settings):
    screen = start(client)
    run_id = screen["pack"]["run_id"]
    client.post(f"/api/runs/{run_id}/ask", json={"check_id": amber_id(screen["checks"]), "texts": texts()})
    approve_all(settings)
    backend.second_read_error = LLMNotConfiguredError("No model is configured: GEMINI_API_KEY is not set.")

    response = client.post(f"/api/runs/{run_id}/approve", json=texts(body={9: "A short habit adds up."}))

    assert response.status_code == 503 and "GEMINI_API_KEY is not set." in response.json()["message"]
    assert "Try again" not in response.json()["message"] and backend.approvals == []


# ---------------------------------------------------------------- approve and export (FR-23, FR-34)


def approved_answer(client, settings, edited: dict[str, Any]) -> dict[str, Any]:
    screen = start(client)
    run_id = screen["pack"]["run_id"]
    client.post(f"/api/runs/{run_id}/ask", json={"check_id": amber_id(screen["checks"]), "texts": texts()})
    approve_all(settings)
    response = client.post(f"/api/runs/{run_id}/approve", json=edited)
    assert response.status_code == 200, response.text
    return response.json()


def test_fr23_the_export_holds_subject_preview_and_an_html_body_with_tracked_links(client, settings):
    sentence = "Read more at https://example.com/guide?ref=email."
    answer = approved_answer(client, settings, texts(body={9: sentence}))

    export = answer["export"]
    assert (export["subject"], export["preview"]) == (example_draft().subject.text, example_draft().preview.text)
    links = re.findall(r"https?://[^\s\"<>]+", export["html"])
    assert len(links) == 2
    assert all(f"utm_{key}=" in link for link in links for key in ("source", "medium", "campaign"))
    assert "https://example.com/guide?ref=email&amp;utm_source=hubspot" in export["html"]
    assert "<p>Hi {{first_name}},</p>" in export["html"] and "Warm regards,<br>The Lighthouse team" in export["html"]


def test_fr23_an_approved_email_s_export_is_given_again_byte_for_byte(client, settings):
    answer = approved_answer(client, settings, texts(subject="A Monday habit for your rates", body={9: "Try it."}))

    again = client.get("/api/runs/run-1/export")

    assert again.status_code == 200
    assert again.json()["export"] == answer["export"]  # the same subject, preview and HTML, to the byte
    assert again.json()["export"]["html"].encode("utf-8") == answer["export"]["html"].encode("utf-8")
    assert (
        again.json()["edits"] == answer["edits"]
        and again.json()["minutes_to_approval"] == answer["minutes_to_approval"]
    )
    assert dt.datetime.fromisoformat(again.json()["approved_at"]).utcoffset() == dt.timedelta(0)


def test_fr23_the_preview_of_an_email_shows_its_links_but_never_opens_them(client, settings):
    answer = approved_answer(client, settings, texts())

    again = client.get("/api/runs/run-1/export").json()

    assert '<a href="https://' in answer["export"]["html"]  # what is copied and downloaded keeps its links
    for preview in (answer["preview_html"], again["preview_html"]):
        assert "href=" not in preview and '<a title="Opens https://' in preview
    assert answer["preview_html"].replace('<a title="Opens ', '<a href="') == answer["export"]["html"]  # else the same


def test_fr23_a_run_not_approved_has_no_export(client):
    start(client)

    assert client.get("/api/runs/run-1/export").status_code == 409
    assert "not approved yet" in client.get("/api/runs/run-1/export").json()["detail"]
    assert client.get("/api/runs/no-such-run/export").status_code == 404


def test_fr23_the_preview_is_the_export_approval_gives_and_records_nothing(client, backend, settings):
    screen = start(client)
    client.post("/api/runs/run-1/ask", json={"check_id": amber_id(screen["checks"]), "texts": texts()})
    approve_all(settings)
    edited = texts(body={9: "Try it."})

    preview = client.post("/api/runs/run-1/preview", json=edited)
    recorded = list(backend.approvals)
    answer = client.post("/api/runs/run-1/approve", json=edited).json()

    assert preview.status_code == 200 and recorded == []  # a preview approves and records nothing
    assert preview.json()["export"] == answer["export"]


def test_fr23_two_approved_runs_of_one_week_and_audience_give_one_row_the_later_with_the_earlier_under_it(tmp_path):
    settings = fast_settings(data_dir=tmp_path / "data")
    moment = dt.datetime(2026, 11, 27, 10, 0, tzinfo=dt.UTC)
    for run_id, as_of in (
        ("run-a", KIT_AS_OF),
        ("run-b", KIT_AS_OF),
        ("run-c", KIT_AS_OF),
        ("run-old", KIT_AS_OF - dt.timedelta(days=7)),
    ):
        pack = kit_pack()
        runs.save_pack(
            pack.model_copy(update={"run": pack.run.model_copy(update={"run_id": run_id, "as_of": as_of})}), settings
        )
    runs.record_approval("run-a", [], moment, settings)
    runs.record_approval("run-b", [], moment + dt.timedelta(hours=1), settings)  # the later approval counts
    runs.record_approval("run-old", [], moment - dt.timedelta(days=7), settings)  # run-c is never approved

    listed = TestClient(create_app(settings)).get("/api/emails").json()

    this_week, last_week = listed["emails"]  # one row per week and audience, newest week first
    assert (this_week["run_id"], this_week["approved"], this_week["week"]) == ("run-b", True, "2026-11-23")  # Monday
    assert this_week["approved_by"] == "Demand Generation" and this_week["subject"] == example_draft().subject.text
    assert {(item["run_id"], item["words"]) for item in this_week["earlier"]} == {
        ("run-a", f"Replaced by the version approved on {approvals.when_words(moment + dt.timedelta(hours=1))}"),
        ("run-c", "Not approved"),
    }
    assert (last_week["run_id"], last_week["earlier"]) == ("run-old", [])
    assert listed["this_week"]["week"] == "2026-11-23" and listed["this_week"]["approved"]["run_id"] == "run-b"


def test_fr23_a_run_started_after_the_approved_one_of_its_week_is_in_progress_not_an_earlier_version(tmp_path):
    settings = fast_settings(data_dir=tmp_path / "data")
    pack = kit_pack()
    started = pack.run.started_at
    for run_id, minutes in (("run-a", 0), ("run-b", 30), ("run-new", 60)):
        run = pack.run.model_copy(update={"run_id": run_id, "started_at": started + dt.timedelta(minutes=minutes)})
        runs.save_pack(pack.model_copy(update={"run": run}), settings)
    runs.record_approval("run-b", [], started + dt.timedelta(minutes=45), settings)  # run-a and run-new are not

    (week,) = TestClient(create_app(settings)).get("/api/emails").json()["emails"]

    assert week["run_id"] == "run-b"  # the approved one counts
    assert [(item["run_id"], item["words"], item["in_progress"]) for item in week["earlier"]] == [
        ("run-new", "In progress", True),  # newer: still being reviewed, it opens as any run
        ("run-a", "Not approved", False),  # older and never approved
    ]


def test_fr23_a_week_runs_from_monday_to_sunday():
    assert week_of(dt.date(2026, 11, 29)) == dt.date(2026, 11, 23)  # a Sunday is in the week of the Monday before
    assert week_of(dt.date(2026, 11, 30)) == dt.date(2026, 11, 30)  # a Monday starts its own week


def test_fr23_a_week_with_no_approved_run_shows_its_latest_run_not_approved(tmp_path):
    settings = fast_settings(data_dir=tmp_path / "data")
    runs.save_pack(kit_pack(), settings)

    listed = TestClient(create_app(settings)).get("/api/emails").json()

    (week,) = listed["emails"]
    assert (week["run_id"], week["approved"], week["approved_at"], week["earlier"]) == ("run-1", False, None, [])
    assert listed["this_week"]["approved"] is None  # starting a new week needs no warning


def test_fr23_the_export_shows_every_text_as_text(settings):
    draft = example_draft()
    draft.body[0] = draft.body[0].model_copy(update={"text": 'Prices <script>alert("x")</script> move.'})

    html = hubspot_export(draft, settings).html

    assert "<script>" not in html and "&lt;script&gt;" in html


def test_fr34_the_owners_edits_and_the_approval_time_are_recorded(client, backend, settings):
    answer = approved_answer(client, settings, texts(subject="A Monday habit for your rates", body={9: "Try it."}))

    run_id, edits, approved_at = backend.approvals[0]
    assert run_id == "run-1" and approved_at.tzinfo is not None
    assert [(edit.part, edit.index, edit.after) for edit in edits] == [
        ("subject", None, "A Monday habit for your rates"),
        ("body", 9, "Try it."),
    ]
    assert edits[1].before == example_draft().body[9].text
    assert [edit["part"] for edit in answer["edits"]] == ["subject", "body"]
    assert answer["minutes_to_approval"] > 0
    assert backend.saved == []  # the record is kept by the run records, never by writing the pack back


def test_fr34_a_run_approved_once_is_not_approved_or_recorded_again(client, backend, settings):
    approved_answer(client, settings, texts(body={9: "Try it."}))
    reads = len(backend.approval_drafts)

    again = client.post("/api/runs/run-1/approve", json=texts(body={9: "Try it now."}))

    assert again.status_code == 409 and again.json()["detail"].startswith("This run was already approved")
    assert len(backend.approvals) == 1 and len(backend.approval_drafts) == reads
    assert client.get("/api/runs/run-1").json()["pack"]["approved_at"]


def test_fr24_an_approved_run_sends_nothing_for_approval(client, backend, settings):
    approved_answer(client, settings, texts())
    sentence = example_draft().body[APPROVAL_MODE_INDEX].text
    rewritten = texts(body={APPROVAL_MODE_INDEX: sentence.replace("one click", "a single click")})
    claim = amber_id(client.post("/api/runs/run-1/check", json=rewritten).json())  # a claim never sent
    before = approvals.requests_for_run("run-1", settings)

    response = client.post("/api/runs/run-1/ask", json={"check_id": claim, "texts": rewritten})  # made by hand

    assert response.status_code == 409 and response.json()["detail"].startswith("This run was already approved")
    assert approvals.requests_for_run("run-1", settings) == before  # nothing reaches the inbox


def test_fr34_a_run_approved_once_drafts_no_other_angle(client, backend, settings):
    approved_answer(client, settings, texts())

    response = client.post("/api/runs/run-1/angle", json={"angle_id": "A2"})

    assert response.status_code == 409 and response.json()["detail"].startswith("This run was already approved")
    assert backend.packs["run-1"].draft.angle_id == "A1"  # the record still describes the stored draft


def test_fr34_an_unchanged_draft_records_no_edits():
    draft = example_draft()

    assert owner_edits(draft, draft) == []
    assert owner_edits(draft, draft.model_copy(update={"sign_off": "Best,"})) == [
        OwnerEdit(part="sign_off", before=draft.sign_off, after="Best,")
    ]
    assert DraftTexts(**texts()) == draft_texts(draft)


# ---------------------------------------------------------------- the kit, through the real pipeline (fake provider)


@pytest.fixture
def kit_app(tmp_path) -> tuple[TestClient, Any]:
    """The screen on the real pipeline and run records, replaying the kit's recorded model answers."""
    settings = fast_settings(data_dir=tmp_path / "data", cache_dir=tmp_path / "cache", sample_folders=(KIT_DIR,))
    return TestClient(create_app(settings)), settings


def texts_of(draft: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """The texts the page sends for a draft as the screen shows it; `body={index: text}` edits sentences."""
    sent = {
        "angle_id": draft["angle_id"],
        "draft_key": draft["key"],
        "subject": draft["subject"]["text"],
        "preview": draft["preview"]["text"],
        "greeting": draft["greeting"],
        "body": [part["text"] for part in draft["body"]],
        "cta": draft["cta"]["text"],
        "sign_off": draft["sign_off"],
    }
    for index, text in changes.pop("body", {}).items():
        sent["body"][index] = text
    return {**sent, **changes}


def test_fr23_the_kit_goes_from_its_folder_to_the_export(kit_app):
    """The demo, through the real pipeline: every amber claim of the kit's draft, however many the recording gives,
    goes to its owner with Ask PMM and is approved in the inbox (FR-24, FR-30); the reloaded review is green, and the
    draft exports with tracked links (FR-23)."""
    client, settings = kit_app
    screen = client.post("/api/runs", data={"folder": "sample:kit", "cta_url": LINK}).json()
    run_id, draft = screen["pack"]["run_id"], screen["pack"]["draft"]
    ambers = [check["id"] for check in screen["checks"]["checks"] if check["status"] == "amber"]

    blocked = client.post(f"/api/runs/{run_id}/approve", json=texts_of(draft))
    asked = [ask_owner(client, run_id, check_id, texts_of(draft)) for check_id in ambers]
    waiting = inbox(client)["requests"]
    decisions = [decide(client, item["id"], "approved").status_code for item in waiting]
    reloaded = client.get(f"/api/runs/{run_id}").json()["checks"]
    answer = client.post(f"/api/runs/{run_id}/approve", json=texts_of(draft))

    assert ambers and screen["checks"]["blocked"] and blocked.status_code == 409
    assert {item["id"] for item in waiting} == {request["id"] for request in asked}
    assert all(item["claim"] and item["sentence"] and item["run"]["id"] == run_id for item in waiting)
    assert decisions == [200] * len(ambers)
    assert [claim_of(reloaded, check_id)["status"] for check_id in ambers] == ["green"] * len(ambers)
    assert not reloaded["blocked"] and answer.status_code == 200, answer.text
    export = answer.json()["export"]
    assert (export["subject"], export["preview"]) == (draft["subject"]["text"], draft["preview"]["text"])
    assert f"{LINK}?utm_source=hubspot&amp;utm_medium=email&amp;utm_campaign=weekly-insights" in export["html"]
    record = runs.load_pack(run_id, settings).run
    assert record.approved_at is not None and record.owner_edits == [] and record.minutes_to_approval is not None


def test_fr30_the_claims_of_one_sentence_reach_the_inbox_together_with_their_reasons(kit_app):
    """On the kit, a product fact and a claim the model flags share one sentence: the inbox gets both requests with
    the reason each was found, so the page shows them as one card and decides the sentence once."""
    client, _settings = kit_app
    screen = client.post("/api/runs", data={"folder": "sample:kit", "cta_url": LINK}).json()
    run_id, draft = screen["pack"]["run_id"], screen["pack"]["draft"]
    ambers = [check for check in screen["checks"]["checks"] if check["status"] == "amber"]
    for check in ambers:
        ask_owner(client, run_id, check["id"], texts_of(draft))

    waiting = inbox(client)["requests"]

    by_sentence: dict[str, list[dict[str, Any]]] = {}
    for item in waiting:
        by_sentence.setdefault(item["sentence"], []).append(item)
    shared = [items for items in by_sentence.values() if len(items) > 1]
    assert shared and all(item["reason"] for item in waiting)
    reasons = {item["reason"] for item in shared[0]}
    assert len(reasons) == len(shared[0]) and reasons <= {check["reason"] for check in ambers}  # one reason each
    page, common = client.get("/inbox").text, client.get("/assets/common.js").text
    assert "bySentence(requests).map(sentenceCard)" in page  # one card per run, sentence and owner
    assert r"${request.run.id}\u0000${request.sentence}\u0000${request.owner}" in common


def test_fr33_an_edited_kit_draft_cannot_be_read_offline_so_approval_stays_blocked(kit_app):
    client, settings = kit_app
    screen = client.post("/api/runs", data={"folder": "sample:kit", "cta_url": LINK}).json()
    run_id, draft = screen["pack"]["run_id"], screen["pack"]["draft"]
    edited = texts_of(draft, body={0: "Checking your rates every Monday keeps you competitive."})

    response = client.post(f"/api/runs/{run_id}/approve", json=edited)

    assert response.status_code == 503 and response.json()["approved"] is False
    assert response.json()["message"].startswith(
        "Approval stays blocked: the AI model could not read your edited draft"
    )
    assert "Try again" not in response.json()["message"]  # waiting does not give the offline model a recording
    assert runs.load_pack(run_id, settings).run.approved_at is None


def test_fr01_a_sample_folder_is_never_named_by_its_drive_or_its_root(backend, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "kit").mkdir()
    settings = fast_settings(data_dir=tmp_path / "data", sample_folders=(Path("kit"), tmp_path / "kit"))

    names = [sample["name"] for sample in folders.sample_folders(settings)]

    assert names[0] == "kit" and len(set(names)) == 2  # the same folder written two ways is told apart
    assert not [name for name in names if ":" in name or name.startswith(("/", "\\"))]
