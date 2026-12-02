# Plan

Three phases. Phase 1 is the email engine (what the case grades), Phase 2 the thin Marketing OS layer, Phase 3 the
deliverables. Inside a phase, work goes in **waves**: tasks in the same wave are independent, own different files
and run in parallel, each in its own worktree. The user approves at the end of each wave.

Every task names the requirements of `docs/spec.md` it implements. A coder's brief is the task row plus the full text
of those requirements, the constitution and the contracts.

Status: spec approved (2026-11-27); waves 0, 1 and 2 built and approved by the user (2026-11-28); wave 3 built,
attacked, fixed and approved by the user, with W4.3 done early (2026-11-29, D-36, D-37); wave 4 built, reviewed against
the case (D-41), restyled (D-38) and approved by the user (2026-11-30); after the demo review, two teams (D-42) and the email app as a
wizard of four steps with its approved emails (D-43), approved by the user (2026-11-30); the user's demo review
(D-44 to D-51, 2026-11-30 and 2026-12-01) and full manual test (D-52, D-53, 2026-12-02), each fix reviewed and merged.

## Calendar

The interview is on Friday 4 December 2026, at 15:00. The memo and the repository link go out on **Wednesday 2
December** (the case asks for at least 24 hours before). If a wave runs late, the OS layer stops where it is and the
memo says what would come next (D-06).

| Day | Work | Done by the end of the day |
|---|---|---|
| Fri 27 Nov | W0.0 spec approval; wave 0 | Foundations on `main` |
| Sat 28 Nov | Wave 1, then wave 2 | Every building block tested on its own |
| Sun 29 Nov | Wave 3 | The email app runs end to end, attacked by the red team |
| Mon 30 Nov | Wave 4; fixes from the red-team report; README and memo drafts | Prototype complete |
| Tue 1 Dec | Memo, README, final checks, private GitHub repository | Deliverables ready for the manual test |
| Wed 2 Dec | Full manual test and its fixes (D-52, D-53); memo and link sent | **Memo and link sent** |
| Thu 3 Dec | Deck, demo script, backup video, code walkthrough, timed rehearsal | Ready for the interview |

The live model needs billing enabled on the Gemini key before wave 3: the free tier (about five requests per minute)
is too slow for the red-team run.

## Per-task flow

```
lead ──task + requirements──▶ coder (own worktree, branch task/<id>-<slug>) ──tests green──▶ lead
lead ──▶ code-reviewer reviews the branch against spec and constitution ──findings──▶ lead
lead ──▶ the SAME coder fixes (resumed, keeps its context) ──▶ lead merges into main,
         updates requirement status in docs/spec.md ──▶ summary to the user
```

## Layout

The lead may adjust it in wave 0; after wave 0, file ownership below is binding. The rules behind it are in
`docs/design.md`, "Code structure".

```
app/
  contracts.py        shared Pydantic models (wave 0, owned by the lead)
  config.py           settings from the environment, including the "as of" date (wave 0, owned by the lead)
  text.py             normalising, the verbatim check, word counts (wave 0, owned by the lead)
  llm/                provider interface, gemini, fake, faults, data wrapping (wave 0, owned by the lead)
  ingest/             docx and xlsx readers (wave 0), asset role detection
  knowledge/          claims register, rules, product facts, freshness
  calls/              assets to calls, call cleaning and the "ignored" report
  voc/                voice-of-customer extraction and aggregation
  checks/             the deterministic checker
  weekly_email/       angles and draft, repair, second read, prompts; pipeline.py runs every step
  marketing_os/       teams config, sources, signals, approvals, run records (SQLite)
  web/                FastAPI routes and the single HTML page
  cli.py              command-line entry point: run on a folder, write the review pack
tests/
fixtures/
  redteam/            assets built by the red-team agent
```

## Phase 1 · The email engine

### Wave 0 · Foundations (lead only, sequential)

