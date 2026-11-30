"""The command line, as a user runs it (FR-01, FR-05, FR-25, FR-26, FR-34): `run` on a folder writes the review pack,
and `check-draft` checks a draft given as a file against a week, with plain messages and exit codes.

The settings come from the environment, as for a user; the shared test fixture makes them offline (the fake provider
on the recorded kit answers), and each test points the state and the cache at its own folder.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from openpyxl import load_workbook

from app.cli import main
from app.contracts import ReviewPack
from app.llm import FakeProvider, LLMClient, LLMRequest, LLMResult
from app.llm.errors import LLMUnavailableError
from app.marketing_os.runs import load_pack, save_pack
from app.weekly_email import pipeline
from app.weekly_email.pipeline import choose_angle

from .conftest import KIT_DIR, RECORDINGS_DIR, REPO_ROOT, fast_settings

WEEK_B = REPO_ROOT / "fixtures" / "redteam" / "week-b" / "assets"
EXPORT_B = "call-recorder-export.xlsx"


@pytest.fixture(autouse=True)
def own_state(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CACHE_DIR", str(tmp_path / "cache"))


def run(tmp_path: Path, *args: str) -> tuple[int, ReviewPack, str]:
    """`run` on a folder: the exit code, the review pack it wrote and the summary it wrote next to it."""
    out = tmp_path / "out"
    code = main(["run", *args, "--out", str(out)])
    [written] = out.glob("*.json")
    return (
        code,
        ReviewPack.model_validate_json(written.read_text(encoding="utf-8")),
        written.with_suffix(".txt").read_text(encoding="utf-8"),
    )


def draft_file(tmp_path: Path, draft: dict) -> str:
    path = tmp_path / "draft.json"
    path.write_text(json.dumps(draft), encoding="utf-8")
    return str(path)


def as_written(pack: ReviewPack) -> dict:
    """A draft as a person writes one by hand: parts with their text and sources, nothing else."""

    def part(item):
        return {"text": item.text, "source_ids": item.source_ids}

    draft = pack.draft
    return {
        "subject": part(draft.subject),
        "preview": part(draft.preview),
        "greeting": draft.greeting,
        "body": [part(sentence) for sentence in draft.body],
        "cta": part(draft.cta),
        "sign_off": draft.sign_off,
    }


def second_angle(pack: ReviewPack, tmp_path: Path) -> ReviewPack:
    """The recorded draft for the kit's second angle, with the recorded second read of it. It is drafted in a state
    folder of its own, so the run the command line reads still holds the first angle's draft."""
    elsewhere = fast_settings(data_dir=tmp_path / "elsewhere", cache_dir=tmp_path / "cache")
    save_pack(pack, elsewhere)
    return choose_angle(pack, "A2", settings=elsewhere)


# Two plain sentences, about as long as the two the recorded second read flags in the kit's draft.
PLAIN = [
    "Most owner-managers would rather spend their week with guests than with spreadsheets, so pricing should stay "
    "simple and calm.",
    "That is why the tool is designed to stay out of your way once you have set it up for your hotel.",
]


def approvable(pack: ReviewPack) -> dict:
    """The run's draft with every sentence that holds an amber claim rewritten in plain words: no number, no product
    fact, no promise. Read with `quiet_second_read`, nothing in it blocks approval."""
    draft = as_written(pack)
    amber = sorted({check.index for check in pack.checks.checks if check.status == "amber" and check.part == "body"})
    for index, text in zip(amber, PLAIN, strict=True):
        draft["body"][index] = {"text": text, "source_ids": draft["body"][0]["source_ids"]}
    return draft


class QuietSecondRead(FakeProvider):
    """The recorded answers, and a second read that flags nothing: the model's reading of a plain draft."""

    def complete(self, request: LLMRequest) -> LLMResult:
        if request.step == "second_read":
            return LLMResult(text='{"flags": []}', finish_reason="stop", model_version=self.model)
        return super().complete(request)


