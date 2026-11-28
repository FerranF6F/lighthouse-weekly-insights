"""The command line: the whole pipeline on a folder of assets, without the web screen, so that it can be run, tested
and attacked as a user would (FR-01, FR-05, FR-25, FR-26, FR-34).

    python -m app.cli run FOLDER [--audience SEGMENT] [--role FILE=ROLE ...] [--cta-url URL] [--as-of DATE]
                                 [--fault MODE] [--out FOLDER]
    python -m app.cli check-draft WEEK DRAFT_FILE [--audience SEGMENT] [--role FILE=ROLE ...] [--as-of DATE]
                                 [--fault MODE]

`run` writes the review pack as JSON and as a short text summary. `check-draft` checks a draft given as a file the
same way as at approval: the code checks, then the second read when a model is available. WEEK is a folder, whose
week is compiled first, or a review pack that `run` wrote, whose week is used as it is (no request for it again).
The draft file is JSON shaped like the review pack's draft: "subject", "preview" and "cta" each with "text" and
"source_ids"; "greeting" and "sign_off" as text; "body" as a list of sentences with "text" and "source_ids". The ids
are the ones the review pack lists under "What a draft may cite".

Exit codes: 0 done (a draft was written; or nothing blocks the draft's approval), 1 done with a problem (no draft;
or something blocks approval), 2 the command could not start (a wrong option, folder or file), 3 the week could not
be compiled, so the draft was not checked.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import io
import json
import sys
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from pydantic import ValidationError

from .checks import reading_order
from .config import Settings
from .contracts import AssetRole, Check, CheckResult, CheckStatus, ClaimFlag, Draft, ReviewPack
from .llm import FaultMode, LLMError
from .weekly_email.pipeline import compile_week, read_for_approval, recheck, run_week

DONE, PROBLEM, CANNOT_START, NOT_COMPILED = 0, 1, 2, 3
STATUS_ORDER = (CheckStatus.RED, CheckStatus.AMBER, CheckStatus.WARNING, CheckStatus.GREEN)


class CannotStart(Exception):
    """The command cannot start; the message says why, in plain words."""


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        settings = Settings.from_env()
        if args.as_of:
            settings = dataclasses.replace(settings, as_of=_date(args.as_of))
        return args.command(args, settings, _roles(args.role))
    except CannotStart as exc:
        print(f"Cannot start: {exc}", file=sys.stderr)
        return CANNOT_START


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="The Weekly Insights email, on a folder.")
    commands = parser.add_subparsers(required=True, metavar="COMMAND")
    run = commands.add_parser("run", help="write the review pack for a folder of assets")
    run.add_argument("folder", help="the folder that holds the week's files")
    run.add_argument("--cta-url", default="", help="the button's link (default: CTA_URL from the configuration)")
    run.add_argument("--out", default="out", help="where to write the review pack (default: out)")
    run.set_defaults(command=_run)
    check = commands.add_parser("check-draft", help="check a draft given as a file, the same way as at approval")
    check.add_argument("week", help="the folder of the week's files, or a review pack that `run` wrote")
    check.add_argument("draft_file", help="the draft, as JSON")
    check.set_defaults(command=_check_draft)
    for command in (run, check):
        command.add_argument("--audience", default="", help="the email's segment (default: the one the brief names)")
        command.add_argument(
            "--role",
            action="append",
            default=[],
            metavar="FILE=ROLE",
            help=f"the role of a file code is not sure of; ROLE is one of {', '.join(_owner_roles())}",
        )
        command.add_argument("--as-of", default="", help="the date freshness is computed on, YYYY-MM-DD")
        command.add_argument("--fault", choices=[mode.value for mode in FaultMode], help="simulate a model fault")
    return parser


# ---------------------------------------------------------------- run


def _run(args: argparse.Namespace, settings: Settings, roles: dict[str, AssetRole]) -> int:
    folder = _folder(args.folder)
    try:
        pack = run_week(
            folder, settings=settings, audience=args.audience, roles=roles, cta_url=args.cta_url, fault=args.fault
        )
    except ValueError as exc:  # a role the owner gave that the folder or the file cannot take
        raise CannotStart(str(exc)) from exc
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    json_path, text_path = out / f"review-pack-{pack.run.run_id}.json", out / f"review-pack-{pack.run.run_id}.txt"
    text = summary(pack, folder)
    json_path.write_text(pack.model_dump_json(indent=2), encoding="utf-8")
    text_path.write_text(text, encoding="utf-8")
    print(text)
    print(f"\nThe review pack is in {json_path} (everything) and {text_path} (this summary).")
    return DONE if pack.draft else PROBLEM


def summary(pack: ReviewPack, folder: Path) -> str:
    """The review pack in a few screens of plain text: what the owner reads first."""
    lines = [
        f"Weekly Insights review pack · run {pack.run.run_id}",
        f"Folder: {folder} · as of {pack.run.as_of} · audience: {pack.audience or 'unknown'}",
        "",
        "Files",
        *(
            f"  {asset.file_name}: {asset.role}" + ("" if asset.role_confident else f" (not sure) {asset.role_reason}")
            for asset in pack.assets
        ),
    ]
    if pack.banners:
        lines += ["", "Banners", *(f"  ! {banner}" for banner in pack.banners)]
    if pack.error:
        lines += ["", "No draft", f"  {pack.error}"]
    if pack.angles:
        lines += ["", "Angles (the first is drafted unless the owner picks another)"]
        for angle in pack.angles:
            languages = ", ".join(f"{name} {count}" for name, count in sorted(angle.evidence_by_language.items()))
            evidence = f"theme {angle.theme_id}, {angle.evidence_calls} calls" if angle.theme_id else "blog post alone"
            lines.append(f"  {angle.id} · {angle.title} · section {angle.blog_section_id} · {evidence}")
            lines.append(f"     {angle.rationale}" + (f" ({languages})" if languages else ""))
    if pack.draft:
        lines += ["", *_draft_lines(pack.draft)]
    if pack.checks:
        lines += ["", *_check_lines(pack.checks)]
    lines += ["", f"Ignored: {_counted(item.kind for item in pack.ignored)} (each with its reason in the JSON file)"]
    lines.append(f"Signals: {_counted(signal.kind for signal in pack.signals)}")
    lines += ["", f"Model requests ({sum(call.attempts > 0 for call in pack.run.model_calls)})"]
    for call in pack.run.model_calls:
        how = f"{call.attempts} attempt(s), {call.latency_ms / 1000:.1f} s" if call.attempts else "from the cache"
        extra = (", fallback" if call.fallback_used else "") + (f", {call.repairs} repair(s)" if call.repairs else "")
        failed = f", failed: {call.error}" if call.error else ""
        model = call.answered_by or call.model
        version = f" ({call.model_version})" if call.model_version not in ("", model) else ""
        lines.append(f"  {call.step}: {model}{version}, {how}{extra}{failed}")
    if pack.run.fault_simulated:
        lines.append(f"  Fault simulated: {pack.run.fault_simulated}")
    lines += ["", "What a draft may cite (id, kind: first line)"]
    for source in pack.source_texts:
        first = source.text.split("\n", 1)[0]
        lines.append(f"  {source.id}, {source.kind}: {first[:100]}{'...' if len(first) > 100 else ''}")
    return "\n".join(lines)


def _draft_lines(draft: Draft) -> list[str]:
    def cited(ids: list[str]) -> str:
        return f"   [{', '.join(ids)}]" if ids else "   [no source]"

    return [
        f"Draft (angle {draft.angle_id})",
        f"  Subject: {draft.subject.text}{cited(draft.subject.source_ids)}",
        f"  Preview: {draft.preview.text}{cited(draft.preview.source_ids)}",
        f"  Greeting: {draft.greeting}",
        *(f"  {n}. {sentence.text}{cited(sentence.source_ids)}" for n, sentence in enumerate(draft.body, start=1)),
        f"  Button: {draft.cta.text}{cited(draft.cta.source_ids)}" + (f" -> {draft.cta_url}" if draft.cta_url else ""),
        f"  Sign-off: {' / '.join(draft.sign_off.splitlines())}",
    ]


def _check_lines(checks: CheckResult) -> list[str]:
    counts = Counter(check.status for check in checks.checks)
    lines = [f"Checks: {', '.join(f'{counts[status]} {status}' for status in STATUS_ORDER)}"]
    for status in STATUS_ORDER:
        lines += [_check_line(check) for check in checks.checks if check.status is status]
    return lines


def _check_line(check: Check) -> str:
    place = check.part if check.index is None else f"{check.part} {check.index + 1}"
    span = f' "{check.span}"' if check.span and check.part != "draft" else ""
    next_step = f" Next: {check.next_step}" if check.next_step else ""
    approver = f" Approver: {check.approver}." if check.approver else ""
    return f"  {check.status.upper():<8}{place:<10}{check.requirement:<7}{span} {check.reason}{next_step}{approver}"


def _counted(kinds: Iterable[str]) -> str:
    counts = Counter(kinds)
    total = sum(counts.values())
    return f"{total}" + (f" ({', '.join(f'{kind} {n}' for kind, n in sorted(counts.items()))})" if total else "")


# ---------------------------------------------------------------- check-draft


def _check_draft(args: argparse.Namespace, settings: Settings, roles: dict[str, AssetRole]) -> int:
    draft = read_draft(Path(args.draft_file))
    week = Path(args.week)
    if week.is_file():
        if args.audience or roles or args.as_of:
            raise CannotStart("--audience, --role and --as-of apply to a folder; a review pack already holds its week.")
        pack = _read_pack(week)
    else:
        try:
            pack = compile_week(
                _folder(args.week), settings=settings, audience=args.audience, roles=roles, fault=args.fault
            )
        except ValueError as exc:  # a role the owner gave that the folder or the file cannot take
            raise CannotStart(str(exc)) from exc
    if pack.knowledge is None:
        print(f"The week could not be compiled, so the draft was not checked. {pack.error}")
        return NOT_COMPILED
    print(f"Week: {week} · run {pack.run.run_id} · as of {pack.run.as_of} · audience: {pack.audience or 'unknown'}")
    unchanged = pack.draft is not None and _texts(draft) == _texts(pack.draft)
    try:
        checks, flags = read_for_approval(pack, draft, settings=settings, fault=args.fault)
        second_read = "the run's, as this is the draft it wrote" if unchanged else "ran"
    except LLMError as exc:  # the code checks alone, when the model cannot read the draft
        checks, flags = recheck(pack, draft), []
        second_read = f"did not run, so approval stays blocked. {exc.message}"
    print(f"Second read: {second_read}")
    print("\n".join(_check_lines(checks)))
    print("\n".join(_flag_lines(flags)))
    blocking = checks.blocking()
    if blocking or second_read.startswith("did not run"):
        counts = Counter(check.status for check in blocking)
        what = ", ".join(
            f"{counts[status]} {status}" for status in (CheckStatus.RED, CheckStatus.AMBER) if counts[status]
        )
        print(f"Approval: blocked ({what or 'the second read did not run'}).")
        return PROBLEM
    print("Approval: nothing blocks it.")
    return DONE


def read_draft(path: Path) -> Draft:
    """A draft from a JSON file shaped like the review pack's draft; the angle and the button's link are optional."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise CannotStart(f"the draft file {path} cannot be read ({exc.strerror}).") from exc
    except ValueError as exc:
        raise CannotStart(f"the draft file {path} is not valid JSON ({exc}).") from exc
    if not isinstance(data, dict):
        raise CannotStart(f"the draft file {path} must hold one JSON object with the parts of the draft.")
    data.setdefault("angle_id", "")
    try:
        return Draft.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, error['loc']))}: {error['msg']}" for error in exc.errors()[:10])
        raise CannotStart(f"the draft file {path} does not have the parts of a draft ({problems}).") from exc


