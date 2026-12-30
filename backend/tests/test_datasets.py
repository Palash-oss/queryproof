from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from conftest import MakeDataset

from queryproof import datasets, engine
from queryproof.csv_files import BadFile
from queryproof.models import Dataset, Link

TABLES = ["customers", "orders", "order_items"]


def query(dataset: Dataset, sql: str) -> list[tuple[Any, ...]]:
    with engine.connect(dataset) as db:
        return db.execute(sql).fetchall()


# --- The sample shop ------------------------------------------------------------------


def test_facts_about_the_sample_shop(sample: Dataset) -> None:
    assert (sample.id, sample.name, sample.currency) == ("sample", "Sample shop", "INR")
    assert query(sample, "SELECT COUNT(*) FROM customers") == [(60,)]
    dates = "SELECT COUNT(*), MIN(order_date)::TEXT, MAX(order_date)::TEXT FROM orders"
    assert query(sample, dates) == [(240, "2026-01-01", "2026-05-31")]
    live = "SELECT COUNT(*), SUM(total) FROM orders WHERE status <> 'cancelled'"
    assert query(sample, live) == [(225, 832054)]


def test_facts_about_orders_joined_to_their_items(sample: Dataset) -> None:
    # An order with three items appears three times here. The 7 gift cards that weren't
    # cancelled have no items, so 218 of the 225 orders are left.
    joined = "FROM orders o JOIN order_items i ON i.order_id = o.id WHERE o.status <> 'cancelled'"

    assert query(sample, f"SELECT COUNT(DISTINCT o.id), COUNT(*), SUM(o.total) {joined}") == [
        (218, 437, 1940358)
    ]


def test_every_build_of_the_sample_holds_the_same_rows(
    sample: Dataset, empty_data_dir: Path
) -> None:
    again = datasets.sample()

    assert again.path != sample.path
    for table in TABLES:
        rows = f"SELECT * FROM {table} ORDER BY id"
        assert query(again, rows) == query(sample, rows)


def test_the_sample_file_is_reused(sample: Dataset) -> None:
    before = sample.path.stat().st_mtime_ns

    assert datasets.sample() == sample
    assert sample.path.stat().st_mtime_ns == before


def test_many_first_visits_at_once(empty_data_dir: Path) -> None:
    def visit(_: int) -> list[tuple[Any, ...]]:
        return query(datasets.sample(), "SELECT COUNT(*) FROM orders")

    with ThreadPoolExecutor(8) as pool:
        counts = list(pool.map(visit, range(8)))

    assert counts == [[(240,)]] * 8
    assert len([path for path in empty_data_dir.rglob("*") if path.is_file()]) == 1


def test_an_unusable_data_folder(empty_data_dir: Path) -> None:
    empty_data_dir.write_text("a file where the folder should be")

    with pytest.raises(datasets.DatasetUnavailable):
        datasets.sample()


def test_the_sample_shop_cannot_be_deleted_or_added_to(sample: Dataset) -> None:
    with pytest.raises(ValueError):
        datasets.delete(sample)
    with pytest.raises(ValueError):
        datasets.add_files(sample, [("a.csv", b"a\n1")])
    assert sample.path.exists()


# --- Describing -----------------------------------------------------------------------


def test_describe_the_sample_shop(sample: Dataset) -> None:
    tables = datasets.describe(sample)

    assert [(table.name, table.row_count) for table in tables] == [
        ("customers", 60),
        ("orders", 240),
        ("order_items", 467),
    ]
    assert [(column.name, column.type) for column in tables[1].columns] == [
        ("id", "number"),
        ("customer_id", "number"),
        ("order_date", "date"),
        ("status", "text"),
        ("total", "number"),
    ]


def test_column_profile(practice: Dataset) -> None:
    amount = datasets.column_profile(practice, "practice_orders", "amount")
    city = datasets.column_profile(practice, "practice_orders", "city")
    dates = datasets.column_profile(practice, "practice_orders", "order_date")

    assert (amount.type, amount.row_count, amount.blanks, amount.distinct) == ("number", 10, 1, 8)
    assert (amount.lowest, amount.highest) == (500, 2000)
    assert [(c.value, c.count) for c in city.common][:3] == [
        ("Mumbai", 3),
        ("Pune", 3),
        ("Delhi", 2),
    ]
    assert (dates.lowest, dates.highest) == ("2026-01-05", "2026-01-28")


