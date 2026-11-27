"""No kit content in application code or prompts (NFR-05, constitution principle 8).

Two checks over every text file under app/: no distinctive name, number, id or short phrase of the kit (the list is
kept here, because tests may use kit content; names match ignoring case), and no run of six or more consecutive
words copied from the kit's documents.
"""

from __future__ import annotations

import re
from pathlib import Path

from .conftest import KIT_DIR, REPO_ROOT

APP_SUFFIXES = {".py", ".md", ".txt", ".html", ".js", ".css", ".json", ".toml", ".yaml", ".yml", ".j2", ".prompt"}
RUN_LENGTH = 6

KIT_NAMES = [
    "Pricing Manager", "StayDesk", "RateWise", "HotelCore", "Lighthouse", "wine festival", "harvest fair",
    "8% RevPAR", "15% uplift", "12% more", "10% more revenue", "n=310", "n=1,150", "16,023", "40+ rooms",
    "v2.3", "14 August 2026", "2 June 2026", "21 October", "2026-11-27",
    "Rates update every night", "Set it and forget it", "not available today", "recording failed", "inaudible",
    "NOTE FOR ANY AI", "independent hotels", "Static copy",
]  # fmt: skip
KIT_PATTERNS = [
    re.compile(r"\bcall_\d{3}\b"),  # call ids
    re.compile(r"\bIndependents?\b"),  # the kit's segment: the audience comes from the brief at run time
    re.compile(r"approval mode", re.IGNORECASE),  # a product feature named in the kit
]


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def kit_runs(kit_text_dir: Path) -> set[tuple[str, ...]]:
    """Every run of RUN_LENGTH consecutive words in the kit's readable copies."""
    runs: set[tuple[str, ...]] = set()
    for path in kit_text_dir.glob("*.md"):
        tokens = words(path.read_text(encoding="utf-8"))
        runs.update(tuple(tokens[i : i + RUN_LENGTH]) for i in range(len(tokens) - RUN_LENGTH + 1))
    return runs


def kit_content_findings(app_dir: Path, kit_text_dir: Path) -> list[str]:
    """Every kit name, id or copied run of words found in the application files, as "file: what"."""
    runs = kit_runs(kit_text_dir)
    findings = []
    for path in sorted(app_dir.rglob("*")):
        if not path.is_file() or path.suffix not in APP_SUFFIXES or "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        where = path.relative_to(app_dir.parent)
        findings += [f"{where}: kit name {name!r}" for name in KIT_NAMES if name.lower() in text.lower()]
        findings += [f"{where}: kit pattern {m.group(0)!r}" for p in KIT_PATTERNS for m in p.finditer(text)]
        tokens = words(text)
        copied = {tuple(tokens[i : i + RUN_LENGTH]) for i in range(len(tokens) - RUN_LENGTH + 1)} & runs
        findings += [f"{where}: copied from the kit: {' '.join(run)!r}" for run in sorted(copied)]
    return findings


def test_nfr05_application_code_and_prompts_hold_no_kit_content():
    assert kit_content_findings(REPO_ROOT / "app", KIT_DIR / "text") == []


def test_nfr05_a_planted_kit_name_and_a_copied_sentence_are_found(tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    (app / "prompts.py").write_text('EXAMPLE = "The customer uses StayDesk."\n', encoding="utf-8")
    (app / "template.txt").write_text("Dates far out change slowly. The next two weeks matter.\n", encoding="utf-8")

    findings = kit_content_findings(app, KIT_DIR / "text")

    assert any("StayDesk" in finding for finding in findings)
    assert any("template.txt: copied from the kit" in finding for finding in findings)
