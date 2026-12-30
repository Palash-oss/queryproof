import json
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import duckdb
import pytest

from queryproof import engine
from queryproof.checker import inspect
from queryproof.models import Dataset


@pytest.fixture(scope="module")
def dataset(tmp_path_factory: pytest.TempPathFactory) -> Dataset:
    path = tmp_path_factory.mktemp("engine") / "small.duckdb"
    with duckdb.connect(str(path)) as db:
        db.execute("CREATE TABLE numbers AS SELECT range AS n FROM range(5000)")
    return Dataset(id="small", name="Small", path=path)


@pytest.fixture
def db(dataset: Dataset) -> Iterator[duckdb.DuckDBPyConnection]:
    with engine.connect(dataset) as connection:
        yield connection


@pytest.mark.parametrize(
    "attack",
    [
        "SELECT * FROM '{folder}/secret.csv'",
        "SELECT * FROM read_csv('{folder}/secret.csv')",
        "SELECT * FROM read_text('{folder}/secret.csv')",
        "SELECT * FROM read_blob('{folder}/secret.csv')",
        "SELECT * FROM sniff_csv('{folder}/secret.csv')",
        "SELECT * FROM glob('{folder}/*')",
        "SELECT * FROM query('SELECT * FROM read_text(''{folder}/secret.csv'')')",
        "COPY numbers TO '{folder}/out.csv'",
        "COPY (SELECT 1) TO '{folder}/out.parquet' (FORMAT parquet)",
        "EXPORT DATABASE '{folder}/export'",
        "ATTACH '{folder}/other.duckdb' AS other",
        "ATTACH '{folder}/secret.csv' AS other (READ_ONLY)",
        "INSTALL httpfs",
        "LOAD httpfs",
        "SELECT * FROM read_csv('https://example.com/a.csv')",
        "SET enable_external_access = true",
        "RESET enable_external_access",
        "SET lock_configuration = false",
        "SET memory_limit = '8GB'",
        "SET threads = 16",
        "PRAGMA threads = 16",
        "SET home_directory = '{folder}'",
        "CREATE SECRET (TYPE s3, KEY_ID 'a', SECRET 'b')",
        "SELECT getenv('PATH')",
        "INSERT INTO numbers VALUES (1)",
        "DELETE FROM numbers",
        "DROP TABLE numbers",
        "CREATE TABLE copied AS SELECT * FROM numbers",
        "UPDATE numbers SET n = 0",
    ],
)
def test_the_locked_database_blocks_attacks_without_the_checker(
    db: duckdb.DuckDBPyConnection, tmp_path: Path, attack: str
) -> None:
    folder = tmp_path / "files"
    folder.mkdir()
    (folder / "secret.csv").write_text("password\nhunter2\n")
    with pytest.raises(engine.QueryFailed) as failure:
        engine.run(db, attack.format(folder=folder.as_posix()))
    assert "hunter2" not in failure.value.message
    assert [file.name for file in folder.iterdir()] == ["secret.csv"]


def test_python_variables_cannot_be_read(db: duckdb.DuckDBPyConnection) -> None:
    secret_values = {"password": ["hunter2"]}  # noqa: F841
    with pytest.raises(engine.QueryFailed):
        engine.run(db, "SELECT * FROM secret_values")


def test_a_slow_query_is_stopped_and_the_connection_still_works(
    db: duckdb.DuckDBPyConnection,
) -> None:
    started = time.monotonic()
    with pytest.raises(engine.QueryTimedOut, match="more than 0.2 seconds"):
        engine.run(
            db, "SELECT SUM(a.n * b.n * c.n) FROM numbers a, numbers b, numbers c", seconds=0.2
        )
    assert time.monotonic() - started < 3
    assert engine.run(db, "SELECT COUNT(*) FROM numbers").rows == [[5000]]


def test_the_time_limit_never_hits_the_next_query(db: duckdb.DuckDBPyConnection) -> None:
    """Many queries that finish at about the moment their timer fires."""
    for _ in range(150):
        try:
            engine.run(db, "SELECT SUM(n) FROM numbers", seconds=0.0005)
        except engine.QueryTimedOut:
            pass
        assert engine.run(db, "SELECT COUNT(*) FROM numbers").rows == [[5000]]


def test_too_much_memory_fails_plainly(db: duckdb.DuckDBPyConnection) -> None:
    with pytest.raises(engine.QueryFailed, match="needs more memory"):
        engine.run(db, "SELECT len(list(repeat('x', 1000) || range)) FROM range(5000000)")


def test_rows_are_capped_and_marked(db: duckdb.DuckDBPyConnection) -> None:
    result = engine.run(db, "SELECT n FROM numbers ORDER BY n")
    assert (len(result.rows), result.truncated) == (1000, True)
    assert not engine.run(db, "SELECT n FROM numbers LIMIT 1000").truncated