def quiet_second_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        pipeline,
        "build_client",
        lambda settings, fault=None: LLMClient(QuietSecondRead(RECORDINGS_DIR), None, settings),
    )


# ---------------------------------------------------------------- run


def test_fr34_run_on_the_kit_writes_the_review_pack_and_records_the_run(tmp_path, capsys):
    code, pack, summary = run(tmp_path, str(KIT_DIR))
    assert code == 0 and pack.draft is not None
    assert "Checks: 0 red, 3 amber, 5 warning, 13 green" in summary and summary in capsys.readouterr().out
    assert "Model requests (5)" in summary and "What a draft may cite" in summary
    stored = load_pack(pack.run.run_id, fast_settings(data_dir=tmp_path / "data"))
    assert stored == pack


def test_fr25_run_on_the_red_team_week_with_the_fake_provider_drafts_nothing_and_says_why(tmp_path):
    code, pack, summary = run(tmp_path, str(WEEK_B), "--audience", "Guesthouses", "--as-of", "2027-02-05")
    assert code == 1 and pack.draft is None
    assert "No draft" in summary and "no recorded answer" in summary
    assert str(pack.run.as_of) == "2027-02-05" and pack.audience == "Guesthouses"


def test_fr01_the_role_option_gives_a_file_the_role_the_owner_picked(tmp_path):
    """Week-b's call export with its speaker labels taken out: code is not sure it holds calls until the owner says."""
    folder = tmp_path / "week"
    shutil.copytree(WEEK_B, folder)
    workbook = load_workbook(folder / EXPORT_B)
    text = [cell.value for cell in workbook.active[1]].index("Transcript")
    for row in workbook.active.iter_rows(min_row=2):
        if isinstance(row[text].value, str):  # "Rep: What made you look?" becomes "What made you look?"
            row[text].value = "\n".join(line.split(": ", 1)[-1] for line in row[text].value.splitlines())
    workbook.save(folder / EXPORT_B)
    _, unsure, before = run(tmp_path / "a", str(folder), "--audience", "Guesthouses")
    _, picked, summary = run(
        tmp_path / "b", str(folder), "--audience", "Guesthouses", "--role", f"{EXPORT_B}=call_export"
    )
    assert f"{EXPORT_B}: call_export (not sure)" in before
    assert not any(source.id.startswith("RC-") for source in unsure.source_texts)
    assert sum(source.id.startswith("RC-") for source in picked.source_texts) == 34
    assert f"{EXPORT_B}: call_export\n" in summary  # sure now: no "(not sure)"


def test_fr05_without_the_audience_option_the_summary_says_the_audience_is_unknown(tmp_path):
    _, pack, summary = run(tmp_path, str(WEEK_B))
    assert pack.audience == "" and "audience: unknown" in summary and "The audience is unknown" in summary


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["run", "no-such-folder"], "is not a folder"),
        (["run", str(WEEK_B), "--role", "pmm-guesthouses.docx=boss"], "ROLE one of"),
        (["run", str(WEEK_B), "--role", "missing.docx=brief"], "no file named missing.docx"),
        (["run", str(WEEK_B), "--as-of", "5 February"], "YYYY-MM-DD"),
    ],
)
def test_fr01_a_wrong_folder_role_or_date_cannot_start_and_says_why(args, message, capsys):
    assert main(args) == 2
    assert message in capsys.readouterr().err


# ---------------------------------------------------------------- check-draft


def test_fr26_check_draft_against_a_review_pack_runs_the_code_checks_and_the_second_read(tmp_path, capsys, monkeypatch):
    _, pack, _ = run(tmp_path, str(KIT_DIR))
    written = draft_file(tmp_path, approvable(pack))  # without the angle and the link: both are optional
    quiet_second_read(monkeypatch)
    capsys.readouterr()

    code = main(["check-draft", "--run", pack.run.run_id, written])

    out = capsys.readouterr().out
    assert code == 0 and "Second read: ran" in out and "Approval: nothing blocks it." in out
    assert "Checks: 0 red, 0 amber, 5 warning, 13 green" in out  # overdue: the brief, both calls, the email; no link
    assert "Model requests of this check (1), in no run's record\n  second_read: " in out


