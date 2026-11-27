# Design

How the prototype works. `docs/spec.md` says what it must do, `docs/decisions.md` says why, and `docs/plan.md` says
in which order it is built.

## In one sentence

The email owner drops in the week's assets and presses **Generate**. The app writes the Weekly Insights draft and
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
| 1 | Read the assets | Code | Text by section (docx) and rows (xlsx), each with its file name, title and dates |
| 2 | Compile the knowledge | LLM proposes, code verifies | Claims register from the brief; format and vocabulary rules from the rules document; freshness of each source |
| 3 | Clean the calls | Code | Usable calls plus an "ignored, and why" report |
| 4 | Voice of customer | LLM extracts, code counts | Themes with call ids, quotes (original language and English), outdated rep answers, rep claims to flag |
| 5 | Choose the angle | LLM proposes, owner picks | Two or three angles, each tied to the blog section and to evidence counts |
| 6 | Write the draft | LLM | Subject, preview, body and call to action; every sentence tagged with its source and the proof point ids it uses |
| 7 | Check the draft | Code (one LLM repair at most) | Green / amber / red checks with the exact span and the reason |
| 8 | Review screen | Code | What the owner sees and does (below) |

### Step 1 · Read the assets
Readers for `.docx` (paragraphs with heading levels, lists, tables) and `.xlsx` (header row plus records). Assets are
identified by role (brief, blog post, rules, calls, previous email), not by file name. Unknown structure is reported,
not guessed.

### Step 2 · Compile the knowledge
The LLM turns the brief into a structured register: proof points with their mandatory qualifier, forbidden claim
types, key messages, voice (use and avoid words), version, date, owner and review rhythm. The rules document becomes
format rules (limits, greeting, sign-off, banned words, required parts) and the pre-send checklist. **Every extracted
item is checked to appear verbatim in its source**; anything that does not is dropped and reported. Results are
cached by file hash, so the same brief is compiled once. Freshness is computed against a configurable "as of" date
(for example: last updated 14 Aug, quarterly review, so overdue in late November).

### Step 3 · Clean the calls
Deterministic: keep the segment of the email's audience; drop exact duplicates; drop empty or failed recordings;
collapse runs of identical lines; quarantine lines that look like instructions to an AI system (they never reach the
model and are shown to the reviewer). Each dropped or changed item goes to the "ignored" report with its reason.

### Step 4 · Voice of customer
One LLM request with all cleaned calls, each wrapped and labelled as data. For each call: the customer's need, a
short quote in the original language with an English translation, whether the rep's answer is outdated given current
product facts, and whether the rep made a claim that is not allowed. Code then aggregates counts per theme, by
language and by date, and turns rep problems into signals.

### Step 5 · Choose the angle
The LLM proposes two or three angles that connect a section of the blog post with the strongest customer evidence,
each with a one-line rationale. The owner picks one; the first is the default.

### Step 6 · Write the draft
The LLM writes within the rules and may only use proof points from the register, citing them by id. The response is
JSON: subject, preview, body sentences (each with source references and proof point ids) and the call to action.

### Step 7 · Check the draft
Plain code, run after every generation and after every edit by the owner:

- **Format**: subject length, no all caps, emoji count; preview length and not repeating the subject; body word
  count; one call to action whose text starts with a verb; exact greeting and sign-off.
- **Vocabulary**: banned words from the brief and the rules (union).
- **Numbers**: every number, in digits or in words ("three times", "twice", "half"), must match a proof point and the
  sentence must contain that proof point's qualifier. Otherwise red (no match) or amber (a sourced number that is
  not approved).
- **Always red**: guarantees and promises of results, roadmap or future-feature statements, named competitors.
- **Amber**: product facts used in the draft that are not in the brief; any source that is overdue for review.
- **Links**: UTM parameters added to every link by code.

If anything is red, the draft goes back to the LLM once with the exact failures. If it is still red, it is shown red.
Nothing is hidden and nothing red can be approved.

### Step 8 · The review screen

