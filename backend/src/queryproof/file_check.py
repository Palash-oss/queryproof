"""File check: finds what in a dataset could make a number wrong, before any question."""

from collections.abc import Iterator
from datetime import date

import duckdb

from queryproof import datasets, engine
from queryproof.models import Column, Dataset, FileFinding, Link, Table
from queryproof.naming import is_id, quote_name, quote_text

MIN_ROWS_FOR_UNUSUAL = 12
# How many times the middle spread a value may lie outside the middle half.
UNUSUAL_SPREADS = 4
MOSTLY_NUMBERS = 0.6
MOSTLY_UNIQUE = 0.9

_NUMBER = r"[-(]?\s*[₹$€£]?\s*-?\d[\d,]*(\.\d+)?\s*%?\)?"


def check_files(dataset: Dataset, *, today: date | None = None) -> list[FileFinding]:
    """Everything worth a warning, table by table. Empty when the files look clean."""
    today = today or date.today()
    with engine.connect(dataset) as db:
        tables = datasets.read_tables(db)
        links = datasets.find_links(db, tables)
        findings: list[FileFinding] = []
        for table in tables:
            findings += _repeated_rows(db, table)
            for column in table.columns:
                findings += _check_column(db, table, column, today)
            findings += [
                finding
                for link in links
                if link.table == table.name
                for finding in _no_match(db, link)
            ]
    return findings


def _number(db: duckdb.DuckDBPyConnection, sql: str) -> int:
    return int(db.execute(sql).fetchall()[0][0] or 0)


def _count(number: int, one: str, many: str) -> str:
    return f"{number:,} {one if number == 1 else many}"


def _repeated_rows(db: duckdb.DuckDBPyConnection, table: Table) -> Iterator[FileFinding]:
    t = quote_name(table.name)
    columns = ", ".join(quote_name(column.name) for column in table.columns)
    groups, rows = db.execute(
        "SELECT COUNT(*), COALESCE(SUM(copies), 0) FROM "
        f"(SELECT COUNT(*) AS copies FROM {t} GROUP BY {columns} HAVING COUNT(*) > 1)"
    ).fetchall()[0]
    extra = int(rows) - groups
    if extra:
        what = "1 row is an exact copy" if extra == 1 else f"{extra:,} rows are exact copies"
        yield FileFinding(
            kind="repeated_rows",
            table=table.name,
            column=None,
            finding=f"{what} of another row. They would be added up more than once.",
            counts={"rows": extra},
            evidence_sql=(
                f"SELECT COUNT(*) AS copies, {columns} FROM {t} "
                f"GROUP BY {columns} HAVING COUNT(*) > 1 ORDER BY MIN(rowid)"
            ),
        )


def _check_column(
    db: duckdb.DuckDBPyConnection,
    table: Table,
    column: Column,
    today: date,
) -> Iterator[FileFinding]:
    t, c, name = quote_name(table.name), quote_name(column.name), column.name
    # One column at a time: a hundred columns together need more memory than there is.
    filled, distinct = db.execute(f"SELECT COUNT({c}), COUNT(DISTINCT {c}) FROM {t}").fetchall()[0]

    def found(kind: str, finding: str, counts: dict[str, int], evidence_sql: str) -> FileFinding:
        return FileFinding.model_validate(
            {
                "kind": kind,
                "table": table.name,
                "column": name,
                "finding": finding,
                "counts": counts,
                "evidence_sql": evidence_sql,
            }
        )

    if is_id(name) and filled * MOSTLY_UNIQUE < distinct < filled:
        extra = filled - distinct
        yield found(
            "repeated_id",
            f"Most values in {name} appear once, but "
            f"{_count(extra, 'row repeats', 'rows repeat')} one that's already used.",
            {"rows": extra},
            f"SELECT * FROM {t} WHERE {c} IN "
            f"(SELECT {c} FROM {t} GROUP BY {c} HAVING COUNT(*) > 1) ORDER BY {c}, rowid",
        )

    blanks = table.row_count - filled
    if blanks:
        if not filled:
            finding = f"Every row is blank in {name}."
        else:
            finding = f"{_count(blanks, 'row has', 'rows have')} nothing in {name}."
            if column.type == "number" and not is_id(name):
                finding += f" Totals and averages skip {'it' if blanks == 1 else 'them'}."
        yield found(
            "blanks",
            finding,
            {"rows": blanks},
            f"SELECT * FROM {t} WHERE {c} IS NULL ORDER BY rowid",
        )
    if not filled:
        return

    if column.type == "text":
        yield from (
            found(kind, finding, counts, sql)
            for kind, finding, counts, sql in _check_text(db, t, c, name, filled)
        )
    elif column.type == "number" and not is_id(name) and filled >= MIN_ROWS_FOR_UNUSUAL:
        low, high = db.execute(
            f"SELECT quantile_cont({c}, 0.25)::DOUBLE, quantile_cont({c}, 0.75)::DOUBLE FROM {t}"
        ).fetchall()[0]
        reach = UNUSUAL_SPREADS * (high - low)
        # Without a middle spread, every value that isn't the usual one would look unusual.
        if reach > 0:
            unusual = f"{c} < {low - reach!r} OR {c} > {high + reach!r}"
            if rows := _number(db, f"SELECT COUNT(*) FROM {t} WHERE {unusual}"):
                yield found(
                    "unusual_values",
                    f"{_count(rows, 'value', 'values')} in {name} {'is' if rows == 1 else 'are'} "
                    "very far from the rest. Check for typing mistakes.",
                    {"rows": rows},
                    f"SELECT * FROM {t} WHERE {unusual} ORDER BY {c} DESC, rowid",
                )
    elif column.type == "date":
        later = f"CAST({c} AS DATE) > DATE '{today.isoformat()}'"
        if rows := _number(db, f"SELECT COUNT(*) FROM {t} WHERE {later}"):
            yield found(
                "future_dates",
                f"{_count(rows, 'row has', 'rows have')} a date after today in {name}.",
                {"rows": rows},
                f"SELECT * FROM {t} WHERE {later} ORDER BY {c} DESC, rowid",
            )