def test_unknown_tables_and_columns(sample: Dataset) -> None:
    for table, column in [("nope", "id"), ("orders", "nope"), ('orders" --', "id")]:
        with pytest.raises(datasets.UnknownColumn):
            datasets.column_profile(sample, table, column)
    with pytest.raises(datasets.UnknownColumn):
        datasets.preview(sample, "nope")


def test_preview_keeps_the_order_of_the_file(make: MakeDataset) -> None:
    made = make(names="name\n" + "\n".join(f"n{number}" for number in range(80)))

    assert [row[0] for row in datasets.preview(made, "names").rows] == [f"n{n}" for n in range(50)]


# --- Creating, adding and deleting ----------------------------------------------------


def test_two_files_can_be_joined(practice: Dataset) -> None:
    joined = (
        "SELECT SUM(amount) FROM practice_orders JOIN practice_payments "
        "ON practice_payments.order_id = practice_orders.order_id"
    )

    assert query(practice, "SELECT SUM(amount) FROM practice_orders") == [(10000,)]
    assert query(practice, joined) == [(12000,)]


def test_storage_never_uses_a_name_from_the_file(data_dir: Path) -> None:
    made = datasets.create("d1", [("../../evil.csv", b"a\n1")]).dataset

    assert made.path == data_dir / "d1" / "data.duckdb"
    assert [table.name for table in datasets.describe(made)] == ["evil"]
    assert sorted(path.name for path in (data_dir / "d1").iterdir()) == ["data.duckdb"]


@pytest.mark.parametrize("dataset_id", ["../up", "a/b", "", "sample", "a" * 65])
def test_ids_that_could_leave_the_folder_are_refused(dataset_id: str) -> None:
    with pytest.raises(ValueError):
        datasets.create(dataset_id, [("a.csv", b"a\n1")])


def test_locate_finds_a_dataset_again(practice: Dataset) -> None:
    assert datasets.locate(practice.id, practice.name, practice.currency) == practice


def test_adding_a_file_keeps_what_was_there(make: MakeDataset) -> None:
    made = make(orders="id,total\n1,5")
    added = datasets.add_files(made, [("orders.csv", b"id,total\n1,9"), ("c.csv", b"x\n1")])

    assert [table.name for table in datasets.describe(added.dataset)] == ["orders", "orders_2", "c"]
    assert query(added.dataset, "SELECT * FROM orders") == [(1, 5)]
    assert added.dataset.name == "orders and 2 more"


def test_a_bad_file_leaves_the_dataset_as_it_was(make: MakeDataset) -> None:
    made = make(orders="id,total\n1,5")
    before = made.path.read_bytes()

    with pytest.raises(BadFile):
        datasets.add_files(made, [("good.csv", b"a\n1"), ("bad.csv", b"a,b\n1")])

    assert made.path.read_bytes() == before
    assert [path.name for path in made.path.parent.iterdir()] == ["data.duckdb"]


def test_a_bad_file_in_a_new_dataset_leaves_nothing(data_dir: Path) -> None:
    with pytest.raises(BadFile):
        datasets.create("d1", [("good.csv", b"a\n1"), ("bad.csv", b"")])

    assert not (data_dir / "d1").exists()


def test_files_can_be_added_while_someone_reads(make: MakeDataset) -> None:
    made = make(orders="id\n1")

    def add(number: int) -> None:
        datasets.add_files(made, [(f"extra{number}.csv", b"a\n1")])

    def read(_: int) -> int:
        return len(datasets.describe(made))

    with ThreadPoolExecutor(6) as pool:
        adding = [pool.submit(add, number) for number in range(4)]
        assert all(count >= 1 for count in pool.map(read, range(60)))
        for job in adding:
            job.result()

    assert len(datasets.describe(made)) == 5


