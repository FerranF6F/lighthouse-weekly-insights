"""The code keeps the structure of docs/design.md, "Code structure" (NFR-06, constitution principle 10).

Dependencies point one way: web and cli -> weekly_email -> shared services -> contracts, text, llm and config. A
shared service never imports another shared service, and nothing imports web or cli. Reading, cleaning the calls and
checking the draft work without the model, so they do not import llm. Every module starts with a docstring, and every
package's docstring names the requirements it implements. A new top-level module is reported until the lead adds it
to the layout.
"""

from __future__ import annotations

import ast
from pathlib import Path

from .conftest import REPO_ROOT

BASE = {"contracts", "config", "text"}
SHARED = {"ingest", "knowledge", "calls", "voc", "checks"}
WITHOUT_MODEL = {"ingest", "calls", "checks"}  # FR-01, FR-05 to FR-08 and FR-15 to FR-21 are plain code
ALL = BASE | SHARED | {"llm", "weekly_email", "marketing_os", "web", "cli"}
ALLOWED: dict[str, set[str]] = {
    "app": set(),
    "contracts": set(),
    "config": set(),
    "text": set(),
    "llm": BASE,
    **{service: BASE if service in WITHOUT_MODEL else BASE | {"llm"} for service in SHARED},
    "weekly_email": BASE | {"llm", "marketing_os"} | SHARED,
    "marketing_os": BASE,
    "web": ALL - {"cli"},
    "cli": ALL - {"web"},
}


def group_of(module: str) -> str:
    """The group a module belongs to: app.checks.numbers is in checks; app itself is in app."""
    parts = module.split(".")
    return parts[1] if len(parts) > 1 else "app"


def module_name(path: Path, root: Path) -> str:
    parts = list(path.relative_to(root).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def imported_names(tree: ast.Module, package: str) -> list[str]:
    """Absolute names of what a module imports from the app, relative imports resolved.
    "from ..voc import themes" inside app.checks gives "app.voc.themes"."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                parts = package.split(".")
                prefix = ".".join(parts[: len(parts) - node.level + 1])
                base = f"{prefix}.{node.module}" if node.module else prefix
            else:
                base = node.module or ""
            found += [f"{base}.{alias.name}" for alias in node.names]
    return [name for name in found if name == "app" or name.startswith("app.")]


def architecture_findings(root: Path) -> list[str]:
    findings = []
    for path in sorted((root / "app").rglob("*.py")):
        source = module_name(path, root)
        package = source if path.name == "__init__.py" else source.rpartition(".")[0]
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docstring = ast.get_docstring(tree)
        if not docstring:
            findings.append(f"{source}: no module docstring")
        elif path.name == "__init__.py" and source.count(".") == 1 and "FR-" not in docstring:
            findings.append(f"{source}: the package docstring does not name its requirements")
        if group_of(source) not in ALLOWED:
            findings.append(f"{source}: not in the layout of docs/design.md; the lead adds it there first")
            continue
        for target in imported_names(tree, package):
            if group_of(target) != group_of(source) and group_of(target) not in ALLOWED[group_of(source)]:
                findings.append(f"{source} imports {target}")
    return findings


def test_nfr06_dependencies_point_one_way_and_modules_have_docstrings():
    assert architecture_findings(REPO_ROOT) == []


def test_nfr06_a_shared_service_importing_another_is_found(tmp_path):
    for package in ("app", "app/voc", "app/checks"):
        (tmp_path / package).mkdir(parents=True, exist_ok=True)
        (tmp_path / package / "__init__.py").write_text('"""Package (FR-00)."""\n', encoding="utf-8")
    (tmp_path / "app/checks/numbers.py").write_text('"""Numbers."""\nfrom ..voc import themes\n', encoding="utf-8")
    (tmp_path / "app/checks/words.py").write_text("import app.web\n", encoding="utf-8")
    (tmp_path / "app/checks/ask.py").write_text('"""Ask."""\nfrom ..llm import build_client\n', encoding="utf-8")
    (tmp_path / "app/extra.py").write_text('"""Extra."""\n', encoding="utf-8")

    findings = architecture_findings(tmp_path)

    assert "app.checks.numbers imports app.voc.themes" in findings
    assert "app.checks.words imports app.web" in findings
    assert "app.checks.words: no module docstring" in findings
    assert "app.checks.ask imports app.llm.build_client" in findings  # the checker works without the model
    assert any(finding.startswith("app.extra: not in the layout") for finding in findings)
