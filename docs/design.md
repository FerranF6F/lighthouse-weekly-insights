# Design

How the prototype works. `docs/spec.md` says what it must do, `docs/decisions.md` says why, and `docs/plan.md` says
in which order it is built.

## In one sentence

The email owner drops in the week's assets and presses **Write the draft**. The app writes the Weekly Insights draft and
hands it over with the evidence and checks that make it safe to send. The owner reviews in about two minutes, edits
if needed, asks PMM for approval when a claim needs it, and approves.

```
TODAY (by hand, 7 steps)
Owner: pick blog → write → visuals → HubSpot → translate → audience → review → SEND

WITH THE APP
App:   read assets → choose angle → WRITE THE EMAIL → check it
Owner:                                          review (2 min) → SEND
```

## The pipeline

| # | Step | LLM or code | Output |
|---|---|---|---|
| 1 | Read the assets | Code | Text by section (docx) and rows (xlsx), each with its file name, title, dates and role |
| 2 | Compile the knowledge | LLM proposes, code verifies | Claims register and product facts; format and vocabulary rules; freshness and owner of each source |
| 3 | Clean the calls | Code | Usable calls plus an "ignored, and why" report |
| 4 | Voice of customer | LLM extracts, code counts and verifies | Themes with call ids, quotes, outdated rep answers, rep issues, contradictions of the brief, competitor names |
| 5 | Choose the angle and write the draft | LLM, one request | Two or three angles and the draft for the first; every sentence tagged with its sources |
| 6 | Check the draft | Code, then one LLM second read | Green / amber / red checks with the exact span, the reason and what to do |
| 7 | Review screen | Code | What the owner sees and does (below) |

Model requests on a first run: at most five (knowledge when its files changed, voice of customer, angles with the
first draft, one repair if red, the second read). A new week usually makes four, because the blog post is new and the
knowledge is compiled again; a re-run on the same files makes three.

### Step 1 · Read the assets
Readers for `.docx` (paragraphs with heading levels, lists, tables) and `.xlsx` (header row plus records). Code
identifies each asset's role (brief, blog post, rules, calls, previous email) from its structure, for example a sheet
of text rows with dates, or lines that start with a speaker label. When it is not sure, the owner picks the role (a
drop-down in the UI, a flag in the CLI); the model never guesses. A file that is not an email asset is reported. A
missing brief, rules document or blog post stops the run before drafting, with a clear message.

### Step 2 · Compile the knowledge
One LLM request turns the brief and the rules into structured data:
- From the brief: proof points with their **limiting elements** (the words of the approved wording and of the
  qualifier that limit the claim), forbidden claim types, key messages, voice (use and avoid words), audience segment,
  version, date, owner and review rhythm.
- From the rules: limits, greeting, sign-off, banned words, required parts and the pre-send checklist.
- From the blog post: **product facts** (a feature, what it does, when it was introduced), marked "not in brief" when
  the brief does not mention them.

**Every extracted item is checked to appear verbatim in its source**; anything that does not is dropped and reported.
Results are cached by file hash, so the same brief is compiled once. Freshness is computed by code against a
configurable "as of" date (for example: last updated 14 Aug, quarterly review, so overdue in late November). Owner and
rhythm come from the asset, otherwise from the sources configuration, otherwise "no owner".

### Step 3 · Clean the calls
Deterministic:
- keep the segment of the email's audience; when no call matches the audience the brief names, the one part of it
  (split at a comma, colon, middle dot or spaced dash) that the calls' segments match, said on screen; with none or
  several, nothing is guessed (D-53);
- drop duplicates (same date and same text after normalising whitespace and case);
- drop failed recordings (no line of speech);
- collapse repeated lines;
- quarantine lines that address an AI system or try to change its instructions. They never reach a model and are
  shown to the reviewer.

Each dropped or changed item goes to the "ignored" report with its reason.

