# Weekly Insights email · prototype

The email owner drops in the week's files: the positioning brief, the blog post, the email rules, the call transcripts
and the previous email. The app **writes** the Weekly Insights draft and hands it over with the checks of its own
draft: every sentence shows its sources, and every claim the brief does not approve is amber until its owner
approves it. The owner edits, approves and exports a HubSpot-ready email.

Around that one app sits a thin Marketing OS: each team sees its own work, every source has an owner and a review
date, signals from the week (customers contradicting the brief, a rep promising a guaranteed result, an overdue
source) go to the team that owns them, and PMM approves claims in its own inbox.

## Run it in five minutes

You need Python 3.12 or later. On Windows:

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

On macOS or Linux, use `source .venv/bin/activate` and `cp .env.example .env`.

**Without a model key (offline).** In `.env`, set `LLM_PROVIDER=fake` and `AS_OF_DATE=2026-11-27`. The fake model
replays the answers the real model gave on the starter kit, so the kit runs end to end with no key and no network.
On any other files it stops and says that it needs the real model.

**With the real model.** Keep `LLM_PROVIDER=gemini` and set `GEMINI_API_KEY`. The free tier allows about five
requests a minute, which is too slow; a key with billing enabled runs the kit in about 30 seconds.

Then start the app and open http://127.0.0.1:8000:

```
uvicorn app.web.server:create_app --factory
```

## A walk through it

1. **Start a run.** Choose "Use a sample week" and the kit (or upload the week's files), then press "Write the draft".
   The app shows which file it took for what, and asks when it is not sure.
2. **Review.** The draft, sentence by sentence, each with its sources. The checks on the right say what passes, what
   to check by hand and what needs approval. The tabs show why this angle was chosen and what was left out.
3. **Ask PMM.** An amber claim, such as a product fact the brief does not cover, goes to its owner. "Approve and
   export" stays off while anything blocks.
4. **View as Product Marketing.** In the sidebar, switch team. My work and the Approvals inbox show what waits on
   PMM; approve the claims.
5. **Back as Demand Generation.** The claims are green. Approve and export: the HTML body, subject and preview, ready
   to paste into HubSpot.
6. **Sources and Signals.** Every source with its owner and freshness. Each team's signals with what to do next. Run
   the kit a second time: a signal seen again is counted, not repeated.

## Run it on other assets

- **On screen:** upload the files, or list more folders in `SAMPLE_FOLDERS` in `.env`. Nothing in the code is tied to
  the kit; file roles are recognised from their content, and the owner can correct them.
- **On the command line,** without the screen: `python -m app.cli run FOLDER` writes the review pack as JSON and as a
  short summary to `out/`. `python -m app.cli --help` lists the options and the exit codes.
- **Other teams and sources:** `config/teams.toml` (teams, the apps each sees, who owns each kind of signal),
  `config/sources.toml` (owners and review rhythm when a document names none) and `config/brand.toml` (logo, colours
  and fonts).
- **Model faults:** `LLM_FAULT` in `.env` simulates a failing, unavailable or malformed model, to show how the app
  degrades: the fallback model, bounded retries, or a run that stops and says why.

## What is real and what is simulated

| Real | Simulated or left out |
|---|---|
| Drafting, checks, sources and signals on any week's files | "View as" stands in for single sign-on: it is not access control |
| The approval hand-off, stored in SQLite, surviving a restart | HubSpot: an export to paste, not a push; the audience is a checklist item |
| Freshness against a configurable "as of" date | Teams, owners and brand come from files in `config/`, not from a directory |
| The real model, with a fallback model and bounded retries | Signals cannot be closed yet; no deployment; no images or translation |

## Test

```
pip install -r requirements-dev.txt
pytest                          # offline, with the fake model: no key and no network
pytest -m live                  # opt in: also calls the real model (needs GEMINI_API_KEY)
ruff check . && ruff format --check .
```

Every requirement has a test named after it, for example `test_fr24_...`. `tests/test_no_kit_content.py` checks that no
kit content is in the code or the prompts.

## Where to read more

| File | What it holds |
|---|---|
| `docs/spec.md` | What the app must do: numbered requirements with acceptance criteria |
| `docs/design.md` | How it works: the pipeline, the checks, the screens, failure handling |
| `docs/decisions.md` | Every decision taken, and why |
| `docs/kit-analysis.md` | The traps and data problems found in the starter kit |
| `docs/constitution.md` | The principles everything follows |
| `fixtures/redteam/REPORT.md` | The attacks on the app and their results |
