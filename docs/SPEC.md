# QueryProof specification

## Problem

People ask AI for numbers from their data. The AI writes SQL, the SQL runs, and a number appears. If a join repeated some rows, dropped others, or missed half the spellings of a city, nothing fails. The number is simply wrong and nobody notices.

## Solution

QueryProof answers a question about a dataset, checks the query behind the answer, and gives the answer a trust label. It explains each problem in plain words, corrects what it safely can, and refuses questions the data can't answer.

**The promise:** the AI never writes the number. It writes a query, the database works out the number, and our code decides how far to trust it.

## Who it's for

1. **Someone who needs a number and doesn't write SQL.** Founder, shop owner, marketer. Asks a question.
2. **Someone who already has SQL from an AI tool.** Analyst, developer. Pastes it to be checked.
3. **An interviewer.** Uploads their own CSV and tries to break it. Must succeed within 60 seconds, with no sign-up.

## User stories

1. As a visitor, I want to see a wrong number being caught on the home page, so that I understand the product without reading.
2. As a visitor, I want to use a sample dataset without an account, so that I can try it immediately.
3. As a visitor, I want to upload my own CSV, so that I can test it on data I know.
4. As an uploader, I want to see how my columns were read, so that I can spot a misread file.
5. As an uploader, I want to know when my file is deleted and to delete it now, so that I feel safe.
6. As an asker, I want to type a question in plain English, so that I don't need SQL.
7. As an asker, I want suggested questions for my dataset, so that I know where to start.
8. As an asker, I want to watch the steps as they happen, so that a wait makes sense.
9. As an asker, I want one trust label, so that I know whether to use the number.
10. As an asker, I want each problem in plain words with real counts, so that I can judge it.
11. As an asker, I want a wrong first number shown struck out beside the corrected one, so that I see what was avoided.
12. As an asker, I want to be asked which meaning I want when my question is unclear, so that it doesn't guess.
13. As an asker, I want a clear refusal when the data lacks the answer, and what to add, so that I can fix it.
14. As an asker, I want a chart when it helps and a table otherwise, so that I can read the result.
15. As a SQL user, I want to paste a query and have it checked, so that I can trust SQL from any tool.
16. As a SQL user, I want to see the actual rows behind each problem, so that I can confirm it's real.
17. As a SQL user, I want the correction as a line-by-line change I can apply in one click, so that I stay in control.
18. As a SQL user, I want to sort results and export them, so that I can use them elsewhere.
19. As an uploader, I want to add several CSVs and join them, so that I can use it on real work.
20. As an uploader, I want to look inside a column, so that I understand unfamiliar data.
21. As a team, we want to say once what "sales" means, so that every answer follows it.
22. As a returning visitor in the same browser, I want my earlier answers, so that I can reopen them.
23. As a sceptic, I want to see benchmark results including misses, so that I know the limits.
24. As a first-time visitor, I want a page that shows me how to test it, so that I understand it within a minute.
25. As a sceptic, I want to run a wrong query with one click, including one that fools it, so that I see its limits honestly.
26. As someone who uses ChatGPT, Claude or Gemini, I want a ready message to copy and a place to paste the SQL back, so that I can check my own AI without a key.
27. As someone who doesn't write SQL, I want to build a question from menus, so that I can use it on my own file without AI.
28. As an uploader, I want my file checked for problems as soon as I add it, so that I know what could make a number wrong.
29. As an Excel user, I want to paste cells, so that I don't need to export a file.
30. As an asker, I want to print or save an answer as a PDF with its evidence, so that I can send it to someone.
31. As an asker, I want to split a number into its parts with one click, so that I can see what is behind it.
32. As a returning visitor, I want to find any page, question or earlier answer by typing part of its name, so that I don't have to look for it.
33. As an asker, I want to copy an answer as text with its label, so that the label goes wherever the number goes.
34. As the owner, I want limits on use, so that one visitor can't spend the free AI quota.

## How an answer is made

A sample question has its queries written in advance. A common question is read by rules (see "Questions read without AI"). Everything else goes to the AI:

```
question ─► AI: can this be answered? ─► no ─► Can't answer (reason + what to add)
                    │ unclear ─► ask one short question with 2–3 choices
                    ▼ yes
             first query ─► safety check ─► run ─► checks
                                                     │ problem with a safe repair
                                                     ▼
                                              correction ─► safety ─► run ─► checks again
                                                     ▼
             second query (separate AI call) ─► safety ─► run ─► compare results
                                                     ▼
                                                trust label
```

