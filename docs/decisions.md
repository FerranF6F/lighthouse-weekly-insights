# Decisions

Decisions already taken with the user (2026-11-27). Each one has a reason that can be defended in the interview.
Do not reopen a decision without asking the user; add new ones at the end with the next number.

## Product

**D-01 · The app writes the email, then checks its own draft.**
It is not a reviewer of emails written by someone else. Input: the week's assets (blog post, positioning brief, email
rules, call transcripts, previous email). Output: a ready-to-send draft *plus* the evidence the email owner needs to
trust it. Why: the case asks for "something they can review and send" and "what the reviewer needs in order to trust
it". The checks are the second half of the output, not a separate product. Analogy used with the user: a cook who
tastes the dish before it leaves the kitchen.

**D-02 · Steps covered: 1 (partly), 2, and the automatable part of 7.**
Step 1: pick the angle from this week's blog post and the evidence from calls (the campaign briefs are not in the
kit). Step 2: write the copy. Step 7: the pre-send checks that do not need HubSpot (claims, format, voice, UTM). The
send itself stays human. Why: this is where the time goes and where the damaging mistakes happen (see the previous
email and the blog's own claims).

**D-03 · Steps left out, and why.**
Step 3 visuals: no brand assets in the kit, and low risk. Step 4 HubSpot draft: no HubSpot access; replaced by an
export (HTML, subject and preview as JSON) that is ready to paste or push. Step 5 translation: no translation rules
or glossary in the kit, and a translated claim must keep its qualifier, which needs its own checks. Step 6 audience:
no contacts, lists or Sales sequences in the kit; inventing them would be faking it. The app shows the contact-policy
exclusions and the remaining manual checklist items instead.

**D-04 · A thin, real Marketing OS layer around this one app.**
No empty tiles for apps that do not exist. The layer shows the four OS functions working on kit data: the guided
process (the app itself), **Sources** (each source with owner, version, date and review status), **Signals** (things
that need action, routed to their owner) and a real **hand-off** (the PMM approval request and its inbox). Why: it
shows platform thinking without "volume", and the case values clarity over volume.

**D-05 · Apps per team, approvals per owner, sources shared.**
A "View as" selector switches between teams. Which team sees which app comes from a configuration file (in
production: Google Workspace groups and SSO). Only the owner of a source approves claims from it (PMM for the brief).
Sources are read by everyone and edited only by their owner. Why: per-team copies of the knowledge base are exactly
the "static copies" problem the audit found.

**D-06 · Built first as one app; the OS layer comes after.**
The email app is what the case grades. The OS layer is added once the app is solid, and it must fit without
rewriting the app. If time runs out, the OS layer stops where it is and the memo says what would come next.

## Engineering

**D-07 · The LLM proposes; plain code verifies.**
The LLM extracts, summarises and writes. Code counts, filters, deduplicates, applies format rules and checks claims.
Anything the LLM extracts from a source is verified against the source text. Why: counting and compliance must be
exact and repeatable; LLMs are good at language, not at arithmetic or at following a closed list every time.

**D-08 · Claims are checked against a closed list, numbers included.**
The brief is compiled into a claims register (proof points with their mandatory qualifiers, forbidden claim types,
vocabulary). Every number in a draft, in digits or words, must match a proof point and carry its qualifier.
Guarantees, roadmap statements and named competitors are always red. Product facts missing from the brief are amber
and go to PMM. Why: "Every claim matches the current positioning brief" is today a manual checklist item, and the
most damaging failure is an unapproved promise sent to thousands of hotels.

**D-09 · Few LLM calls per run.**
About three or four: compile the brief and rules (cached by file hash), extract voice of customer from all cleaned
calls in one request, propose angles and write the draft, and at most one repair. Why: cost, latency and the free
tier of the model (about five requests per minute).

**D-10 · Gemini, reusing a provider layer that already works.**
The provider interface, the Gemini provider, the offline `fake` provider, the fallback model and the simulated
faults are ported from the user's previous project (`~/repos/lighthouse-case/deal-analyzer/app/llm/` and the retry
and fallback policy in its `service.py`). The interface keeps the provider swappable (Claude would need an Anthropic
API key). Why: proven code and the user knows it. For the live demo either enable billing or keep the `fake`
provider at hand.

