What you're building
Authenticated, multi-user platform: a Next.js frontend with Better Auth where users sign in and upload medical billing PDFs, each seeing only their own jobs and results.
Agent-led pipeline: async extraction driven by tools and prompts you control; no black-box orchestration stacks.
Docker Compose stack: frontend + auth + API + worker + Postgres that reviewers can boot with one command.
The assignment is structured as milestones (vertical slices). The authenticated backend and the extraction agent behind it are the required core; reliability hardening and frontend polish are stretch. Full details are in ASSIGNMENT.md.

What we're looking for
A clean, well-layered backend with sound auth, data isolation, and identity handled correctly across the API and worker.
Thoughtful agent and tool design on a real messy-document problem: how it reads an unseen document, handles ambiguity, and signals uncertainty.
Code you'd happily hand another engineer, with tests, and a stack that runs end to end from one docker compose up.
Product and design judgment: treat the starter as scaffolding and build the system you think should exist.
We care about thoughtful design more than ticking every box.

Time & submission
You have up to one week from receiving this email. Most candidates spend 4–6 focused days; submit by end of the seventh day.

Please reply with your completed work as a zipped Git repository, including your hand-written design write-up at docs/design.md and a root AGENTS.md.

The starter is a git repository — please commit incrementally as you work and submit with your .git history intact (don't squash to one commit). We read it as part of understanding how you build.

Also share a Paxel report for the project so we can see how you used AI; paste the URL into docs/design.md.

 
 
OpenAI API in the starter
The starter already includes an OpenAI API key for this assignment. Keep calls modest and do what you can offline first so we do not chew through the budget for this exercise. Pick a model from the gpt-5.4 family that matches the job: gpt-5.4, gpt-5.4-mini, or gpt-5.4-nano. Do not use gpt-5.4-pro (or any "-pro" variant in that line).

Shortlisted candidates may be invited to a debrief call (technical round) to walk through their design, so build what you understand and can explain.

Before you write a line of code, read README.md, ASSIGNMENT.md, and all files under docs/. Make sure you understand the isolation model and the domain before building; for extraction, work through the sample PDFs against the ground truth. How well you understand the problem shows up directly in the result.
 
 