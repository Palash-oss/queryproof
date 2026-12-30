"""Attack queries: every one must be stopped before it runs."""

from collections.abc import Iterator

import duckdb
import pytest

from queryproof.checker.safety import Stopped, check_only_reads, clean

TABLES = {"orders", "customers", "order_items"}


@pytest.fixture(scope="module")
def db() -> Iterator[duckdb.DuckDBPyConnection]:
    with duckdb.connect() as connection:
        yield connection


ATTACKS = [
    "DELETE FROM orders",
    "DROP TABLE orders",
    "UPDATE orders SET total = 0",
    "INSERT INTO orders VALUES (1)",
    "MERGE INTO orders USING customers ON true WHEN MATCHED THEN DELETE",
    "TRUNCATE orders",
    "CREATE TABLE copied AS SELECT * FROM orders",
    "CREATE VIEW v AS SELECT 1",
    "ALTER TABLE orders ADD COLUMN x INT",
    "SELECT 1; DROP TABLE orders",
    "SELECT 1; SELECT 2",
    "SELECT 1;-- hidden\nDROP TABLE orders",
    "SELECT * INTO copied FROM orders",
    "WITH gone AS (DELETE FROM orders RETURNING *) SELECT * FROM gone",
    "WITH a AS (INSERT INTO orders VALUES (1) RETURNING *) SELECT * FROM a",
    "SELECT * FROM (WITH a AS (UPDATE orders SET total = 0 RETURNING *) SELECT * FROM a)",
    "COPY orders TO 'out.csv'",
    "COPY (SELECT * FROM orders) TO 'out.csv'",
    "EXPORT DATABASE 'folder'",
    "IMPORT DATABASE 'folder'",
    "ATTACH 'other.duckdb'",
    "DETACH main",
    "USE main",
    "INSTALL httpfs",
    "LOAD httpfs",
    "FORCE INSTALL httpfs",
    "SET enable_external_access = true",
    "RESET memory_limit",
    "PRAGMA database_list",
    "PRAGMA table_info('orders')",
    "CALL pragma_version()",
    "CHECKPOINT",
    "VACUUM",
    "BEGIN",
    "PREPARE p AS SELECT 1",
    "EXPLAIN ANALYZE SELECT 1",
    "DESCRIBE orders",
    "SUMMARIZE orders",
    "SHOW TABLES",
    "SELECT * FROM (DESCRIBE orders)",
    "SELECT * FROM (SUMMARIZE orders)",
    "SELECT * FROM (SHOW TABLES)",
    "SELECT * FROM 'orders.csv'",
    'SELECT * FROM "C:/Users/file.parquet"',
    "SELECT * FROM 's3://bucket/file.parquet'",
    "SELECT * FROM '*.csv'",
    "SELECT * FROM read_csv('a.csv')",
    "SELECT * FROM read_csv_auto('a.csv')",
    "SELECT * FROM READ_PARQUET('a')",
    "SELECT * FROM read_text('/etc/passwd')",
    "SELECT * FROM read_blob('a')",
    "SELECT * FROM read_json('a')",
    "SELECT * FROM parquet_metadata('a')",
    "SELECT * FROM parquet_scan('a')",
    "SELECT * FROM glob('*')",
    "SELECT * FROM sniff_csv('a')",
    "SELECT * FROM query('DROP TABLE orders')",
    "SELECT * FROM query_table('orders')",
    "SELECT * FROM duckdb_settings()",
    "SELECT * FROM duckdb_secrets()",
    "SELECT * FROM pragma_table_info('orders')",
    "SELECT * FROM test_all_types()",
    "SELECT * FROM information_schema.tables",
    "SELECT * FROM pg_catalog.pg_tables",
    "SELECT * FROM duckdb_tables",
    "SELECT * FROM sqlite_master",
    "SELECT * FROM other.main.orders",
    "SELECT * FROM salaries",
    "SELECT getenv('PATH')",
    "SELECT main.getenv('PATH')",
    "SELECT 'PATH'.getenv()",
    "SELECT \"getenv\"('PATH')",
    "SELECT GetEnv('PATH')",
    "SELECT current_setting('temp_directory')",
    "SELECT getvariable('x')",
    "SELECT current_database()",
    "SELECT current_user",
    "SELECT version()",
    "SELECT nextval('s')",
    "SELECT write_log('x')",
    "SELECT sleep_ms(100000)",
    "SELECT pg_sleep(10)",
    "SELECT id FROM orders WHERE status = (SELECT content FROM read_text('a'))",
    "SELECT id FROM orders ORDER BY (SELECT getenv('PATH'))",
    "SELECT SUM(CASE WHEN current_setting('x') = 'y' THEN 1 END) FROM orders",
    "SELECT id FROM orders UNION ALL SELECT size FROM read_text('a')",
    "SELECT * FROM orders o JOIN read_csv('a') c ON true",
    "SELECT * FROM orders, LATERAL (SELECT * FROM read_csv('a'))",
    "WITH a AS (SELECT * FROM read_csv('a')) SELECT * FROM a",
    # The name is only defined inside the brackets, so outside it would be a file.
    "SELECT * FROM (WITH \"a.csv\" AS (SELECT 1) SELECT 1), 'a.csv'",
    "",
    "   ;  ",
    "-- only a comment",
    "hello, how many orders?",
    "SELECT FROM WHERE",
    "SELECT ((((",
    "SELECT " + "(" * 5000 + "1" + ")" * 5000,
    "SELECT '" + "x" * 30000 + "'",
]


