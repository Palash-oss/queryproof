# 05: Use my own CSV

**What to build:** Someone adds one or more CSVs, sees how the columns were read, looks inside a column, joins the files in SQL, and can delete everything.

**Blocked by:** 04: The working paper

**Status:** built and tested by agents on 2026-12-30. The boxes below still need Palash to confirm them.

- [ ] Handles quoted commas, blank cells, ₹ and comma-grouped numbers, duplicate headers and non-English text
- [ ] Two files can be joined, and a double count between them is caught
- [ ] Day/month and month/day dates are read correctly, and the person is told which was used
- [ ] A bad file names the row or column and how to fix it
- [ ] Another browser can't open the dataset
- [ ] It's removed at its delete time, and at once with the delete button
- [ ] Palash answers three interview questions about this ticket in his own words
