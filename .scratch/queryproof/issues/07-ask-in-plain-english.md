# 07: Ask in plain English

**What to build:** Someone types a question and gets an answer. Unclear questions get a short choice, and questions the data can't answer are refused with what to add.

**Blocked by:** 05: Use my own CSV

**Status:** built and tested by agents on 2026-12-30. The boxes below still need Palash to confirm them.

- [ ] Only names, types and definitions leave the server, proven by a test
- [ ] “Best customers” asks what best means. “Profit” without costs is refused.
- [ ] A failed query is retried once with the database error
- [ ] When the AI is unavailable, Check my SQL still works
- [ ] Palash answers three interview questions about this ticket in his own words
