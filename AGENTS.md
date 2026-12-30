# Rules for the coding agent

- Work on one ticket at a time. Do not start the next.
- Use the words in `GLOSSARY.md` for code, API and interface text.
- `docs/SPEC.md` wins over the prototype on behaviour. `docs/DESIGN.md` and the prototype win on looks.
- The prototype is throwaway. Copy its behaviour and design, never its code. It reads SQL with regular expressions; the product must use a real SQL parser.
- Write the test first. Test what a user or API caller sees, not internals.
- **Tickets marked "Palash writes this":** write failing tests, explain the idea in plain words, give hints and review his code. Do not write the solution, even if he asks for speed. If he is stuck after three hints, show a similar example on different tables.
- After each ticket, ask Palash three interview questions about what was built. Do not close the ticket until he has answered in his own words.
- Never invent a number. Benchmark scores, speeds and user counts come from a real run or stay blank.
- Never label an answer Verified unless the rule in the spec passes. When unsure, use Check this.
- The AI provider is reached only through one adapter. No other module imports its SDK.
- No secrets in the repo or browser. Keep `.env.example` current.
- Do not add a dependency, a service or a feature the ticket doesn't need. Ask first.
- Never bring in code, data or ideas from Palash's employer.

Before saying a ticket is done, run linting, type checks and tests, and open the page at 390px and 1360px wide.
