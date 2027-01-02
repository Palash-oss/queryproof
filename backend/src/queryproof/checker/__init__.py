"""The Checker: inspects one query against one dataset. Knows nothing about AI or HTTP.

`inspect` runs these steps:

1. `safety`: may it run at all? If not, nothing else happens.
2. Run it.
3. `reading`: work out its tables, joins and filters.
4. Each check looks for one kind of mistake and returns *fine*, *problem* or *not checked*.
5. `correction`: if there is a certain repair, try it and run every check again.
"""

import logging
import time

import duckdb
import sqlglot
from sqlglot import exp

from queryproof import engine
from queryproof.checker import correction
from queryproof.checker.aggregates import aggregates_in
from queryproof.checker.blanks import NAME as BLANKS
from queryproof.checker.blanks import check_blanks
from queryproof.checker.counting import LEFT_OUT, TWICE, check_counting, rows_used
from queryproof.checker.database import Database
from queryproof.checker.dates import NAME as DATES
from queryproof.checker.dates import check_dates
from queryproof.checker.definitions import (
    MissingRule,
    applies_to,
    check_definitions,
    check_name,
)
from queryproof.checker.reading import DIALECT, NotUnderstood, Reading, read
from queryproof.checker.safety import SafeQuery, Stopped, check_only_reads, clean
from queryproof.checker.spelling import NAME as SPELLING
from queryproof.checker.spelling import check_spelling
from queryproof.checker.suspect_rows import NAME as SUSPECT_ROWS
from queryproof.checker.suspect_rows import check_suspect_rows
from queryproof.labels import results_agree
from queryproof.models import (
    Check,
    CheckId,
    Correction,
    Dataset,
    Definition,
    Inspection,
    Result,
)

ONLY_READS = "Only reads data"
HAS_ANSWER = "Has an answer"
# No further suggestion is tried after this long. One that has started may still finish.
SECONDS_FOR_CORRECTIONS = 5.0

# sqlglot logs pieces of the SQL it can't read. People's queries don't belong in our logs.
logging.getLogger("sqlglot").setLevel(logging.CRITICAL)


def inspect(dataset: Dataset, sql: str, definitions: list[Definition]) -> Inspection:
    """Run a query and check it. Never raises for anything the query itself does wrong."""
    with engine.connect(dataset) as db:
        inspection, looked = _inspect(db, sql, definitions)
        if looked:
            inspection.correction = _correct(db, inspection, looked, definitions)
    return inspection


class _Looked:
    """What the first inspection learned that a correction needs."""

    def __init__(self, query: SafeQuery, reading: Reading, missing: list[MissingRule]) -> None:
        self.query = query
        self.reading = reading
        self.missing_rules = missing


def _inspect(
    db: duckdb.DuckDBPyConnection, sql: str, definitions: list[Definition]
) -> tuple[Inspection, _Looked | None]:
    database = Database(db)
    try:
        query = check_only_reads(db, sql, set(database.columns))
    except Stopped as reason:
        stopped = Check(id="only_reads", name=ONLY_READS, state="stopped", finding=str(reason))
        return Inspection(sql=clean(sql), checks=[stopped]), None

    checks = [
        Check(
            id="only_reads",
            name=ONLY_READS,
            state="fine",
            finding="One query that reads data. Nothing can be changed.",
        )
    ]
    inspection = Inspection(sql=query.sql, checks=checks)
    checks = inspection.checks
    try:
        result = engine.run(db, query.sql)
    except engine.QueryFailed as failure:
        inspection.error = failure.message
        return inspection, None
    inspection.result = result

    database.start_clock()
    looked = None
    try:
        reading = read(database, query.tree)
        _confirm(database, reading, result)
        checks += check_counting(database, reading)
        checks += [
            check
            for check in (
                check_suspect_rows(database, reading),
                check_blanks(database, reading),
                check_dates(database, reading),
                check_spelling(database, reading),
            )
            if check
        ]
        definition_checks, missing = check_definitions(database, reading, definitions)
        checks += definition_checks
        looked = _Looked(query, reading, missing)
    except (NotUnderstood, RecursionError) as error:
        reason_text = str(error) if isinstance(error, NotUnderstood) else "This query is too deep"
        checks[1:] = _nothing_checked(database, reason_text, definitions)
    checks.append(_has_answer(result))
    return inspection, looked


def _confirm(database: Database, reading: Reading, result: Result) -> None:
    """Run our own reading of the query. If it gives another result, we misread it."""
    try:
        sql = reading.tree.sql(dialect=DIALECT)
        ours = engine.run(database.db, sql, seconds=database.seconds_left())
    except engine.QueryTimedOut as error:
        raise NotUnderstood("This query is slow and there was no time left") from error
    except engine.QueryFailed as error:
        raise NotUnderstood("This query is written in a way the checks can't follow") from error
    if reading.tree.find(exp.Limit, exp.Fetch) or result.truncated:
        # Which rows make the cut can differ from run to run, so only compare how many.
        same = len(ours.rows) == len(result.rows) and len(ours.columns) == len(result.columns)
    else:
        same = results_agree(ours, result)
    if not same:
        raise NotUnderstood("This query is written in a way the checks can't follow")