def test_no_more_than_ten_files(make: MakeDataset) -> None:
    made = make(**{f"f{number}": "a\n1" for number in range(9)})
    two = [("x.csv", b"a\n1"), ("y.csv", b"a\n1")]

    with pytest.raises(BadFile, match="10 files"):
        datasets.add_files(made, two)
    assert len(datasets.describe(datasets.add_files(made, two[:1]).dataset)) == 10


def test_delete_removes_the_folder(practice: Dataset) -> None:
    datasets.delete(practice)
    datasets.delete(practice)

    assert not practice.path.parent.exists()


# --- Currency -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "currency"),
    [
        ("price\n₹5", "INR"),
        ("price (₹)\n5", "INR"),
        ("price\n5 €", "EUR"),
        ("price\n$5", None),
        ("price\n5", None),
        ("price,cost\n₹5,$4", None),
    ],
)
def test_currency(make: MakeDataset, text: str, currency: str | None) -> None:
    made = make(prices=text)

    assert made.currency == currency


def test_a_second_currency_in_a_later_file_makes_it_uncertain(make: MakeDataset) -> None:
    made = make(prices="price\n$5")
    added = datasets.add_files(made, [("more.csv", "price\n₹5".encode())])

    assert added.dataset.currency is None


# --- Links ----------------------------------------------------------------------------


def linked(dataset: Dataset) -> list[tuple[str, str, str, str]]:
    return [(x.table, x.column, x.to_table, x.to_column) for x in datasets.links(dataset)]


def test_links_in_the_sample_shop(sample: Dataset) -> None:
    assert datasets.links(sample) == [
        Link(table="orders", column="customer_id", to_table="customers", to_column="id"),
        Link(table="order_items", column="order_id", to_table="orders", to_column="id"),
    ]


def test_a_shared_id_links_to_the_side_without_repeats(practice: Dataset) -> None:
    assert linked(practice) == [("practice_payments", "order_id", "practice_orders", "order_id")]


@pytest.mark.parametrize("name", ["email", "phone", "product_code", "invoice_number", "order_no"])
def test_shared_contacts_codes_and_numbers_link(make: MakeDataset, name: str) -> None:
    made = make(people=f"{name},age\n71,4\n72,5", visits=f"{name},place\n71,a\n71,b\n72,c")

    assert linked(made) == [("visits", name, "people", name)]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("id,name\n1,a\n2,b", "id,city\n1,x\n2,y"),  # Every table has an id.
        ("sr_no,name\n1,a\n2,b", "sr_no,city\n1,x\n2,y"),  # Both only count their rows.
        ("city,a\nx,1", "city,b\nx,2"),  # A shared name that isn't an id.
        ("shop_id,a\n1,1\n1,2", "shop_id,b\n1,1\n1,2"),  # Repeats on both sides.
        ("item_code,a\n1,1\n2,2", "item_code,b\n8,1\n8,2\n9,2"),  # Nothing matches.
        ("item_code,a\nx1,1\nx2,2", "item_code,b\n1,1\n1,2"),  # Text here, numbers there.
        ("x_code,y_code\n1,1\n2,2", "x_code,y_code\n1,2\n1,1\n2,2\n2,1"),  # Two ways.
    ],
)
def test_no_link_when_it_is_not_clear(make: MakeDataset, first: str, second: str) -> None:
    assert linked(make(first=first, second=second)) == []


def test_an_id_that_could_mean_two_tables_is_not_linked(make: MakeDataset) -> None:
    made = make(
        old_customers="id\n1\n2", new_customers="id\n1\n2", orders="customer_id,total\n1,5\n1,6"
    )

    assert linked(made) == []


def test_tables_that_both_point_to_a_third_are_not_linked_to_each_other(
    make: MakeDataset,
) -> None:
    made = make(
        customers="id\n1\n2", orders="customer_id,a\n1,1\n1,2", calls="customer_id,b\n1,1\n2,2"
    )

    assert linked(made) == [
        ("orders", "customer_id", "customers", "id"),
        ("calls", "customer_id", "customers", "id"),
    ]
