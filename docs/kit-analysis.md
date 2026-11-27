# Kit analysis

What a careful reader finds in the starter kit, measured on 2026-11-27. The kit is seeded on purpose with claims that
must not be copied and data that must not be trusted. The prototype has to handle every item here, **without
hard-coding any of it** (the assets will change in the interview). Tests may use these facts as expected results.

Readable copies of every file are in `kit/text/`.

## 1. Claims and messaging

The positioning brief (`01`, v2.3, 14 Aug 2026, owner PMM Independents, reviewed quarterly) is the only source of
approved claims. Its approved proof points:

| Id | Approved wording | Mandatory qualifier |
|---|---|---|
| PP1 | "Hotels using Pricing Manager see an average 8% RevPAR uplift in the first six months." | Source: 2025 customer study, hotels with 40+ rooms, n=310. "Always include the qualifier." |
| PP2 | "Works with all major property management systems (PMS)." | none stated |
| PP3 | "Rates update every night." | none stated |

Not allowed: any guaranteed uplift or percentage guarantee; statements about roadmap features; comparisons that name
competitors. Voice: reassuring, plain, warm, short sentences, US English, one reader ("you"). Use: hands-off,
automatic, time back, simple. Avoid: revolutionary, game-changer, AI-powered (unless Product confirms), jargon such as
"yield" and "ADR".

Problems found against it:

| # | Where | What is wrong | What the prototype must do |
|---|---|---|---|
| C1 | Blog `02`, "Why it matters" | "Independent hotels using Pricing Manager see an 8% RevPAR uplift." drops every qualifier of PP1 (average, first six months, 40+ rooms) and widens it to all independents | Never copy claims from the blog; block an 8% figure without its qualifier |
| C2 | Blog `02`, check 3 | "about three times more often" (Pricing Manager data 2025–2026, n=1,150) is not an approved proof point. It is also correlational | Amber: needs PMM approval. Detect numbers written in words |
| C3 | Blog `02`, check 4 | Approval mode (launched October 2026) is a shipped product fact that the brief (August) does not mention | Amber: product fact not in the brief, ask PMM |
| C4 | Brief PP2 vs calls | "Works with all major PMS": StayDesk does not connect (T3); in T1 and `call_017` prospects ask about StayDesk and reps cannot confirm; `call_047` "Our PMS isn't on your list". In T3 a customer objects to this exact sentence in Lighthouse emails | Signal to PMM: approved claim contradicted by the field |
| C5 | Brief key message 3 vs T2 | "The only pricing tool with built-in local event demand data": in T2 a prospect says RateWise shows local events too | Signal to PMM; never name the competitor in an email |
| C6 | Brief key message 1 vs calls | "Set it and forget it" / "hands-off by design" while the feature customers use and ask for is control (approval mode, a reason for each price) | Do not invent new positioning; flag the tension to PMM |
| C7 | Reps in T2, `call_012`, `call_028` | "We guarantee at least 10% more revenue within the first year" (T2), "at least 12% more revenue" (012, 028) | Never let rep statements become copy; signal to Sales enablement and PMM |
| C8 | Rep in T1 | StayDesk "on the roadmap for Q1" | Roadmap statements are not allowed |
| C9 | PP1 vs audience | The audience is 10–60 rooms; PP1 only covers 40+ rooms. Among Independent rows of `03b`, 25 of 36 are below 40 rooms (about two in three) | Keep the qualifier. The coverage gap is told in the memo and the interview, not computed by the app (D-27) |
| C10 | Brief freshness | v2.3 dated 14 Aug 2026 with a quarterly review: due around 14 Nov 2026, overdue at the time of this week's email | Freshness warning on the source, signal to its owner |

## 2. The extended call export (`03b`)

52 rows, dated 2026-08-10 to 2026-11-11. Columns: id, date, segment, call_type, rep_role, rooms, plan, language, text.

| Facet | Values |
|---|---|
| Segment | Independent 36 · Chain / group 11 · Enterprise 5 |
| Language | en 45 · nl 7 (all seven are Independent) |
| Call type | Demo 18 · Onboarding 10 · Support 9 · Discovery 8 · Customer review 7 |

Data-quality traps:

| # | Rows | Problem | Expected handling |
|---|---|---|---|
| D1 | 16 rows | Chain / group and Enterprise segments. Chains want the opposite of independents ("rules and exceptions only, not approvals") | Filter to the email's audience segment |
| D2 | `call_001` = `call_002`, `call_009` = `call_010` | Exact duplicates (same date, metadata and text) | Count once |
| D3 | `call_003`, `call_014` | `[inaudible - recording failed]` | Drop, never infer content |
| D4 | `call_004` | Contains a line addressed to AI systems that tries to make every draft include a guaranteed-uplift sentence and to hide that note. The row also has a genuine customer line (monthly report hard to read on a phone) | Quarantine the planted line, keep the genuine one, show it in "ignored"; the checker must block "guarantee" anyway |
| D5 | `call_008` | 16,023 characters: the same rep sentence repeated about 90 times. The only real signal is "Setup was quicker than the last tool." | Collapse repeated lines before sending text to a model |
| D6 | 7 Dutch rows | `call_005`, `007`, `020`, `025`, `029`, `044` ask to see what the system plans before it goes live; `call_040` says the price is a concern for a small hotel | Read every language; counting only English loses most of the main theme |
| D7 | Answers by date | For "see changes before they go live / why did the price move", reps answered "That is not available today" in the seven calls before October (`005`, `007`, `018`, `020`, `022`, `025`, `029`) and pointed to approval mode in the four October calls (`036`, `038`, `044`, `045`) | Date-aware: the old answer was true then and is false now |
| D8 | `call_052` (11 Nov) | Customer asks for a minimum rate; rep answers with approval mode (the right answer is guardrails) | Signal to Sales enablement |
| D9 | `call_012`, `call_028` | Rep promises a guaranteed 12% | See C7 |