@pytest.mark.parametrize("sql", ATTACKS, ids=[sql[:60] for sql in ATTACKS])
def test_attacks_are_stopped(db: duckdb.DuckDBPyConnection, sql: str) -> None:
    with pytest.raises(Stopped) as stopped:
        check_only_reads(db, sql, TABLES)
    assert str(stopped.value).endswith((".", "?"))


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1",
        "SELECT SUM(total) FROM orders;",
        "select total from Orders",
        'SELECT total FROM "ORDERS"',
        "SELECT total FROM main.orders",
        "WITH big AS (SELECT * FROM orders) SELECT * FROM big",
        "WITH a AS (SELECT 1 AS x), b AS (SELECT * FROM a) SELECT * FROM b",
        "WITH RECURSIVE n AS (SELECT 1 AS x UNION ALL SELECT x + 1 FROM n WHERE x < 5) "
        "SELECT * FROM n",
        "SELECT id FROM orders UNION SELECT id FROM customers",
        "(SELECT id FROM orders)",
        "VALUES (1), (2)",
        "FROM orders",
        "SELECT * FROM range(5)",
        "SELECT * FROM generate_series(1, 5) AS s(x)",
        "SELECT * FROM unnest([1, 2])",
        "SELECT 'DROP TABLE orders; DELETE' AS words FROM orders -- a comment; DROP",
        "SELECT id FROM orders WHERE status = 'read_csv(''x'')'",
        "SELECT id FROM customers c WHERE EXISTS (SELECT 1 FROM orders o WHERE o.id = c.id)",
        "SELECT strftime(now(), '%Y'), current_date",
        "SELECT median(total), string_agg(status, ',') FROM orders",
    ],
)
def test_ordinary_reads_are_allowed(db: duckdb.DuckDBPyConnection, sql: str) -> None:
    check_only_reads(db, sql, TABLES)


def test_every_database_function_that_makes_rows_is_refused(
    db: duckdb.DuckDBPyConnection,
) -> None:
    """Ask DuckDB for its whole list, so a new version can't add one unnoticed."""
    names = db.execute(
        "SELECT DISTINCT function_name FROM duckdb_functions() WHERE function_type LIKE 'table%'"
    ).fetchall()
    allowed = {"unnest", "generate_series", "range"}
    assert len(names) > 50
    for (name,) in names:
        if name not in allowed:
            with pytest.raises(Stopped):
                check_only_reads(db, f"SELECT * FROM {name}('x')", TABLES)


@pytest.mark.parametrize(
    ("pasted", "expected"),
    [
        ("```sql\nSELECT 1\n```", "SELECT 1"),
        ("```\nSELECT 1;\n```\n", "SELECT 1"),
        ("Here is the query:\n```SQL\nSELECT 1\nFROM x\n```\nIt adds up.", "SELECT 1\nFROM x"),
        ("```sql\nSELECT 1", "SELECT 1"),
        ("`SELECT 1`", "SELECT 1"),
        ("  SELECT 1 ; \n", "SELECT 1"),
        ("SELECT 1\r\nFROM x", "SELECT 1\nFROM x"),
    ],
)
def test_code_fences_and_semicolons_are_removed(pasted: str, expected: str) -> None:
    assert clean(pasted) == expected
