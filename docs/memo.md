# Weekly Insights email · technical memo

The prototype writes the Weekly Insights draft from the week's files and hands it to the email owner with the checks
it ran on its own draft. It covers step 2, the checks of step 7 that need no HubSpot, and the part of step 1 the kit
allows (the angle from the blog post and the calls): that is where the time and the costly mistakes are. Step 4
becomes an export; visuals, translation, the audience and the send stay with people. Each claim it checks is green,
amber (it blocks until its owner approves it) or red (it must change).

## 1. Where it would break

- **Wording no pattern knows.** Code catches guarantees, roadmap statements, competitors and result numbers in
  English. "A factor of three" is left to the model's second read of the draft against the brief, which can only make
  it amber; if it misses, nothing stops it. Another language loses most code checks.
- **The brief, as the model reads it.** Code puts back a limit the model drops when it holds a number ("n=310"), not
  one without ("in Europe only"). A proof point it misses gives amber or red, never green.
- **Variance.** In 2 of 3 live runs on a red-team week, the model called a manual check ("every link opens the right
  page") one the app makes; in 1 of 3 it hid a reply posing as the CMO. Both are now rules in code. With the model
  down, there is no draft.
- **Too many ambers.** If most are harmless, PMM learns to approve without reading.
- **Told, not solved.** The 8% proof point covers hotels with 40+ rooms, yet 25 of the 36 independents in the calls
  are smaller; the app keeps the limit but does not warn that it misses most readers.

## 2. How I would test it

- **A test for every requirement**, run offline with a fake model that replays recorded answers: 1,131 tests.
- **A red team that never read the code** attacked new weeks with planted instructions and tricky claims: 164 cases,
  154 passed, each failure became a fix and a test, and none let an unapproved claim into the export as green.
- **Before production:** past weeks and the emails people approved, rerun live several times (the model varies) on
  every prompt or model change, comparing owner edits, amber rate and time to approval, which every run records.

## 3. How its claims stay within the approved messaging

The model proposes; plain code verifies. The brief becomes a closed list of proof points with their limits, banned
words and the blog post's product facts. Every sentence cites its sources. A result number must come from a proof
point and keep all its limits ("average", "first six months", "n=310"); otherwise it is red, or amber when a source
has it but the brief does not, or when a limit seems kept in other words, which only its owner can judge. Recognised
guarantees, roadmap statements and competitors are red. The second read can add amber, never clear it; a changed
sentence is read again. Amber blocks approval until the claim's owner, never the writer's team, approves that exact
sentence; an edit reopens it. Text in the files is data: a line that tries to instruct the email's writer, person or
AI, is removed before drafting and shown to the owner.

## 4. What I would change before 30 marketers depend on it

- **Sources, not copies:** the brief, product facts and competitors versioned in the shared knowledge base, each with
  an owner; apps read the current version.
- **Real sign-in** instead of the prototype's team selector ("View as"), recording who approved what.
- **The shared platform:** the model through Vertex AI, Postgres instead of SQLite, run records in BigQuery.
- **Monitoring for drift:** amber and red rates, owner edits, second-read flags, fallbacks and cost, with alerts.
- **Close the loop:** HubSpot with the real audience, approvals and signals in Slack, the tone and template as a
  skill marketers edit in Harbor.
