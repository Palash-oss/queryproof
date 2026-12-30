"""Runs the checks' own small queries, within one time limit for all of them together."""

import time

import duckdb

from queryproof import engine
from queryproof.models import Cell

SECONDS_FOR_ALL_CHECKS = 5.0


class Database:
    def __init__(self, db: duckdb.DuckDBPyConnection) -> None:
        self.db = db
        # Table name to column name to DuckDB type, all names in lower case.
        self.columns: dict[str, dict[str, str]] = {}
        self._answers: dict[str, list[list[Cell]]] = {}
        self._stop_at = float("inf")
        for table, column, data_type in db.execute(
            "SELECT table_name, column_name, data_type FROM duckdb_columns()"
            " WHERE NOT internal AND schema_name = 'main' ORDER BY table_oid, column_index"
        ).fetchall():
            self.columns.setdefault(table.lower(), {})[column.lower()] = data_type

    def start_clock(self) -> None:
        self._stop_at = time.monotonic() + SECONDS_FOR_ALL_CHECKS

    def seconds_left(self) -> float:
        seconds = min(self._stop_at - time.monotonic(), engine.TIME_LIMIT_SECONDS)
        if seconds <= 0:
            raise engine.QueryTimedOut("The checks ran out of time.")
        return seconds

    def rows(self, sql: str) -> list[list[Cell]]:
        """Run a query, or reuse its answer when a check already asked the same thing."""
        if sql not in self._answers:
            self._answers[sql] = engine.run(self.db, sql, seconds=self.seconds_left()).rows
        return self._answers[sql]

    def numbers(self, sql: str) -> list[int]:
        """The first row of a query that only counts things."""
        return [int(value or 0) for value in self.rows(sql)[0]]

    def number(self, sql: str) -> int:
        return self.numbers(sql)[0]

    def column_type(self, table: str, column: str) -> engine.ColumnType | None:
        data_type = self.columns.get(table.lower(), {}).get(column.lower())
        return engine.column_type(data_type) if data_type else None
