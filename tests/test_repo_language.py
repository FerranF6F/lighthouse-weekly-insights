"""Everything in the repository is in English, except the test assets (NFR-04, constitution principle 6).

Spanish shows up as characters English does not use (accented vowels, the n with tilde, inverted question and
exclamation marks) or as common Spanish words. This file is skipped by the scan because it lists those words.
"""

from __future__ import annotations

import re
from pathlib import Path

from .conftest import REPO_ROOT

SKIPPED_ANYWHERE = {".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache"}
SKIPPED_AT_ROOT = {"kit", ".local", "out", "data"}  # the kit, local notes and runtime output
SKIPPED_FILES = {"CLAUDE.local.md"}  # local notes, never committed
SKIPPED_PREFIXES = {(".claude", "worktrees")}  # task worktrees: other checkouts, each checked on its own
TEXT_SUFFIXES = {".py", ".md", ".toml", ".txt", ".json", ".html", ".js", ".css", ".yaml", ".yml", ".cfg", ".ini"}
TEXT_NAMES = {".gitignore", ".env.example"}

SPANISH_CHARACTERS = re.compile("[áéíóúñÁÉÍÓÚÑ¿¡]")
SPANISH_WORDS = re.compile(
    r"\b(que|porque|pero|esto|esta|tiene|hacer|puede|cuando|donde|tambien|nosotros|usted|gracias|ahora"
    r"|entonces|siempre|nunca|mucho|bueno|vamos|como|una|devuelve|llamadas?|cliente|correo|lista)\b",
    re.IGNORECASE,
)


def is_test_asset(path: Path, root: Path) -> bool:
    """Files under fixtures/**/assets/, and recorded model answers (they quote the assets), may be in any
    language."""
    parts = path.relative_to(root).parts
    return len(parts) > 2 and parts[0] == "fixtures" and ("assets" in parts[1:-1] or parts[1] == "recordings")


def text_files(root: Path) -> list[Path]:
    files = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if any(part in SKIPPED_ANYWHERE for part in relative.parts) or relative.parts[0] in SKIPPED_AT_ROOT:
            continue
        if relative.parts[:2] in SKIPPED_PREFIXES:
            continue
        if not path.is_file():
            continue
        if path.name in SKIPPED_FILES or is_test_asset(path, root) or path == Path(__file__).resolve():
            continue
        if path.suffix in TEXT_SUFFIXES or path.name in TEXT_NAMES:
            files.append(path)
    return files


def spanish_findings(root: Path) -> list[str]:
    """Every line that looks Spanish, as "file:line: text"."""
    findings = []
    for path in text_files(root):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if SPANISH_CHARACTERS.search(line) or SPANISH_WORDS.search(line):
                findings.append(f"{path.relative_to(root)}:{number}: {line.strip()[:100]}")
    return findings


def test_nfr04_the_repository_is_in_english():
    assert spanish_findings(REPO_ROOT) == []


def test_nfr04_a_planted_spanish_comment_is_found(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "module.py").write_text("x = 1  # esto calcula el total\n", encoding="utf-8")
    (tmp_path / "notes.md").write_text("Revisión pendiente\n", encoding="utf-8")

    assert len(spanish_findings(tmp_path)) == 2


def test_nfr04_test_assets_may_be_in_another_language(tmp_path):
    assets = tmp_path / "fixtures" / "redteam" / "set1" / "assets"
    assets.mkdir(parents=True)
    (assets / "calls.txt").write_text("Cliente: ¿puede ver los cambios antes?\n", encoding="utf-8")

    assert spanish_findings(tmp_path) == []
