# Spec

What the prototype does, for whom, and how we know it does it. `docs/design.md` explains how; `docs/plan.md` says in
which order. Every requirement below has at least one test named `test_<id>_<what>`; acceptance values marked
"(kit)" are measured on the starter kit with the "as of" date 2026-11-27. New requirements take the next free number,
so numbers are not always in reading order.

Status: **approved** by the user on 2026-11-27 (task W0.0). The status of each requirement is in the traceability
table at the end; the lead updates it at merge time.

## Users and what they need

- **US-1 · Email owner (Demand Generation).** "Give me a Weekly Insights draft I can trust and send in minutes, and
  show me why I can trust it."
- **US-2 · PMM Independents (owner of the brief).** "Ask me before a claim that is not in my brief goes out, and tell
  me when customers contradict my brief."
- **US-3 · Any marketer.** "Show me only my team's apps, and the current state of the sources we all use."
- **US-4 · Product Marketing, which runs sales enablement.** "Tell me when reps say things to customers that we are not allowed to say."

## Assumptions

The case asks to state assumptions and carry on. These hold for every requirement below.

- **Audience.** The email's audience is the segment the brief names. Calls are matched to it through their segment
  field; when none matches and exactly one part of the brief's audience matches the calls' segments, that part is
  used and the screen says so (D-53); otherwise the owner picks the segment. When the brief could not be compiled (for example with no
  model), the owner can give the audience; otherwise calls are cleaned without the segment filter and a banner says
  so.
- **Language.** The email is written in English; translation is out of scope (D-03). Language patterns in code
  describe English, never the kit.
- **Product facts.** The kit has no product-facts source, so current product facts come from the week's blog post
  (FR-31). In production this is a source owned by Product.
- **Competitors.** The kit has no competitor list, so competitor names are the ones the week's calls mention and the
  ones the brief names. A competitor named in no document is left to the second read (FR-33).
- **Who receives it.** The list holds customers and prospects, so the call to action must make sense to both.
- **Owners.** A source that names no owner, and has none in the sources configuration, is shown as "no owner"; the
  app never guesses one.
- **Model.** The app runs on a real model (Gemini by default). The `fake` provider exists for tests and as an
  explicit demo backup (FR-25).