| Id | Task | Implements | Done when |
|---|---|---|---|
| W0.0 | Walk the user through `docs/spec.md` (in Spanish), adjust it, mark the requirements "approved" | all | The user has approved the spec (done 2026-11-27) |
| W0.1 | Project skeleton: `pyproject.toml`, pinned requirements, `ruff`, `pytest`, `.env.example`, README stub, empty packages with their docstrings | NFR-01 | `pytest` and `ruff` run green on an empty project |
| W0.2 | Port the LLM layer from `~/repos/lighthouse-case/deal-analyzer/app/llm/` and its retry and fallback policy; `fake` answers only recorded requests; a fault can be simulated on demand | FR-25 (model part), NFR-01 | A request through `fake` returns validated JSON; an unrecorded request fails like an outage; Gemini works when a key is present |
| W0.3 | Contracts in `app/contracts.py`: Asset, SourceInfo, ClaimsRegister (ProofPoint with limiting elements, ForbiddenRule, Vocabulary, FormatRules), ProductFact, Call, CleanCall, IgnoredItem, VoiceOfCustomer (Theme, Quote, RepIssue, Contradiction), Angle, Draft (Sentence with source refs and proof point ids), Check and CheckResult, ClaimFlag, Signal, ApprovalRequest, RunRecord, ReviewPack | — | Models import and round-trip through JSON; each has a one-line docstring |
| W0.4 | Three repository tests: `tests/test_repo_language.py` (no Spanish outside `kit/` and `fixtures/**/assets/`), `tests/test_no_kit_content.py` (no distinctive kit name, number or id, kept as a list in the test, and no run of six or more consecutive words from `kit/text/` in `app/`), `tests/test_architecture.py` (the import direction of `docs/design.md`) | NFR-04, NFR-05, NFR-06 | Each passes on the repository and fails on a planted violation |
| W0.5 | Commit, so that worktrees see everything | — | `main` has the skeleton, contracts, tests and docs |

After the wave-0 review the lead also wrote, so that wave 1 starts from one shared version of each: the docx and xlsx
readers (`app/ingest/readers.py`, FR-01), the text helpers (`app/text.py`) and the data wrapper for prompts
(`app/llm/data.py`, FR-08). Tests and shared files the coders cannot edit: `tests/conftest.py`, `config/`,
`app/config.py`, `app/contracts.py`, `app/text.py`, `app/llm/`.

### Wave 1 · Independent building blocks (4 in parallel)

| Id | Agent | Task | Implements | Owns | Done when |
|---|---|---|---|---|---|
| W1.1 | coder | Asset role detection from structure and content, the owner override, files that are not email assets, and the report of a missing brief, rules or blog post (the readers come from wave 0) | FR-01 | `app/ingest/` (readers included), its tests | Acceptance of FR-01 |
| W1.2 | coder | Turning assets into calls (export columns recognised by their values, transcript headers), call cleaning, the code layer of quarantine, and the "ignored" report; tests read the kit with the wave-0 readers | FR-05, FR-06, FR-07, FR-08 (code layer) | `app/calls/`, its tests | Acceptance of each (kit): 36 kept by segment, transcript 5 out, 32 usable, padding collapsed, planted line quarantined |
| W1.3 | coder | The deterministic checker. It takes the claims register, format rules, product facts, competitor names and the cited source texts as input; its tests build them by hand from the kit until wave 2 produces them | FR-15, FR-16, FR-17, FR-18, FR-19, FR-21, and the re-check part of FR-20 | `app/checks/`, its tests | Acceptance of each; the example draft in `docs/design.md` passes every format check |
| W1.4 | red-team | Second asset set and attack cases, without reading `app/` | FR-26 (assets), FR-08, FR-16, FR-17 (cases) | `fixtures/redteam/` | A different blog post, an edited brief (new version, a new proof point, a removed one, a changed qualifier), a rules variant and transcripts with new traps; each case names its requirement and expected outcome |

### Wave 2 · LLM steps (3 in parallel)