def _nothing_checked(database: Database, reason: str, definitions: list[Definition]) -> list[Check]:
    names: list[tuple[CheckId, str]] = [
        ("counted_twice", TWICE),
        ("left_out", LEFT_OUT),
        ("suspect_rows", SUSPECT_ROWS),
        ("blanks", BLANKS),
        ("dates", DATES),
        ("spelling", SPELLING),
    ]
    names += [("definition", check_name(d)) for d in definitions if applies_to(database, d)]
    return [
        Check(
            id=check_id,
            name=name,
            state="not_checked",
            finding=f"{reason}, so this wasn't checked.",
        )
        for check_id, name in names
    ]


def _has_answer(result: Result) -> Check:
    """Check: Has an answer. No rows, or rows with nothing in them, don't answer anything."""
    if not result.rows:
        return Check(
            id="has_answer",
            name=HAS_ANSWER,
            state="problem",
            finding="The query ran but found no rows.",
            counts={"rows": 0},
        )
    if all(cell is None for row in result.rows for cell in row):
        return Check(
            id="has_answer",
            name=HAS_ANSWER,
            state="problem",
            finding="The query ran but the answer is blank.",
            counts={"rows": len(result.rows)},
        )
    count = len(result.rows)
    more = "More than " if result.truncated else ""
    return Check(
        id="has_answer",
        name=HAS_ANSWER,
        state="fine",
        finding=f"{more}{count:,} {'row' if count == 1 else 'rows'} came back.",
        counts={"rows": count},
    )


def _correct(
    db: duckdb.DuckDBPyConnection,
    first: Inspection,
    looked: _Looked,
    definitions: list[Definition],
) -> Correction | None:
    """Offer a repair only if every check runs on it again, problems go, and none are added."""
    before = _keys(first, "problem")
    counting_is_wrong = bool(before & {("counted_twice", TWICE), ("left_out", LEFT_OUT)})
    if not before or not (counting_is_wrong or looked.missing_rules):
        return None
    suggestions = correction.suggest(
        looked.query.sql,
        looked.query.tree,
        looked.reading.qualified,
        counting_is_wrong=counting_is_wrong,
        may_remove_joins=_counts_every_row(looked.reading),
        missing_rules=looked.missing_rules,
    )
    stop_trying_at = time.monotonic() + SECONDS_FOR_CORRECTIONS
    for suggestion in suggestions:
        if time.monotonic() > stop_trying_at:
            break
        second, looked_again = _inspect(db, suggestion.sql, definitions)
        after = _keys(second, "problem")
        is_better = second.result is not None and after < before
        doubts = _keys(second, "not_checked")
        counting = {("counted_twice", TWICE), ("left_out", LEFT_OUT)}
        # A number that may still be counted wrong isn't a correction.
        counting_is_repaired = not counting & (after | doubts if counting_is_wrong else after)
        no_new_doubt = doubts <= _keys(first, "not_checked")
        if is_better and counting_is_repaired and no_new_doubt:
            return Correction(
                explanation=suggestion.explanation + _rows_back(db, suggestion, looked_again),
                diff=correction.line_diff(first.sql, suggestion.sql),
                inspection=second,
            )
    return None


def _rows_back(
    db: duckdb.DuckDBPyConnection, suggestion: correction.Suggestion, corrected: _Looked | None
) -> str:
    """Say how many rows return with a removed join, because it may have been there on purpose."""
    if not suggestion.removed:
        return ""
    try:
        if corrected is None:
            raise NotUnderstood("The corrected query wasn't understood")
        database = Database(db)
        database.start_clock()
        with_joins = read(database, sqlglot.parse_one(suggestion.with_joins_sql, read=DIALECT))
        warning = correction.rows_back(
            rows_used(database, with_joins),
            rows_used(database, corrected.reading),
            suggestion.removed,
        )
    except (NotUnderstood, engine.QueryFailed):
        warning = "Rows without a match may come back. If that isn't what you want, keep your own."
    return f" {warning}" if warning else ""


def _counts_every_row(reading: Reading) -> bool:
    """False when a query only uses aggregates such as COUNT(DISTINCT id).

    There, a join may be the point: "how many customers have ordered" is written that way.
    Removing it would answer a different question.
    """
    return any(
        aggregate.kind not in ("different", "one_value")
        for block in reading.blocks
        for aggregate in aggregates_in(block)
    )


def _keys(inspection: Inspection, state: str) -> set[tuple[CheckId, str]]:
    return {(check.id, check.name) for check in inspection.checks if check.state == state}


__all__ = ["inspect"]
