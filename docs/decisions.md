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

**D-15 · Repository outside the corporate OneDrive**, at `~/repos/lighthouse-email`.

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
