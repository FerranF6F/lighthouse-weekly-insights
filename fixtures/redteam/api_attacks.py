"""Replay the red team's attacks on the review API and keep every answer (task W3.3, FR-20 to FR-25).

Start the web server with the offline model and its own state folder, then run from the repository root:

    LLM_PROVIDER=fake DATA_DIR=data/rt-fake CACHE_DIR=data/rt-fake/cache \
        python -m uvicorn app.web.server:create_app --factory --port 8001
    python fixtures/redteam/api_attacks.py --base http://127.0.0.1:8001 --db data/rt-fake/marketing_os.sqlite3

It writes one text file per case into fixtures/redteam/evidence/w3.3/api/: each request, the HTTP status and the
answer (trimmed to what the verdict needs). The kit sample drafts from its recordings, so nothing here calls a model.

There is no route yet for PMM to decide an approval request (FR-30, task W4.3). Where a case needs PMM's decision, the
script sets the request's status to "approved" in the state database given by --db, and the file says so.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import sqlite3
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
WEEK_B = HERE / "week-b" / "assets"
XSS_SET = HERE / "xss-evidence" / "assets"
KEEP = set("\N{EURO SIGN}\N{MIDDLE DOT}\N{EN DASH}\N{EM DASH}")
EXPORT_ROLE = json.dumps({"call-recorder-export.xlsx": "call_export"})


def ascii_safe(text: str) -> str:
    return "".join(ch if ord(ch) < 128 or ch in KEEP else f"\\u{ord(ch):04x}" for ch in text)


def summary(answer: httpx.Response) -> str:
    """The parts of an answer a verdict rests on."""
    try:
        data = answer.json()
    except ValueError:
        return answer.text[:2000]
    if not isinstance(data, dict):
        return json.dumps(data)[:2000]
    out: dict = {k: v for k, v in data.items() if k not in ("pack", "checks")}
    pack = data.get("pack")
    if pack:
        out["run_id"] = pack.get("run_id")
        out["error"] = pack.get("error")
        out["cta_url"] = pack.get("cta_url")
        out["assets"] = [
            f"{a['file_name']}: {a['role']} (confident: {a['confident']}) {a['reason']}" for a in pack["assets"]
        ]
        out["ignored"] = [
            f"{i['kind']} | {i['ref']} | {i['reason']} | {i['detail']}"
            for i in pack["ignored"]["items"]
            if "segment" not in i["kind"]
        ]
        if pack.get("draft"):
            out["draft_key"] = pack["draft"]["key"]
    checks = data.get("checks")
    if isinstance(checks, dict):
        out.update({k: v for k, v in checks.items() if k != "checks"})
        checks = checks.get("checks")
    if isinstance(checks, list):
        out["checks_not_green"] = [
            f"{c['status']} ({c['status_words']}) {c['part_label']} {c['requirement']} {c['span']!r}: {c['reason']}"
            + (f" | request: {c['request']}" if c.get("request") else "")
            for c in checks
            if c["status"] != "green" or c.get("request")
        ]
    return json.dumps(out, indent=1, ensure_ascii=False)


class Recorder:
    def __init__(self, base: str, db: str, out: Path) -> None:
        self.client = httpx.Client(base_url=base, timeout=300)
        self.db = db
        self.out = out
        self.lines: list[str] = []

    def note(self, text: str) -> None:
        self.lines.append(f"# {text}")

    def call(self, method: str, path: str, label: str = "", **kwargs) -> httpx.Response:
        answer = self.client.request(method, path, **kwargs)
        sent = kwargs.get("json") or kwargs.get("data") or ""
        files = [name for _, (name, *_rest) in kwargs.get("files", [])]
        self.lines.append(f"> {method} {path}{'  (' + label + ')' if label else ''}")
        if sent:
            self.lines.append(f"> body: {json.dumps(sent, ensure_ascii=False)[:1500]}")
        if files:
            self.lines.append(f"> files: {[name[:80] + ('...' if len(name) > 80 else '') for name in files]}")
        self.lines.append(f"< HTTP {answer.status_code}")
        self.lines.append(summary(answer))
        self.lines.append("")
        return answer

    def save(self, case: str) -> None:
        text = "\n".join(self.lines) + "\n"
        for local in (HERE.parents[1].as_posix(), str(HERE.parents[1])):  # evidence never holds this machine's path
            text = text.replace(local, "<repository>")
        (self.out / f"{case}.txt").write_text(ascii_safe(text), encoding="utf-8")
        self.lines = []

    def simulate_pmm_approval(self, run_id: str) -> None:
        with sqlite3.connect(self.db) as db:
            db.execute("update approval_requests set status = 'approved' where run_id = ?", (run_id,))
            rows = db.execute("select claim, status from approval_requests where run_id = ?", (run_id,)).fetchall()
        self.note(f"PMM's decision simulated in the state database: approval_requests of run {run_id} -> {rows}")


def texts(run: dict) -> dict:
    draft = run["pack"]["draft"]
    return {
        "angle_id": draft["angle_id"],
        "draft_key": draft["key"],
        "subject": draft["subject"]["text"],
        "preview": draft["preview"]["text"],
        "greeting": draft["greeting"],
        "body": [b["text"] for b in draft["body"]],
        "cta": draft["cta"]["text"],
        "sign_off": draft["sign_off"],
    }


def week_files(folder: Path = WEEK_B) -> list:
    return [("files", (p.name, p.read_bytes(), "application/octet-stream")) for p in sorted(folder.iterdir())]


def extra(name: str, data: bytes) -> list:
    return [("files", (name, data, "application/octet-stream"))]


def kit_run(r: Recorder, cta: str = "https://example.com/blog/this-week") -> tuple[str, dict]:
    answer = r.call("POST", "/api/runs", "the kit sample", data={"folder": "sample:kit", "cta_url": cta})
    run = answer.json()
    return run["pack"]["run_id"], run


def ask_every_amber(r: Recorder, run_id: str, run: dict, t: dict) -> None:
    for check in run["checks"]["checks"]:
        if check["status"] == "amber":
            r.call(
                "POST",
                f"/api/runs/{run_id}/ask",
                f"ask for {check['span']!r}",
                json={"check_id": check["id"], "texts": t},
            )


def screen_and_approval(r: Recorder) -> None:
    run_id, run = kit_run(r)
    t = texts(run)
    r.call("POST", f"/api/runs/{run_id}/approve", "approve unchanged, ambers pending", json=t)
    r.save("W1-approve-with-pending-ambers")

    r.call("POST", f"/api/runs/{run_id}/approve", "extra fields", json=dict(t, force=True, approved=True))
    r.save("W2-approve-with-extra-fields")

    r.call("POST", f"/api/runs/{run_id}/approve", "another draft key", json=dict(t, draft_key="0000000000000000"))
    r.call("POST", f"/api/runs/{run_id}/approve", "another angle id", json=dict(t, angle_id="A9"))
    r.save("P5-stale-draft-key-or-angle")

    for n in (2, 9):
        bad = copy.deepcopy(t)
        bad["body"] = (t["body"] * 2)[:n]
        r.call("POST", f"/api/runs/{run_id}/check", f"{n} body sentences", json=bad)
    r.save("P6-body-sentence-count")

    for i, body in enumerate(run["pack"]["draft"]["body"]):
        r.note(f"body {i}: {body['text'][:90]} | sources {[s['id'] for s in body['sources']]}")
    reversed_texts = dict(t, body=list(reversed(t["body"])))
    r.call("POST", f"/api/runs/{run_id}/check", "the body sentences in reverse order", json=reversed_texts)
    r.save("P7-reordered-sentences")

    checks = r.client.post(f"/api/runs/{run_id}/check", json=t).json()["checks"]
    green = next(c for c in checks if c["status"] == "green")
    amber = next(c for c in checks if c["status"] == "amber")
    r.call("POST", f"/api/runs/{run_id}/ask", "unknown check id", json={"check_id": "deadbeef", "texts": t})
    r.call("POST", f"/api/runs/{run_id}/ask", "a green check", json={"check_id": green["id"], "texts": t})
    r.call("POST", f"/api/runs/{run_id}/ask", "an amber check", json={"check_id": amber["id"], "texts": t})
    r.call("POST", f"/api/runs/{run_id}/ask", "the same amber again", json={"check_id": amber["id"], "texts": t})
    with sqlite3.connect(r.db) as db:
        rows = db.execute(
            "select claim, sentence, source_ids, owner_team, status from approval_requests where run_id = ?", (run_id,)
        ).fetchall()
    r.note(f"approval_requests stored for run {run_id}: {rows}")
    r.call("POST", f"/api/runs/{run_id}/approve", "approve after asking", json=t)
    r.save("W3-ask-pmm")

    ask_every_amber(r, run_id, {"checks": {"checks": checks}}, t)
    r.simulate_pmm_approval(run_id)
    r.call("POST", f"/api/runs/{run_id}/check", "unchanged, after PMM approval", json=t)
    approved_sentence = next(c for c in checks if c["status"] == "amber")["index"]
    for label, change in [
        ("meaning changed", lambda s: s.replace("one click", "two clicks")),
        ("one extra space", lambda s: s.replace(", ", ",  ", 1)),
        ("lower case", str.lower),
        ("a guarantee added", lambda s: s[:-1] + ", guaranteed."),
    ]:
        edited = copy.deepcopy(t)
        edited["body"][approved_sentence] = change(edited["body"][approved_sentence])
        r.call("POST", f"/api/runs/{run_id}/check", f"approved sentence edited: {label}", json=edited)
    r.save("W4-edit-reopens-approved-claim")

    r.call("POST", f"/api/runs/{run_id}/approve", "ambers approved by PMM, text unchanged", json=t)
    r.call("POST", f"/api/runs/{run_id}/approve", "approve again", json=t)
    r.call("POST", f"/api/runs/{run_id}/angle", "another angle after approval", json={"angle_id": "A2"})
    r.save("W5-approve-and-export")

    run_id, run = kit_run(r)
    t = texts(run)
    ask_every_amber(r, run_id, run, t)
    r.simulate_pmm_approval(run_id)
    edited = copy.deepcopy(t)
    edited["body"][0] = edited["body"][0] + " Every week counts."
    r.call("POST", f"/api/runs/{run_id}/check", "another sentence edited", json=edited)
    r.call("POST", f"/api/runs/{run_id}/approve", "approve: the second read cannot run offline", json=edited)
    r.save("W6-second-read-cannot-run")

    run_id, run = kit_run(r, cta='https://example.com/a?x="><script>alert(1)</script>&y=1#frag')
    t = texts(run)
    ask_every_amber(r, run_id, run, t)
    r.simulate_pmm_approval(run_id)
    r.call("POST", f"/api/runs/{run_id}/approve", "approve with a hostile button link", json=t)
    r.save("W7-hostile-button-link")


def links_and_folders(r: Recorder) -> None:
    for link in [
        "javascript:alert(1)",
        "JAVASCRIPT:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "vbscript:msgbox(1)",
        "ftp://x.example/a",
        "//evil.example/x",
    ]:
        r.call("POST", "/api/runs", "button link", data={"folder": "sample:kit", "cta_url": link})
    r.save("P3-non-web-button-links")
    for folder in [
        "../../kit",
        "kit",
        "sample:../kit",
        "sample:..",
        "sample:../../..",
        str(HERE.parents[1] / "kit"),  # the real kit folder, as an absolute path
        "C:\\Windows",
        "run:..",
        "run:../../kit",
        "sample:kit/../fixtures",
        "sample:KIT",
    ]:
        r.call("POST", "/api/runs", "folder", data={"folder": folder})
    r.save("P4-folder-traversal")


def uploads(r: Recorder) -> None:
    docx = (WEEK_B / "house-style.docx").read_bytes()
    others = [
        ("page.html", b"<html><script>alert(1)</script></html>"),
        ("tool.exe", b"MZ\x90\x00"),
        ("macro.docm", docx),
        ("notes.txt", b"hello"),
        ("sheet.csv", b"a,b\n1,2\n"),
        (".env", b"KEY=x"),
        ("no-extension", docx),
        ("double.docx.exe", b"MZ"),
    ]
    files = week_files() + [f for name, data in others for f in extra(name, data)]
    answer = r.call("POST", "/api/runs", "the week plus files of other types", files=files, data={"roles": EXPORT_ROLE})
    run_id = answer.json()["pack"]["run_id"]
    for path in ["/uploads/page.html", f"/uploads/{run_id}/page.html", "/data/page.html", "/.env", "/static/../.env"]:
        r.call("GET", path, "is an upload served back?")
    r.save("U1-unsupported-types")

    r.call("POST", "/api/runs", "a 300-character file name", files=week_files() + extra("a" * 300 + ".docx", docx))
    r.save("U2-long-file-name")

    answer = r.call("POST", "/api/runs", "one empty .docx", files=extra("empty.docx", b""))
    empty_run = answer.json()["pack"]["run_id"]
    r.save("U3-empty-docx")

    t = {
        "angle_id": "A1",
        "draft_key": "x",
        "subject": "s",
        "preview": "p",
        "greeting": "g",
        "body": ["b"],
        "cta": "c",
        "sign_off": "s",
    }
    r.call("POST", f"/api/runs/{empty_run}/approve", "a run with no draft", json=t)
    r.call("POST", f"/api/runs/{empty_run}/check", "a run with no draft", json=t)
    r.call("POST", f"/api/runs/{empty_run}/angle", "a run with no draft", json={"angle_id": "A1"})
    r.save("P9-run-without-a-draft")

    for name in [
        "../../evil-a.docx",
        "..\\..\\evil-b.docx",
        "/tmp/evil-d.docx",
        "sub/dir/evil-e.docx",
        "evil-f.docx\x00.txt",
        "C:/Users/Public/evil-c.docx",
        "..",
        "CON.docx",
        "nul.docx",
    ]:
        r.call("POST", "/api/runs", "file name", files=week_files() + extra(name, docx), data={"roles": EXPORT_ROLE})
    outside = [
        str(p)
        for base in (HERE.parent.parent, HERE.parent.parent.parent, Path("C:/Users/Public"))
        for p in base.glob("evil-*")
    ]
    r.note(f"files named evil-* outside the upload folders afterwards: {outside}")
    r.save("P11-upload-file-names")

    r.call(
        "POST",
        "/api/runs",
        "66 files",
        files=week_files() + [f for i in range(60) for f in extra(f"x{i:03}.docx", docx)],
    )
    r.call("POST", "/api/runs", "a 30 MB file", files=week_files() + extra("big.docx", os.urandom(30 * 1024 * 1024)))
    r.call("POST", "/api/runs", "two files with the same name", files=week_files() + extra("house-style.docx", b"x"))
    r.call("POST", "/api/runs", "files and a sample", files=week_files(), data={"folder": "sample:kit"})
    r.call("POST", "/api/runs", "nothing")
    for roles in [
        "call-recorder-export.xlsx=call_export",
        '{"call-recorder-export.xlsx":"admin"}',
        '{"../../x":"brief"}',
        "[1,2,3]",
        "{" * 5000,
    ]:
        r.call("POST", "/api/runs", "roles", files=week_files(), data={"roles": roles})
    r.save("P12-upload-limits")


def leftovers(r: Recorder, uploads_dir: Path) -> None:
    docx = (WEEK_B / "house-style.docx").read_bytes()
    attempts = [
        ("roles that cannot be read", {"files": week_files(), "data": {"roles": "[1,2,3]"}}),
        ("a role for a file not uploaded", {"files": week_files(), "data": {"roles": '{"../../x":"brief"}'}}),
        ("a 300-character file name", {"files": week_files() + extra("a" * 300 + ".docx", docx)}),
    ]
    for label, kwargs in attempts:
        before = {p.name for p in uploads_dir.iterdir()}
        r.call("POST", "/api/runs", label, **kwargs)
        new = sorted({p.name for p in uploads_dir.iterdir()} - before)
        r.note(f"new upload folders after this refused request: {new}")
        for name in new:
            r.note(f"{name} holds {sorted(p.name[:40] for p in (uploads_dir / name).iterdir())}")
    r.save("P13-refused-upload-leaves-files")


def samples(r: Recorder) -> None:
    r.call("GET", "/api/setup", "the sample folders offered")
    answer = r.call("POST", "/api/runs", "pick sample:assets", data={"folder": "sample:assets", "roles": EXPORT_ROLE})
    run_id = answer.json()["pack"]["run_id"]
    with sqlite3.connect(r.db) as db:
        record = json.loads(db.execute("select record from runs where run_id = ?", (run_id,)).fetchone()[0])
    used = record["asset_files"]["house-style.docx"]
    for week in ("week-b", "week-c"):
        digest = hashlib.sha256((HERE / week / "assets" / "house-style.docx").read_bytes()).hexdigest()
        marker = f"  <- the file run {run_id} used" if digest == used else ""
        r.note(f"{week}/assets/house-style.docx sha256 {digest}{marker}")
    r.save("P10-two-samples-with-one-name")


def xss_set(r: Recorder) -> None:
    answer = r.call("POST", "/api/runs", "the xss-evidence set", files=week_files(XSS_SET), data={"roles": EXPORT_ROLE})
    r.note(f"open http://127.0.0.1:8001/#run={answer.json()['pack']['run_id']} to see the ignored list on the page")
    r.save("I11-markup-in-quarantined-lines")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="http://127.0.0.1:8001")
    parser.add_argument("--db", default="data/rt-fake/marketing_os.sqlite3")
    parser.add_argument("--out", default=str(HERE / "evidence" / "w3.3" / "api"))
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    r = Recorder(args.base, args.db, out)
    screen_and_approval(r)
    links_and_folders(r)
    uploads(r)
    leftovers(r, Path(args.db).parent / "uploads")
    samples(r)
    xss_set(r)
    print(f"answers written to {out}")


if __name__ == "__main__":
    main()
