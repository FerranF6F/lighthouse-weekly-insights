# Weekly Insights email · prototype

The email owner drops in the week's files: the positioning brief, the blog post, the email rules, the call transcripts
and the previous email. The app **writes** the Weekly Insights draft and hands it over with the checks it ran on its
own draft: every sentence shows its sources; a claim that breaks the brief or the rules is red until it is rewritten,
and one the brief does not cover is amber until its owner approves it. The owner edits, approves and exports a
HubSpot-ready email. An AI model (Gemini) reads the brief, the rules, the blog post and the calls and writes the
draft, then reads it once more for claims the patterns miss, which it can only flag; plain code does the counting,
every check that can pass a claim, and the approval rules.

Around that one app sits a thin Marketing OS, laid out after the case's four promises: My work tracks each team's
work and hand-offs; each team's own apps guide a process (Weekly Insights for Demand Generation, Approvals for
Product Marketing, PMM); and two pages are shared across apps. Sources is the knowledge base: every source with its
owner (or that it has none), when it is due for review and which apps use it. Signals flags what needs action, such
as customers contradicting the brief, a rep promising a guaranteed result or an overdue source, each sent to the team
that owns it and naming the app that found it. No team approves its own claims.

## Run it in five minutes

You need Python 3.12 or later. On Windows:

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

On macOS or Linux, use `source .venv/bin/activate` and `cp .env.example .env`. If PowerShell refuses to run the
activation script, first run `Set-ExecutionPolicy -Scope Process RemoteSigned`.

**Without a model key (offline).** In `.env`, set `LLM_PROVIDER=fake` and uncomment `AS_OF_DATE=2026-11-27`, the
week the starter kit (`kit/`) describes. The fake model replays the answers the real model gave on the kit, so the kit
runs end to end with no key and no network. Approve the draft as written: an edited sentence needs the real model to
read it again, so offline the app stays on the draft step. On any other files the fake model stops and says that it
needs the real model.

**With the real model.** Keep `LLM_PROVIDER=gemini` and set `GEMINI_API_KEY`. The free tier (about five requests a
minute) may stop a run halfway; a key with billing enabled runs the kit in about 30 seconds. Restart the app after
changing `.env`.

Then start the app and open http://127.0.0.1:8000:

```
uvicorn app.web.server:create_app --factory
```

## A walk through it

Weekly Insights opens on its emails, one row per week and audience, approved or not, and offers to continue a week in
progress. A new week goes through four steps, shown in a bar at the top: Files, Draft & checks, Approvals, and Approve
& export. Only the current step is on screen, and a step already done can be opened again from the bar.

1. **Files.** Press "Start a new week", pick the kit under "Start from" (or add the week's files with "Add files";
   any file can be removed from the list), type the button's link (any https address), then press "Write the
   draft". The app shows which file it took for what, and asks when it is not sure.
2. **Draft & checks.** The draft, sentence by sentence, each with its sources. The checks on the right say first
   whether code and the AI model have checked the latest text, then list, one row per sentence, what stands before
   approval: each finding marked "Code" or "AI", with what to do. A sentence with an amber claim, such as a product
   fact the brief does not cover, goes to its owner with its one "Ask … to approve" button. Code checks every edit
   as you type; a sentence you change is not yet read by the AI model, which reads it when you press "Check my
   changes with AI" or move on. The tabs show why this angle was chosen, what the draft used from the week's files
   and where ("Used"), and what it set aside ("Left out").
3. **Approvals.** The sentences sent and where each stands; one you have rewritten since shows "Replaced by a
   rewrite" and no longer counts. Next stays off until every sentence is approved, and the step says what is left.
4. **View as Product Marketing.** In the sidebar, switch team: My work opens, with the sentences waiting for you.
   "Open in Approvals" leads to the inbox, which shows each sentence, the claim, the reason and its source; approve
   it, or reject it with a line on why, which the email owner sees beside it.
5. **Back as Demand Generation: Approve & export.** Open Weekly Insights and continue the week. The email shows as it
   will look (its button shows its address but does not open). If you changed the draft, "Approve and export" has the
   AI model read it once more; if that read finds a claim the earlier reads missed, approval is refused and the screen
   says in which part and what to do. Otherwise it gives the subject, preview and HTML body to paste into HubSpot, and
   a "Before you send" list of what stays with people, such as the checks the app cannot make, the visuals and the
   audience. The email joins the list, one per week and audience: a later approved version of the same week replaces
   it there, and the earlier one stays folded under it, read-only.
6. **Sources and Signals.** Every source with its owner, freshness and the apps that use it, the team's own first.
   Each team's signals with the app that found them and what to do next. Run the kit a second time: a signal seen
   again is counted, not repeated.

## Run it on other assets

- **On screen:** upload the files, or list more folders in `SAMPLE_FOLDERS` in `.env`. Nothing in the code is tied to
  the kit; file roles are recognised from their content, and the owner can correct them.
- **A week it has never seen:** `fixtures/redteam/week-b/assets` holds another company's brief, rules, blog post and
  calls, written by a red team that never read the code. With the real model:
  `python -m app.cli run fixtures/redteam/week-b/assets --as-of 2027-02-05`, or add the folder to `SAMPLE_FOLDERS`.
  Its documents are dated 2027, so with an earlier "as of" date their freshness shows as unknown.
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
| Drafting, checks, sources and signals on another week's .docx and .xlsx files, in English | "View as" stands in for single sign-on: it is not access control |
| The approval hand-off, stored in SQLite, surviving a restart | HubSpot: an export to paste, not a push; the audience is a checklist item |
| Freshness against a configurable "as of" date | Teams, owners and brand come from files in `config/`, not from the company's user directory |
| The real model, with a fallback model and bounded retries | Signals cannot be closed yet; no deployment; no images or translation |

**Assumptions.** The audience is the segment the brief names; product facts come from the week's blog post;
competitors are the ones the brief and the calls name. Owners for documents that name none are set in
`config/sources.toml`: the call files belong to Sales enablement, which the teams configuration counts as part of
Product Marketing (the case puts enablement there), the blog post to Content and the previous email to Demand
Generation. The rules document is left without an owner on purpose, so the app shows a source with no owner.
The full list is in `docs/spec.md`, under "Assumptions".

## Test

```
pip install -r requirements-dev.txt
pytest                          # offline, with the fake model: no key and no network
pytest -m live                  # only the four tests that call the real model (needs GEMINI_API_KEY)
ruff check .
ruff format --check .
```

Every requirement has a test named after it, for example `test_fr24_...`. `tests/test_no_kit_content.py` checks that no
kit content is in the code or the prompts.

## Where to read more

| File | What it holds |
|---|---|
| `docs/memo.md` | The one-page technical memo: where it would break, how to test it, how claims stay approved, what comes next |
| `docs/spec.md` | What the app must do: numbered requirements with acceptance criteria |
| `docs/design.md` | How it works: the pipeline, the checks, the screens, failure handling |
| `docs/decisions.md` | Every decision taken, and why |
| `docs/kit-analysis.md` | The traps and data problems found in the starter kit |
| `docs/constitution.md` | The principles everything follows |
| `fixtures/redteam/REPORT.md` | The red team's attack run: 154 of 164 cases passed; each failure was then fixed, with a test (`docs/decisions.md`) |
| `CLAUDE.md`, `.claude/agents/` | How it was built: a lead session with coder, code-reviewer, case-criteria-reviewer and red-team agents, spec first |