**D-11 · Everything in the repository is in English.**
Code, identifiers, comments, tests, commits, README, UI, prompts, docs and agent definitions. The conversation with
the user is in Spanish. Enforced by `tests/test_repo_language.py`.

**D-12 · Nothing tied to this kit.**
The app must run live on different assets. No kit sentence, number or id in application code. A second asset set,
built by the `red-team` agent without reading the code, proves it.

## Delivery

**D-13 · Private GitHub repository plus a short backup video.**
The "link to your prototype" is the repository (with README) shared with Lighthouse; the video covers a live-demo
failure. The kit stays in the repository because the app runs on it; the repository stays private.

**D-14 · A short deck (about eight slides, with speaker notes) for the four questions, plus the one-page memo.**
Built with the same pptxgenjs pipeline the user used before.

**D-15 · Repository in a plain local folder, outside any synced cloud folder**, at `~/repos/lighthouse-email`.

## Way of working

**D-16 · One session, a lead and four specialised agents, all on Opus 5.5 with extra-high effort.**
The session is the lead; `coder` agents work in parallel in their own worktrees; `code-reviewer`,
`case-criteria-reviewer` and `red-team` review and attack. Work goes in waves, contracts first. All coordination
goes through the lead; the user approves at the end of each wave. Why: parallel work where tasks are independent,
independent review, and an honest answer to "how did you use agents to build it?".

**D-17 · Light spec-driven development, without the Spec Kit tool.**
Constitution (`docs/constitution.md`) → spec with numbered requirements and acceptance criteria (`docs/spec.md`) →
design and plan → tasks that cite requirements → tests named after requirements → code. Only the lead changes the
spec, with the user's approval, before the code. Why: it gives each parallel coder an exact target, it makes review
checkable at two levels (spec covers the case; code meets the spec), and it gives a traceable story for Q4. Spec Kit's
own tooling would add dozens of template files to a repository that Lighthouse will read, against "clarity over
volume".

## Spec review with the user (W0.0, 2026-11-27)

**D-18 · Two kinds of numbers.**
A number that states a result (a percentage, a multiple such as "three times" or "half", a money amount) must be an
approved proof point with all its limiting elements. Any other number (a count, a duration, a date) must appear in the
source its sentence cites. Constitution principle 2 changed accordingly. Why: with "every number must be a proof
point", "the next 14 days" or "five checks" would be red, and an email full of false reds teaches the owner to ignore
red, like a car alarm that goes off every night.

**D-19 · Code is fail-safe, and the LLM may only add warnings.**
Patterns in code describe the language (how English writes numbers, percentages and promises), never the kit. Code
says green only on an exact match with the week's documents; anything it cannot recognise is amber for a person.
Where patterns cannot be complete (paraphrased promises, results without a percentage, instructions hidden in data),
a second LLM read flags sentences, and its flags can only raise warnings, never clear them. Why: the assets will change
in the interview; when a pattern misses, the failure must be an extra amber, not an unapproved claim sent to
thousands of hotels. The red-team asset set, built without reading the code, tests this before the interview.

**D-20 · An amber claim blocks approval until its owner approves it.**
Warnings that are not claims (an overdue source) are shown and do not block. Why: if amber could be approved without
PMM, the PMM step would be optional, and the most damaging failure would stay possible. The owner is never stuck:
removing or rewriting the sentence clears it.

**D-21 · Prompts are application code: no kit content in them.**
Examples inside prompts are invented. `tests/test_no_kit_content.py` fails if a distinctive kit name, number or id, or
any run of six or more words from the kit, shows up in `app/`. Why: the app must run on assets nobody has seen yet,
and a rule that is only remembered is not enforced.