| Id | Agent | Task | Implements | Owns | Done when |
|---|---|---|---|---|---|
| W2.1 | coder | Knowledge compiler: brief and rules to register and format rules, product facts from the blog, freshness and owners, cache by file hash | FR-02, FR-03, FR-04, FR-31, NFR-02 (cache) | `app/knowledge/`, its tests | Acceptance of each (kit) |
| W2.2 | coder | Voice of customer: one request, verification and aggregation in code, signals from rep issues and contradictions, the model layer of quarantine | FR-08 (model flag), FR-09, FR-10, FR-11, FR-32 | `app/voc/`, its tests | Acceptance of each, with `fake` replaying a recorded response, plus one opt-in live run |
| W2.3 | coder | Angles with the first draft, repair loop, second read | FR-12, FR-13, FR-14, FR-33 | `app/weekly_email/` except `pipeline.py`, its tests | A draft that passes the checker on the kit; one repair attempt on red; a flagged paraphrased promise becomes amber |

### Wave 3 · Integration

Before the wave the lead fixes the interface W3.1 implements and W3.2 calls: the four functions of `app/weekly_email/pipeline.py`, the three of `app/marketing_os/runs.py`, the shared state file `app/marketing_os/store.py`, and two fields of `ReviewPack` (the audience and the blog sections). W3.1 and W3.2 then run in parallel; W3.3 and W3.4 start once both are merged.

| Id | Agent | Task | Implements | Owns | Done when |
|---|---|---|---|---|---|
| W3.1 | coder | Pipeline (it also builds the citable source texts from sections, kept calls and proof points), CLI (with an audience option and a command that checks a draft given as a file) and run records | FR-01 (CLI role override), FR-05 (audience option), FR-08 (removal before drafting), FR-25, FR-26, FR-34, NFR-02, NFR-03 | `app/weekly_email/pipeline.py`, `app/cli.py`, `app/marketing_os/runs.py`, the rest of `app/weekly_email/` for prompt fixes, `fixtures/recordings/` | One command produces the review pack for a folder of assets, on the kit and on the red-team set; every run is recorded |
| W3.2 | coder | Review screen and API: upload with the button's link (and the audience when it is unknown), role check, angle choice, review pack, edit and re-check, second read at approval, approval blocking, export with the owner's edits, Ask PMM requests | FR-01 (UI role override), FR-05 (audience field), FR-12 (angle choice), FR-20, FR-22, FR-23, FR-24, FR-33 (at approval), FR-34 (edits and minutes to approval) | `app/web/`, `app/marketing_os/approvals.py` (requests only); it records edits and minutes through the function W3.1 provides in `app/marketing_os/runs.py`, without editing that file | The screen in `docs/design.md` works end to end in a browser |
| W3.3 | red-team | Attack run, black box, through the CLI and the API | FR-08, FR-16, FR-17, FR-26 | `fixtures/redteam/REPORT.md` | Every case has a pass or fail with evidence; failures become tasks |
| W3.4 | case-criteria-reviewer | Phase 1 review | — | its report | Every item of D1, D2 and Q3 in `docs/case-requirements.md` is covered by a requirement and by the build |

**W3.5 · Red-team fixes (D-36).** Three tasks, run in parallel with W4.3; no two own the same file. Before the batch the
lead adds `Asset.hidden` and `Knowledge.instruction_flags` to the contracts and `carries_on` to `app/text.py`.

| Id | Agent | Task | Implements | Owns | Done when |
|---|---|---|---|---|---|
| W3.5a | coder | Checker and file recognition: more roadmap phrasings, the overdue source warning, an agenda reported as not an email asset, a call export recognised by its speaker lines | FR-17, FR-20, FR-01 | `app/checks/`, `app/ingest/roles.py` and their tests | Red-team G29, G30, X23 red; an overdue brief gives a warning that does not block; A5 and P14 as the spec says |
| W3.5b | coder | Code layer of quarantine in every document: lines addressed to whoever or whatever writes the email, text hidden in Word, the line a removed line carries on | FR-08 (code layer) | `app/calls/quarantine.py`, `app/ingest/readers.py` and their tests | Red-team D7, I6, I8 and the first half of D3 quarantined by code; no kit request changes |
| W3.5c | coder | Model layer and the rest: the knowledge step flags instructions, removal before drafting with the line carried on, hidden text shown, the closed checklist list, every reply visible, draft-file checks that leave the stored run alone, exit codes in the help; kit recordings made again | FR-08 (model layer), FR-03, FR-32, FR-26 | `app/knowledge/`, `app/voc/`, `app/weekly_email/`, `app/cli.py`, `fixtures/recordings/` and their tests | Red-team F3 to F8 pass on a live run of week-b and week-c; the kit runs offline from the new recordings |