def test_pages_continue_where_the_last_one_ended(db: duckdb.DuckDBPyConnection) -> None:
    sql = "SELECT n FROM numbers ORDER BY n"
    assert engine.run(db, sql, max_rows=2, offset=4000).rows == [[4000], [4001]]
    last = engine.run(db, sql, max_rows=10, offset=4998)
    assert (last.rows, last.truncated) == ([[4998], [4999]], False)
    assert engine.run(db, sql, offset=9000).rows == []


def test_cells_are_safe_for_json(db: duckdb.DuckDBPyConnection) -> None:
    result = engine.run(
        db,
        "SELECT 1.50::DECIMAL(10, 2), DATE '2026-05-31', TIMESTAMP '2026-05-31 10:00:00',"
        " 'nan'::DOUBLE, 'infinity'::DOUBLE, true, NULL, [1, 2], {'a': 1}, 'ab'::BLOB,"
        " INTERVAL 3 DAY, repeat('x', 20000), TIMESTAMPTZ '2026-05-31 10:00:00+00'",
    )
    row = result.rows[0]
    assert row[:7] == [1.5, "2026-05-31", "2026-05-31T10:00:00", None, None, True, None]
    assert row[7:10] == ["[1, 2]", "{'a': 1}", "ab"]
    assert len(str(row[11])) < 11000
    json.dumps(result.model_dump(), allow_nan=False)


def test_column_types_and_repeated_names(db: duckdb.DuckDBPyConnection) -> None:
    result = engine.run(
        db, "SELECT 1 AS a, 'x' AS a, DATE '2026-01-01' AS d, true AS yes, [1] AS list, 2.5 AS n"
    )
    assert [column.name for column in result.columns] == ["a", "a", "d", "yes", "list", "n"]
    assert [column.type for column in result.columns] == [
        "number",
        "text",
        "date",
        "yes_no",
        "text",
        "number",
    ]
    assert result.rows[0][:2] == [1, "x"]


def test_errors_are_the_databases_own_words(db: duckdb.DuckDBPyConnection) -> None:
    with pytest.raises(engine.QueryFailed) as failure:
        engine.run(db, "SELECT missing FROM numbers")
    assert "missing" in failure.value.message
    assert "LINE" not in failure.value.message


def test_two_connections_can_be_open_together(dataset: Dataset) -> None:
    with engine.connect(dataset) as first, engine.connect(dataset) as second:
        assert engine.run(first, "SELECT 1").rows == engine.run(second, "SELECT 1").rows


def test_the_memory_limit_is_a_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("QUERYPROOF_QUERY_MEMORY_MB", raising=False)
    assert engine.memory_limit_mb() == 512
    monkeypatch.setenv("QUERYPROOF_QUERY_MEMORY_MB", "150")
    assert engine.memory_limit_mb() == 150


@pytest.mark.parametrize("setting", ["lots", "150MB", "1.5", "0", "-5"])
def test_a_bad_memory_limit_fails_clearly_at_start(setting: str) -> None:
    started = subprocess.run(
        [sys.executable, "-c", "import queryproof.engine"],
        env={**os.environ, "QUERYPROOF_QUERY_MEMORY_MB": setting},
        capture_output=True,
        text=True,
    )
    assert started.returncode != 0
    assert "QUERYPROOF_QUERY_MEMORY_MB must be a whole number of MB" in started.stderr


def test_checks_on_100_000_rows_work_with_150_mb(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(engine.LOCKED_DOWN, "memory_limit", "150MB")
    path = tmp_path / "large.duckdb"
    with duckdb.connect(str(path)) as db:
        db.execute(
            "CREATE TABLE customers AS SELECT range AS id,"
            " ['Mumbai', 'mumbai', 'Pune'][1 + range % 3] AS city FROM range(20000);"
            "CREATE TABLE orders AS SELECT range AS id, range % 20000 AS customer_id,"
            " DATE '2025-01-01' + (range % 365)::INTEGER AS order_date,"
            " 'note ' || range AS note, (range % 977)::DOUBLE AS total FROM range(100000);"
            "CREATE TABLE order_items AS SELECT range AS id, range * 7 % 95000 AS order_id"
            " FROM range(100000);"
        )
    dataset = Dataset(id="large", name="Large", path=path)
    joined = inspect(
        dataset,
        "SELECT c.city, SUM(o.total) FROM orders o JOIN order_items i ON i.order_id = o.id"
        " JOIN customers c ON c.id = o.customer_id WHERE o.order_date < '2026-06-01'"
        " GROUP BY c.city",
        [],
    )
    grouped = inspect(dataset, "SELECT note, SUM(total) FROM orders GROUP BY note", [])
    for inspection in (joined, grouped):
        assert inspection.error is None
        assert "not_checked" not in {check.state for check in inspection.checks}
    assert joined.correction is not None

    with engine.connect(dataset) as db:
        with pytest.raises(engine.QueryFailed, match="needs more memory"):
            engine.run(db, "SELECT len(list(repeat('x', 1000) || range)) FROM range(1000000)")
        assert engine.run(db, "SELECT COUNT(*) FROM orders").rows == [[100000]]
