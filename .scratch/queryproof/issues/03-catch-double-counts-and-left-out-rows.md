# 03: Catch double counts and left-out rows

**What to build:** Pasting the sales query that joins order items shows how many orders were repeated, how many vanished, and a correction when it's safe.

**Blocked by:** 02: Only reads data

**Status:** built and tested by agents on 2026-12-30. The boxes below still need Palash to confirm them.

- [ ] The three-order example gives 2,500 before and 1,800 after correction
- [ ] Order totals grouped by item category are explained and never corrected
- [ ] A query shape that isn't understood returns not checked
- [ ] A correction goes through every check again
- [ ] Palash answers three interview questions about this ticket in his own words