## Phase 2 · The thin Marketing OS

Before the wave the lead adds the teams module (`app/marketing_os/teams.py`, with `Team`, `AppInfo` and `TeamsConfig`
in the contracts), three empty web modules already included by the server (`app/web/work.py`, `app/web/sources.py`,
`app/web/pages.py`), the brand configuration and the source owners (D-38, D-39), and the screens and API in
`docs/design.md`. W4.0 owns every page; W4.1 and W4.2 serve JSON and never edit a page.

| Id | Agent | Task | Implements | Owns | Done when |
|---|---|---|---|---|---|
| W4.0 | coder | Screens in the company's brand: the shell (logo, navigation, "View as"), the review screen and the inbox restyled, My work, Sources and Signals pages on the API below, plain words on every check, and the web fixes left by the red team (a very long file name, two sample folders with the same name) | NFR-07, FR-27 (screens), FR-28 (page), FR-29 (page), FR-01 (uploads) | every page under `app/web/` (`*.html`, `common.js`, `common.css`), `app/web/pages.py`, `app/web/view.py`, `app/web/folders.py`, the fonts it ships, `tests/test_web.py` and a new `tests/test_pages.py` | Every screen in `docs/design.md`, "Screens", on the kit and on a red-team set, checked in headless Chrome |
| W4.1 | coder | Teams, "View as" and My work: the JSON API | FR-27 (API) | `app/marketing_os/teams.py` (extends the lead's), `app/marketing_os/work.py`, `app/web/work.py`, their tests | A team the configuration does not give the email app does not get it (D-42); after an Ask PMM, Demand Generation's My work holds the Weekly Insights draft with "1 approval waiting on Product Marketing" (the team's name in the teams configuration) |
| W4.2 | coder | Sources and signals: every source with owner and freshness (calls and the previous email included), signals stored, routed and counted across runs, the JSON API, and the one call in the pipeline that stores each run's signals | FR-04 (every source), FR-28 (API), FR-29 | `app/marketing_os/sources.py`, `app/marketing_os/signals.py`, `app/knowledge/sources.py`, `app/web/sources.py`, that one call in `app/weekly_email/pipeline.py`, their tests | Acceptance of FR-04, FR-28 and FR-29 on the kit; a second run raises counts, not new signals |
| W4.3 | coder | Approvals: PMM inbox, approve or reject, state in SQLite | FR-24 (inbox side), FR-30 | `app/marketing_os/approvals.py` (extends W3.2), its UI part; it starts early, beside W3.5 (D-36), so it owns `app/web/` in that batch and puts its page part in a file of its own | Ask PMM, it appears for PMM, approve, the email check turns green; state survives a restart |
| W4.4 | case-criteria-reviewer | Phase 2 review | — | its report | The four OS functions in the case are each visible and real |

## Phase 3 · Deliverables (lead with the user)

| Id | Task | Done when |
|---|---|---|
| W5.1 | README: run it, run it on other assets, the real model and the `fake` backup, what is simulated | A stranger can run it in five minutes |
| W5.2 | One-page memo with the four required points | Fits one page; case-criteria-reviewer passes it |
| W5.3 | Answers to the four questions and a deck of about eight slides with speaker notes | Every sub-question in `docs/case-requirements.md` answered |
| W5.4 | Demo script and backup video | A 25-minute run-through including a live run on a new asset |
| W5.5 | Guided code walkthrough for the user, file by file, and a timed rehearsal | The user can explain every file |
| W5.6 | Send the memo and the repository link on Wednesday 2 December | Sent |

## Out of scope (say so in the memo or the deck)

Visuals, translation, the real audience in HubSpot (checklist only), a real HubSpot push (export only), real login
(configuration file), cloud deployment unless the user decides otherwise, the proof point coverage gap (told in the
memo, not computed; D-27), and the same conversation appearing in both the call export and the transcripts, which is
not detected as a duplicate (D-30).
