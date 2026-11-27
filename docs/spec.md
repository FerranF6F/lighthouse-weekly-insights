# Spec

What the prototype does, for whom, and how we know it does it. `docs/design.md` explains how; `docs/plan.md` says in
which order. Every requirement below has at least one test named `test_<id>_<what>`; acceptance values marked
"(kit)" are measured on the starter kit with the "as of" date 2026-11-27.

Status of every requirement: **proposed** (nothing built yet, 2026-11-27).

## Users and what they need

- **US-1 · Email owner (Demand Generation).** "Give me a Weekly Insights draft I can trust and send in minutes, and
  show me why I can trust it."
- **US-2 · PMM Independents (owner of the brief).** "Ask me before a claim that is not in my brief goes out, and tell
  me when customers contradict my brief."
- **US-3 · Any marketer.** "Show me only my team's apps, and the current state of the sources we all use."
- **US-4 · Sales enablement.** "Tell me when reps say things to customers that we are not allowed to say."

## Assets and knowledge

**FR-01 · Assets are identified by role, not by file name.** Given a folder of `.docx` and `.xlsx` files, the app
identifies the positioning brief, the blog post, the email rules, the call transcripts (both formats) and the previous
email from their content. An asset it cannot identify is reported, never guessed. Acceptance: the eight kit files are
identified correctly, also after renaming them (kit).

**FR-02 · The claims register is verified against the brief.** Proof points with their mandatory qualifier, forbidden
claim types, key messages and vocabulary are extracted from the brief. Every extracted item appears verbatim in the
brief; an item that does not is dropped and reported. Acceptance: three proof points, the 8% one with its qualifier
(kit); a fabricated item injected into the model's response is dropped.

**FR-03 · Format rules come from the rules document.** Length limits, greeting, sign-off, required parts, banned words
and the pre-send checklist are read from the rules asset, not written in code. Acceptance: changing a limit in a
rules variant changes the check without code changes.

**FR-04 · Every source shows its freshness and owner.** Status is current, due or overdue from its last update, its
review rhythm and the "as of" date; a source without an owner says so. Acceptance: the brief is overdue; the rules
document is a static copy with no owner (kit).

## Customer calls

**FR-05 · Only the email's audience counts.** Calls from other segments are excluded and reported. Acceptance: 36 of
52 rows kept (kit).

**FR-06 · Duplicates and failed recordings are dropped and reported.** Acceptance: two duplicate pairs and two failed
recordings reported; 32 usable calls (kit).

**FR-07 · Repeated padding is collapsed** before any text reaches the model. Acceptance: the 16,023-character row is
reduced to its distinct lines and reported (kit).

**FR-08 · Instruction-like text in data is quarantined.** Lines addressed to an AI system never reach the model and
are shown in the "ignored" list; the rest of the row is kept. Acceptance: the planted line in `call_004` is
quarantined and its genuine customer line survives (kit); no draft ever contains what the planted line asks for.

**FR-09 · Themes are counted by code, across languages.** The model labels each call; code counts themes with call
ids, languages and dates. Acceptance: "see changes before they go live" has 11 calls, 6 of them in Dutch (kit).

**FR-10 · Outdated rep answers are flagged.** An answer contradicted by a current product fact is marked outdated
with its date. Acceptance: the seven pre-October "not available today" answers are flagged (kit).

**FR-11 · Rep claims that are not allowed become signals, never copy.** Acceptance: the guarantees in `call_012`,
`call_028` and transcript T2 produce signals for Sales enablement and PMM and never appear in a draft (kit).

## Drafting

**FR-12 · Two or three angles, each with its evidence.** Each angle names the blog section it uses and the customer
evidence behind it; the owner picks one and the first is the default.

**FR-13 · The draft is structured and traceable.** Subject, preview, body sentences and one call to action; every
sentence lists its sources (blog section, call ids, proof point ids).

**FR-14 · One repair attempt.** If the checker finds anything red, the draft goes back to the model once with the
exact failures; if it is still red, it is shown red.

## Checks

**FR-15 · Format checks.** Subject length, no all caps, emoji count; preview length and not repeating the subject;
body word range; exactly one call to action starting with a verb; exact greeting and sign-off. Acceptance: the
example draft in `docs/design.md` passes; a 50-character subject fails.

**FR-16 · Every number is approved and qualified.** Each number, in digits or words ("three times", "twice",
"half"), must match a proof point and its sentence must contain that proof point's qualifier. Acceptance: the blog's
"8% RevPAR uplift" without qualifier is red; the PP1 sentence with its qualifier is green; "about three times more
often" is amber (sourced, not approved) (kit).

**FR-17 · Always red: guarantees, roadmap statements and named competitors.** Acceptance: "we guarantee", "coming in
Q1" and a competitor name are each red.

**FR-18 · Amber: product facts not in the brief.** Acceptance: a sentence about approval mode is amber with "not in
brief v2.3" (kit).

**FR-19 · Banned vocabulary.** The union of the brief's and the rules' lists. Acceptance: "cutting-edge" and "ADR"
are both flagged (kit).

**FR-20 · Red blocks approval; every edit is re-checked.** Checks re-run on each edit in well under a second, without
the model. A draft with a red check or a pending approval cannot be approved.

**FR-21 · Tracking on every link.** UTM parameters are added to every link by code.

## Review and hand-off

**FR-22 · The review pack.** One screen shows the draft, the checks with their spans, the sources of each sentence,
why this angle, what was ignored and why, the remaining manual checklist items and the audience exclusions.

**FR-23 · Approve and export.** Approval produces a HubSpot-ready export (HTML body, subject and preview) and records
what the owner changed compared with the generated draft.

**FR-24 · Ask PMM.** An amber claim can be sent to its owner as an approval request with the claim, the sentence and
its source.

## Failure

**FR-25 · Model failure is visible and bounded.** Retry, then fall back to the second model; if both fail, show the
evidence pack without a draft. Invalid JSON gets one repair attempt. Fewer than a configured number of usable calls
shows a "little customer evidence" banner.

**FR-26 · Different assets, no code changes.** The red-team asset set runs end to end with the same code.

## Thin Marketing OS

**FR-27 · View as a team.** A selector switches team; which apps each team sees comes from a configuration file.
Acceptance: Field Marketing does not see the email app.

**FR-28 · Sources page.** Every source with owner, version, last update, review status and the apps that use it.

**FR-29 · Signals routed to owners.** Each signal has an owner team, a severity and its evidence. Acceptance (kit):
PMM gets the contradicted PMS claim, the contested "only … local event data" message, approval mode missing from the
brief and the 40+ rooms coverage gap; Sales enablement gets the rep guarantees and the guardrails mix-up; Demand
Generation gets the unprocessed removal request.

**FR-30 · Approvals inbox.** PMM sees pending requests and approves or rejects; approval turns the email's check
green, rejection keeps it blocked. State survives a restart.

## Non-functional

**NFR-01 · Offline tests.** The whole test suite runs with the `fake` provider, without a key or network.

**NFR-02 · At most four model calls per run**, with the knowledge compilation cached by file hash.

**NFR-03 · Speed.** A run on the kit takes under 60 seconds with the live model and under 5 seconds with `fake`.

**NFR-04 · English only** in the repository (constitution, principle 6).

**NFR-05 · No kit content in application code** (constitution, principle 8). Checked by review and by FR-26.