def test_fr26_checking_a_draft_file_against_a_stored_run_never_changes_it(tmp_path, capsys):
    """P17: every check used to add its request and its flags to the run it was checked against."""
    _, pack, _ = run(tmp_path, str(KIT_DIR))
    stored = fast_settings(data_dir=tmp_path / "data")
    before = load_pack(pack.run.run_id, stored)
    draft = as_written(second_angle(pack, tmp_path))
    edited = {**draft, "body": [{"text": "Your bookings will go up.", "source_ids": []}, *draft["body"][1:]]}

    for checked in (draft, edited):  # a second read that runs, and one the fake provider cannot answer
        main(["check-draft", "--run", pack.run.run_id, draft_file(tmp_path, checked)])

    assert load_pack(pack.run.run_id, stored) == before
    out = capsys.readouterr().out
    assert out.count("Model requests of this check (1), in no run's record\n  second_read: ") == 2
    assert "Second read: did not run" in out and ", failed: " in out  # the failed request is shown, not stored


def test_fr26_the_folder_form_prints_the_requests_and_adds_the_check_to_no_run(tmp_path, capsys, monkeypatch):
    _, pack, _ = run(tmp_path, str(KIT_DIR))
    written = draft_file(tmp_path, approvable(pack))
    quiet_second_read(monkeypatch)
    capsys.readouterr()

    assert main(["check-draft", str(KIT_DIR), written]) == 0

    out = capsys.readouterr().out
    week = out.split("Week: run ", 1)[1].split(" ", 1)[0]
    assert f"Model requests to compile the week (1), in run {week}'s record" in out  # knowledge from the cache
    assert "Model requests of this check (1), in no run's record\n  second_read: " in out
    steps = [call.step for call in load_pack(week, fast_settings(data_dir=tmp_path / "data")).run.model_calls]
    assert steps == ["knowledge", "voice_of_customer"]


def test_fr26_the_help_lists_the_exit_codes(capsys):
    """P20: the exit codes were only in the code."""
    for args in (["--help"], ["check-draft", "--help"], ["run", "--help"]):
        with pytest.raises(SystemExit) as stopped:
            main(args)
        out = capsys.readouterr().out
        assert stopped.value.code == 0 and "exit codes:" in out
        assert all(f"\n  {code}  " in out for code in range(5))


def test_fr26_the_draft_a_run_wrote_keeps_its_second_read_and_its_amber_claims_block(tmp_path, capsys):
    _, pack, _ = run(tmp_path, str(KIT_DIR))
    written = draft_file(tmp_path, as_written(pack))
    capsys.readouterr()

    code = main(["check-draft", "--run", pack.run.run_id, written])

    out = capsys.readouterr().out
    assert code == 1 and "Second read: the run's, as this is the draft it wrote" in out
    assert "Approval: blocked (3 amber)." in out  # approval mode is not in the brief; two second-read flags


def test_fr26_check_draft_compiles_the_week_from_a_folder_first(tmp_path, capsys, monkeypatch):
    _, pack, _ = run(tmp_path, str(KIT_DIR))
    written = draft_file(tmp_path, approvable(pack))
    quiet_second_read(monkeypatch)
    capsys.readouterr()

    assert main(["check-draft", str(KIT_DIR), written]) == 0
    assert "Approval: nothing blocks it." in capsys.readouterr().out


def test_fr26_a_red_sentence_blocks_approval_and_without_its_second_read_approval_stays_blocked(tmp_path, capsys):
    _, pack, _ = run(tmp_path, str(KIT_DIR))
    draft = as_written(pack)
    draft["body"][0] = {"text": "We guarantee more bookings next month.", "source_ids": ["call_999"]}
    capsys.readouterr()

    code = main(["check-draft", "--run", pack.run.run_id, draft_file(tmp_path, draft)])

    out = capsys.readouterr().out
    assert code == 1 and "Second read: did not run" in out  # the fake provider has no answer for this draft
    assert 'It cites "call_999", which is not in this week\'s documents.' in out  # FR-13
    assert "RED     body 1    FR-17" in out and "Approval: blocked (" in out


