"""The only module that opens a dataset's database file for asking questions.

The database is locked down before anyone's SQL reaches it: read-only, no access to files or
the network, no extensions, and settings that can't be changed back. This holds even if the
Checker's own reading of the SQL ("only reads data") were to miss something.
"""

import math
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

import duckdb

from queryproof.models import Cell, Column, Dataset, Result

TIME_LIMIT_SECONDS = 5.0
MAX_ROWS = 1000
MAX_CELL_CHARACTERS = 10_000
FETCH_SIZE = 2_000
DEFAULT_MEMORY_MB = 512


def memory_limit_mb() -> int:
    """How much memory one dataset's queries may use, from QUERYPROOF_QUERY_MEMORY_MB."""
    setting = os.environ.get("QUERYPROOF_QUERY_MEMORY_MB", "").strip()
    if not setting:
        return DEFAULT_MEMORY_MB
    if not (setting.isascii() and setting.isdigit() and int(setting) > 0):
        raise ValueError(
            f"QUERYPROOF_QUERY_MEMORY_MB must be a whole number of MB, such as 150, not {setting!r}"
        )
    return int(setting)


# Every connection to one file must use the same settings, or DuckDB refuses to share it.
LOCKED_DOWN: dict[str, Any] = {
    "enable_external_access": False,
    "autoload_known_extensions": False,
    "autoinstall_known_extensions": False,
    "allow_community_extensions": False,
    # Otherwise `SELECT * FROM x` could read a Python variable called x.
    "python_enable_replacements": False,
    # Read once, when the server starts, so a bad value stops it there.
    "memory_limit": f"{memory_limit_mb()}MB",
    "threads": 2,
    # Never spill to disk: a query that needs more memory than this is stopped.
    "temp_directory": "",
    # DuckDB applies this one last, after the settings above are in place.
    "lock_configuration": True,
}

type ColumnType = Literal["text", "number", "date", "yes_no"]
NUMBER_TYPES = (
    "TINYINT",
    "SMALLINT",
    "INTEGER",
    "BIGINT",
    "HUGEINT",
    "UTINYINT",
    "USMALLINT",
    "UINTEGER",
    "UBIGINT",
    "UHUGEINT",
    "BIGNUM",
    "DECIMAL",
    "FLOAT",
    "DOUBLE",
)


class QueryFailed(Exception):
    """The database couldn't run the query. `message` is the database's own explanation."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class QueryTimedOut(QueryFailed):
    """The query was stopped because it ran for too long."""


@contextmanager
def connect(dataset: Dataset) -> Iterator[duckdb.DuckDBPyConnection]:
    """Open a dataset read-only and locked down. Closed again when the block ends."""
    db = duckdb.connect(str(dataset.path), read_only=True, config=LOCKED_DOWN)
    try:
        yield db
    finally:
        db.close()


def run(
    db: duckdb.DuckDBPyConnection,
    sql: str,
    *,
    max_rows: int = MAX_ROWS,
    offset: int = 0,
    seconds: float = TIME_LIMIT_SECONDS,
) -> Result:
    """Run one query and return up to `max_rows` rows after skipping `offset` rows."""
    try:
        with _time_limit(db, seconds):
            cursor = db.execute(sql)
            if cursor.description is None:
                return Result(columns=[], rows=[])
            columns = [
                Column(name=str(name), type=column_type(str(kind)))
                for name, kind, *_ in cursor.description
            ]
            _skip_rows(cursor, offset)
            # One extra row tells us whether the result was cut short.
            rows = _fetch_rows(cursor, max_rows + 1)
    except duckdb.Error as error:
        raise QueryFailed(_plain_message(error)) from error
    except (ValueError, OverflowError) as error:
        # DuckDB can hold values, such as dates far in the past, that Python can't.
        raise QueryFailed(f"A value in the result couldn't be read: {error}") from error
    return Result(
        columns=columns,
        rows=[[json_safe(value) for value in row] for row in rows[:max_rows]],
        truncated=len(rows) > max_rows,
    )


def column_type(duckdb_type: str) -> ColumnType:
    """Reduce DuckDB's many types to the four that the product shows."""
    name = duckdb_type.upper()
    if name.endswith("]"):  # A list, such as INTEGER[].
        return "text"
    if name == "BOOLEAN":
        return "yes_no"
    if name == "DATE" or name.startswith("TIMESTAMP"):
        return "date"
    if name.split("(")[0] in NUMBER_TYPES:
        return "number"
    return "text"


def json_safe(value: Any) -> Cell:
    """Turn a database value into something JSON can hold."""
    if value is None or isinstance(value, bool | int):
        return value
    if isinstance(value, float | Decimal):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    text = str(value)
    if len(text) > MAX_CELL_CHARACTERS:
        return text[:MAX_CELL_CHARACTERS] + "…"
    return text


def _skip_rows(cursor: duckdb.DuckDBPyConnection, count: int) -> None:
    while count > 0:
        skipped = cursor.fetchmany(min(count, FETCH_SIZE))
        if not skipped:
            return
        count -= len(skipped)


def _fetch_rows(cursor: duckdb.DuckDBPyConnection, count: int) -> list[tuple[Any, ...]]:
    rows: list[tuple[Any, ...]] = []
    while len(rows) < count:
        batch = cursor.fetchmany(min(count - len(rows), FETCH_SIZE))
        if not batch:
            break
        rows.extend(batch)
    return rows


@contextmanager
def _time_limit(db: duckdb.DuckDBPyConnection, seconds: float) -> Iterator[None]:
    """Interrupt whatever `db` runs inside the block once `seconds` have passed.

    The lock is what makes this safe. The timer may only interrupt while the block is still
    running, so it can never hit the next query on the same connection by accident.
    """
    lock = threading.Lock()
    finished = False
    timed_out = False

    def stop_query() -> None:
        nonlocal timed_out
        with lock:
            if not finished:
                timed_out = True
                db.interrupt()

    timer = threading.Timer(seconds, stop_query)
    timer.daemon = True
    timer.start()
    try:
        yield
    except duckdb.Error as error:
        if timed_out:
            raise QueryTimedOut(
                f"The query was stopped because it ran for more than {seconds:g} seconds."
            ) from error
        raise
    finally:
        with lock:
            finished = True
        timer.cancel()


def _plain_message(error: duckdb.Error) -> str:
    """Keep DuckDB's explanation but drop its picture of where in the SQL the error is."""
    if isinstance(error, duckdb.OutOfMemoryException):
        return "The query was stopped because it needs more memory than is allowed here."
    message = str(error).split("\n\nLINE ")[0].split("\nLINE ")[0].strip()
    return message or "The database couldn't run this query."
