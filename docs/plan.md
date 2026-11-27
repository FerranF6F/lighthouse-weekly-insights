# Plan

Three phases. Phase 1 is the email engine (what the case grades), Phase 2 the thin Marketing OS layer, Phase 3 the
deliverables. Inside a phase, work goes in **waves**: tasks in the same wave are independent, own different files
and run in parallel, each in its own worktree. The user approves at the end of each wave.

Every task names the requirements of `docs/spec.md` it implements. A coder's brief is the task row plus the full text
of those requirements, the constitution and the contracts.

Status: nothing built yet (2026-11-27). The interview date is still unknown; the memo and the prototype link must be
sent at least 24 hours before it.

## Per-task flow

```
lead ──task + requirements──▶ coder (own worktree, branch task/<id>-<slug>) ──tests green──▶ lead
lead ──▶ code-reviewer reviews the branch against spec and constitution ──findings──▶ lead
lead ──▶ the SAME coder fixes (resumed, keeps its context) ──▶ lead merges into main,
         updates requirement status in docs/spec.md ──▶ summary to the user
```

## Proposed layout

The lead may adjust it in wave 0; after wave 0, file ownership below is binding.

```
app/
  contracts.py        shared Pydantic models (wave 0, owned by the lead)
  config.py           settings from the environment, including the "as of" date
  llm/                provider interface, gemini, fake, faults (ported in wave 0)
  ingest/             docx and xlsx readers, asset role detection
  knowledge/          claims register and rules from the brief and the rules document; freshness
  calls/              call cleaning and the "ignored" report
  voc/                voice-of-customer extraction and aggregation
  drafting/           angles, draft, repair loop, prompts
  checks/             the deterministic checker
  pipeline.py         runs steps 1–7 end to end
  cli.py              command-line entry point: run on a folder, write the review pack
  web/                FastAPI routes and the single HTML page
  os/                 teams config, sources, signals, approvals (SQLite)
tests/
fixtures/
  redteam/            assets built by the red-team agent
```

## Phase 1 · The email engine

### Wave 0 · Foundations (lead only, sequential)

| Id | Task | Implements | Done when |
|---|---|---|---|
| W0.0 | Walk the user through `docs/spec.md` (in Spanish), adjust it, mark the requirements "approved" | all | The user has approved the spec |
| W0.1 | Project skeleton: `pyproject.toml`, pinned requirements, `ruff`, `pytest`, `.env.example`, README stub | NFR-01 | `pytest` and `ruff` run green on an empty project |
| W0.2 | Port the LLM layer from `~/repos/lighthouse-case/deal-analyzer/app/llm/` and its retry and fallback policy | FR-25 (model part), NFR-01 | A request through the `fake` provider returns validated JSON; Gemini works when a key is present |
| W0.3 | Contracts in `app/contracts.py`: Asset, SourceInfo, ClaimsRegister (ProofPoint, ForbiddenRule, Vocabulary, FormatRules), Call, CleanCall, IgnoredItem, VoiceOfCustomer (Theme, Quote, RepIssue), Angle, Draft (Sentence with source refs and proof point ids), Check and CheckResult, Signal, ApprovalRequest, ReviewPack | — | Models import and round-trip through JSON; each has a one-line docstring |
| W0.4 | `tests/test_repo_language.py`: fails if Spanish shows up in code, docs or agent files (Spanish-only characters such as accented vowels, the n with tilde and inverted question or exclamation marks, and a short list of common Spanish words), excluding test assets in `kit/` and `fixtures/**/assets/` | NFR-04 | Passes on the repo and fails on a planted Spanish comment |
| W0.5 | Commit, so that worktrees see everything | — | `main` has the skeleton, contracts and docs |

### Wave 1 · Independent building blocks (4 in parallel)