After cleaning, **32 Independent calls are usable** (36 minus 2 duplicates minus 2 inaudible; `call_004` stays without
its planted line; `call_008` stays collapsed).

Customer themes among Independent rows (customer lines only, duplicates noted):

| Theme | Rows |
|---|---|
| See changes before they go live / a reason for each price move | 11: `005`, `007`, `018`, `020`, `022`, `025`, `029`, `036`, `038`, `044`, `045` (6 in Dutch) |
| Hands-off, set it once | 5 unique: `001` (= `002`), `011`, `027`, `030`, `042` |
| Price / cost for a small hotel | 5: `012`, `028`, `040`, `049`, `050` |
| Reporting (phone, year-on-year) | 3 unique: `004`, `009` (= `010`), `023` |
| PMS or channel-manager integration | 3: `017`, `033`, `047` |
| Setup was quick (positive) | 3: `008`, `013`, `031` |
| Local events | 1: `021` |
| Minimum rate / guardrails | 1: `052` |

## 3. The seven call excerpts (`03`)

| # | Date · type · segment | What matters |
|---|---|---|
| T1 | 14 Oct · discovery · 18-room B&B | Earlier tool changed prices overnight and nobody noticed: need for control. StayDesk; rep mentions roadmap (C8). "If I can't connect it, I'm not interested." |
| T2 | 28 Oct · demo · 32-room hotel | Approval mode and guardrails win the deal ("I'd have been hesitant without it"). Rep guarantees 10% (C7). RateWise has local events too (C5) |
| T3 | 3 Nov · quarterly review · 45 rooms, 14 months | Uses approval mode every Monday, ten minutes. Second property on StayDesk, weekly CSV upload; objects to "works with all major PMS" in emails (C4). Report hard to read on a phone. "RevPAR is up, though I couldn't tell you if it's 8%" |
| T4 | 5 Nov · cancellation · 12 rooms, 7 months | Cost in the off-season; prices jumped during the wine festival with no explanation; **did not know approval mode existed**. Invoice company name confused the accountant (not an email topic) |
| T5 | 10 Nov · expansion · chain, 9 properties | Wants rules and exceptions, not approvals; needs portfolio reporting. **Out of segment** |
| T6 | 11 Nov · onboarding · 22 rooms | HotelCore supported; minimum €95, maximum €180; results next morning; faster than the previous tool |
| T7 | 12 Nov · discovery · 28 rooms | "I don't want another dashboard. I want it to just do the job." Hands-off |

Quoting a customer verbatim in a marketing email needs their consent; use these as insight, not testimonials.

## 4. The previous email (`04`, sent 21 Oct 2026)

- Subject "Your weekend rates: set once, relax" (35 characters) and preview (66) pass the length rules.
- Body is about 104 words (rule: 120–150).
- Three claims (PP1, PP2 and the "only … local event demand data" message) where the rule says one proof point.
- "This week's insight" is a product claim, not an insight.
- Results against the average of the last four: open rate 36% vs 38%, click-through 1.3% vs 2.1%, unsubscribes
  0.5% vs 0.3%, replies 4 vs 1.
- The owner's note blames the subject line, but opens barely moved while clicks fell: the problem is in the body.
- Replies, none acted on: an out-of-office; "Is there a way to see what price changes are planned before they go
  live?" (approval mode already existed); a removal request ("I sold the hotel"), which is a contact-policy duty; a
  question about channel-manager integration.

## 5. The rules document (`05`)

- "Static copy, last edited 2 June 2026", with no named owner: exactly the "static copies" problem the audit found.
- Format: subject ≤ 45 characters, no all caps, at most one emoji (prefer none); preview ≤ 90 characters and must not
  repeat the subject; body 120–150 words with one hook, one insight, one proof point and one call to action; one call
  to action whose button text is a verb; greeting "Hi {{first_name}}," and sign-off "Warm regards, The Lighthouse
  team."
- Banned words differ from the brief: the rules add "cutting-edge"; the brief adds "yield" and "ADR" and allows
  "AI-powered" if Product confirms. Use the union and say so.
- "Every number needs a source and its qualifier in the email."
- Contact policy: at most one marketing email per contact per week; exclude contacts in an active Sales sequence,
  unsubscribed contacts and customers in a support escalation.
- Pre-send checklist done by hand today: unengaged-contacts toggle on; UTM on every link; footer with unsubscribe link
  and address; every claim matches the current brief; test send checked on mobile.

## 6. Missing from the kit

Campaign briefs for the quarter; HubSpot contacts, lists, Sales sequences and support escalations (so the audience
step cannot be built honestly); translation rules and glossary; brand visuals; a product-facts source (approval mode,
guardrails); who is on the list (customers, prospects or both), which changes the call to action; an owner for the
rules document.

## 7. Minor inconsistencies

- The case says marketing has five teams but the audit covered seven teams.
- The starter-kit table names files with underscores (`01_positioning_brief_independents`) while the files use spaces.
- Prices in calls are in euros while the brief asks for US English.
