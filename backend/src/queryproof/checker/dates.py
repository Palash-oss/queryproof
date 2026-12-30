"""Check: Dates are covered.

Works out which days the query asks for, then compares them with the first and last day in the
data. To find the days asked for, the database tries the query's own date conditions on every
day of a calendar. Gaps of up to three days are allowed, for weekends and quiet days.
"""

from dataclasses import dataclass
from datetime import date

from sqlglot import exp

from queryproof.checker.database import Database
from queryproof.checker.filters import (
    ColumnFilter,
    Filters,
    columns_of,
    filters_in,
    with_value,
)
from queryproof.checker.observation import Observation, combine, fine, not_checked, observe, problem
from queryproof.checker.reading import Reading
from queryproof.checker.rows import quoted, text
from queryproof.checker.wording import day
from queryproof.models import Check

NAME = "Dates are covered"
ALLOWED_GAP_DAYS = 3
FIRST_DAY, LAST_DAY = date(1800, 1, 1), date(2199, 12, 31)
ISO_DATE = "^\\d{4}-\\d{2}-\\d{2}"

DATE_PARTS = (exp.Cast, exp.TryCast, exp.StrToDate, exp.StrToTime, exp.TsOrDsToDate, exp.Date)


@dataclass(frozen=True)
class DateColumn:
    table: str
    column: str
    # How a calendar day looks in this column: a date, or text such as 2026-05-31.
    is_text: bool
    has_time: bool
    first: date
    last: date


def check_dates(database: Database, reading: Reading) -> Check | None:
    seen: list[Observation] = []
    for block in reading.blocks:
        for filters in filters_in(block):

            def look(filters: Filters = filters) -> list[Observation]:
                return _covered(database, filters)

            seen += observe(look, "the dates weren't checked")
    return combine("dates", NAME, seen)


def _covered(database: Database, filters: Filters) -> list[Observation]:
    seen = []
    for on_column in filters.by_column:
        dates = _date_column(database, on_column.table, on_column.column)
        if dates and _only_asks_for_blanks(database, on_column.conditions):
            continue
        if dates:
            seen.append(_compare(database, dates, on_column))
        elif _reads_as_date(database, on_column):
            seen.append(
                not_checked(
                    f"The dates in {on_column.column} aren't written like 2026-05-31,"
                    " so they weren't checked."
                )
            )
    for part in filters.mixed:
        if _only_asks_for_blanks(database, [part]):
            continue
        if _date_column(database, *next(iter(columns_of(part)))):
            seen.append(
                not_checked("A date is combined with another filter, so dates weren't checked.")
            )
    for condition in filters.untraced:
        if _mentions_date(condition):
            seen.append(
                not_checked("This query filters on a date it worked out, so it wasn't checked.")
            )
    return seen


def _only_asks_for_blanks(database: Database, conditions: list[exp.Expr]) -> bool:
    """True for `shipped_date IS NULL`, which asks for rows without a date, not for a period.

    `shipped_date IS NULL OR shipped_date > ...` does ask for a period, so a date passes too.
    """
    if not all(_is_blank_test(condition) for condition in conditions):
        return False
    blank = " AND ".join(f"({text(with_value(c, 'NULL'))})" for c in conditions)
    return database.rows(f"SELECT ({blank}) IS TRUE") == [[True]]


def _is_blank_test(condition: exp.Expr) -> bool:
    condition = condition.unnest()
    return isinstance(condition, exp.Is) and isinstance(condition.expression, exp.Null)


def _date_column(database: Database, table: str, column: str) -> DateColumn | None:
    """A column of dates with its first and last day, or None when it holds something else."""
    kind = database.column_type(table, column)
    name = quoted(column)
    if kind == "text":
        dated, filled = database.numbers(
            f"SELECT COUNT(*) FILTER (WHERE regexp_matches({name}, '{ISO_DATE}')), COUNT({name})"
            f" FROM {quoted(table)}"
        )
        if not filled or dated < filled:
            return None
    elif kind != "date":
        return None
    day_sql = f"TRY_CAST({name} AS DATE)"
    first, last = database.rows(
        f"SELECT MIN({day_sql}), MAX({day_sql}) FROM {quoted(table)} WHERE isfinite({day_sql})"
    )[0]
    if first is None or last is None:
        return None
    data_type = database.columns[table][column].upper()
    return DateColumn(
        table=table,
        column=column,
        is_text=kind == "text",
        has_time=data_type.startswith("TIMESTAMP"),
        first=date.fromisoformat(str(first)),
        last=date.fromisoformat(str(last)),
    )


