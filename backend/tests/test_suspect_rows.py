"""Rows that don't look like real records: what the file check says, and when a query used them."""

import pytest
from conftest import MakeDataset

from queryproof import engine
from queryproof.checker import inspect
from queryproof.file_check import check_files
from queryproof.models import Check, Dataset

REPORT = "product,city,amount\nRice,Pune,100\nOil,Delhi,200\n"
ORDERS = "order_id,city,amount\n" + "\n".join(f"{n},Pune,{100 + n}" for n in range(1, 21))


def found_in(dataset: Dataset, sql: str) -> Check | None:
    checks = inspect(dataset, sql, []).checks
    return next((c for c in checks if c.id == "suspect_rows"), None)


def state(dataset: Dataset, sql: str) -> str | None:
    found = found_in(dataset, sql)
    return found.state if found else None


def rows_behind(dataset: Dataset, sql: str) -> list[list[object]]:
    found = found_in(dataset, sql)
    assert found and found.evidence_sql
    with engine.connect(dataset) as db:
        return [list(row) for row in engine.run(db, found.evidence_sql).rows]


@pytest.mark.parametrize(
    "last",
    ["Total,,300", "TOTAL:,,300", "Grand Total,,300", "Subtotal,-,300", "Pune Total,,100"],
)
def test_a_total_row_is_found_in_the_file_and_in_the_answer(make: MakeDataset, last: str) -> None:
    made = make(t=REPORT + last)

    assert "total_row" in [f.kind for f in check_files(made)]
    assert state(made, "SELECT SUM(amount) FROM t") == "problem"
    assert state(made, "SELECT COUNT(*) FROM t") == "problem"
    assert state(made, "SELECT city, SUM(amount) FROM t GROUP BY city") == "problem"


def test_a_total_row_without_a_blank_is_known_by_its_amount(make: MakeDataset) -> None:
    made = make(t="product,amount\nRice,100\nOil,200\nTotal,300")

    found = found_in(made, "SELECT SUM(amount) FROM t")
    assert found and found.finding == (
        "1 row looks like a total of other rows, so the same amounts may be counted again. "
        "You can fix this on the Data page."
    )
    assert rows_behind(made, "SELECT SUM(amount) FROM t") == [["Total", 300]]


@pytest.mark.parametrize(
    "last", ["Total,Pune,50", "Colgate Total,Pune,50", "Totally Rice,,50", "Soap,,300"]
)
def test_a_product_that_is_called_total_is_fine(make: MakeDataset, last: str) -> None:
    made = make(t=REPORT + last)

    assert "total_row" not in [f.kind for f in check_files(made)]
    assert state(made, "SELECT SUM(amount) FROM t") == "fine"


def test_a_filter_that_leaves_the_row_out_is_fine(make: MakeDataset) -> None:
    made = make(t=REPORT + "Total,,300")

    assert state(made, "SELECT SUM(amount) FROM t WHERE city IS NOT NULL") == "fine"
    assert state(made, "SELECT SUM(amount) FROM t WHERE city = 'Pune'") == "fine"


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("SELECT SUM(amount) FROM t", "problem"),
        ("SELECT AVG(amount) FROM t", "problem"),
        ("SELECT COUNT(*) FROM t", "problem"),
        ("SELECT SUM(amount) FROM (SELECT amount FROM t LIMIT 100)", "problem"),
        ("SELECT MAX(amount) FROM t", "fine"),
        ("SELECT COUNT(DISTINCT order_id) FROM t", "fine"),
        ("SELECT SUM(amount) FROM t WHERE order_id <> 3", "fine"),
        ("SELECT SUM(amount) FROM (SELECT DISTINCT * FROM t)", "fine"),
    ],
)
def test_copied_rows(make: MakeDataset, sql: str, expected: str) -> None:
    assert state(make(t=ORDERS + "\n3,Pune,103"), sql) == expected


def test_copied_rows_are_shown_together(make: MakeDataset) -> None:
    made = make(orders=ORDERS + "\n3,Pune,103")
    sql = "SELECT SUM(amount) FROM orders"

    found = found_in(made, sql)
    assert found and found.finding == (
        "1 order is an exact copy of another row and was counted again. "
        "You can fix this on the Data page."
    )
    assert rows_behind(made, sql) == [[2, 3, "Pune", 103]]


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("SELECT SUM(amount) FROM t", "problem"),
        ("SELECT MAX(amount) FROM t", "problem"),
        ("SELECT order_id FROM t ORDER BY amount DESC LIMIT 1", "problem"),
        ("SELECT COUNT(*) FROM t", "fine"),
        ("SELECT SUM(amount) FROM t WHERE amount < 1000", "fine"),
    ],
)
def test_an_amount_far_above_all_the_others(make: MakeDataset, sql: str, expected: str) -> None:
    made = make(t=ORDERS + "\n21,Pune,99999999")

    assert state(made, sql) == expected
    if expected == "problem":
        assert rows_behind(made, sql) == [[21, "Pune", 99999999]]


def test_a_large_order_is_not_a_typing_mistake(make: MakeDataset) -> None:
    assert state(make(t=ORDERS + "\n21,Pune,900"), "SELECT SUM(amount) FROM t") == "fine"


@pytest.mark.parametrize(("suffix", "expected"), [("", "fine"), ("\nTotal,,2210", "not_checked")])
def test_a_query_that_cannot_be_followed_is_only_in_doubt_when_a_row_is_suspicious(
    make: MakeDataset, suffix: str, expected: str
) -> None:
    sql = "SELECT order_id, SUM(amount) OVER () FROM t"

    assert state(make(t=ORDERS + suffix), sql) == expected


def test_awkward_names(make: MakeDataset) -> None:
    made = make(t="""it's,"a ""b"" c"\nx,5\ny,6\nTotal,11""")

    assert [f.kind for f in check_files(made)] == ["total_row"]


CITIES = "id,city,amount\n" + "\n".join(f"{n},Mumbai,{n}" for n in range(1, 41)) + "\n41,Mumbay,5"


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("SELECT city, SUM(amount) FROM t GROUP BY city", "problem"),
        ("SELECT SUM(amount) FROM t WHERE city = 'Mumbai'", "problem"),
        ("SELECT SUM(amount) FROM t WHERE city IN ('Mumbai', 'Mumbay')", "fine"),
        ("SELECT SUM(amount) FROM t", "fine"),
    ],
)
def test_a_misspelled_city(make: MakeDataset, sql: str, expected: str) -> None:
    assert state(make(t=CITIES), sql) == expected


def test_a_total_row_without_words(make: MakeDataset) -> None:
    made = make(t=REPORT + "Soap,Pune,50\n,,350")

    assert "total_row" in [f.kind for f in check_files(made)]