def test_fr26_a_week_that_cannot_be_compiled_is_not_checked_and_says_why(tmp_path, capsys):
    _, pack, _ = run(tmp_path, str(KIT_DIR))
    written = draft_file(tmp_path, as_written(pack))
    capsys.readouterr()

    assert main(["check-draft", str(WEEK_B), written, "--audience", "Guesthouses"]) == 3
    assert "could not be compiled" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("content", "message"),
    [("not json", "is not valid JSON"), ('["a list"]', "one JSON object"), ('{"subject": {}}', "parts of a draft")],
)
def test_fr26_a_draft_file_that_is_not_a_draft_cannot_start(tmp_path, capsys, content, message):
    path = tmp_path / "draft.json"
    path.write_text(content, encoding="utf-8")
    assert main(["check-draft", str(KIT_DIR), str(path)]) == 2
    assert message in capsys.readouterr().err


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--run", "no-such-run"], "no stored run no-such-run"),
        (["--run", "RUN", str(KIT_DIR)], "give no folder"),
        (["--run", "RUN", "--audience", "Guesthouses"], "give no folder, --audience"),
        ([], "give the folder"),
    ],
)
def test_fr26_a_stored_run_is_checked_by_its_id_alone(tmp_path, capsys, args, message):
    _, pack, _ = run(tmp_path, str(KIT_DIR))
    written = draft_file(tmp_path, as_written(pack))
    capsys.readouterr()
    assert main(["check-draft", *[pack.run.run_id if arg == "RUN" else arg for arg in args], written]) == 2
    assert message in capsys.readouterr().err


def test_fr26_a_week_whose_voice_of_customer_failed_is_not_checked(tmp_path, capsys, monkeypatch):
    _, pack, _ = run(tmp_path, str(KIT_DIR))
    written = draft_file(tmp_path, approvable(pack))  # nothing blocks it if checked
    capsys.readouterr()

    def fails(*args: object) -> None:
        raise LLMUnavailableError("The model is not available right now.")

    monkeypatch.setattr(pipeline, "voice_of_customer", fails)
    assert main(["check-draft", str(KIT_DIR), written]) == 3  # without it, competitors named in calls are unknown
    out = capsys.readouterr().out
    assert "could not be compiled" in out and "not available" in out


def test_fr26_a_draft_file_saved_with_a_byte_order_mark_is_read(tmp_path, capsys, monkeypatch):
    _, pack, _ = run(tmp_path, str(KIT_DIR))
    path = tmp_path / "draft.json"
    path.write_text(json.dumps(approvable(pack)), encoding="utf-8-sig")  # as Notepad saves it
    quiet_second_read(monkeypatch)
    assert main(["check-draft", str(KIT_DIR), str(path)]) == 0


def test_fr26_a_setting_that_cannot_be_read_stops_with_a_plain_message(monkeypatch, capsys):
    monkeypatch.setenv("ATTEMPT_TIMEOUT_S", "soon")
    assert main(["run", str(KIT_DIR)]) == 2
    assert "a setting in the environment or the .env file is not valid" in capsys.readouterr().err


@pytest.mark.parametrize("blocked", ["file", "database"])
def test_fr34_a_state_that_cannot_be_written_stops_with_a_plain_message(tmp_path, monkeypatch, capsys, blocked):
    if blocked == "file":  # the data folder's place is taken by a file
        (tmp_path / "taken").write_text("", encoding="utf-8")
        monkeypatch.setenv("DATA_DIR", str(tmp_path / "taken" / "data"))
    else:  # the state file's place is taken by a folder: SQLite cannot open it
        (tmp_path / "data" / "marketing_os.sqlite3").mkdir(parents=True)
    assert main(["run", str(KIT_DIR), "--out", str(tmp_path / "out")]) == 4
    assert "could not be read or written" in capsys.readouterr().err