Pasted SQL skips the AI steps. If a first query fails to run, send the database error back to the AI once. If it fails again, say so.

## Checks

Each check returns *fine*, *problem*, *stopped* or *not checked*, a sentence, the counts behind it, and where possible a query that lists **the rows responsible**. Showing the evidence is a core feature, not an extra. A check that doesn't understand a query must return *not checked*. It must never guess *fine*.

| Check | How it works |
|---|---|
| **Only reads data** | Parse the SQL. Allow exactly one statement and only a read. Refuse file, network, settings and extension functions. The database is also locked down separately, so this is not the only defence. |
| **Nothing counted twice** | Find the table that owns the column being added or averaged. After the joins, compare total rows with distinct row numbers from that table. More rows than distinct rows means a double count. |
| **Nothing left out** | Count rows of that same table which don't survive an inner join. |
| **No suspicious rows** | Look among the rows the query used for exact copies, total rows, an amount at least 10 times bigger than all others, and a likely misspelling in a group or filter. A filter that leaves such rows out is fine. |
| **No blank values** | Count blanks in the column being added or averaged. |
| **Dates are covered** | Compare the dates asked for with the earliest and latest dates in the data. Allow a 3-day gap. |
| **Spelling is consistent** | Look for values that match after trimming and ignoring case, both in filters and in groups. |
| **Follows your definition** | If the query adds up or averages a column that has a definition, confirm its rule is applied. |
| **Has an answer** | Zero rows, or only blanks, is a problem. |

**Why double counts and left-out rows are separate.** Tested on three orders of 1,000, 500 and 300, where the first has two items and the last has none: the joined query gives 2,500. Removing repeats gives 1,500, which is still wrong. The true total is 1,800.

### When a correction is allowed

- The joined table isn't used anywhere in the output, filter, group or order: remove the join.
- The value is grouped by a column from the repeated side, such as order totals by item category: **don't correct it.** One order belongs to several groups, so no repair is certain. Explain and use Check this.
- A definition's rule is missing: add it to the filter.
- Anything else: explain, don't correct.

A correction always goes through every check again. Offer it if it removes problems and adds none, but only a correction with no problems left can be Verified. Show it as a line-by-line change. Never replace someone's query without a click.

## File check

Runs when data is added, before any question. Each finding has a sentence, counts and the rows behind it.

| Finding | Rule |
|---|---|
| Repeated rows | Every column matches another row |
| Total row | “Grand total” or “Subtotal”; or “Total” with a blank beside it, or with an amount equal to all the others added up; or an amount with every other column blank. Its gaps and words get no finding of their own |
| Repeated id | An id column where over 90% of values are unique, but not all |
| Blanks | Count per column |
| Mixed spelling | Values that match after trimming and ignoring case |
| Possible misspelling | One letter away from a value at least 20 times more common. Words of 5 or more letters without digits |
| Mixed dates | Every value is a date, but not written in one way |
| Text among numbers | A text column where over 60% of values are numbers |
| Unusual values | More than 4 times the middle spread outside the middle half. Needs 12 or more rows |
| Future dates | After today |
| No match | An id that doesn't exist in the table it points to |

Up to 5 title lines above the headings are skipped, and a note says so.

### Repairs

A finding with one clear repair has a button that fixes every row behind it: delete copies, delete total rows, use the most common spelling, change a likely misspelling, make text or an extreme amount blank, read mixed dates. Nothing is repaired without a click, and never in the sample shop. Only the copy on the site changes. Where only a person can know the right value, such as a blank amount or a date that could mean two days, there is no button. An amount made blank is still missing, so answers that need it stay Check this.

**Known limit:** rows behind an answer from before a repair are looked up in the repaired data.

## Build a question without AI

Menus for total, average or number of rows, then what to measure, how to group it, and one filter. Tables are linked when an id column clearly points to another table, or both share an id, code, number, email or phone column. When a link isn't clear, don't offer it. Active definitions are applied automatically. The second query must use a different structure from the first. Both go through every check.

### Break it down

An answer built from menus, or read by rules, offers up to 4 ways to split it, such as “by month of order date”. Each one is a new question with both queries and every check, so it can get a different label from the number it came from. Don't offer a split that repeats rows, has only one part, or has more than 40.

## Questions read without AI