def _compare(
    database: Database,
    dates: DateColumn,
    asked: ColumnFilter,
    first_day: date = FIRST_DAY,
    last_day: date = LAST_DAY,
) -> Observation:
    test = " AND ".join(f"({_on_calendar(dates, condition)})" for condition in asked.conditions)
    calendar = (
        f"FROM (SELECT CAST(range AS DATE) AS d FROM range(DATE '{first_day}',"
        f" DATE '{last_day}' + INTERVAL 1 DAY, INTERVAL 1 DAY)) WHERE {test}"
    )
    lowest, highest, count, inside = database.rows(
        f"SELECT MIN(d), MAX(d), COUNT(*),"
        f" COUNT(*) FILTER (WHERE d BETWEEN DATE '{dates.first}' AND DATE '{dates.last}')"
        f" {calendar}"
    )[0]
    span = f"Your data runs from {day(dates.first)} to {day(dates.last)}"
    if lowest is None or highest is None:
        return not_checked("No date can pass this filter, so the dates weren't checked.")
    start, end = date.fromisoformat(str(lowest)), date.fromisoformat(str(highest))
    days_asked, days_inside = int(count or 0), int(inside or 0)
    if days_inside == 0:
        return problem(f"{span}, and none of it is in the period this query asks for.")

    # `year(d) = 2026` names one period. `month(d) = 6` means June of any year, back to the first.
    open_start, open_end = start.year <= FIRST_DAY.year, end.year >= LAST_DAY.year
    if open_start and open_end and days_asked < 0.9 * (LAST_DAY - FIRST_DAY).days:
        # When all the data is in one year, June can only mean that year's June. Days with
        # breaks between them, such as every Monday, still don't name a period.
        year = dates.first.year
        if dates.last.year == year:
            start_of_year, end_of_year = date(year, 1, 1), date(year, 12, 31)
            unbroken = database.rows(
                f"SELECT COUNT(*) = MAX(d) - MIN(d) + 1 FROM (SELECT CAST(range AS DATE) AS d"
                f" FROM range(DATE '{start_of_year}', DATE '{end_of_year}' + INTERVAL 1 DAY,"
                f" INTERVAL 1 DAY)) WHERE {test}"
            )[0][0]
            if unbroken:
                return _compare(database, dates, asked, start_of_year, end_of_year)
        return not_checked("This date filter doesn't name a year, so the dates weren't checked.")
    if not open_end and (end - dates.last).days > ALLOWED_GAP_DAYS:
        return problem(
            f"Your data stops on {day(dates.last)}, but the question goes up to {day(end)}.",
            {"days_missing": (end - dates.last).days},
        )
    if not open_start and (dates.first - start).days > ALLOWED_GAP_DAYS:
        return problem(
            f"Your data starts on {day(dates.first)}, but the question starts on {day(start)}.",
            {"days_missing": (dates.first - start).days},
        )
    return fine(f"{span}.")


def _on_calendar(dates: DateColumn, condition: exp.Expr) -> str:
    """The condition as asked about a whole day `d`."""
    if dates.is_text:
        return text(with_value(condition, "CAST(d AS VARCHAR)"))
    if not dates.has_time:
        return text(with_value(condition, "d"))
    # A day with times is asked for when its first or its last moment is.
    start = text(with_value(condition, "CAST(d AS TIMESTAMP)"))
    end = text(with_value(condition, "(CAST(d AS TIMESTAMP) + INTERVAL 86399 SECOND)"))
    return f"({start}) OR ({end})"


def _reads_as_date(database: Database, on_column: ColumnFilter) -> bool:
    """True when a text column that isn't in ISO form is compared as if it held dates."""
    if database.column_type(on_column.table, on_column.column) != "text":
        return False
    return any(_mentions_date(condition) for condition in on_column.conditions)


def _mentions_date(condition: exp.Expr) -> bool:
    for node in condition.walk():
        if isinstance(node, exp.StrToDate | exp.StrToTime | exp.CurrentDate | exp.Interval):
            return True
        if isinstance(node, exp.Cast | exp.TryCast) and node.to.is_type(
            "date", "timestamp", "timestamptz"
        ):
            return True
        if isinstance(node, exp.Literal) and _is_iso_date(node.name):
            return True
        if isinstance(node, exp.Anonymous) and node.name.lower() in ("strptime", "try_strptime"):
            return True
    return False


def _is_iso_date(words: str) -> bool:
    try:
        date.fromisoformat(words[:10])
    except ValueError:
        return False
    return len(words) >= 10
