# The benchmark

Written and run by an AI agent. Nobody has hand-checked it.

| | |
|---|---|
| Planted mistakes | 60, each with the number it gives and the true one |
| Correct queries | 60, many of them suspicious-looking on purpose |
| Questions | 100, of which 20 can't be answered from the data |

Every truth is worked out in plain Python from the CSV files (`truth.py`), with no SQL and
nothing from the product. `tests/test_benchmark.py` works them all out again, and runs each
planted mistake to confirm it really gives its wrong number.

## Run it

From `backend/`:

```
uv run python -m benchmark.run --checks-only                planted mistakes and correct queries
uv run --env-file ../.env python -m benchmark.run           everything, then publish
uv run --env-file ../.env python -m benchmark.run --questions --half tune
```

Only a run of both parts on the publish half writes
`src/queryproof/benchmark_results.json`. If the free AI quota runs out, the questions' scores are
left out of the file; run it again later and it carries on. Replies are kept in
`data/benchmark_ai_replies.json`, which git ignores, so running it again after a change to the
Checker costs no AI calls. `ai_replies_from` in the results says when the replies were written.

## How it's scored

- **Caught**: any check says *problem* or *stopped*. A mistake where checks only said
  *not checked* isn't counted as caught, but it is counted separately, because its label is
  Check this and never Checks passed.
- **False alarm**: any check says *problem* or *stopped* about a correct query.
- **Without checking**: the first query's result as it is. If that query didn't run, the AI
  gets one more try, as in the product.
- **With checking**: the result the person sees, which is the corrected one when the correction
  passes every check.
- **Right**: the result holds the expected number, name or groups, in any reasonable shape
  (`score.py`). Asking the person a question back isn't counted as right.
- **Wrong and Verified** is the figure that matters most.
- The questions measure the AI. The product now answers simple questions with rules and no AI
  (`plain_questions`), so the benchmark skips those rules and the AI's circuit breaker:
  `known=NotUnderstood()` in `run.py`, `adapts=False` in `patient_ai.py`. The published results
  are from before the rules existed.
- "Right" counts only the questions that have an answer. Refusals are counted on their own.

## Two halves

`split.py` sorts each kind of case by the hash of its name and deals them out in turn. The
product may be tuned on the *tune* half. Only the *publish* half is published.

## The freeze

The cases, data, truths, split and scorer were frozen before the product was run on any of them.
The one who wrote them worked from the spec and the glossary, and had not read the Checker, the
trust label or their tests. `cases_hash` in the results covers all of these files, and a test
fails if they no longer match. Once a result has been seen, a case may change only if its own
truth is wrong, and the change is listed here.

First frozen hash: `6810a582f5d6cfd4698ead56e5bdfc79721de3f476b79ba72eefd974b80efa71`

Changes since: none.

The check for suspicious rows was added on 2027-01-02, after the freeze, so no case plants one.

## The data

Rows and columns were dropped to keep the files small (`make_data.py`). No mistake was added to
the data: the blanks and mixed spellings are the originals' own.

| Dataset | From | Licence |
|---|---|---|
| `chinook` | [Chinook_Sqlite.sqlite](https://github.com/lerocha/chinook-database/raw/master/ChinookDatabase/DataSources/Chinook_Sqlite.sqlite) | MIT, copyright (c) 2008-2024 Luis Rocha |
| `northwind` | [create.sql](https://raw.githubusercontent.com/jpwhite3/northwind-SQLite3/main/src/create.sql), made from [Microsoft's sample](https://github.com/microsoft/sql-server-samples/tree/master/samples/databases/northwind-pubs) | MIT, copyright (c) 2016 JP White; MIT, copyright (c) Microsoft Corporation |
| `airports` | [airports, runways, frequencies and countries](https://ourairports.com/data/) for FI, IE, NO, NZ, PT and SE, downloaded 2026-12-30 | Public domain |

The full licence texts are in `data/LICENCES.md`.

## The AI run

The publish half's questions were asked once, on 2026-12-30: 88 replies kept, from 155 requests.
The rest were timeouts or "busy" errors, which the product handles by switching model. So one
model often wrote both queries: `same_model_wrote_both` counts them. The tune half's questions
have not been asked.
