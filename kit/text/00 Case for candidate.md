# Case: simplify the weekly email process

| Preparation | Prepare this exercise at home. Bring a short deck or document with your answers to the questions, a prototype, and a one-page technical memo. Send the memo and a link to your prototype at least 24 hours before the interview. |
|---|---|
| Presentation | You will present your work live in a panel interview. |
| Format | Bring whatever supports your narrative: a deck, a diagram, a document, a prototype, or a combination. We value clarity over volume. |
| Questions | If anything is unclear, treat the ambiguity as part of the exercise and state your assumptions explicitly. |

All data in this kit is synthetic and fictional.

## Context

Lighthouse is a commercial intelligence platform serving 85,000+ hospitality businesses across 35 countries. We turn complex market data into actionable pricing and revenue decisions for hotels and vacation rentals.

Marketing team: About 30 people in five teams: Product Marketing (positioning, messaging, enablement), Brand and Content (brand, website, design, content), Hospitality Research (insights, thought leadership), Demand Generation (campaigns, paid, email, marketing ops, funnel) and Field Marketing (regional events). We market to three segments: chains and groups, independent hotels, and enterprise.

Tech stack: HubSpot (automation, forms, email, lead scoring) · Salesforce (CRM and system of record, synced daily to BigQuery) · BigQuery and Looker (data and funnel reporting) · Mixpanel (product usage) · Clay (enrichment) · n8n (self-hosted orchestration) · GCP (Cloud Run, GCS, Vertex AI) · Python and FastAPI · Claude and Gemini · Slack and Google Workspace.

Our goal - a marketing OS: Our goal is one place where marketers start, run and track their work. It does four things:

- Guides marketers through a process, with the right skill at each step.
- Works from one shared, current knowledge base: positioning, voice of customer, product facts, brand and translation rules. Each source has an owner.
- Tracks work and hand-offs, so teams hear about work when it is planned, not when it is published.
- Flags what needs action, with recurring signals instead of one-off checks.
What marketers care about: Generating pipeline Sales believes in. Spending less time assembling information and producing first drafts, and more time on ideas and judgment. Knowing which accounts and segments to focus on this week. Assets that are on brand and on message without a long review cycle. Knowing what Sales is hearing from customers. Being able to show which campaigns worked.

How marketing works with AI today:

- Marketers use Claude every day: Projects, skills and artifacts, with connectors to tools such as HubSpot, Storyblok and Slack.
- Teams build and own their skills. Shared skills are published in Harbor, our internal skill marketplace and the source of truth for skills.
- An audit found close to 100 skills, projects and tools across seven teams. Some overlap, some go stale, and many hold static copies of briefs and style guides.

### Key concepts

You don't need to be a marketing expert for this role, but you will need to learn the domain quickly. These are the terms you will hear most.

| Concept | What it means here |
|---|---|
| MQL / SQL | MQL: a lead with enough interest and fit to pass to Sales. SQL: a lead Sales has accepted as an opportunity. SQLs and the revenue they close are how Marketing is measured. |
| Attribution | Sourced (the channel or campaign that created the lead) versus influenced (the campaigns that touched it before the deal). Hard to get right, and we are investing in it. |
| Campaign and assets | A coordinated push to an audience across email, paid, web, events and sales outreach, with a message, assets (blogs, webinars, case studies, emails, decks, one-pagers) and a goal. Sales uses many of these assets with prospects. |
| Positioning, messaging, brand | What we say about each product, to whom, and why it is different, plus how we look and sound. Everything customer-facing must follow both. |
| Signals | Evidence an account is ready to talk: a website visit, product usage, an event attended, a form fill, a market change in a hotel's city. |
| Contact policy | How often, and by whom, a contact can be emailed. When Sales, Marketing and automated tools email the same contact without knowing about each other, people stop reading. |

## The business case

Our main goal is a marketing OS, one platform to support marketing with their work.

One of the domains that need to fit in the Marketing OS is email marketing. Marketing at Lighthouse sends a Weekly Insights email to independent hotels. Today one person creates it by hand, in seven steps:

- Request and brief: the email owner collects the campaign briefs for the quarter and agrees with the content team which blog post fits this week's email
- Write the copy
- Create visuals
- Build the HubSpot draft
- Translate
- Set the audience: find the right audience in HubSpot; if it doesn't exist, ask Marketing Operations to create it
- Review and send
A marketer in Demand Generation owns the email. Other teams own some of the inputs. Many people at Lighthouse talk to customers every day, in different places.

## The task

Design and prototype a simplified version of this process.

You do not need to cover all seven steps. Choose the ones you think are worth simplifying first, and tell us why, including what you decided to leave out.

Your prototype takes the material in the starter kit and gives the email owner something they can review and send. Decide for yourself what that output includes, and what the reviewer needs in order to trust it. The email owner is a marketer, not an engineer: show us what they see when they review your output, and what they do next.

Also prepare a technical memo: one page at most, submitted with the prototype. Tell us where your prototype would break, how you would test it, how you keep its claims within our approved messaging, and what you would change before 30 marketers depend on it.

## Starter kit

| File | What it is |
|---|---|
| 01_positioning_brief_independents | Messaging document for Independents |
| 02_blog_post | The blog post this week's email is based on |
| 03_call_transcripts | Excerpts from recent customer and prospect calls |
| 03b_call_transcripts_extended | A larger export of calls (id, date, segment, call type, rep role, rooms, plan, language, text) |
| 04_previous_weekly_email | The Weekly Insights email sent three weeks ago, with results and replies |
| 05_email_rules_and_checklist | Writing rules, contact policy, pre-send checklist |
| 06_questions | The four questions for the interview, plus a list of pain points |

Not everything in the kit may be useful, and it may not be complete.

## Time and what good enough looks like

Plan on about 4 to 5 hours of work.. We would rather see a small, working, well-explained piece than a large one. If the time runs out, stop and tell us what you would do next.

Good enough looks like this:

- It runs on the starter kit, for the steps you chose, and gives the email owner something to review and send.
- We can see what the email owner sees when they review it.
- A short README, a one-page technical memo and answers to the questions.
- You can explain what you simplified, what you left out and why.
- You can explain where you would use AI
We do not expect a polished interface, all seven steps, or production-ready code.

## Ground rules

- In the interview you will run your prototype yourself, on a screen-share. It should be able to run on different assets too.
- We value clarity over volume.
- Using AI tools is expected. Be ready to show how you used them and where you include them.
- If something is unclear, state your assumption and carry on.
