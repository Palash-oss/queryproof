from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import duckdb
import pytest

from queryproof.datasets import open_dataset

TABLES = ["customers", "orders", "order_items"]


def query(sql: str) -> list[tuple[Any, ...]]:
    with open_dataset("sample") as db:
        return db.execute(sql).fetchall()


def test_facts_about_the_sample_shop() -> None:
    assert query("SELECT COUNT(*) FROM customers") == [(60,)]
    assert query("SELECT COUNT(*), MIN(order_date)::TEXT, MAX(order_date)::TEXT FROM orders") == [
        (240, "2026-01-01", "2026-05-31")
    ]
    assert query("SELECT COUNT(*), SUM(total) FROM orders WHERE status <> 'cancelled'") == [
        (225, 832054)
    ]


def test_facts_about_orders_joined_to_their_items() -> None:
    # An order with three items appears three times here. The 7 gift cards that weren't
    # cancelled have no items, so 218 of the 225 orders are left.
    joined = "FROM orders o JOIN order_items i ON i.order_id = o.id WHERE o.status <> 'cancelled'"

    assert query(f"SELECT COUNT(DISTINCT o.id), COUNT(*), SUM(o.total) {joined}") == [
        (218, 437, 1940358)
    ]


def test_dates_and_money_have_proper_types() -> None:
    sql = "SELECT typeof(order_date), typeof(total) FROM orders LIMIT 1"

    assert query(sql) == [("DATE", "DOUBLE")]


def test_the_sample_shop_is_read_only() -> None:
    with pytest.raises(duckdb.InvalidInputException):
        query("DELETE FROM orders")


def test_every_build_holds_the_same_rows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def build_in(folder: str) -> list[list[tuple[Any, ...]]]:
        monkeypatch.setenv("QUERYPROOF_DATA_DIR", str(tmp_path / folder))
        return [query(f"SELECT * FROM {table} ORDER BY id") for table in TABLES]

    assert build_in("one") == build_in("two")


def test_an_existing_file_is_reused(data_dir: Path) -> None:
    query("SELECT 1")
    before = [(path, path.stat().st_mtime_ns) for path in data_dir.rglob("*")]
    query("SELECT 1")

    assert [(path, path.stat().st_mtime_ns) for path in data_dir.rglob("*")] == before


def test_many_first_visits_at_once(data_dir: Path) -> None:
    with ThreadPoolExecutor(8) as pool:
        counts = list(pool.map(lambda _: query("SELECT COUNT(*) FROM orders"), range(8)))

    assert counts == [[(240,)]] * 8
    assert len([path for path in data_dir.rglob("*") if path.is_file()]) == 1