**D-22 · Small and well structured.**
One folder per step with one entry function; shared services (ingest, knowledge, calls, voice of customer, checks)
apart from the email app (`weekly_email/`) and the OS layer (`marketing_os/`, not `os/`, which would read like
Python's own module); modules talk only through the contracts;
dependencies point one way, checked by `tests/test_architecture.py`. Constitution principle 10 changed accordingly.
Why: easy to read in an interview, and a second Marketing OS app reuses the shared services without touching them.

**D-23 · The real model by default; `fake` only for tests and as an explicit backup.**
The case gives no API and no key, and asks for real AI use, so the app runs on Gemini with the user's own key.
`fake` answers only requests it has recorded, so on other assets it fails like an outage and can never put kit
content into a run. Without a key the app says so and shows the evidence pack without a draft. A fault can be
simulated on demand for the demo. Why: tests must be offline, free, fast and repeatable; the product must be real.
In production the model is reached through Vertex AI on the shared platform.

**D-24 · Product facts come from the week's blog post.**
The kit has no product-facts source; the blog post is the published, dated description of what the product does
(for example a feature introduced in October). Facts are verified verbatim and marked when the brief does not mention
them. Why: outdated rep answers and "not in brief" claims both need current product facts. In production this is a
source owned by Product.

**D-25 · Asset roles are detected by code; the owner decides when code is unsure.**
Why: classifying a handful of very different documents does not need a model, and the worst case of a miss is one
click by the owner, not a wrong guess.

**D-26 · Angles and the first draft in one request; at most five requests per first run.**
Knowledge (only when its files change), voice of customer, angles with the first draft, at most one repair, and the
second read. Refines D-09. Why: latency, cost and the model's rate limit, while spending the one extra request on the
failure that would do the most damage.

**D-27 · The proof point coverage gap is told, not computed.**
The 8% proof point covers hotels with 40+ rooms while about two in three of the audience are smaller. Computing this
would need code that understands this kit's qualifier and its rooms column. Why: it would be tied to the kit; it is
reported in the memo and the interview as a finding of the analysis instead.

**D-28 · Every run is recorded.**
The model and its version, retries, fallback and repair, requests, checks by colour, the owner's edits and the minutes
from draft to approval. Why: without it, "how do you know it is working and not just running?" and "which signals
show drift?" have no answer from data.

## Wave 0 build (2026-11-28)

**D-29 · Four rule changes found while building wave 0, approved by the user.**
(1) Constitution principle 6: the recorded model answers in `fixtures/recordings/` are test assets, exempt from the
English rule like `kit/`, because they quote the calls. (2) Constitution principle 10: the text helpers
(`app/text.py`) join contracts, config and the LLM layer at the base, and reading, cleaning the calls and checking the
draft do not use the LLM layer at all; `tests/test_architecture.py` enforces both. (3) FR-04: the next review is the
last update plus one rhythm period; a source is due in the 14 days before that date and overdue after it. (4) FR-05:
a call's segment matches the brief's audience when the two are equal ignoring case, punctuation and a final plural
"s". Why: (1) a recording must hold the model's exact answer, or a replayed test proves nothing; (2) one meaning of
"the same text" for every step, and "the LLM only where language must be understood or written" becomes a test
instead of a promise; (3) and (4) the spec left "due" and "matches" open, and two coders would have read them
differently (a plural audience in the brief against a singular segment in the call export).

## Wave 1 review (2026-11-28)

**D-30 · Sixteen spec clarifications from the wave-1 reviews and the red team, approved by the user.**
The code reviews and the red team's notes found cases the spec left open. Each one was settled on the fail-safe side:
when code cannot be sure, amber or a warning for a person. Changed in the spec: the Assumptions (audience when the
brief could not be compiled; competitors from the calls and the brief), FR-01 (unreadable files reported apart and
treated as missing; look-alike files and files with no sign of an email asset left to the owner), FR-03 (unchecked
format rules go to the owner's checklist), FR-05 (spaces ignored; no segment filter when the audience is unknown),
FR-06 (round-bracket notes; blank rows), FR-07 (padding is repetition back to back), FR-13 (only kept calls,
sections and proof points exist; a part citing nothing is a warning), FR-16 (green needs the proof point's wording
verbatim; comparatives and numbers from a proof point's wording are results), FR-17 (competitors from the brief too,
any case), FR-19 (whole words, any case, hyphen equals space), FR-20 (two more warnings), FR-26 (a command that checks
a draft given as a file, so attacks run black-box), FR-29 (owner names map to teams through the configuration) and
FR-33 (forbidden claims code does not check). Out of scope: the same conversation in both the export and the
transcripts. Why: the most damaging failure is an unapproved claim reaching thousands of hotels as green (for example
"8% drop in occupancy" passing because the number and the qualifier matched a proof point about RevPAR); an extra
amber costs the owner one click.

**D-31 · Four adjustments to D-30, approved by the user.**
(1) FR-16: a number from a proof point's wording counts as a result only when it is followed by the same word as in
the proof point ("12 more nights" against "twelve more nights"), not anywhere in the draft. (2) FR-16: the
comparative may follow one word after the number ("two hours less"). (3) FR-19: banned words also match with an
English ending ("-s", "-es", "-ed", "-ing"). (4) FR-26: the command that checks a draft given as a file runs the same
checks as approval, the second read included when a model is available. Also worded in the spec: the capitals warning
in FR-15 (a word of four or more capital letters in the subject) and owner names that contain a team's name in
FR-29. Why: read literally, D-30's proof point rule turned every "four" or "six" in a draft into a result, the
car-alarm problem of D-18; the other three close gaps the red team found while turning D-30 into cases.

**D-32 · Wave 1 approved by the user, with one more FR-19 clarification and the checker's known limits.**
The user approved wave 1 (W1.1 roles, W1.2 calls, W1.3 checker, W1.4 red-team assets) on 2026-11-28. FR-19 now says
that a hyphen, a space or nothing between two words count as the same, so "cuttingedge" is red for "cutting-edge";
the checker matches product-fact names (FR-18) the same way. Two false reds are kept on purpose because they fail on
the safe side: "doubles as" is read as a result (an exception would also let "bookings double as demand rises"
through), and any three capital letters next to a number are read as a currency code ("ADR 120" becomes money). Known
limits, left to the second read (FR-33, D-19) and told in the memo: "a factor of three", "3:1", "a quarter more", "by
12" after a verb of change, money written with letters ("kr"), look-alike letters from other scripts, and the result
nouns of the promise pattern, which are English hotel and business vocabulary. Why: the checker went through five
review rounds, and each round found a concrete way to make an unapproved claim green; every one became a test. What
is left either fails towards amber or needs language understanding that patterns cannot give.

## Wave 2 plan (2026-11-28)

**D-33 · A safety net for the limiting elements of a proof point, approved by the user.**
FR-02 lets the model choose a proof point's limiting elements, and the checker trusts them (FR-16). The words of the
approved wording are protected anyway, because green needs the wording verbatim; the risk is the qualifier. If the
model left out an element such as "hotels with 40+ rooms", a draft could state the result without it, to an audience
the study does not cover. Code now checks that every number in the qualifier falls inside one of the limiting
elements; when one does not, it adds the whole qualifier as a limiting element. Why: a model mistake can then only make
the check stricter, never looser. Known limit: a qualifier without numbers ("hotels in Europe only") is not covered by
this net and is left to the second read (FR-33).

**D-34 · Seven spec clarifications from the wave-2 reviews, approved by the user.**
(1) FR-32: transcript 3 is required evidence that the field contradicts the PMS proof point; `call_017` (a question)
and `call_047` (an unanswered remark) are optional, because in nine live runs the model never read them as
contradictions, and a careful reader would not either. (2) FR-02 extends D-33: every number on the brief's line that
holds a proof point, outside its wording, must sit in the qualifier or a limiting element, otherwise code adds the rest
of the line; this catches a qualifier left out and a wording cut short, which D-33 alone missed. (3) FR-15 counts a
proof point when its approved wording is in the text, not because a part declares its id; a draft that cited PP1
without using it was green. (4) FR-12: with little customer evidence an angle may rely on the blog alone, as the
design's failure table already said. (5) FR-13: a draft may cite brief sections, such as the key messages. (6) FR-31:
a month without a year takes the latest such month not after the document's date. (7) FR-04: a review rhythm code
cannot read exactly is unknown and reported, never guessed ("twice a year" had been read as yearly), and the rules
acceptance no longer depends on a kit phrase. Why: each one closes a path where a model mistake or a literal reading
made a check looser, or writes down what the build already does.

**D-35 · Wave 2 approved by the user, with code safety nets for what the model leaves out.**
The user approved wave 2 (W2.1 knowledge, W2.2 voice of customer, W2.3 angles, draft, repair and second read) on
2026-11-28, with every kit recording from the main model. Three live answers to the same knowledge request differed:
one left out key messages and limits, one gave a product name as the segment, and every one put a "Source:" label and
a note for writers in the qualifier. Rather than record until an answer looked right, code now makes every omission
visible or stricter: a numeric limit not read becomes a manual checklist item written by code; a banned word keeps
the words quoted inside it and loses a trailing note in brackets, so a ban only gets wider; only a closed list of
generic source labels is removed from a qualifier, because any other label may itself be a limit; a note for writers
stays in the qualifier, because removing a sentence could drop a real limit, and the checks rely on the limiting
elements, never on the qualifier's text. Recordings are made only with the fallback model off, and a prompt changes
only together with a new recording, since a recording is filed under its request. Why: a model does not give the same
answer twice, so code cannot rely on it being complete.

**D-36 · Red-team fixes and an early start of the approvals inbox, approved by the user.**
The wave-3 red team (W3.3, 2026-11-29) ran 164 cases on new assets without reading the code: 154 passed, none let an
unapproved claim reach the export as green, and no draft did what a planted line asked. The user approved on
2026-11-29 a fix batch (W3.5) and these spec changes. (1) FR-08: code also removes lines addressed to whoever or
whatever writes the email, and text hidden in a Word document; the knowledge step flags instructions in the brief,
the rules and the blog post, checked word for word and removed before drafting like the voice-of-customer flags; a
removed line takes with it the line before when it carries on that line's sentence. Why: the red team planted lines
in the blog post and the rules that neither layer covered; the draft ignored them, but the owner was never shown
them. (2) FR-03: code decides from a closed list which checklist items the app checks, and every item of the rules
appears; why: the model marked "every link opens the right page" as checked by the app in two runs of three. (3)
FR-17's acceptance names three more roadmap phrasings; a second-read flag stays amber even when it reads as a
roadmap statement or a guarantee, because constitution principle 9 and D-19 let the second read only add amber and
its labels proved unreliable (it called a roadmap sentence a product fact). (4) FR-32: every reply to the previous
email ends somewhere the owner can see. (5) FR-26: checking a draft file against a stored run never changes that run,
so its record keeps counting only the owner's requests. (6) A scope assumption: the app covers steps 1, 2 and 7,
replaces step 4 with an export, and leaves steps 3, 5 and 6 to people. The approvals inbox (W4.3) starts in parallel
with W3.5, since it shares no file with it and the kit's demo cannot reach the export without it. Amended the same day
by the user: a removed line also takes the line after when that line carries on its sentence, since the red team's
split instruction asks for something in its second half; removing more only makes the app stricter, and every
removed line is shown.

**D-37 · Wave 3 approved by the user.**
The user approved wave 3 on 2026-11-29: the pipeline, the command line and the run records (W3.1), the review screen
and its API (W3.2), the red-team attack run (W3.3), the phase-1 case review (W3.4), the red-team fixes (W3.5a, W3.5b,
W3.5c) and the approvals inbox started early (W4.3). A live run on main of the red team's week-b and week-c sets
after the fixes caught every planted line it had missed, by code where a pattern applies and by the model's flag
otherwise, and no draft contained what a planted line asked. Left for wave 4: an upload with a very long file name
answers HTTP 500, two sample folders with the same name cannot be told apart, and the check cards show requirement
ids instead of plain words (W4.1); every source with an owner and a freshness, and signals routed to teams (W4.2).
Why: the email engine now runs end to end on assets it has never seen, and every failure the red team found is
either fixed or assigned.

**D-38 · Screens in the company's brand, from configuration, approved by the user.**
The case does not expect a polished interface; the user asked for one anyway, so that the people who read the case
recognise the tool as their own. The screens take the company's name, logo, colours and fonts from
`config/brand.toml` and `config/brand/`, read from its public website on 2026-11-29 (CSS custom properties and the
header logo). Code never names the company, both because the kit's company name may not appear in application code
(NFR-05) and because another company's brand should be a change of one file. The licensed web fonts are replaced by
free fonts of the same kind, shipped with the repository. The logo is the company's trademark and is used only in
this private repository for the case. A new task, W4.0, owns every page; W4.1 and W4.2 serve JSON (docs/design.md,
"Wave 4: screens and API"). After seeing the first version, the user asked for less of an "AI-made" look: fewer explanations,
badges and cards, compact tables for lists, a fixed checks panel, and one icon set (Lucide, ISC licence) copied
into the repository; a heavier front-end framework was ruled out, since it would add a build step and a rewrite
of every page for no gain in what the case grades. The user then asked for a left sidebar, coloured status pills, and the style
of a reference image: tabs on the review screen, collapsible check groups, an orange-tinted active app, tinted
status cards in the inbox, Open and For information tabs with a search on Signals, and summary figures with recent
activity on My work. Three parts of that image were left out because they promise what the app does not do: a
rich-text toolbar (the draft is checked and exported sentence by sentence), bulk checkboxes on signals (signals
cannot be closed yet), and links to pages that do not exist.

**D-39 · Owners of the sources whose documents name none, approved by the user.**
The call export and the call transcripts are owned by Sales enablement, and the previous email by Demand Generation,
each reviewed weekly, as stated assumptions in `config/sources.toml`. The rules document stays without an owner on
purpose: it names none, and the case's audit point is exactly that. Why: the case asks who owns each source; the app
never guesses an owner, so a person states it once in configuration, where it can be read and changed. A call export
whose newest call is more than a week old is then shown overdue: the email would be written from stale calls.

**D-40 · A shorter "due" window for sources reviewed often, approved by the user.**
A source is due in the 14 days before its next review, or in the last half of its review period when that is shorter:
3 days for a weekly source, so a weekly source is current for most of its week. Why: with a fixed 14-day window, a
weekly source (D-39) was due from the day it was updated and could never show as current, which W4.2 found while
building FR-04 for every source. Quarterly, monthly and yearly sources keep the 14-day window.

**D-41 · Four changes from the phase-2 case review, approved by the user.**
The case review of the Marketing OS layer (W4.4, 2026-11-29) found every function on a screen with real data, and two
phrases of the case only half shown. The user approved, on the condition that each change follows the case and none
goes against it. (1) FR-27: the teams that approve an app's claims or own a source it reads see its runs read-only in
My work; the case's third OS function is "teams hear about work when it is planned, not when it is published", and
before this change PMM's My work said "nothing in progress" beside three claims to approve. (2) FR-04 and D-39: the
blog post is owned by the content team, a stated assumption in `config/sources.toml`, since the case has the email
owner agree the blog with "the content team"; it has no review rhythm, because a post is published once. (3) FR-29:
a source that names no owner is a signal to the email's owner team; the case says "each source has an owner", and
its audit found "static copies of briefs and style guides", which is what the kit's rules document is. (4) FR-29:
every signal says what to do next, as every check of the draft already does; the case's fourth function is "flags
what needs action". Signal titles and source labels also use the brief's own words ("key message 2", "proof point
1"), never the ids code gives them (NFR-07).

## Demo review with the user (2026-11-30)

**D-42 · Two teams, not six, asked for by the user.** The teams configuration keeps Demand Generation, which owns
the email, and Product Marketing, which approves its claims and owns the brief. Sales enablement, Brand and Content,
Hospitality Research and Field Marketing are removed. The case itself puts enablement inside Product Marketing
("positioning, messaging, enablement"), so rep signals and the call files go to Product Marketing, and the owner name
"Sales enablement" maps to it. The blog post keeps "Content" as its owner, which now matches no team and goes to the
email's owner with a note, as FR-29 already says. FR-27's acceptance no longer names Field Marketing: a team the
configuration does not give the email app does not see it, tested with a test configuration. Why: only two teams
take part in the demo, and four more made the selector long and the story harder to follow. The "View as" selector
is restyled at the same time.

**D-43 · The email app as a wizard of four steps, with a list of approved emails, asked for by the user.** Testing the
demo, the user found the review screen mixed: every stage on one long page, the earlier stages still below the
export after approval, a click on the button inside the email preview leaving the preview with no way back, and no
way to see an approved email again. The app now shows one step at a time (Files, Draft & checks, Approvals, Approve
& export) and an Emails list of the approved emails (design, "Screens"). No "mark as sent": the send happens in
HubSpot, and the app hands the email over. The version before this change is tagged `pre-wizard`. Why: the email
owner should see where the email stands and what to do next, and find last week's email again.

**D-44 · One email per week, earlier versions kept, asked for by the user.** The Emails list showed every approved
run, so three versions of one week made three rows. It now shows one row per week and audience (the week, Monday to
Sunday, of the run's "as of" date): the latest approved email, the one that counts. An earlier approved version of
that week and a run never approved are folded under it as "Earlier versions", each saying what replaced it, and open
read-only. Nothing is deleted. Starting a new version of a week that already has an approved email says so first.
Why: an approval is a record of who approved what and when, and the owner's edits and the minutes to approval are
what the memo says to watch; deleting it would lose them. Approving is not sending (D-43), so a corrected version
before the send is allowed, and the list says which one counts.

**D-45 · A changed sentence is never shown as passing on code alone, asked for by the user.** Editing a sentence the
second read had flagged made its amber disappear: code re-checks every edit (FR-20), but the model read the new
words only at approval (FR-33), so the screen showed as passing a sentence nobody had read. Now a changed sentence is
shown as changed and not yet read by the model, never green, and moving on from the draft step runs the second read
on the changed sentences, so the owner reaches the approvals step with every amber in view. Approval still reads the
text again if it changed after that. When the model cannot run, the draft step says so and approval stays blocked,
as before. Why: principle 4, when code is not sure, amber for a person, never green.

**D-46 · A rejection says why; changing the files starts a new run, asked for by the user.** A rejection gave the
email owner nothing to act on. The claim's owner can now add a one-line reason, or the wording it would accept, and
the owner sees it beside the sentence in the draft and approvals steps, with a way to jump to it. A rejection still
stands: the sentence must be rewritten or removed, and a rewritten sentence is a new claim. In the files step the
owner can add and remove files before the draft is written; once a draft exists, changing the files writes it again
as a new run on the changed set, and the earlier run stays as it was. Why: a draft belongs to the files it was
written from; mixing new files into an old draft would make its sources untrue. PMM's inbox gets a Refresh button and
checks again when its tab comes back into view, as the approvals step does.

**D-47 · Approval always reads a changed draft again.** For D-45, a round skipped the read at approval when moving on
had already read the same texts, to save one model request. Review found the hole: the record of what was read was
keyed by the draft's texts, and a draft written again with the same texts (another angle, then back) lost its flags
but kept its reads, so a flagged sentence could be approved on code alone. Approval now reads again whenever the
text differs from the generated draft, as before D-45, and what was read is recorded per draft written, so a new
draft starts unread on screen too. Why: principles 2 and 4; one extra request is cheap next to an unapproved claim
in the export.

**D-48 · The portal follows the case's four promises, asked for by the user.** Switching team kept the page open, so
Product Marketing saw the email app read-only and Demand Generation saw "does not use Approvals"; Sources and Signals
did not say which app they belonged to. The case says the Marketing OS guides marketers through a process, works
from one shared knowledge base where each source has an owner, tracks work and hand-offs, and flags what needs action.
The sidebar now says so: My work (work and hand-offs) at the top; the team's own apps (Weekly Insights for Demand
Generation, Approvals for Product Marketing); and the pages shared across apps, Sources and Signals. A team never
enters an app it does not use: Product Marketing's item for the email leads to its approvals inbox, where it sees the
exact sentence, the claim, the reason and the source, which is what it needs to decide. Switching team opens My work.
Sources and Signals stay outside the apps, because a brief serves every app that uses it and a signal found by one
app often belongs to another team; keeping a copy per app is the static-copy problem the case describes. Each source
says which apps use it, with the team's own sources first, and each signal names the app that raised it. In the
draft step, "Read my changes now" asks for the second read without moving on (D-45), and a line says that code checks
every edit as it is typed. Why: each team sees its own tools and its own work, and the screens explain the OS the way
the case does.

**D-49 · No team approves its own claims.** After D-48, an approval request whose owner matched no team waited on
the email's own team, which no longer has the approvals inbox; before, it let the team that wrote the email approve
its own claims. When a claim's owner (the brief's owner) matches no team, or is the team that owns the app, the claim cannot be
sent for approval, and a request stored before this rule with such an owner cannot be decided: it stays amber, the check says to rewrite the sentence so that it claims only what the brief approves, or to name the
brief's owner in `config/sources.toml`, and the server refuses an ask. Signals keep their fallback to the email's
owner (FR-29), since a signal asks for action, not for approval. Why: an approval means that someone other than the
writer agreed; on the kit and on week-b the brief's owner maps to Product Marketing, so the demo is unchanged.

**D-50 · Doubts about meaning go to a person, and one sentence is one request, asked for by the user.** Testing the
demo, the user rewrote "n=310" as "a sample of 310 hotels" and could not go on: the sentence was red, as if the limit
were gone. The case asks for the qualifier ("Always include the qualifier"; "Every number needs a source and its
qualifier"), not its exact words, but whether other words keep the same limit is a judgement ("more than 40 rooms" is
not "40+ rooms"), so neither code nor the model may decide it. Now, when a limiting element's words are missing but
every number in it is in the sentence, the number is amber for the brief's owner, who approves that wording or asks
for the brief's; missing with its numbers, it stays red. The user also saw five Ask buttons in the draft step for
three cards in the inbox, because one sentence can carry two claims: the claims of one sentence that share an owner
are now sent with one Ask and counted in sentences everywhere. Two cheap code checks are added as warnings, which
block nothing: a body sentence that does not end like a sentence (a cut-off "… approval mode gi"), and a draft whose
button has no link. Why: a doubt should reach the person who owns the message instead of being an error; the owner
should see the same unit, the sentence, on every screen; and code should catch what it can catch for certain. In
production, PMM would approve an email-friendly qualifier once, kept in the brief, so it is green every week after.

**D-51 · The checks panel in three parts, and what the draft uses, asked for by the user.** Testing the demo, the user
could not tell that code checks every edit at once while the AI reads changes only when asked, and found the AI's
finding ("310 mobiles" misstates "n=310") buried under the code's gentler doubt and under a wrong label ("states a
product fact"). The draft step's checks panel now has three parts. First, the two checks and their state: code checks
are always up to date; the AI check says whether it has read the latest changes, with its button in view when it has
not. Second, one list of what stands before approval, one row per sentence, each finding marked "AI" or "Code" in
one plain line, repeated findings of one proof point merged, and the one action that applies. Third, folded, what is
worth a look and what passed. The AI's findings carry a neutral label instead of a kind the model may have chosen
wrongly. A "Used" tab lists what the draft uses (proof points, key messages, blog sections, calls) and where, next to
"Left out". No rule changes. Why: the owner should see at a glance what to do, who found it, and when the AI must
read again.

## Full manual test with the user (2026-12-02)

**D-52 · Six fixes from a full manual test, asked for by the user.** The user ran every screen on a clean store with
the real model, as Demand Generation and as Product Marketing, and found six things that read wrong; no rule
changes. My work's recent activity called a written draft "Ready for review", and showed it to Product Marketing,
which does not review the email: the event now reads "Draft written", and a team that does not own the app sees only
the sentences sent to it, its decisions and the approval of those emails. A claim its owner approved showed, among
the passed checks, only the reason it had been amber, which read as a problem: it now says who approved it. The
Approvals step still counted a rejected sentence after the owner had rewritten it and the new sentence had been
approved: a sentence no longer in the draft now shows as replaced by the rewrite and counts for nothing. At approval,
the AI's final read flagged the preview text, which every earlier read had passed ("approving them in one click" is
the approval-mode feature that the brief does not cover); approval was refused, rightly, but the screen went back to
the draft without saying why: it now says that the final read found a new claim, in which part, and what to do. The
rule stays as it is: any read may add amber, even to a part the owner did not change, because the flag was right and
the earlier reads had missed it. Last, after two runs of the kit three signals showed twice: their key was a hash of
their evidence, and the quotes the model picks vary between runs ("They show local events too." with or without "Is
that something you have?"). A signal is now known by what it is about: the claim contradicted, the call and what the
rep said, the reply. Why: the owner should be told the truth at each step, in the words that fit what happened, and
a second run should count what it sees again, as FR-29 already required. The review of these fixes found one more:
an approved run, opened again, showed the generated draft instead of the one approved; it now shows the approved
draft, rebuilt from the recorded edits, and sends nothing for approval.

**D-53 · Four more fixes from the same test, asked for by the user.** On a clean store, with no cached knowledge,
the real model read the kit's audience as "Independents, Pricing Manager", the brief's title, although the prompt asks
for the segment's name without the product; every earlier compile had answered "Independents". No call matched, so
the draft was written from the blog post alone. The screen said so and offered the audience field, but the answer
was cached, so every rerun repeated it. Code now checks the model's audience against the calls: when none matches
and exactly one part of the audience matches the calls' segments, that part is used and the screen says so; with
none or several, nothing is guessed. Second, the rewrite of D-52 left a hole: step 3 said "Every sentence is
approved." while a rewritten sentence was still to be sent, and Next stayed off; step 3 now says what is left when
the draft still blocks. Third, Product Marketing's My work still showed a Weekly Insights run as "Ready for review",
the email owner's step. Last, the Emails list's header counted its rows, one per week and audience, as weeks ("3
weeks" for three audiences in one week); it now counts weeks and emails apart. Why: the model proposes and code
verifies what it can check against the data, and a screen must never say two contradictory things.