| Id | Agent | Task | Implements | Owns | Done when |
|---|---|---|---|---|---|
| W1.1 | coder | Readers for docx and xlsx, asset role detection | FR-01 | `app/ingest/`, its tests | Acceptance of FR-01 |
| W1.2 | coder | Call cleaning and the "ignored" report | FR-05, FR-06, FR-07, FR-08 | `app/calls/`, its tests | Acceptance of each (kit): 36 kept by segment, 32 usable, padding collapsed, planted line quarantined |
| W1.3 | coder | The deterministic checker. It takes a ClaimsRegister and FormatRules as input; its tests build them by hand from the kit until wave 2 produces them | FR-15, FR-16, FR-17, FR-18, FR-19, FR-21, and the re-check part of FR-20 | `app/checks/`, its tests | Acceptance of each; the example draft in `docs/design.md` passes |
| W1.4 | red-team | Second asset set and attack cases, without reading `app/` | FR-26 (assets), FR-08, FR-16, FR-17 (cases) | `fixtures/redteam/` | A different blog post, an edited brief (new version, a new proof point, a removed one), a rules variant and transcripts with new traps; each case names its requirement and expected outcome |

### Wave 2 · LLM steps (3 in parallel)

| Id | Agent | Task | Implements | Owns | Done when |
|---|---|---|---|---|---|
| W2.1 | coder | Knowledge compiler: brief to claims register, rules to format rules, freshness, cache by file hash | FR-02, FR-03, FR-04, NFR-02 (cache) | `app/knowledge/`, its tests | Acceptance of each (kit) |
| W2.2 | coder | Voice of customer: one request, aggregation in code | FR-09, FR-10, FR-11 | `app/voc/`, its tests | Acceptance of each, with the `fake` provider replaying a recorded response, plus one opt-in live run |
| W2.3 | coder | Angles, draft and repair loop | FR-12, FR-13, FR-14 | `app/drafting/`, its tests | A draft that passes the checker on the kit; one repair attempt on red |

### Wave 3 · Integration

| Id | Agent | Task | Implements | Owns | Done when |
|---|---|---|---|---|---|
| W3.1 | coder | Pipeline and CLI | FR-25, FR-26, NFR-02, NFR-03 | `app/pipeline.py`, `app/cli.py` | One command produces the review pack for a folder of assets, on the kit and on the red-team set |
| W3.2 | coder | Review screen and API | FR-20, FR-22, FR-23, FR-24 | `app/web/` | The screen in `docs/design.md` works end to end in a browser |
| W3.3 | red-team | Attack run, black box, through the CLI and the API | FR-08, FR-16, FR-17, FR-26 | `fixtures/redteam/REPORT.md` | Every case has a pass or fail with evidence; failures become tasks |
| W3.4 | case-criteria-reviewer | Phase 1 review | — | its report | Every item of D1, D2 and Q3 in `docs/case-requirements.md` is covered by a requirement and by the build |

## Phase 2 · The thin Marketing OS

W4.1–W4.3 share the web page: before the wave the lead splits it into separate templates or scripts so that each task
owns its own file.

| Id | Agent | Task | Implements | Owns | Done when |
|---|---|---|---|---|---|
| W4.1 | coder | Teams configuration, "View as" selector, My work | FR-27 | `app/os/teams*`, its UI part | Acceptance of FR-27 |
| W4.2 | coder | Sources and Signals | FR-04 (display), FR-28, FR-29 | `app/os/sources*`, `app/os/signals*`, their UI parts | Acceptance of each (kit) |
| W4.3 | coder | Approvals: request, PMM inbox, approve or reject, state in SQLite | FR-24 (inbox side), FR-30 | `app/os/approvals*`, its UI part | Ask PMM, it appears for PMM, approve, the email check turns green; state survives a restart |
| W4.4 | case-criteria-reviewer | Phase 2 review | — | its report | The four OS functions in the case are each visible and real |

## Phase 3 · Deliverables (lead with the user)

| Id | Task | Done when |
|---|---|---|
| W5.1 | README: run it, run it on other assets, offline mode, what is simulated | A stranger can run it in five minutes |
| W5.2 | One-page memo with the four required points | Fits one page; case-criteria-reviewer passes it |
| W5.3 | Answers to the four questions and a deck of about eight slides with speaker notes | Every sub-question in `docs/case-requirements.md` answered |
| W5.4 | Demo script and backup video | A 25-minute run-through including a live run on a new asset |
| W5.5 | Guided code walkthrough for the user, file by file, and a timed rehearsal | The user can explain every file |
| W5.6 | Send the memo and the repository link at least 24 hours before the interview | Sent |

## Out of scope (say so in the memo)

Visuals, translation, the real audience in HubSpot (checklist only), a real HubSpot push (export only), real login
(configuration file), cloud deployment unless the user decides otherwise.
