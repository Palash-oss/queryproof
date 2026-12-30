# Rules for the coding agent

- Tickets may be built in parallel. `docs/CONTRACT.md` is the shared interface; keep it true to the code.
- Use the words in `GLOSSARY.md` for code, API and interface text.
- `docs/SPEC.md` wins over the prototype on behaviour. `docs/DESIGN.md` and the prototype win on looks.
- The prototype is throwaway. Copy its behaviour and design, never its code. It reads SQL with regular expressions; the product must use a real SQL parser.
- Write the test first. Test what a user or API caller sees, not internals.
- Agents may write every ticket, including the Checker, trust label and benchmark (Palash decided this on 2026-12-30). Never claim a person wrote or hand-checked something that an agent did.
- After a batch of tickets, explain each part to Palash in plain words and give three interview questions per ticket. Tick the interview line only when he has answered.
- Never invent a number. Benchmark scores, speeds and user counts come from a real run or stay blank.
- Never label an answer Verified unless the rule in the spec passes. When unsure, use Check this.
- The AI provider is reached only through one adapter. No other module imports its SDK.
- No secrets in the repo or browser. Keep `.env.example` current.
- Do not add a dependency, a service or a feature the ticket doesn't need. Ask first.
- Never bring in code, data or ideas from Palash's employer.

Before saying a ticket is done, run linting, type checks and tests, and open the page at 390px and 1360px wide.