```
DRAFT · Weekly Insights · Independents                      as of 2026-11-27
Subject: Ten minutes each Monday, rates on track       39/45 ✅
Preview: Five quick checks that catch most pricing mistakes.   51/90 ✅

Hi {{first_name}},
Ten minutes each Monday keeps your rates on track.
This week's insight: start with the next 14 days. ...
Want to see changes before they go live? Approval mode shows each suggested
rate with its reason, and you approve it with one click.
Hotels using Pricing Manager see an average 8% RevPAR uplift in the first
six months (2025 customer study, hotels with 40+ rooms).
[Read the five checks]
Warm regards,
The Lighthouse team

CHECKS
✅ 127 words (120–150) · one button, starts with a verb · greeting and sign-off
✅ "8% RevPAR…" matches proof point PP1 and carries its qualifier
   (the blog stated it without the qualifier: not copied)
⚠️ "Approval mode" is not in brief v2.3          [Ask PMM]
⚠️ Brief v2.3 is overdue for its quarterly review (owner: PMM)

WHY THIS ANGLE
11 customer calls ask to see changes before they go live (6 in Dutch).
Blog check 1 and check 4.

IGNORED, AND WHY
16 calls from other segments · 2 duplicates · 2 failed recordings
· 1 line addressed to AI systems (quarantined) · 1 call collapsed from 16,023 characters

STILL MANUAL BEFORE SENDING
[ ] Unengaged-contacts toggle   [ ] Footer present   [ ] Mobile test send
Audience: standard Independents list minus active Sales sequences,
unsubscribed contacts and support escalations.

[Approve and export]   [Edit]   [Ask PMM]
```

What keeps the review fast: one screen; every sentence traceable to its source; checks re-run instantly on edit
(they are code); amber items come with a ready-made request for their owner; nothing the owner must hunt for.

What the owner does next: edits if needed, sends the PMM request for amber claims, and once nothing is red or
pending, approves. Approval produces the HubSpot-ready export and records what the owner changed (used later to
measure whether the app is working).

## The thin Marketing OS layer

Four screens on top of the app, all fed by real kit data:

- **My work**: what is in progress for the selected team, and what waits on whom.
- **Sources**: each source with owner, version, last update, review rhythm and status, and which apps use it. On the
  kit: the brief is overdue; the rules document is a static copy with no owner.
- **Signals**: things that need action, routed to their owner. On the kit: to PMM, the approved PMS claim contradicted
  by customers, the "only … local event data" message contradicted by a prospect, approval mode missing from the
  brief, the proof point that covers only 40+ room hotels; to Sales enablement, reps promising guarantees and a rep
  confusing approval mode with guardrails; to Demand Generation, a removal request in the previous email's replies.
- **Approvals**: the PMM inbox. A request from the email app shows the claim, the sentence and the source; PMM
  approves or rejects; the email's check turns green or stays blocked.

A "View as" selector switches team. `teams.yaml` (name may change in wave 0) says which apps each team sees and which
sources each team owns. Example: Demand Generation sees the email app; PMM sees approvals and its sources; Field
Marketing does not see the email app.

```
┌─ Marketing OS ──────────────────────────── View as: [Demand Generation ▾] ─┐
│ My work │ Weekly Insights │ Sources │ Signals (2)                          │
├────────────────────────────────────────────────────────────────────────────┤
│ THIS WEEK                                                                  │
│ ✉ Weekly Insights · Independents   Draft ready · 1 approval waiting on PMM │
│ SIGNALS FOR YOU                                                            │
│ 🔴 1 removal request not processed (reply to the 21 Oct email)             │
│ 🟠 The brief your email uses is overdue for review (owner: PMM)            │
└────────────────────────────────────────────────────────────────────────────┘
```

## Failure and low confidence

| Situation | Behaviour |
|---|---|
| Model unavailable or slow | Retry, then fall back to the second model; if both fail, show the evidence pack without a draft |
| Model returns invalid JSON | One repair attempt with the validation error, then fail visibly |
| Few usable calls | Banner "little customer evidence"; the angle relies on the blog post only |
| A source is overdue | Banner on the source and a signal to its owner |
| Blog contradicts the brief | The brief wins; the sentence is amber and PMM is asked |
| Instruction-like text in data | Quarantined, shown in "ignored", never sent to the model |
| Unknown asset structure | Reported as such; nothing guessed |

## Production shape (for Q3 and Q4)

- What a marketer can change: the skill that holds tone guidance, angle preferences and the email template, published
  in Harbor; the source documents themselves, through their owners.
- What needs a service: the checker, the claims register and its verification, call cleaning, the approval workflow
  and the connections to HubSpot and Slack. They run on the shared project platform (Cloud Run), triggered weekly
  (for example by n8n), with run logs in BigQuery for monitoring.
- The brief stops being a copied document and becomes a versioned register with an owner; apps read the current
  version instead of holding copies.