def _check_text(
    db: duckdb.DuckDBPyConnection, t: str, c: str, name: str, filled: int
) -> Iterator[tuple[str, str, dict[str, int], str]]:
    same = f"LOWER(TRIM({c}))"
    # The most common first, so the sentence names the ones that matter most.
    spellings = (
        f"SELECT {same} AS plain, LIST(DISTINCT {c} ORDER BY {c}) AS written, COUNT(*) AS rows "
        f"FROM {t} WHERE {c} IS NOT NULL GROUP BY {same} HAVING COUNT(DISTINCT {c}) > 1"
    )
    values, rows = db.execute(
        f"SELECT COUNT(*), COALESCE(SUM(rows), 0) FROM ({spellings})"
    ).fetchall()[0]
    if values:
        examples = db.execute(
            f"SELECT written FROM ({spellings}) ORDER BY rows DESC, plain LIMIT 3"
        ).fetchall()
        said = ", ".join(_and([_quoted(text) for text in written]) for (written,) in examples)
        more = f", and {_count(values - 3, 'more value', 'more values')}," if values > 3 else ""
        yield (
            "mixed_spelling",
            f"{said}{more} in {name} will be treated as different.",
            {"values": values, "rows": int(rows)},
            f"SELECT {c}, COUNT(*) AS rows FROM {t} WHERE {same} IN "
            f"(SELECT {same} FROM {t} GROUP BY {same} HAVING COUNT(DISTINCT {c}) > 1) "
            f"GROUP BY {c} ORDER BY {same}, {c}",
        )

    is_number = f"regexp_full_match(TRIM({c}), {quote_text(_NUMBER)})"
    numbers = _number(db, f"SELECT COUNT(*) FROM {t} WHERE {is_number}")
    if filled * MOSTLY_NUMBERS < numbers < filled:
        others = filled - numbers
        yield (
            "text_among_numbers",
            f"{_count(others, 'row has', 'rows have')} text in {name} instead of a number, "
            "so this column can't be added up.",
            {"rows": others},
            f"SELECT * FROM {t} WHERE {c} IS NOT NULL AND NOT {is_number} ORDER BY rowid",
        )


def _no_match(db: duckdb.DuckDBPyConnection, link: Link) -> Iterator[FileFinding]:
    t, c = quote_name(link.table), quote_name(link.column)
    other, key = quote_name(link.to_table), quote_name(link.to_column)
    unknown = f"{c} IS NOT NULL AND {c} NOT IN (SELECT {key} FROM {other} WHERE {key} IS NOT NULL)"
    if rows := _number(db, f"SELECT COUNT(*) FROM {t} WHERE {unknown}"):
        yield FileFinding(
            kind="no_match",
            table=link.table,
            column=link.column,
            finding=(
                f"{_count(rows, 'row has', 'rows have')} a value in {link.column} that isn't in "
                f"{link.to_table}. Joining the two drops {'it' if rows == 1 else 'them'}."
            ),
            counts={"rows": rows},
            evidence_sql=f"SELECT * FROM {t} WHERE {unknown} ORDER BY rowid",
        )


def _quoted(text: str) -> str:
    return f"“{text if len(text) <= 40 else text[:39] + '…'}”"


def _and(items: list[str]) -> str:
    if len(items) > 4:
        items = [*items[:3], f"{len(items) - 3} more spellings"]
    return f"{', '.join(items[:-1])} and {items[-1]}"