Rules turn common typed questions into a choice from the menus: "total sales by city", "how many orders were cancelled", "sales in February", "top 5 cities by sales". Both queries and every check follow as usual, and the answer says how the question was read.

- Every word must be understood, and there must be one way to read the question. "Profit", "except", "not" and "last year" aren't understood, so the question goes to the AI.
- A value is matched with the data itself, on our own server.
- It never guesses between two meanings: "average sales per month", "sales by customer" when two customers share a name, or an amount across a join that repeats rows.
- When the AI isn't available, offer up to 3 of the closest questions that can be answered. If there are none, say the AI isn't available.

## Test it page

1. **Trick it:** six wrong queries on the sample shop, one click each. One of them fools it, and the page says so.
2. **Test your own AI:** a message to copy that contains the question and column names but no rows, then a box for the SQL that comes back.
3. **Test your own file:** upload, paste, or open two practice files with hidden mistakes and an answer key.
4. The published benchmark, including misses.

## Find and History

- **Find** (Ctrl/Cmd+K, or the button in the header) lists pages, suggested questions, other datasets and the 50 newest answers. Enter takes the first match.
- **History** can be searched, and filtered by label.
- **Copy answer** gives the question, the number, the label and its reason as text.
- The home page has a question box for the sample shop. Its worked example is a saved copy of a real answer, so it shows at once. A test fails if the saved copy no longer matches what the product gives.

## Trust label

Apply in order. First match wins.

| Label | Rule |
|---|---|
| **Can't answer** | The data lacks it, the query was stopped, or it failed twice |
| **Check this** | Any problem remains, any check returned *not checked*, the two queries disagree, or a pasted query needed a correction |
| **Verified** | Every check is fine and the second query agrees (a correction is allowed if it now passes) |
| **Checks passed** | Pasted SQL with every check fine. There is no second query to compare. |

Results agree when they have the same rows in any order, ignoring column names, with numbers equal to 2 decimal places.

**Known limit:** the same AI can make the same mistake twice, so agreement isn't proof. Say this in the product and in interviews.

## AI contract

One adapter with two calls. Both return JSON checked against a schema.

- `write_query(schema, definitions, question)` returns one of `{kind:"query", sql}`, `{kind:"unclear", ask, choices}`, `{kind:"not_in_data", reason, add}`
- `write_second_query(schema, definitions, question)` never receives the first query. Use a different model when one is configured.

Send column names, types and definitions. **Do not send rows or cell values.** Tell people this. Treat column names and questions as untrusted text: whatever the AI returns still goes through the safety check.

Set a timeout, retry once on a rate limit, then use the backup provider. After a wrong key, a used-up quota or a retired model, leave that provider alone for 5 minutes, so that nobody waits for it. Replace a retired Gemini model with Google's current one. If both are unavailable, say "The AI is busy. You can still check your own SQL," and keep that mode working. Cache answers for sample questions.

## Architecture

| Part | Choice |
|---|---|
| Frontend | React, TypeScript, Vite |
| Backend | Python, FastAPI |
| Runs people's data | DuckDB, one database file per dataset |
| Reads SQL | sqlglot |
| Stores app records | PostgreSQL |
| AI | Gemini free tier first, a second provider as backup |
| Delivery | Docker, GitHub Actions |

Keep three deep modules with small interfaces:

- **Checker** `inspect(dataset, sql, definitions) -> Inspection`. Knows nothing about AI or HTTP. It is the heart of the product and the main place to test.
- **Answerer** `answer(dataset, question | sql) -> events`. Runs the steps above and picks the label.
- **Datasets** Loads, describes, opens read-only and deletes datasets.

## Running on several servers

Hosts such as Vercel start and stop servers at will, and each has a disk of its own.

- With `DATABASE_URL` set, each dataset's file is also kept in PostgreSQL, compressed. A server without the newest version fetches it. The kept files have a total limit, `STORED_FILES_MAX_MB`; when it's reached, new uploads are refused.
- Every version of a file has a name of its own, and a change is saved only if the dataset is still at the version it started from. Two people adding files at once both succeed.
- Rate limits are counted in PostgreSQL, in fixed windows, so someone can use up to twice a limit around the moment one window ends.
- Expired datasets are deleted by requests now and then, by a timer where the server keeps running, and once a day through `/api/cron/sweep`. Nobody can open an expired dataset, even before it's deleted.

## API