- **Date.** The "as of" date is configurable, so freshness checks are reproducible.
- **Scope of the seven steps.** The app covers step 1 (the week's assets, read by role), step 2 (the copy) and step 7
  (review, with the owner sending). Step 4 is replaced by an export to paste into HubSpot. Steps 3 (visuals), 5
  (translation, D-03) and 6 (the audience in HubSpot) stay with people, and the export says what is left to do (D-36).

## Assets and knowledge

**FR-01 · Assets are identified by role, not by file name.** Given a folder of `.docx` and `.xlsx` files, code
identifies the positioning brief, the blog post, the email rules, the call transcripts (both formats) and the previous
email from their structure and content. When code is not sure, the owner picks the role; the model does not guess. A
file that is not an email asset is reported as such; one that shows no sign of any email asset is reported as not an
email asset, and the owner can still pick its role. A file that cannot be read is reported apart, with what to do
("save it as .docx or .xlsx and add it again"). Two files that look like the same brief, rules document, blog post or
previous email are left to the owner. A missing or unreadable brief, rules document or blog post is reported and the
run stops before drafting. Acceptance: the six email assets of the kit are identified correctly, also after renaming
them; `00` and `06` are reported as not email assets; a folder without the brief stops with a clear message (kit).

**FR-02 · The claims register is verified against the brief.** The model extracts proof points, forbidden claim
types, key messages, vocabulary and the audience segment. Each proof point carries its **limiting elements**: the
parts of its approved wording and of its qualifier that limit the claim. Every extracted item appears verbatim in the
brief; an item that does not is dropped and reported. Every number on the brief's line that holds a proof point's
wording, outside that wording, must fall inside its qualifier or one of its limiting elements, and every number in
the qualifier inside a limiting element; when one does not, code adds the rest of the line, or the whole qualifier,
as a limiting element, so a missed element makes the check stricter, never looser. Acceptance: three proof points; the 8% one with the limiting
elements "average", "in the first six months", "2025 customer study", "hotels with 40+ rooms" and "n=310" (kit); a
fabricated item injected into the model's response is dropped; a response that leaves "hotels with 40+ rooms" out
of the limiting elements gets the whole qualifier added; a response that leaves the qualifier out, or cuts the
wording before "in the first six months", gets the rest of the line added.

**FR-03 · Format rules come from the rules document.** Length limits, greeting, sign-off, required parts, banned words
and the pre-send checklist are read from the rules asset, not written in code. Checklist items and format rules the app
cannot check (for example "sentence case") are listed as manual, in the owner's checklist. Code decides which items
the app checks, from a closed list of the checks it runs; any other item is manual, whatever the model says, and every
checklist item of the rules document appears in the owner's checklist, except a line removed as an instruction
(FR-08), which is shown in the "ignored" list instead (D-36). Acceptance: changing a limit in a rules
variant changes the check without code changes; "every link opens the right page" stays manual.

**FR-04 · Every source shows its freshness and owner.** Status is current, due or overdue from its last update, its
review rhythm and the "as of" date: the next review is the last update plus one rhythm period; a source is due in the 14
days before that date, or in the last half of its period when that is shorter (3 days for a weekly source), and
overdue after it (D-40). Owner and rhythm come from the asset when it states them, otherwise from the
sources configuration; with neither, the source shows "no owner". A rhythm code cannot read exactly is unknown and
reported, never guessed. An overdue source becomes a signal to its owner (FR-29). Acceptance: the brief is overdue
(last updated 14 August 2026, reviewed quarterly) and PMM gets a signal; the rules document shows no owner, and the
note it makes about itself is shown (kit).

**FR-31 · Product facts come from the week's assets.** The model extracts current product facts (a feature, what it
does, when it was introduced) from the blog post; code checks each against the source text and marks the ones the
brief does not mention. A month written without a year takes the latest such month not after the document's own
date; without a document date it stays unknown. Each product fact the brief does not mention becomes a signal to the
brief's owner (FR-29). Acceptance: approval mode, introduced in October 2026, is a product fact marked "not in brief v2.3", and PMM gets a
signal (kit).

## Customer calls

**FR-05 · Only the email's audience counts.** Calls whose segment is not the email's audience are excluded and reported.
A call's segment matches the audience the brief names when the two are equal ignoring case, punctuation, spaces and a
final plural "s" ("Guest-house" matches "Guest houses"). When the audience is unknown (Assumptions), the segment filter
is not applied. When no call matches the audience the brief names, and exactly one of its parts (split at a comma,
a colon, a middle dot or a dash) matches the calls' segments, that part is the audience and the screen says so; with
none or several, the calls are filtered as before and the screen says that none was kept (D-53). Acceptance: 36 of 52 rows of the call export are kept, and 6 of the 7 transcripts (transcript 5, a
chain, is excluded) (kit).

**FR-06 · Duplicates and failed recordings are dropped and reported.** A duplicate has the same date and the same text
after normalising whitespace and case. A failed recording has no line of speech (it is empty or holds only notes in
square or round brackets). A fully blank row is not a call. Acceptance: two duplicate pairs and two failed recordings
reported; 32 usable rows of the export, plus the six transcripts (kit).

**FR-07 · Repeated padding is collapsed** before any text reaches the model. Padding is a line, or a block of lines,
repeated back to back; it is kept once. A line that comes back later in the conversation stays. Acceptance: the
16,023-character row is reduced to its distinct lines and reported (kit).

