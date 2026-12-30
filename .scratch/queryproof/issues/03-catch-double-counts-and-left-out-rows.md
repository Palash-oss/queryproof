# 03: Catch double counts and left-out rows

**What to build:** Pasting the sales query that joins order items shows how many orders were repeated, how many vanished, and a correction when it's safe.

**Blocked by:** 02: Only reads data

**Status:** ready-for-agent

**Palash writes this.** The agent writes failing tests, explains and reviews. It does not write the solution.

- [ ] The three-order example gives 2,500 before and 1,800 after correction
- [ ] Order totals grouped by item category are explained and never corrected
- [ ] A query shape that isn't understood returns not checked
- [ ] A correction goes through every check again
- [ ] Palash answers three interview questions about this ticket in his own words