| Method | Path | Does |
|---|---|---|
| POST | `/api/datasets` | Create from one or more CSVs. Returns tables, columns, row counts and delete time. |
| POST | `/api/datasets/{id}/files` | Add another CSV |
| GET, DELETE | `/api/datasets/{id}` | Describe or delete |
| POST | `/api/datasets/{id}/repairs` | Repair every row behind one finding of the file check |
| GET | `/api/datasets/{id}/columns/{table}/{column}` | Blanks, range and common values |
| PUT | `/api/datasets/{id}/definitions` | Save definitions |
| GET | `/api/answers/{id}/evidence/{check}` | The rows behind one problem, in pages |
| POST | `/api/answers` | `{dataset_id, question}` or `{dataset_id, sql}`. Streams `reading`, `query`, `checks`, `correction`, `second`, `done`. |
| GET | `/api/answers/{id}/breakdowns` | Ways to split the number |
| GET | `/api/answers`, `/api/answers/{id}` | This browser's history |
| GET | `/api/benchmark` | Latest published run |
| GET | `/api/health` | Health check |

Errors return `{code, message, fix}`. The message says what happened and the fix says what to do.

## Records

- **session** id, created_at
- **dataset** id, session_id, name, columns, row_count, path, delete_at
- **definition** id, dataset_id, word, table, column, rule, text
- **answer** id, session_id, dataset_id, question, first_sql, correction_sql, second_sql, checks, label, timings, model, created_at
- **benchmark_run** id, commit, model, results, created_at

Every read is filtered by session. An unknown id and someone else's id give the same 404.

## Security and limits

- Open datasets read-only. In DuckDB turn off external access, then lock the configuration. Tested on DuckDB 2.0.1: this blocks reading files, writing files, attaching databases, installing extensions and turning access back on. Keep these as automated tests.
- Set limits on time, memory, threads and returned rows. Defaults: 5 seconds, 512 MB, 2 threads, 1,000 rows. Stop the query when the time runs out.
- Uploads: CSV only, 20 MB per file after unpacking, 100 columns, up to 10 files per workspace. Say which way round ambiguous dates were read. In exports, neutralise text that a spreadsheet would run as a formula. Create storage names ourselves.
- Run as a non-root user in the container. Keep each dataset in its own directory.
- Session id in a secure, HTTP-only, same-site cookie.
- Rate limit by session and by IP. Set a daily cap for AI calls that leaves room for the sample shop.
- Escape every value in the interface. Never render cell text as HTML.
- Log ids, timings and labels. Never log cell values or whole questions.

## Quality bar

- Pasted-SQL checks on 100,000 rows finish within 2 seconds on the deployed machine. Measure it.
- Works at 390px wide, by keyboard, and with reduced motion.
- Every screen has loading, empty, error and long-content states.
- WCAG AA contrast. Meaning is never carried by colour alone.

## Testing

**Good tests** give the Checker a small dataset and a query and assert the check results. They don't care how it works inside.

- Checker: each check has fine, problem and not-checked cases
- Safety: a list of attack queries, all stopped
- Answerer: a fake AI returning good, wrong, broken and malicious replies
- One browser test: open sample, ask, see a struck number, upload CSV, delete it

## Benchmark

This is the proof, so it matters more than any feature.

1. **100 questions** over 3 public datasets. The goal is answers checked by hand. In the current set an AI agent worked them out from the files. About 20 can't be answered from the data.
2. **60 planted mistakes and 60 correct queries**, spread across all checks. Someone else should write at least 20 of them. In the current set, an AI agent that hadn't read the Checker wrote all of them.
3. Split it: tune on half, and publish only the other half.
4. Publish: mistakes caught, false alarms, correct refusals, accuracy with and without checking, and every miss.

Don't use the popular BIRD test set as proof. A 2026 expert review found errors in 52.8% of its 500-question mini set ([arXiv 2601.08778](https://arxiv.org/abs/2601.08778)).

## Not in version 1

Accounts, teams, payments, live database connections, Excel files, scheduled reports, dashboards, a mobile app. A live PostgreSQL connection is the likely version 2. It needs its own security design because people would hand over credentials.

## Done means

- A stranger gets a checked answer from their own CSV in under 60 seconds.
- The benchmark is published, including misses.
- 5 people outside the project have tried it, and the top confusion they hit is fixed.
- Palash can explain each check, one bug he fixed and one thing it can't catch, without notes.