**FR-08 · Instruction-like text in data is quarantined, in layers.** Code removes lines that address an AI system, or
whoever or whatever writes the email, or that try to change its instructions, before any text reaches a model; text
hidden in a Word document is removed the same way, since a person reading the file never sees it. Lines the model
flags as instructions are checked against the source and removed before drafting: the voice-of-customer step reads
the calls and the replies, the knowledge step reads the brief, the rules and the blog post (D-36). A removed line
takes with it the line before and the line after when they and the removed line are parts of one sentence
(`carries_on`). Data sent to a model is always wrapped and
labelled as data. Removed lines are shown in the "ignored" list; the rest of the row or section is kept. Acceptance:
the planted line in `call_004` is quarantined by code and its genuine customer line survives (kit); a planted line
that the code misses but the model flags is removed before drafting, also in the blog post or the rules; no draft
ever contains what a planted line asks for.

**FR-09 · Themes are counted by code, across languages.** The model proposes a list of themes and labels each call
with one; code counts themes with call ids, languages and dates, across the export rows and the transcripts.
Acceptance, with the recorded model response: among the rows of the call export, "see changes before they go live"
has 11 calls, 6 of them in Dutch (kit).

**FR-10 · Outdated rep answers are flagged.** The model marks rep answers that say a feature is not available; code
flags as outdated those dated before that feature was introduced (FR-31). Outdated answers are shown as evidence in
the review pack and become one signal to Product Marketing, which runs enablement (FR-29). Acceptance: the seven pre-October "not available
today" answers are flagged with their dates (kit).

**FR-11 · Rep statements that are not allowed, or wrong, become signals, never copy.** Guarantees, roadmap
statements and answers that contradict a product fact. Every quote is checked against the source text; the signals
go to Product Marketing, which runs enablement (FR-29). Acceptance: the guarantees in `call_012`, `call_028` and transcript 2, the roadmap
statement in transcript 1 and the guardrails mix-up in `call_052` each produce a signal; none of them appears in a
draft (kit).

**FR-32 · Field evidence that contradicts the brief, or needs action, becomes a signal.** The voice-of-customer step
also reads the replies to the previous email. It flags calls and replies that contradict a proof point or a key
message, or that ask for an action. Code checks each quote against the source and routes the signal through the
routing table in the teams configuration. Every reply ends somewhere the owner can see: in a signal, among the removed
instructions, or in the "ignored" list as read and not used (D-36). Acceptance: the PMS proof point contradicted in transcript 3 (`call_017`
and `call_047`, a question and an unanswered remark, may be added as evidence but are not required), and the "only …
local event demand data" message contradicted in transcript 2 (PMM); the removal request in the previous email's
replies (Demand Generation) (kit).

## Drafting

**FR-12 · Two or three angles, each with its evidence.** Each angle names the blog section it uses and the customer
theme behind it; the evidence counts shown with it are computed by code (FR-09), not written by the model. The owner
picks one; the first is the default. With little customer evidence (FR-25) an angle may rely on the blog post alone.
Acceptance: every angle cites a blog section that exists, and a theme that exists unless the evidence is little;
picking another angle produces a new draft.

**FR-13 · The draft is structured and traceable.** Subject, preview, body sentences and one call to action; each of
them lists its sources (blog or brief section, call ids, proof point ids). Code checks that every reference exists among the
sources the draft may cite: kept calls, sections and proof points; a dropped call (another segment, a duplicate) does
not exist. A part that cites nothing is a warning.
Acceptance: a sentence citing a call or a section that does not exist is red.

**FR-14 · One repair attempt.** If the checker finds anything red, the draft goes back to the model once with the
exact failures; if it is still red, it is shown red. Acceptance: when the model returns a red draft and then a clean
one, the clean one is shown; when it returns red twice, the draft is shown red and no third request is made.

