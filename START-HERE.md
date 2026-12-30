# QueryProof: start here

An AI data analyst that checks its own answers. AI can write a query that runs perfectly and still returns the wrong number. QueryProof catches that, shows why, and says when it can't answer.

## What's in this folder

| File | What it's for |
|---|---|
| `prototype/queryproof-prototype.html` | Open it in a browser. A working version to copy: layout, words, checks and features. |
| `docs/SPEC.md` | What to build: features, rules, API, data, security, testing |
| `docs/DESIGN.md` | How it looks and speaks |
| `docs/DEMO.md` | What to show an interviewer, in 90 seconds |
| `docs/OPEN-QUESTIONS.md` | Decisions Palash still has to make. Each has a default. |
| `docs/adr/` | Decisions that are hard to undo, and why |
| `GLOSSARY.md` | One meaning per word. Use these names in code. |
| `AGENTS.md` | Rules for the coding agent |
| `.scratch/queryproof/issues/` | 16 tickets |

Build in this order: 01 to 06, 14, 15, 07 to 11, 16, 12, 13.

## How to run it in VS Code

1. Open this folder in VS Code and run `git init`.
2. Answer `docs/OPEN-QUESTIONS.md`, or accept every default.
3. Start your coding agent and paste:

> Read AGENTS.md, GLOSSARY.md, docs/SPEC.md, docs/DESIGN.md and docs/adr. Open prototype/queryproof-prototype.html to see the target. Then do ticket 01 only. Tell me your plan in five lines before you write code. Stop when its acceptance criteria pass and show me how to check them myself.

4. For every later ticket, start a **fresh chat** and paste:

> Read AGENTS.md, GLOSSARY.md, docs/SPEC.md and docs/DESIGN.md. Do ticket NN only.

Tickets 02, 03, 08 and 11 are marked **Palash writes this**. The agent coaches and writes tests there. It must not write the solution. These are the parts interviewers will ask about.

If you have Matt Pocock's skills installed in that project, run `/setup-matt-pocock-skills` first, then `/implement` with a ticket. Otherwise the prompts above are enough.