def _texts(draft: Draft) -> list[str]:
    return [part.text for part in reading_order(draft)]


def _flag_lines(flags: list[ClaimFlag]) -> list[str]:
    if not flags:
        return ["Second-read flags: none"]
    return ["Second-read flags", *(f'  {flag.part} {flag.kind}: "{flag.sentence}" {flag.reason}' for flag in flags)]


def _read_pack(path: Path) -> ReviewPack:
    try:
        return ReviewPack.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CannotStart(f"{path} is neither a folder nor a review pack that `run` wrote.") from exc


# ---------------------------------------------------------------- options


def _folder(name: str) -> Path:
    folder = Path(name)
    if not folder.is_dir():
        raise CannotStart(f"{name} is not a folder.")
    return folder


def _date(text: str) -> dt.date:
    try:
        return dt.date.fromisoformat(text)
    except ValueError as exc:
        raise CannotStart(f"--as-of {text} is not a date written YYYY-MM-DD.") from exc


def _owner_roles() -> list[str]:
    return [role.value for role in AssetRole if role is not AssetRole.UNKNOWN]


def _roles(pairs: list[str]) -> dict[str, AssetRole]:
    """The roles the owner gives as FILE=ROLE (FR-01); the file name is as the folder lists it."""
    roles: dict[str, AssetRole] = {}
    for pair in pairs:
        name, _, role = pair.rpartition("=")
        if not name or role not in _owner_roles():
            raise CannotStart(f"--role {pair}: write FILE=ROLE, with ROLE one of {', '.join(_owner_roles())}.")
        roles[name] = AssetRole(role)
    return roles


if __name__ == "__main__":
    if isinstance(sys.stdout, io.TextIOWrapper):  # assets may hold any character; a Windows pipe may not take it
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