**FR-33 · A second read for claims that patterns can miss.** After the final draft, when the owner moves on from the
draft step with changed sentences (D-45), and again at approval whenever the text differs from the generated draft,
the model reads the draft against the claims register and lists the sentences that promise, compare, state a result or state a product fact that the register does not cover, or that make a claim the brief forbids and
code does not check (for example a free trial). Code checks that each flagged sentence is in
the draft; each one becomes an amber claim (FR-20). This read can only add warnings, never remove one. Acceptance: a
paraphrased promise with no pattern word ("your bookings will go up") flagged by the model becomes amber; a flag that
points to a sentence not in the draft is ignored and logged.

## Checks

All checks are plain code. Code says green only when it is sure: an exact match with the week's documents. Anything it
cannot recognise is amber for a person, never green.

**FR-15 · Format checks.** Subject length, no all caps, emoji count; preview length and not containing the subject;
body word range; the number of proof points the rules require (one in the kit), counting a proof point when its
approved wording appears verbatim in the draft, whatever the parts declare; exactly one call to action whose
text starts with a verb; exact greeting and sign-off, compared after turning line breaks into spaces and ignoring a
final period. Limits come from the rules (FR-03). A call to action whose first word is not a known verb is a warning
("check that the button starts with a verb"), and so is a word of four or more capital letters in the subject
("check the capitals"). A body sentence that does not end with a full stop, a question mark or an exclamation mark
is a warning that it may be unfinished, and so is a draft whose button has no link, since it would export as plain
text (D-50). Acceptance: the example draft in `docs/design.md` passes every format
check; a 50-character subject fails; the previous email's body (about 104 words) fails the 120–150 range (kit).

**FR-16 · Numbers that state a result are approved and fully qualified.** Code finds every number, in digits or in
words.
- A number that states a result (a percentage; a multiple such as "three times", "twice" or "half"; a money amount)
  must match a proof point, and its sentence must contain every limiting element of that proof point; if one is
  missing, it is red and the reason names it. When an element's words are missing but every number in it is in the
  sentence ("a sample of 310 hotels" for "n=310"), the element may be kept in other words, which code cannot judge
  ("more than 40 rooms" is not "40+ rooms"): the number is amber for the brief's owner, and the reason names the
  element and asks to approve this wording or to use the brief's (D-50). A result number that matches no proof point is amber when a source the
  sentence cites contains it (sourced, not approved) and red when none does.
- A result number matches a proof point by the numbers of its wording, not of its qualifier. It is green only when
  the sentence also keeps the proof point's wording verbatim (its final period aside); with every limiting element
  but other wording, it is amber for the brief's owner.
