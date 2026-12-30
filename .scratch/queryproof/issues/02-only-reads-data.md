# 02: Only reads data

**What to build:** Someone pastes SQL and anything that could change data or reach files is stopped, with a reason in plain words.

**Blocked by:** 01: Sample answer from end to end

**Status:** built and tested by agents on 2026-12-30. The boxes below still need Palash to confirm them.

- [ ] Exactly one read statement is allowed, using a real SQL parser
- [ ] Delete, drop, copy, attach, install, settings changes and a hidden second statement are all stopped
- [ ] With the parser check switched off in a test, the locked database still blocks file and settings access
- [ ] Queries over the time limit are stopped
- [ ] Palash answers three interview questions about this ticket in his own words
