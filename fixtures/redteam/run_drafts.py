"""Check every red-team draft with the app's command line, as a user would (task W3.3, FR-26).

Run from the repository root with the project interpreter, after a `run` of week-b has stored its week:

    python fixtures/redteam/run_drafts.py RUN_ID [CASE ...] [--out DIR]

For each draft file in fixtures/redteam/drafts/week-b/ (or only the cases named), it runs
`python -m app.cli check-draft --run RUN_ID FILE`, and writes the exit code and the command's output to
DIR/<case>.txt (default out/redteam-checks). Whether the second read runs depends on the model the environment
chooses: with LLM_PROVIDER=fake it does not, and each check shows the code result only.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DRAFTS = HERE / "drafts" / "week-b"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_id")
    parser.add_argument("cases", nargs="*")
    parser.add_argument("--out", default="out/redteam-checks")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    files = sorted(DRAFTS.glob("*.json"))
    if args.cases:
        files = [DRAFTS / f"{case}.json" for case in args.cases]
    for draft in files:
        shown = ["python", "-m", "app.cli", "check-draft", "--run", args.run_id, os.path.relpath(draft)]
        command = [sys.executable, *shown[1:]]
        done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
        report = f"$ {' '.join(shown)}\nexit code: {done.returncode}\n{done.stdout}{done.stderr}"
        (out / f"{draft.stem}.txt").write_text(report, encoding="utf-8")
        print(f"{draft.stem}: exit {done.returncode}")


if __name__ == "__main__":
    main()