### Step 4 · Voice of customer
One LLM request with all cleaned calls and the replies to the previous email, each wrapped and labelled as data. The
model returns:
- a short list of themes, and for each call its theme;
- the customer's need, with a short quote in the original language and an English translation;
- rep answers that say a feature is not available;
- rep statements that are not allowed (guarantees, roadmap) or that contradict a product fact;
- calls and replies that contradict a proof point or a key message, or that ask for an action;
- competitor names;
- any line that looks like an instruction to an AI system.

Code then checks every quote and name against the source text, counts themes by language and date, flags as outdated
the answers dated before a feature was introduced, removes flagged instruction lines before drafting, and turns rep
issues, outdated answers, contradictions and replies that ask for an action into signals routed by the teams
configuration (the routing table is in FR-29).

### Step 5 · Choose the angle and write the draft
One LLM request proposes two or three angles that connect a section of the blog post with the strongest customer
theme, each with a one-line rationale, and writes the draft for the first angle. Evidence counts next to each angle
come from code, not from the model. The model writes within the rules, may only use proof points from the register,
citing them by id, and tags every sentence with its sources. The response is JSON: angles, subject, preview, body
sentences (each with source references and proof point ids) and the call to action. Picking another angle costs one
more draft request.

### Step 6 · Check the draft
Plain code, run after every generation and after every edit by the owner, in under half a second:

- **Format**: subject length, no all caps, emoji count; preview length and not containing the subject; body word
  count (the words between the greeting and the sign-off, without the button); the number of proof points the rules
  require; one call to action whose text starts with a known verb (otherwise a warning, "check the button"); exact
  greeting and sign-off, compared after turning line breaks into spaces and ignoring a final period.
- **References**: every source that the subject, the preview, a sentence or the button cites exists (otherwise red).
- **Vocabulary**: banned words from the brief and the rules (union), red.
- **Numbers**: code finds digits, percentages, money and English number words ("two" upwards, "twice", "half",
  "double", "times"; "one" is too common as a pronoun to count). A section includes its heading, and a cited proof
  point covers the numbers in its own wording and qualifier. Then:

  | The number | Found in | Result |
  |---|---|---|
  | States a result (%, a multiple, money) | a proof point, and the sentence has all its limiting elements | green |
  | States a result | a proof point, but a limiting element is missing | red, naming what is missing |
  | States a result | no proof point, but a cited source contains it | amber claim: sourced, not approved, ask PMM |
  | States a result | nothing | red |
  | Anything else (a count, a duration, a date) | a cited blog or brief section, or a cited proof point | green |
  | Anything else | a cited call | warning: "number from a call, check it" |
  | Anything else | only a source the sentence does not cite | warning: "cite its source" |
  | Anything else | none of the week's documents | red |

- **Always red**: guarantees and promises of results, roadmap or future-feature statements, named competitors. English
  phrase patterns plus the competitor names found in step 4.
- **Amber claims, blocking**: a result number that is sourced but not approved; a product fact that is not in the
  brief; a sentence flagged by the second read. Each blocks approval until the brief's owner approves it or the
  sentence changes. An approval covers the exact sentence it was given; editing it opens the claim again.
- **Warnings, not blocking**: a number cited from a call or from the wrong source; a button whose first word is not a
  known verb; a source overdue for review.
- **Links**: UTM parameters added to every link by code.

If anything is red, the draft goes back to the LLM once with the exact failures. If it is still red, it is shown red.

Then the **second read**: one LLM request reads the final draft against the claims register and lists the sentences
that promise, compare, state a result or state a product fact that the register does not cover. Code checks that each
flagged sentence is in the draft, and each one becomes an amber claim. The second read can only add warnings, never
clear one. It runs again at approval if the owner has changed the text.

Nothing is hidden, and nothing red or pending can be approved.

### Step 7 · The review screen

