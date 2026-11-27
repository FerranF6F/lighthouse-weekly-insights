# Case requirements

Everything the case documents ask for, quoted from `kit/00 Case for candidate.docx` and
`kit/06 Questions for the interview.docx`. Use this as the checklist for "is the work complete?".

## The task

> "Design and prototype a simplified version of this process."

> "You do not need to cover all seven steps. Choose the ones you think are worth simplifying first, and tell us why,
> including what you decided to leave out."

> "Your prototype takes the material in the starter kit and gives the email owner something they can review and send.
> Decide for yourself what that output includes, and what the reviewer needs in order to trust it. The email owner is
> a marketer, not an engineer: show us what they see when they review your output, and what they do next."

The seven steps of today's manual process:

1. Request and brief: the email owner collects the campaign briefs for the quarter and agrees with the content team
   which blog post fits this week's email.
2. Write the copy.
3. Create visuals.
4. Build the HubSpot draft.
5. Translate.
6. Set the audience: find the right audience in HubSpot; if it doesn't exist, ask Marketing Operations to create it.
7. Review and send.

Roles (from `05`): the email owner (Demand Generation) chooses the topic and the blog, checks the copy and gives the
final send approval; **PMM Independents approves claims and proof points**.

## Deliverables

| # | Deliverable | Requirement |
|---|---|---|
| D1 | Prototype | "It runs on the starter kit, for the steps you chose, and gives the email owner something to review and send." |
| D2 | Review view | "We can see what the email owner sees when they review it." |
| D3 | README | "A short README" |
| D4 | Technical memo | "one page at most, submitted with the prototype" (content below) |
| D5 | Answers to the questions | "Bring a short deck or document with your answers to the questions" |
| D6 | Explanation | "You can explain what you simplified, what you left out and why." and "You can explain where you would use AI" |

Timing: "Send the memo and a link to your prototype at least 24 hours before the interview."

### The technical memo must say

1. Where the prototype would break.
2. How you would test it.
3. How you keep its claims within the approved messaging.
4. What you would change before 30 marketers depend on it.

## Ground rules

- "In the interview you will run your prototype yourself, on a screen-share. **It should be able to run on different
  assets too.**"
- "We value clarity over volume."
- "Using AI tools is expected. Be ready to show how you used them and where you include them."
- "If something is unclear, state your assumption and carry on."
- "Plan on about 4 to 5 hours of work. We would rather see a small, working, well-explained piece than a large one.
  If the time runs out, stop and tell us what you would do next."
- "We do not expect a polished interface, all seven steps, or production-ready code."
- "Not everything in the kit may be useful, and it may not be complete."
- "All data in this kit is synthetic and fictional."

## Context worth remembering

- Lighthouse: commercial intelligence platform, 85,000+ hospitality businesses, 35 countries.
- Marketing: about 30 people in five teams: Product Marketing (positioning, messaging, enablement), Brand and Content,
  Hospitality Research, Demand Generation (campaigns, paid, email, marketing ops, funnel), Field Marketing. Segments:
  chains and groups, independent hotels, enterprise.
- Stack: HubSpot, Salesforce (synced daily to BigQuery), BigQuery and Looker, Mixpanel, Clay, n8n (self-hosted), GCP
  (Cloud Run, GCS, Vertex AI), Python and FastAPI, Claude and Gemini, Slack and Google Workspace.
- **Marketing OS goal**, "one place where marketers start, run and track their work". It does four things:
  1. Guides marketers through a process, with the right skill at each step.
  2. Works from one shared, current knowledge base (positioning, voice of customer, product facts, brand and
     translation rules). **Each source has an owner.**
  3. Tracks work and hand-offs, so teams hear about work when it is planned, not when it is published.
  4. Flags what needs action, with recurring signals instead of one-off checks.
- AI today: marketers use Claude daily (Projects, skills, artifacts, connectors to HubSpot, Storyblok, Slack). Teams
  build and own their skills; shared skills are published in **Harbor**, the internal skill marketplace and source of
  truth for skills. An audit found close to 100 skills, projects and tools across seven teams: some overlap, some go
  stale, and **many hold static copies of briefs and style guides**.

## The four interview questions

### Q1 · Triage: where would you start?

For each of seven pain points, decide whether it needs the **Marketing OS** (a shared system), a **quick win** (a small
skill or tool change), a **process fix** (no AI needed) or is a **parked idea** (score later). Pick the top three and
say why. Say which of them you would **deliberately not use AI for**.

1. Performance dashboard numbers don't add up between sources.
2. Teams hear about content when it is published, not while it is planned.
3. Competitor lists are reviewed irregularly and by different people.
4. Claude-made assets are close to brand but not on it.
5. Several skills exist only to patch a broken event process (invoice emails, two briefing formats).
6. Email reporting numbers are copied by hand between exports and sheets.
7. Sales and Marketing both email the same hotel without knowing about each other.

Note: "The case we provided to you is not necessarily the best process to start the bigger project with."

### Q2 · Discovery: what would you ask?

A 10-minute interview with one marketer (any team you pick): the first questions you would ask, and what you would
want to know before you build anything.

### Q3 · Design: your prototype

Every sub-question must be answered:

- What triggers it?
- What data does it use?
- What does the LLM do and what is plain code?
- Where does a human review, and how do you keep that review fast?
- Which parts could a marketer change themselves (for example in a skill or a shared document), which need code that
  runs as a service, and why?
- What happens on failure or low confidence?
- Who owns each source, and how often should it be refreshed?
- What is the one thing that, if you got it wrong, would do the most damage to output quality, to the brand in front
  of customers, or to trust inside the team?

### Q4 · Build and operate

- How did you use agents to build it, and what did you deliberately do yourself?
- How would you test it?
- How do you know it is working and not just running?
- Which signals would show that quality is drifting?
- What does a 90-day monitoring setup look like?
- Where would it run, given that Harbor is the source of truth for skills and apps run on a shared project platform?
