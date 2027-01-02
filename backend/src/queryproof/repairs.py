"""Repairs: puts right every row behind one finding of the file check, when someone asks for it.

Nothing is repaired on its own. Each repair here has one clear result, which the button names.
Where only a person can know the right value, such as a blank amount, there is no repair.
"""

import duckdb

from queryproof import suspects
from queryproof.csv_files import CURRENCY_COMMENT, Reread, reread_dates, reread_numbers
from queryproof.engine import column_type
from queryproof.models import FileFinding
from queryproof.naming import quote_name, quote_text


class NothingToRepair(Exception):
    """This finding has no repair, or the rows aren't there any more."""


def repair(db: duckdb.DuckDBPyConnection, finding: FileFinding) -> str:
    """Change the rows, and say what was done. Needs a connection that can write."""
    table, column = finding.table, finding.column or ""
    t, c = quote_name(table), quote_name(column)
    place = f"{table}.{column}"
    if finding.kind == "repeated_rows":
        rows = _delete(db, table, suspects.copies(table, _columns(db, table)))
        return f"Deleted {_rows(rows, 'copied row')} from {table}."
    if finding.kind == "total_row":
        rows = _delete(db, table, suspects.totals(table, _columns(db, table)))
        _retype(db, table)
        return f"Deleted {_rows(rows, 'total row')} from {table}."
    if finding.kind == "mixed_spelling":
        same = f"LOWER(TRIM({c}))"
        rows = _update(
            db,
            f"UPDATE {t} SET {c} = usual.written FROM (SELECT {same} AS word, "
            f"TRIM(MODE({c} ORDER BY {c})) AS written FROM {t} WHERE {c} IS NOT NULL "
            f"GROUP BY 1 HAVING COUNT(DISTINCT {c}) > 1) AS usual "
            f"WHERE {same} = usual.word AND {c} <> usual.written",
        )
        return f"Changed {_rows(rows, 'row')} in {place} to the most common spelling."
    if finding.kind == "misspelling":
        rows = _update(
            db,
            f"UPDATE {t} SET {c} = likely.meant FROM ({suspects.misspellings(table, column)}) "
            f"AS likely WHERE LOWER(TRIM({c})) = likely.word",
        )
        return f"Changed {_rows(rows, 'row')} in {place} to the usual spelling."
    if finding.kind == "unusual_values":
        far = suspects.far_values(table, column)
        rows = _update(db, f"UPDATE {t} SET {c} = NULL WHERE rowid IN ({far})")
        return f"Made {_rows(rows, 'value')} in {place} blank."
    if finding.kind == "text_among_numbers":
        rows = _reread(db, table, column, reread_numbers(_texts(db, t, c)))
        return f"Made {_rows(rows, 'value')} in {place} blank. The rest are numbers now."
    if finding.kind == "mixed_dates":
        _reread(db, table, column, reread_dates(_texts(db, t, c)))
        return f"Read {place} as dates."
    raise NothingToRepair


def _delete(db: duckdb.DuckDBPyConnection, table: str, rows: str | None) -> int:
    if rows is None:
        raise NothingToRepair
    return _update(db, f"DELETE FROM {quote_name(table)} WHERE rowid IN ({rows})")


def _retype(db: duckdb.DuckDBPyConnection, table: str) -> None:
    """The word "Total" keeps a whole column as text. Without it, read the column again."""
    t = quote_name(table)
    for name, kind in _columns(db, table).items():
        c = quote_name(name)
        without_digit = f"SELECT COUNT(*) FROM {t} WHERE NOT regexp_matches({c}::VARCHAR, '[0-9]')"
        if kind != "text" or _number(db, without_digit):
            continue
        texts = _texts(db, t, c)
        for reread in (reread_numbers(texts), reread_dates(texts)):
            if texts and reread and len(reread.values) == len(texts):
                _reread(db, table, name, reread)
                break


def _update(db: duckdb.DuckDBPyConnection, sql: str) -> int:
    changed = int(db.execute(sql).fetchall()[0][0])
    if not changed:
        raise NothingToRepair
    return changed


def _reread(db: duckdb.DuckDBPyConnection, table: str, column: str, reread: Reread | None) -> int:
    """Give a text column its real type. Returns how many values became blank."""
    if reread is None:
        raise NothingToRepair
    t, c = quote_name(table), quote_name(column)
    filled = _number(db, f"SELECT COUNT({c}) FROM {t}")
    db.execute("CREATE TEMP TABLE reread (written VARCHAR, value VARCHAR)")
    db.execute(
        "INSERT INTO reread SELECT UNNEST(?::VARCHAR[]), UNNEST(?::VARCHAR[])",
        [list(reread.values), list(reread.values.values())],
    )
    db.execute(
        f"UPDATE {t} SET {c} = (SELECT value FROM reread WHERE written = {c}) WHERE {c} IS NOT NULL"
    )
    db.execute("DROP TABLE reread")
    # DuckDB converts deleted rows too. TRY_CAST lets it pass over a deleted "Total".
    db.execute(
        f"ALTER TABLE {t} ALTER {c} SET DATA TYPE {reread.type} "
        f"USING TRY_CAST({c} AS {reread.type})"
    )
    if reread.currency:
        db.execute(f"COMMENT ON COLUMN {t}.{c} IS {quote_text(CURRENCY_COMMENT + reread.currency)}")
    return filled - _number(db, f"SELECT COUNT({c}) FROM {t}")


def _number(db: duckdb.DuckDBPyConnection, sql: str) -> int:
    return int(db.execute(sql).fetchall()[0][0])


def _texts(db: duckdb.DuckDBPyConnection, t: str, c: str) -> set[str]:
    rows = db.execute(f"SELECT DISTINCT {c} FROM {t} WHERE {c} IS NOT NULL").fetchall()
    return {text for (text,) in rows}


def _columns(db: duckdb.DuckDBPyConnection, table: str) -> suspects.Columns:
    rows = db.execute(
        "SELECT column_name, data_type FROM duckdb_columns() WHERE table_name = ? "
        "ORDER BY column_index",
        [table],
    ).fetchall()
    return {name: column_type(kind) for name, kind in rows}


def _rows(count: int, one: str) -> str:
    return f"{count:,} {one}{'' if count == 1 else 's'}"