The owner first uploads the week's files (or picks a sample folder), checks the roles the app detected and gives the
link the button should open (for example the blog post's address). Then:

```
DRAFT · Weekly Insights · Independents                      as of 2026-11-27
ANGLE  (•) See changes before they go live   ( ) Five checks, one habit   ( ) Local events

Subject: A Monday habit for your hotel rates           35/45 ✅   [blog: intro]
Preview: Five checks that fit into a Monday morning.   43/90 ✅   [blog: intro]

Hi {{first_name}},
Pricing your rooms should not take over your week.                    [brief: key messages]
A few minutes each Monday is enough to catch most of what matters.    [blog: intro]
This week's insight: start with the next 14 days, because that is
where small pricing mistakes cost the most.                            [blog: 1]
Dates further out change slowly, so they can wait.                    [blog: 1]
Next, look at the biggest price moves and check that each makes sense. [blog: 2]
Then compare your weekends with what's on in town.                    [blog: 3]
Many of you told us you want to see changes before they go live.      [calls: theme 1]
Approval mode does exactly that: Pricing Manager suggests a change,
shows the reason, and you approve it with one click.                  [blog: 4]
Hotels using Pricing Manager see an average 8% RevPAR uplift in the
first six months (2025 customer study, hotels with 40+ rooms, n=310).  [PP1]
A short weekly habit adds up quickly.                                  [blog: why it matters]
[Read the five checks]                                                 [blog: intro]
Warm regards,
The Lighthouse team

CHECKS
✅ 136 words (120–150) · one proof point · one button, starts with a verb · greeting and sign-off
✅ "8% RevPAR…" matches proof point PP1 with all its limiting elements
   (the blog states it without them: not copied)
✅ Every other number is in the source it cites (14 days, five checks; six, 2025, 40, 310 in PP1)
⚠️ "Approval mode" is not in brief v2.3: blocks approval until PMM approves     [Ask PMM]
ℹ️ Brief v2.3 is overdue for its quarterly review (owner: PMM): does not block

WHY THIS ANGLE
11 calls in the call export ask to see changes before they go live (6 in Dutch);
transcripts 2 and 4 say the same. Blog check 1 and check 4.

IGNORED, AND WHY
17 calls from other segments (16 export rows, 1 transcript) · 2 duplicates · 2 failed recordings
· 1 line addressed to AI systems (quarantined) · 1 call collapsed from 16,023 characters

STILL MANUAL BEFORE SENDING
[ ] Unengaged-contacts toggle   [ ] Footer present   [ ] Mobile test send
Audience: standard Independents list minus active Sales sequences,
unsubscribed contacts and support escalations.

[Approve and export: blocked, 1 claim waiting on PMM]   [Edit]   [Ask PMM]
```

(The early sketch: the built screen is the four steps under "Wave 4: screens and API", and what blocks is counted
in sentences, D-50.)

This draft is the reference example for the checker's tests: it passes every format check, every number is green,
and its only blocking item is the approval-mode claim.

What keeps the review fast: one step at a time, with the draft and its checks side by side; every sentence traceable to its source; checks re-run instantly on edit
(they are code); every red or amber says in plain words what is wrong and what to do; amber items come with a
ready-made request for their owner; nothing the owner must hunt for.

What the owner does next: edits if needed, sends the PMM request for amber claims, and once nothing is red or
pending, approves. Approval produces the HubSpot-ready export and records what the owner changed (used later to
measure whether the app is working).

## The thin Marketing OS layer

Four screens on top of the app, all fed by real kit data:

- **My work**: what is in progress for the selected team, and what waits on whom.
- **Sources**: each source with owner, version, last update, review rhythm and status, and which apps use it. On the
  kit: the brief is overdue; the rules document is a static copy with no owner.
- **Signals**: things that need action, routed to their owner and remembered across runs (a signal seen again raises
  its count instead of being duplicated; its key comes from what it is about, not from the quotes the model picked,
  D-52). On the kit: to PMM, the approved PMS claim contradicted by customers, the
  "only … local event data" message contradicted by a prospect, approval mode missing from the brief, and the overdue
  brief, and, as it runs enablement, reps promising guarantees, a rep's roadmap statement, a rep confusing approval mode
  with guardrails, the answers made outdated by approval mode, and the overdue call files (D-39); to Demand
  Generation, a removal request in the previous email's replies, the overdue previous email and the rules document
  that names no owner (D-41). A team also sees, for information, the signals about the sources its apps use. Each
  signal says what to do next.
- **Approvals**: the PMM inbox. A request from the email app shows the claim, the sentence and the source; PMM
  approves or rejects; the email's check turns green or stays blocked.

A "View as" selector switches team; it stands in for single sign-on and is not access control. A teams
configuration file (`config/teams.toml`) says which apps each team sees, which owner names stand for it and where each
kind of signal is routed; a source's owner comes from the document or from `config/sources.toml`. Example: Demand
Generation sees the email app; PMM sees approvals and not the email app. Teams that approve the
email's claims or own a source it reads see the week's email in My work, and its link leads to their own page: the
approvals inbox for the approver, Sources for a source's owner; never into the email app (D-48).

```
┌─ Marketing OS ──────────────────────────── View as: [Demand Generation ▾] ─┐
│ My work │ Weekly Insights │ Sources │ Signals (3)                          │
├────────────────────────────────────────────────────────────────────────────┤
│ THIS WEEK                                                                  │
│ ✉ Weekly Insights · Independents   Draft ready · 1 approval waiting on PMM │
│ WAITING FOR YOU                                                            │
│ 🔴 3 signals: a removal request, the overdue last issue, rules with no owner│
│ (the early sketch; the built screens use a left sidebar, see W4.0)         │
│                                                                            │
└────────────────────────────────────────────────────────────────────────────┘
```

Every run is also recorded: the model that answered and its version, retries, fallback and repair, the number of
requests, the checks by colour, the owner's edits and the minutes from draft to approval. This is what answers "is it
working, not just running?" and shows drift (more edits or more reds week after week).

## Wave 4: screens and API

Wave 4 splits front and back so that three tasks never edit the same file: W4.1 and W4.2 serve JSON, W4.0 owns every
page. A change to a shape below goes through the lead.

### Screens (W4.0, NFR-07)

**The email app is a wizard of four steps (D-43).** A bar at the top names them and marks each one done:

1. **Files**: one list of the week's files, started from an upload, a sample week or the run's own files, with
   files added and removed; the button's link; and which file is which. Once a draft exists, a changed list writes
   it again as a new run, and the earlier run stays as it was (D-46).
2. **Draft & checks**: the draft to edit and its checks; amber claims are sent to their owner from here. A changed
   sentence shows as changed and not yet read; moving on, by Next or by the bar, has the model read the changed
   sentences first, and stays on this step if that read adds an amber or cannot run (D-45). "Check my changes with AI"
   asks for that read without moving on, and a line says that code checks every edit as it is typed (D-48).
3. **Approvals**: the sentences sent for approval and where each stands; skipped when nothing is amber.
4. **Approve & export**: the final email as it will look, its subject, preview and HTML to copy, and what stays
   with people before sending.

Only the current step is shown; a done step can be opened again from the bar. The step comes from the run's state
(no run, a draft with something blocking, sentences waiting, approved), so a reload opens the right one. The app's
**Emails** list shows one email per week (Monday to Sunday of the run's "as of" date) and audience: the latest
approved, which is the one that counts. The week's other runs fold under it as earlier versions, approved and
replaced or never approved, and open read-only; a run started after the counted one is in progress and opens as
usual. Nothing is deleted, and starting a new version of a week that already has an approved email says so first
(D-44). Opening an approved email shows it read-only, rebuilt from the stored draft and the owner's recorded edits, the same way as at
approval. The preview of an email never navigates: its links show their address but do not open. The rules do not
change: the server still checks everything at approval.

The screens should feel like the company's own tool. The brand comes from `config/brand.toml` and `config/brand/`
(name, logo, colours, fonts), never from code, so another company is a change of that file (D-38).

- **One shell for every page.** A left sidebar carries the logo, the product name ("Marketing OS"), the "View as"
  team selector at its top, and the pages of the selected team in three groups that follow the case's four promises
  (D-48): My work (work and hand-offs); the team's own apps (Weekly Insights, Approvals), which guide a process; and
  the pages shared across apps, Sources (the knowledge base, each source with its owner) and Signals (what needs
  action). Each has its icon and a count of what waits. Under 1024 px it folds to icons. Switching team opens that
  team's My work. The selected team is kept in the address (`#team=…`) and remembered by the browser.
- **Shared pages say which app.** Each source shows the apps that use it, and the team's own sources come first;
  each signal names the app that raised it (D-48).
- **One job per screen, one primary action.** The review screen leads to "Approve and export"; the inbox to a
  decision; My work to the next thing to do. Secondary actions look secondary.
- **Plain words.** No requirement ids, no internal terms ("limiting elements", "FR-18") on any screen: each check
  says what is wrong and what to do next, in the owner's words. Ids stay in the JSON and the command line.
- **Status is never colour alone.** Red, amber, warning and green each have a colour, an icon and a word, and pass
  WCAG 2.1 AA contrast. Status is shown as a pill (a soft tint of its colour, its icon and its word) everywhere it
  appears, so it reads at a glance; pills are kept for status only. Status colours are distinct from the brand's orange, which marks the primary action.
- **Every state is designed.** Loading, empty, error and "the model is unavailable" have their own message and next
  step; nothing shows a blank area or a raw error.
- **Usable by keyboard and at tablet width.** Visible focus, labelled controls, headings in order, no horizontal
  scroll from 768 px up.
- **Served from this repository.** No font or script from the internet at run time; free fonts close to the brand's
  are shipped with their licences.
- **Restraint over decoration** (the user's review of the first version, D-38). A real product trusts the reader: no
  subtitle that explains the obvious, no uppercase label above every block, no badge for what is fine (checks that
  pass fold into one line), no card inside a card. Lists people scan (sources, signals, runs) are compact tables
  with rows that open; the review screen keeps the draft and a fixed checks panel side by side, with what blocks
  always in view. The brand's orange marks the primary action only. Icons come from one set (Lucide, ISC licence),
  copied into the repository: only the ones used.

### API (W4.1 and W4.2)

Every route takes the selected team as `?team=<team id>`; without it, the email app's owner team is used. Dates are
ISO 8601. Every list is ordered as the page shows it.

- `GET /api/teams` (W4.1): `{"teams": [{"id", "name", "apps": [app ids]}], "apps": [{"id", "name", "owner"}],
  "default_team": "<team id>"}`.
- `GET /api/my-work?team=` (W4.1): `{"team": {"id", "name"}, "items": [{"app", "title", "run_id", "status",
  "status_words", "waiting_on": [{"team", "team_name", "what", "count"}], "updated_at", "draft_ready_at", "approved_at", "as_of", "link", "role", "role_words"}], "for_you":
  [{"kind": "approval", "count", "words", "link"}]}`; the page adds the team's signal count from `/api/signals`. `status` is one of `no_draft`,
  `draft_ready`, `waiting_on_others`, `waiting_on_you` (the run waits on the selected team, "Waiting for you"),
  `approved`. `role` is `owner` (the team owns the app), `approver` (it approves the run's claims) or
  `source_owner` (it owns a source the run reads); `role_words` says why in plain words, for example "You approve
  its claims" or "It reads your call export", and is "" for `owner` (D-41). The page shows another team's
  `draft_ready` as "Draft written", since "Ready for review" is the owner's step (D-53). `link` leads to the team's own page:
  the run for `owner`, the approvals inbox for `approver`, Sources for `source_owner` (D-48). Approvals waiting on a team are counted with
  `approvals.waiting()`.
- **What waits on a team is counted in sentences, not claims.** One sentence can carry two claims (a product fact
  code found and the second read's flag on the whole sentence), and its owner decides them together. My work, the
  sidebar and the inbox count one per run, sentence and owner, the way the inbox groups its cards.
- `GET /api/approvals` (W4.3, W4.0): each request also gives `team`, the id of the team its owner maps to (D-52),
  and `asked_at` and `decided_at` (ISO UTC or null), from which
  My work lists recent activity together with each run's `draft_ready_at` and `approved_at`: all of it to the team
  that owns the app, and to any other team only the sentences sent to it, its decisions and the approval of those
  emails (D-52).
- `GET /api/emails` (W4.0, D-43, D-44): `{"emails": [{"week", "run_id", "as_of", "audience", "subject",
  "approved", "approved_at", "approved_by", "link", "earlier": [{"run_id", "words", ...}]}], "this_week": {"week",
  "audience", "approved": row or null}}`. One row per week and audience; `week` is the Monday of the run's `as_of`.
  `subject` is the approved one, with the owner's edits; `approved_by` is the name of the team that owns the email
  app. `earlier` holds the week's other runs, each with its plain words ("Replaced by the version approved on …",
  "Not approved", "In progress"). `this_week` lets the page warn before a new version, without computing weeks.
- `POST /api/runs` (W3.2, W4.0, D-46): the uploaded `files`, or a base `folder` (a sample, or an earlier run's
  folder) with any uploads and `leave_out`, a JSON list of the base's file names to drop. A changed set is written
  as a new upload folder through the same checks of name, count and size; the base is never written. A name left
  out that is not in the base is a 400. `GET /api/setup` lists each sample's `files`.
- `POST /api/runs/{run_id}/read` (W4.0, D-45): takes the draft's texts and has the model read them against the
  brief, as at approval, storing its flags; it approves nothing. `{"read": true, "checks"}`, or 503 with `{"read":
  false, "message", "checks"}` when the model cannot run. What was read is recorded per draft written and part, so
  a new draft starts unread, even with the same texts; approval reads again any draft that differs from the generated
  one (D-47). When approval is refused because that read found claims it had not flagged before, its message names
  their parts and what to do (D-52). An approved run shows its draft as approved, rebuilt from the run record's owner
  edits, with that draft's checks; nothing can be sent for approval from it (D-52, FR-24).
- Every checks view gives `changed`, the number of parts the second read has not read, and each such part a
  warning that never shows as passing and blocks nothing.
- Every checks view gives, for the draft step's panel (D-51), `rows`: one entry per part that stands before
  approval, `{"part", "index", "part_label", "state", "state_words", "why", "owner", "action", "check_ids",
  "findings": [{"by": "AI" | "Code", "status", "words", "next_step", "spans", "check_ids"}]}`, findings with the same
  words and next step merged; then `worth_a_look` (warnings) and `passed` (greens), where a claim its owner approved
  gives `approved_by` (D-52). `/api/runs/{run_id}/ask` sends
  every unsent claim of the row's sentence and owner with one ask, returning `requests` (D-50). What blocks approval
  is counted in sentences.
- The screen also gives `used`: the items the draft cites (proof points, brief and blog sections, calls), each with
  a short excerpt, its file and the parts that use it (D-51).
- `POST /api/approvals/{id}/decision` (W4.3, D-46): `{"status": "approved" | "rejected", "note"}`. The note is
  optional, one line of at most 200 characters, kept only with a rejection; each request in `/api/approvals` and
  each check's `request` gives it. Databases from before the note gain its column when they are opened.
- `GET /api/runs/{run_id}/export` (W4.0, D-43): `{"export": {"subject", "preview", "html"}, "preview_html", "edits",
  "minutes_to_approval", "approved_at"}`. The export is rebuilt from the stored draft and the run record's owner
  edits through the same function as at approval, so it is the same text. 404 for an unknown run, 409 for one not
  approved.
- `POST /api/runs/{run_id}/preview` (W4.0, D-43): takes the draft's texts and returns `{"export", "preview_html"}`,
  to show the email in step 4 before approval. It approves and records nothing.
- `preview_html`, on approve, export and preview, is the export's HTML with the button's link replaced by a title
  that shows its address. The page shows it in a sandboxed frame, so nothing in it runs or navigates; copy and
  download keep the real link.
- `GET /api/sources?team=` (W4.2): `{"as_of", "sources": [{"role", "file_name", "title", "version",
  "last_updated", "owner", "owner_team", "owner_team_name", "owner_from", "review_rhythm", "status",
  "status_words", "next_review", "notes", "apps": [{"id", "name"}], "own": bool, "own_words", "run_id"}]}`. One
  entry per source of the latest run of each app, the selected team's own first (D-48); `owner_team` is "" when the
  owner matches no team. A source with no team owner is the team's own when it owns an app that uses it, and
  `own_words` says why.
- `GET /api/signals?team=` (W4.2): `{"signals": [{"key", "kind", "kind_words", "title", "severity", "owner_team",
  "owner_team_name", "for_information": bool, "note", "evidence": [{"ref", "label", "quote", "source_file"}], "source_file",
  "count", "first_seen", "last_seen", "run_id", "app", "app_name"}], "counts": {"<team id>": n}}`. `app` is the app
  whose run raised the signal (D-48). A team's own signals first, then
  those it sees for information (signals about the sources its apps use).

## Code structure

```
app/
  contracts.py        shared data models: the only interface between modules
  config.py           settings from the environment, including the "as of" date
  text.py             what "the same text" means: normalising, the verbatim check, word counts
  llm/                provider interface, gemini, fake, simulated faults, wrapping data for prompts
  ── shared services (any future Marketing OS app reuses them) ──
  ingest/             read docx and xlsx, detect asset roles
  knowledge/          claims register, rules, product facts, freshness
  calls/              turn assets into calls, clean them, the "ignored" report
  voc/                voice of customer
  checks/             the deterministic checker
  ── the app ──
  weekly_email/       angles and draft, repair, second read, the pipeline that runs every step
  ── the OS layer and the entry points ──
  marketing_os/       teams, sources, signals, approvals, run records (SQLite)
  web/                FastAPI routes and the single HTML page
  cli.py              command line: run on a folder, write the review pack
```

Rules: one folder per step with one entry function; modules talk only through `app/contracts.py`; dependencies point
one way (`web`, `cli` → `weekly_email` → shared services → `contracts`, `text`, `llm`, `config`; `marketing_os` is
used by `weekly_email` and `web`). A shared service never imports another shared service, `weekly_email`, `web` or
`cli`; `ingest`, `calls` and `checks` do not import `llm` either, because they work without the model. A
second app (for example a LinkedIn post for the same segment) would be a new folder next to `weekly_email` that
reuses the shared services without touching them. `tests/test_architecture.py` checks the import direction.

## Failure and low confidence

| Situation | Behaviour |
|---|---|
| Model unavailable or slow | Retry, then fall back to the second model; if both fail, show the evidence pack without a draft |
| No model configured | Say so; show the evidence pack without a draft |
| `fake` provider on assets it has no recording for | Fails like an outage: evidence pack only, never kit content |
| Model returns invalid JSON | One repair attempt with the validation error, then fail visibly |
| A fault is simulated on demand (for the demo) | The same paths as a real fault, recorded in the run record |
| Few usable calls | Banner "little customer evidence"; the angle relies on the blog post only |
| A source is overdue | Banner on the source and a signal to its owner |
| Blog contradicts the brief | The brief wins; the sentence is amber or red and PMM is asked |
| Code cannot recognise something | Amber for a person, never green |
| Instruction-like text in data | Quarantined, shown in "ignored", never sent to the drafting model |
| Unknown asset structure | The owner picks the role; nothing guessed |
| Missing brief, rules or blog | The run stops before drafting, with a clear message |

## Production shape (for Q3 and Q4)

- What a marketer can change: the skill that holds tone guidance, angle preferences and the email template, published
  in Harbor; the source documents themselves, through their owners.
- What needs a service: the checker, the claims register and its verification, call cleaning, the approval workflow
  and the connections to HubSpot and Slack. They run on the shared project platform (Cloud Run), triggered weekly
  (for example by n8n), with the model reached through Vertex AI and run records in BigQuery for monitoring.
- The brief stops being a copied document and becomes a versioned register with an owner; apps read the current
  version instead of holding copies. Product facts and the competitor list become sources with owners too.
