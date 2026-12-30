# Contract between the parts

`docs/SPEC.md` says what to build. This file says how the parts meet. Shared shapes live in `backend/src/queryproof/models.py`.

## Backend modules

| Module | Interface |
|---|---|
| `engine` | `connect(dataset)`: context manager giving a read-only, locked-down connection. `run(db, sql, *, max_rows=1000, offset=0) -> Result`: applies the time limit. Raises `QueryFailed(message)` or `QueryTimedOut` (a `QueryFailed`). |
| `checker` | `inspect(dataset, sql, definitions) -> Inspection`. Knows nothing about AI or HTTP. |
| `labels` | `results_agree(a, b) -> bool`; `decide(inspection, second, *, pasted) -> tuple[Label, str]`, giving the label and its reason. `second` is an `Inspection` or None. |
| `datasets` | `sample() -> Dataset`; `create(dataset_id, files) -> LoadedFiles` and `add_files(dataset, files) -> LoadedFiles` where `files` is `list[tuple[str, bytes]]`; `describe(dataset) -> list[Table]`; `column_profile(dataset, table, column) -> ColumnProfile`; `links(dataset) -> list[Link]`; `delete(dataset)`. `LoadedFiles` has `dataset` and `notes: list[str]`. `locate(id, name, currency) -> Dataset` finds one made earlier; `preview(dataset, table) -> Result`. Raises `BadFile(message, fix)`, `UnknownColumn` or `DatasetUnavailable`. |
| `file_check` | `check_files(dataset) -> list[FileFinding]` |
| `menus` | `options(dataset, definitions) -> MenuOptions`; `build(dataset, definitions, choice: MenuChoice) -> QueryPair`. A date column groups by month. Raises `BadChoice(message, fix)` |
| `samples` | `find(question, choice=None) -> QueryPair \| Refusal \| Unclear \| None`, `suggested_questions()`, `starting_definitions()`, `practice_files()`, `practice_file(name)`, `PRACTICE_KEY`. The sample shop's prewritten questions, each a `QueryPair` or a refusal, its starting definition, and the two practice files |
| `ai` | The only module that talks to an AI provider. `Ai.write_query(...)`, `Ai.write_second_query(...)` as in the spec |
| `answers` | The `Answer` shape, and `public(...)`, which removes every `evidence_sql` before sending |
| `records` | Stores sessions, datasets, definitions, answers. SQLAlchemy Core; `DATABASE_URL` is PostgreSQL when deployed and defaults to a local SQLite file so nobody needs a database to start |
| `answerer` | Runs the steps and yields events |
| `library` | Each session's datasets: keeps the files and the records in step, and sweeps up expired ones |
| `limits`, `errors`, `guard` | Rate limits; every error's words; the cookie, headers, size limit and log in front of every request |
| `api` | The HTTP addresses |

## HTTP

Every error is `{code, message, fix}`. All JSON uses the model field names. The session cookie is set on the first request. The sample shop has id `sample`; it can't be deleted or added to, and its definitions are kept per session.

| Request | Reply |
|---|---|
| `GET /api/status` | `{ai_available: bool, build_commit: str \| null}` |
| `GET /api/datasets` | `[DatasetInfo]`, this browser's, the sample shop first |
| `POST /api/datasets` (multipart, `files` repeated) | `DatasetInfo` |
| `POST /api/datasets/{id}/files` (same) | `DatasetInfo` |
| `POST /api/datasets/practice` | `DatasetInfo` made from the two practice files |
| `GET /api/practice/{filename}` | The practice CSV to download |
| `GET`, `DELETE /api/datasets/{id}` | `DatasetInfo`; 204 |
| `GET /api/datasets/{id}/preview/{table}` | `Result`, first 50 rows |
| `GET /api/datasets/{id}/columns/{table}/{column}` | `{name, type, row_count, blanks, distinct, lowest, highest, common: [{value, count}]}` |
| `GET /api/datasets/{id}/file-check` | `[FileFinding]` without `evidence_sql` |
| `GET /api/datasets/{id}/file-check/{index}/evidence?offset=&limit=` | `Result` |
| `GET /api/datasets/{id}/questions` | `[{question}]` suggested questions |
| `GET /api/datasets/{id}/menus` | `MenuOptions` |
| `PUT /api/datasets/{id}/definitions` | Body and reply `[Definition]`; the whole list |
| `GET /api/datasets/{id}/ai-message?question=` | `{message}` to copy into another AI. Names and types only, never values |
| `POST /api/answers` | One of `{dataset_id, question, choice?}`, `{dataset_id, sql}`, `{dataset_id, build: MenuChoice}`. Streams events |
| `GET /api/answers` | `[{id, dataset_id, dataset_name, question, sql, label, created_at}]`, newest first |
| `GET /api/answers/{id}` | `Answer` |
| `GET /api/answers/{id}/evidence/{check}?offset=&limit=` | `Result`: the rows behind a problem in the first query |
| `GET /api/benchmark` | Latest published run, or 404 `no_benchmark` |
| `GET /api/health` | `{status: "ok"}` |

`DatasetInfo`: `{id, name, currency, tables: [Table], links: [Link], definitions: [Definition], delete_at: ISO time | null, notes: [str]}`

`MenuOptions`: `{measures: [{how: "total"|"average"|"count", table, column|null, words, groups: [{table, column, words}], filters: [{table, column, type, words, values: [str]}]}]}`. Groups and filters are only those with a clear link.

`MenuChoice`: `{how, table, column|null, group: {table, column}|null, filter: {table, column, op, value}|null}`

Error codes a page may want to treat specially: `dataset_not_found`, `answer_not_found`, `no_evidence`, `column_not_found`, `no_benchmark` (404); `bad_file`, `no_files`, `bad_choice`, `bad_definition`, `invalid_request` (422); `too_large` (413); `sample_is_fixed`, `cross_site_request` (403); `too_many_requests`, `too_many_datasets`, `ai_limit_reached` (429); `ai_unavailable`, `server_busy`, `dataset_unavailable`, `records_unavailable` (503). `POST /api/answers` can refuse before the stream starts, with a status and a JSON error, or during it, with an `error` event. `ai_unavailable` is always an event.

Lengths: question 500 characters, SQL 20,000, choice 200. Evidence `limit` is 1 to 200, default 50.

### The answer stream

`text/event-stream`. Each event has a name and one JSON object. A step that isn't needed is left out. The stream always ends with `done` or `error`; a stream that ends without either was cut off.

| Event | Data |
|---|---|
| `reading` | `{step}`, a line to show, such as "Writing the query" |
| `query` | `{sql}` |
| `checks` | `{checks, result}` |
| `correction` | `Correction` |
| `second` | `{sql, result, agrees}` |
| `done` | `Answer` |
| `error` | `{code, message, fix}` |

`Answer`: `{id, dataset_id, dataset_name, currency, kind: "question"|"sql"|"menu", question: str|null, written_by: "ai"|"prewritten"|"person"|"menu", outcome: "answered"|"unclear"|"refused", first: Inspection|null, second: {sql, result, agrees}|null, label: Label|null, reason: str, ask: str|null, choices: [str], add: str|null, model: str|null, ms: int, created_at}`. `label` is null only when `outcome` is `unclear`. `evidence_sql` is never sent; each check instead has `has_evidence: bool`.

For a question or menu answer, a correction that passes is part of the answer: `label` judges the corrected query. For pasted SQL nothing is replaced until the person clicks, so the label is Check this, and using the correction means posting the corrected SQL.