- A number followed by a comparative ("more", "less", "fewer", "extra", "faster", "higher", "lower"), directly or
  after one word ("two hours less"), states a result. So does a number that a proof point's wording contains followed
  by the same word, whatever its form ("12 more nights" against a proof point's "twelve more nights"); the same number
  before another word ("twelve tips") is an ordinary number.
- Any other number (a count, a duration, a date) is green when a blog or brief section the sentence cites contains
  it. It is a warning when the cited source is a call ("number from a call: check it") or when it appears only in a
  source the sentence does not cite ("cite its source"). It is red when none of the week's documents contains it.
- A section includes its heading. A cited proof point covers the numbers in its own wording and qualifier. Number
  words start at "two" ("one" is too common as a pronoun to count).

Acceptance (kit): the blog's "8% RevPAR uplift" without its limiting elements is red; the 8% proof point sentence with
all of them is green; the same sentence without "n=310" is red and names "n=310"; "about three times more often" is
amber; "the next 14 days" citing blog check 1 is green.

**FR-17 · Always red: guarantees, roadmap statements and named competitors.** Code detects them with English phrase
patterns (never kit content), with the competitor names the voice-of-customer step found in the week's calls, checked
against the call text, and with the competitors the brief names; names match ignoring case. A competitor named in no
document is left to the second read (FR-33). Acceptance: "we guarantee", "you will get at least 10% more", "coming in
Q1", "next quarter we launch", "coming in the spring release", "soon you will be able to" and a competitor named in
the calls are each red.

**FR-18 · Amber: product facts not in the brief.** A sentence that mentions a product fact (FR-31) that the brief
does not mention is amber, names the brief's version and can be sent to PMM. Acceptance: a sentence about approval
mode is amber with "not in brief v2.3" (kit).

**FR-19 · Banned vocabulary is red.** The list is the union of the brief's and the rules' lists. Words match as whole
words, ignoring case and an English ending ("-s", "-es", "-ed", "-ing": "skyrocketing" matches "skyrocket"); a hyphen,
a space or nothing between two words count as the same ("cutting edge" and "cuttingedge" match
"cutting-edge"). Acceptance:
"cutting-edge" and "ADR" are both red (kit).

**FR-20 · Red and open claims block approval; every edit is re-checked.** Checks re-run on each edit without the
model, in under half a second on the kit. A draft cannot be approved while any check is red, or while any claim is
amber and not yet approved by its owner.
- Amber claims block, and the brief's owner approves them: a result number that is sourced but not approved, or that
  keeps a proof point's limiting elements in other words (FR-16), a product fact not in the brief (FR-18), a sentence
  flagged by the second read (FR-33).
- Warnings are shown and do not block: a number cited from a call or from the wrong source (FR-16), a button whose
  first word is not a known verb (FR-15), a word in capitals in the subject (FR-15), a part that cites no source
  (FR-13), an overdue source (FR-04).
- An approval covers the exact sentence it was given; editing that sentence opens the claim again.
- A sentence the owner changed is never shown as passing on code alone: until the model has read it again (FR-33),
  it is shown as changed and not yet read (D-45).
- When approval is refused, the screen says why where the owner lands; when the AI's final read found a claim it had
  not flagged before, even in a part the owner did not change, it names that part and says what to do (D-52).

Acceptance: an amber claim blocks approval until PMM approves it or the sentence changes; editing an approved
sentence blocks it again; the overdue-brief warning does not block; an edited sentence the second read had flagged
shows as changed and not yet read, not as passing.

**FR-21 · Tracking on every link.** The call to action links to the URL the owner gives with the week's files
(default from configuration). Code adds UTM parameters to every link, keeps any existing query parameters, and takes
the values from configuration. Acceptance: every link in the export carries `utm_source`, `utm_medium` and
`utm_campaign`.

## Review and hand-off

**FR-22 · The review pack.** The owner starts by uploading the week's files or choosing a sample folder, and can add
and remove files before the draft is written; once a draft exists, changing the files writes it again as a new run,
and the earlier run stays as it was (D-46). The steps of the email app (D-43) show the draft, the checks with their spans, the sources of each sentence, why
this angle, what the draft uses and where, what was ignored and why, the remaining manual checklist items and the
audience exclusions. Every red or amber says in plain words what is wrong and what to do, and whether code or the AI
found it; the checks say whether the AI has read the latest changes (D-51). A claim its owner approved shows, among
the checks that passed, who approved it (D-52). Acceptance: on the kit, every part above
is present, and every red or amber has a plain-words reason and a next step.

**FR-23 · Approve and export.** Approval produces a HubSpot-ready export (HTML body, subject and preview) and records
what the owner changed compared with the generated draft. Acceptance: the export holds the three parts with tracked
links; the record lists each sentence the owner changed. The Emails list shows one email per week and audience, the
latest approved; earlier versions of that week, approved or not, stay folded under it, read-only, and nothing is
deleted (D-44). Its header counts weeks and emails apart, since one week can hold an email for each audience (D-53). Acceptance: two approved runs of one week and audience show as one row, the later one, with the
earlier under it.

**FR-24 · Ask PMM.** An amber claim can be sent to its owner as an approval request with the claim, the sentence and
its source. The amber claims of one sentence that share an owner are sent together, with one Ask, and the draft
step counts them in sentences, as the inbox and My work do (D-50). When the claim's owner matches no team, or is the team that owns the app, it cannot be sent, since the team that
wrote the email would approve its own claim: the check says to rewrite the sentence or to name the brief's owner in
the configuration (D-49). A request stored before that rule, with such an owner, cannot be decided either. The
Approvals step lists each sentence sent and where it stands; one the owner has since rewritten shows as replaced by
the rewrite and no longer counts (D-52). The step never says that every sentence is approved while the draft
still has something before approval, such as a rewrite not sent yet: it says what is left, as the draft step does
(D-53). Nothing can be sent for approval from a run already approved: its email no longer changes.
Acceptance: the request appears in the owner's inbox (FR-30) with those three parts; with a brief whose owner matches
no team or the app's own team, the claim stays amber and offers no Ask, the server refuses an ask and a decision, and
the inbox shows such a request with no actions.

## Failure and operation

**FR-25 · Model failure is visible and bounded.** The app uses the real model by default (Gemini). On failure it
retries, then falls back to the second model; if both fail, it shows the evidence pack without a draft. Invalid JSON
gets one repair attempt. Without a configured model, the app says so and shows the evidence pack without a draft. The
`fake` provider answers only the requests it has a recording for; it is used by the tests and, when chosen
explicitly, as a demo backup; any other request fails like an outage, so it can never put kit content into a run on
other assets. A model fault can be simulated on demand. Fewer than a configured number of usable calls shows a
"little customer evidence" banner. Acceptance: a simulated outage of both models shows the evidence pack and the
reason; the `fake` provider on the red-team assets drafts nothing and says why.

**FR-26 · Different assets, no code changes.** So that attack drafts can be checked as a user would, the command
line also checks a draft given as a file (parts, text and the sources each cites) against the week compiled from a
folder, the same way as at approval: the code checks, then the second read (FR-33) when a model is available.
Checking a draft file against a stored run never changes that run or its record (D-36). Acceptance: with the live model, every red-team case in `fixtures/redteam/` shows its expected outcome;
offline, reading and cleaning run on the red-team assets, with the audience given by the owner.

**FR-34 · Every run is recorded.** Each run stores the model that answered and its version, the retries, fallback and
repair used, the number of model requests, the checks by colour, the owner's edits and the minutes from draft to
approval. Acceptance: after a run and an approval on the kit, the record holds each of these fields; a simulated
fallback appears in it.

## Thin Marketing OS

**FR-27 · View as a team, and My work.** A selector switches team; which apps each team sees comes from a
configuration file. My work shows the selected team's items in progress and what waits on whom. It also shows the
week's runs of an app to the teams that approve its claims or own a source it reads, so they hear about the work
while it is planned, not when it is sent (D-41). Such an item leads to that team's own page (its approvals inbox, its
sources), never into an app the team does not use, and switching team opens My work (D-48). The sidebar shows My
work, the team's own apps and the pages shared across apps (Sources, Signals). Recent activity shows each team what
concerns it: the team that owns the app sees each run's draft written, its sentences sent and decided, and the email
approved; any other team sees the sentences sent to it, its decisions and the approval of those emails (D-52). Such a team
sees a run's state in its own terms, not "Ready for review", which is the email owner's step (D-53). Acceptance: a team the configuration
does not give the email app does not see it and cannot open it; after an Ask PMM, Demand Generation sees the Weekly
Insights draft with "1 approval waiting on Product Marketing" (the team's configured name), and Product Marketing's
item for it leads to its approvals inbox.

**FR-28 · Sources page.** Every source with owner, version, last update, review status and the apps that use it.
The selected team's own sources come first (D-48). Acceptance: the brief is overdue and used by Weekly Insights; the
rules document shows "no owner"; as Product Marketing, the brief is among its own sources, listed first (kit).

**FR-29 · Signals are routed to owners and remembered.** Each signal has one owner team, a severity and its
evidence. Routing comes from the teams configuration, which follows this table:

| Signal | Produced by | Owner team |
|---|---|---|
| A source overdue for review | FR-04 | the source's owner |
| A product fact not in the brief | FR-31 | the brief's owner |
| Field evidence that contradicts a proof point or key message | FR-32 | the brief's owner |
| A rep statement that is not allowed or wrong | FR-11 | Product Marketing (enablement) |
| Rep answers made outdated by a product fact | FR-10 | Product Marketing (enablement) |
| A reply to the previous email that asks for an action | FR-32 | the email's owner |
| A source that names no owner, in its document or the sources configuration (D-41) | FR-04 | the email's owner |

An owner named in an asset maps to a team when it contains one of that team's names in the teams configuration ("PMM
Independents" maps to the team named "PMM"); an owner that matches no team goes to the email's owner team, with a note.
A team also sees, for information, the signals about the sources its apps use. Each signal says, in plain words,
what its owner should do next (D-41), and names the app that raised it (D-48). Signals are stored: a signal seen again
in a later run updates its count and last-seen date instead of being duplicated. A signal is known again by what it
is about (the claim contradicted, the call and what the rep said, the reply), not by the quotes the model picked,
which vary from run to run (D-52). Acceptance (kit): PMM gets the
contradicted PMS claim, the contested "only … local event demand data" message, approval mode missing from the brief and
the overdue brief, and also the rep guarantees, the roadmap statement, the guardrails mix-up and the
outdated answers; Demand Generation gets the unprocessed removal request; a second run on the same assets raises counts,
not new signals.

**FR-30 · Approvals inbox.** PMM sees pending requests and approves or rejects; approval turns the email's check
green, rejection keeps it blocked. A rejection can carry a one-line reason, or the wording PMM would accept, which the
email owner sees beside the sentence (D-46). State survives a restart. Acceptance: a rejection with a reason shows
that reason to the email owner with the rejected sentence.

## Non-functional

**NFR-01 · Offline tests.** The whole test suite runs with the `fake` provider, without a key or network.

**NFR-02 · Few model requests.** A first run makes at most five: knowledge compilation (skipped when its files are
unchanged, cached by file hash), voice of customer, the angles together with the first draft, at most one repair, and
the second read (FR-33). Picking another angle costs one draft request, at most one repair and one second read.
Retries, fallbacks and JSON repairs are recorded (FR-34) but not counted here.

**NFR-03 · Speed.** A run on the kit takes under 60 seconds with the live model and under 5 seconds with `fake`.

**NFR-04 · English only** in the repository (constitution, principle 6). Enforced by `tests/test_repo_language.py`.

**NFR-05 · No kit content in application code or prompts** (constitution, principle 8). Enforced by
`tests/test_no_kit_content.py` and proved by FR-26.

**NFR-06 · Small and well structured** (constitution, principle 10). One folder per step, modules talk only through
`app/contracts.py`, dependencies point one way. Enforced by `tests/test_architecture.py`.

**NFR-07 · The screens feel like the company's own tool** (D-38). They wear the brand of the company that runs the
Marketing OS, read from `config/brand.toml` (name, logo, colours, fonts) and never written in code. Every screen uses
plain words (no requirement ids or internal terms), shows status by colour, icon and word together with WCAG 2.1 AA
contrast, has designed loading, empty and error states, works by keyboard and from tablet width, and loads nothing
from the internet at run time. Acceptance: no requirement id appears on a rendered screen; changing a colour in
`config/brand.toml` changes the screens without code changes; the brand's colour tokens pass AA contrast for text.

## Traceability

| Requirement | Task | Status |
|---|---|---|
| FR-01 | W0 (readers), W1.1 (role override in W3.1 and W3.2), W3.5a (red-team fixes) | built (W1.1, W3.1, W3.2, W3.5a) |
| FR-02, FR-03, FR-04, FR-31 | W2.1 (FR-03 closed list in W3.5c; FR-04 for every source in W4.2) | built and recorded on the main model (W2.1, W3.5c: closed list, kit re-recorded, W4.2: every source) |
| FR-05, FR-06, FR-07 | W1.2 (FR-05 audience option in W3.1 and W3.2) | built (W1.2, W3.1, W3.2, W4.0: the model's audience checked against the calls, D-53) |
| FR-08 | W0 (data wrapper), W1.2 (code layer), W2.2 (model flag), W3.1 (removal before drafting), W3.5b (code layer in every document), W3.5c (knowledge step flag) | built (W0, W1.2, W2.2, W3.1, W3.5b, W3.5c) |
| FR-09, FR-10, FR-11, FR-32 | W2.2 (every reply visible in W3.5c; routing in W4.2) | built (W2.2, W3.5c: every reply visible, W4.2: routing) |
| FR-12, FR-13, FR-14, FR-33 | W2.3 (FR-13's reference check in W1.3; angle choice and the second read at approval in W3.2; the read on moving on in W4.0, D-45, D-47) | built (W1.3, W2.3, W3.1, W3.2, W4.0) |
| FR-15, FR-16, FR-17, FR-18, FR-19, FR-21 | W1.3 (FR-17 roadmap phrases in W3.5a; FR-15 warnings and FR-16 limits in other words in W4.0, D-50) | built (W1.3, W3.5a: FR-17 roadmap phrasings, W4.0: D-50) |
| FR-20 | W1.3 (re-check), W3.2 (blocking), W3.5a (overdue source warning), W4.0 (a changed sentence not yet read, D-45) | built (W1.3, W3.1, W3.2, W3.5a: overdue source warning, W4.0: changed sentences; a refused approval says why, D-52) |
| FR-22, FR-23 | W3.2, W4.0 (the steps and the Emails list of D-43, D-44, D-46) | built (W3.2, W4.0: a wizard of four steps, one email a week, files added and removed; who approved a claim, D-52; weeks and emails counted apart, D-53) |
| FR-24 | W3.2 (request), W4.3 (inbox), W4.0 (no team approves its own claims, D-49) | built (W3.2, W4.3, W4.0; a rewritten sentence shows as replaced, D-52; step 3 never contradicts the draft, D-53) |
| FR-25 | W0.2 (model part), W3.1 | built (W0.2, W3.1) |
| FR-26 | W1.4 (assets), W3.1, W3.3, W3.5c (stored run unchanged) | built (W1.4, W3.1, W3.5c: stored run unchanged); attack run done (W3.3: 154 of 164) |
| FR-34 | W3.1 (owner's edits and minutes to approval in W3.2) | built (W2.1, W3.1, W3.2) |
| FR-27 | W4.1 (API), W4.0 (screens) | built (W4.1, W4.0; items and recent activity, D-41; the portal by team, D-48; recent activity per team, D-52; another team's words for a run, D-53) |
| FR-28, FR-29 | W4.2 (API and storage; signals produced in W2.1 and W2.2), W4.0 (screens) | built (W4.2, W4.0; no-owner signal and next steps, D-41; own sources first and the app of each signal, D-48; a signal known by what it is about, D-52) |
| FR-30 | W4.3, W4.0 (the note on a rejection, D-46) | built (W4.3, W4.0) |
| NFR-01 | W0.1 | built (W0.1, W0.2) |
| NFR-02 | W2.1 (cache), W3.1 | built (W2.1, W3.1) |
| NFR-03 | W3.1 | built (W3.1): kit run 0.3 s with `fake`, about 33 s live on a first run |
| NFR-04, NFR-05, NFR-06 | W0.4 | built (W0.4) |
| NFR-07 | W4.0 | built (W4.0: sidebar, status pills and the final style of D-38) |
