# Questions for the interview

Prepare answers to the four questions below. There is no single right answer. We want to see how you prioritize, and where you think AI helps and where it adds noise.

## 1. Triage: where would you start?

The case provided to you contains a specific process to build as a prototype. The goal is to build a marketing OS that holds all the processes and signals. The case we provided to you is not necessarily the best process to start the bigger project with. Below are seven pain points we've heard from marketing teams. For each, decide whether it needs the Marketing OS (a shared system), a quick win (a small skill or tool change), a process fix (no AI needed), or a parked idea (score later). Pick your top three and say why. Say which of them you would deliberately not use AI for.

- Performance dashboard numbers don't add up between sources.
- Teams hear about content when it is published, not while it is planned.
- Competitor lists are reviewed irregularly and by different people.
- Claude-made assets are close to brand but not on it.
- Several skills exist only to patch a broken event process (invoice emails, two briefing formats).
- Email reporting numbers are copied by hand between exports and sheets.
- Sales and Marketing both email the same hotel without knowing about each other.

## 2. Discovery: what would you ask?

Imagine there is an interview where you will meet one of our marketers (you can pick from which team) for about 10 minutes. You will need to find out what they need. Prepare the first questions you would ask, and what you would want to know before you build anything.

## 3. Design: your prototype

Walk us through your prototype of the selected process. What triggers it? What data does it use? What does the LLM do and what is plain code? Where does a human review, and how do you keep that review fast? Say which parts a marketer could change themselves, for example in a skill or a shared document, and which parts need code that runs as a service, and why? What happens on failure or low confidence? Who owns each source, and how often should it be refreshed? What is the one thing that, if you got it wrong, would do the most damage to output quality, to our brand in front of customers, or to trust inside the team?

## 4. Build and operate

How did you use agents to build it, and what did you deliberately do yourself? How would you test it? How do you know it is working and not just running? Which signals would show that quality is drifting? What does a 90-day monitoring setup look like? Where would it run, given that Harbor is our source of truth for skills and apps run on a shared project platform?
