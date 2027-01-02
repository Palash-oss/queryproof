"""The Checker, tested as its callers use it: a small dataset and a query in, checks out."""

import itertools
import random
from collections.abc import Callable, Iterator
from pathlib import Path

import duckdb
import pytest

from queryproof import engine
from queryproof.checker import inspect
from queryproof.models import Check, Dataset, Definition, Inspection, Result, Rule

SALES = Definition(
    id="1",
    word="sales",
    table="orders",
    column="total",
    rule=Rule(column="status", op="<>", value="cancelled"),
)

# Customer 6 has no orders. Order 7 points to a customer who doesn't exist. Orders 3 and 7 have
# no items. Order 5 is cancelled, order 6 has a blank total and order 8 a blank status.
SHOP = """
CREATE TABLE customers (id INTEGER, name TEXT, city TEXT);
INSERT INTO customers VALUES (1, 'Asha', 'Mumbai'), (2, 'Ravi', 'mumbai'), (3, 'Neha', 'Pune'),
  (4, 'Dev', 'Delhi'), (5, 'Farah', 'Mumbai '), (6, 'Imran', 'Pune');
CREATE TABLE orders (id INTEGER, customer_id INTEGER, order_date DATE, status TEXT, total DOUBLE);
INSERT INTO orders VALUES
  (1, 1, '2026-01-01', 'delivered', 1000), (2, 1, '2026-01-20', 'delivered', 500),
  (3, 2, '2026-02-10', 'delivered', 300), (4, 3, '2026-03-05', 'delivered', 200),
  (5, 3, '2026-04-01', 'cancelled', 900), (7, 99, '2026-05-10', 'delivered', 100);
CREATE TABLE order_items
  (id INTEGER, order_id INTEGER, product_id INTEGER, category TEXT, qty INTEGER, price DOUBLE);
INSERT INTO order_items VALUES (1, 1, 1, 'Kitchen', 1, 600), (2, 1, 2, 'Bedding', 2, 200),
  (3, 2, 1, 'Kitchen', 1, 500), (4, 4, 2, 'Bedding', 1, 200), (5, 5, 1, 'Kitchen', 1, 900);
CREATE TABLE products (id INTEGER, name TEXT, cost DOUBLE);
INSERT INTO products VALUES (1, 'Pan', 100), (2, 'Sheet', 50);
CREATE TABLE payments (id INTEGER, order_id INTEGER, method TEXT, amount DOUBLE);
INSERT INTO payments VALUES (1, 1, 'card', 500), (2, 1, 'cash', 500), (3, 2, 'card', 500);
CREATE TABLE visits (id INTEGER, seen_at TIMESTAMP, day_text TEXT, day_first TEXT, score DOUBLE);
INSERT INTO visits VALUES
  (1, '2026-01-01 09:00:00', '2026-01-01', '01/01/2026', 5),
  (2, '2026-01-31 23:30:00', '2026-01-31', '31/01/2026', NULL),
  (3, '2026-01-15 12:00:00', '2026-01-15', NULL, 7);
CREATE TABLE "My Sales" ("Order Date" DATE, "Total Amount" DOUBLE, "group" TEXT, "it's" TEXT);
INSERT INTO "My Sales" VALUES ('2026-01-01', 5, 'a', 'x'), ('2026-01-02', NULL, 'A', 'X');
"""

THREE_ORDERS = """
CREATE TABLE orders (id INTEGER, total DOUBLE);
INSERT INTO orders VALUES (1, 1000), (2, 500), (3, 300);
CREATE TABLE order_items (id INTEGER, order_id INTEGER);
INSERT INTO order_items VALUES (1, 1), (2, 1), (3, 2);
"""

type Look = Callable[..., Inspection]


def make(folder: Path, name: str, sql: str) -> Dataset:
    path = folder / f"{name}.duckdb"
    with duckdb.connect(str(path)) as db:
        db.execute(sql)
    return Dataset(id=name, name=name, path=path)


@pytest.fixture(scope="module")
def shop(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Dataset]:
    dataset = make(tmp_path_factory.mktemp("checker"), "shop", SHOP)
    with engine.connect(dataset):  # Keeping it open makes each later connection much faster.
        yield dataset


@pytest.fixture(scope="module")
def three(tmp_path_factory: pytest.TempPathFactory) -> Dataset:
    return make(tmp_path_factory.mktemp("checker"), "three", THREE_ORDERS)


@pytest.fixture(scope="module")
def look(shop: Dataset) -> Look:
    def run(sql: str, *definitions: Definition) -> Inspection:
        return inspect(shop, sql, list(definitions))

    return run


def check(inspection: Inspection, check_id: str) -> Check:
    return next(c for c in inspection.checks if c.id == check_id)


def states(inspection: Inspection) -> dict[str, str]:
    return {c.id: c.state for c in inspection.checks}


def evidence(dataset: Dataset, found: Check, **page: int) -> Result:
    assert found.evidence_sql
    with engine.connect(dataset) as db:
        return engine.run(db, found.evidence_sql, **page)


# The example in the spec


def test_three_orders_give_2500_and_the_correction_gives_1800(three: Dataset) -> None:
    sql = "SELECT SUM(o.total)\nFROM orders o\nJOIN order_items i ON i.order_id = o.id"
    result = inspect(three, sql, [])
    assert result.result and result.result.rows == [[2500.0]]
    twice, left_out = check(result, "counted_twice"), check(result, "left_out")
    assert twice.finding == (
        "2 orders became 3 rows after joining, so some orders were added more than once."
    )
    assert left_out.finding == (
        "1 order has no match in the joined table, so it was silently dropped."
    )
    assert [row[:3] for row in evidence(three, twice).rows] == [[2, 1, 1000.0], [2, 1, 1000.0]]
    assert evidence(three, left_out).rows == [[3, 300.0]]

    fixed = result.correction
    assert fixed and fixed.inspection.result and fixed.inspection.result.rows == [[1800.0]]
    assert fixed.inspection.sql == "SELECT SUM(o.total)\nFROM orders o"
    assert set(states(fixed.inspection).values()) == {"fine"}
    assert fixed.inspection.correction is None
    assert [(line.kind, line.text) for line in fixed.diff] == [
        ("same", "SELECT SUM(o.total)"),
        ("same", "FROM orders o"),
        ("removed", "JOIN order_items i ON i.order_id = o.id"),
    ]


# Nothing counted twice, and nothing left out

JOIN_ITEMS = "FROM orders o JOIN order_items i ON i.order_id = o.id"


@pytest.mark.parametrize(
    ("sql", "twice", "left_out"),
    [
        # One table, or nothing added up.
        ("SELECT SUM(total) FROM orders", "fine", None),
        ("SELECT * FROM orders", "fine", None),
        (f"SELECT o.id, i.category {JOIN_ITEMS}", "fine", None),
        # Every kind of aggregate that repeats change.
        (f"SELECT SUM(o.total) {JOIN_ITEMS}", "problem", "problem"),
        (f"SELECT AVG(o.total) {JOIN_ITEMS}", "problem", "problem"),
        (f"SELECT COUNT(o.id) {JOIN_ITEMS}", "problem", "problem"),
        (f"SELECT MEDIAN(o.total) {JOIN_ITEMS}", "problem", "problem"),
        (f"SELECT fsum(o.total) {JOIN_ITEMS}", "problem", "problem"),
        (f"SELECT ROUND(SUM(o.total) / 100, 2) {JOIN_ITEMS}", "problem", "problem"),
        (f"SELECT i.category {JOIN_ITEMS} GROUP BY 1 ORDER BY SUM(o.total)", "problem", "problem"),
        # Aggregates that repeats don't change.
        (f"SELECT COUNT(DISTINCT o.id) {JOIN_ITEMS}", "fine", "problem"),
        (f"SELECT MAX(o.total) {JOIN_ITEMS}", "fine", "problem"),
        # The value belongs to the table that repeats the other one.
        (f"SELECT SUM(i.qty * i.price) {JOIN_ITEMS}", "fine", "fine"),
        (f"SELECT i.category, SUM(i.qty * i.price) {JOIN_ITEMS} GROUP BY ALL", "fine", "fine"),
        (
            "SELECT SUM(i.qty * p.cost) FROM order_items i JOIN products p ON p.id = i.product_id",
            "fine",
            "fine",
        ),
        # Terms of one sum can belong to different tables.
        (f"SELECT SUM(i.price + o.total) {JOIN_ITEMS}", "problem", "problem"),
        # Two joins multiply each other.
        (
            f"SELECT SUM(i.price) {JOIN_ITEMS} JOIN payments y ON y.order_id = o.id",
            "problem",
            "problem",
        ),
        (
            f"SELECT SUM(i.price * y.amount) {JOIN_ITEMS} JOIN payments y ON y.order_id = o.id",
            "not_checked",
            "problem",
        ),
        # Other ways to write a join.
        (
            "SELECT SUM(total) FROM orders o, order_items i WHERE i.order_id = o.id",
            *["problem"] * 2,
        ),
        ("SELECT SUM(total) FROM orders o CROSS JOIN products", "problem", "fine"),
        (
            "SELECT SUM(total) FROM orders"
            " JOIN (SELECT order_id AS id FROM order_items) i USING (id)",
            "problem",
            "problem",
        ),
        ("SELECT SUM(o.total) FROM order_items i RIGHT JOIN orders o ON i.order_id = o.id",)
        + ("problem", "fine"),
        ("SELECT SUM(o.total) FROM orders o LEFT JOIN order_items i ON i.order_id = o.id",)
        + ("problem", "fine"),
        ("SELECT SUM(o.total) FROM orders o LEFT JOIN customers c ON c.id = o.customer_id",)
        + ("fine", "fine"),
        ("SELECT SUM(o.total) FROM orders o FULL JOIN customers c ON c.id = o.customer_id",)
        + ("fine", "fine"),
        ("SELECT SUM(o.total) FROM orders o JOIN customers c ON c.id = o.customer_id",)
        + ("fine", "problem"),
        # The orders are on the side that a LEFT JOIN doesn't keep.
        ("SELECT SUM(o.total) FROM customers c LEFT JOIN orders o ON o.customer_id = c.id",)
        + ("fine", "problem"),
        # WHERE turns this LEFT JOIN into an inner one, and this one it doesn't.
        (
            "SELECT SUM(o.total) FROM orders o LEFT JOIN customers c ON c.id = o.customer_id"
            " WHERE c.city <> 'Pune'",
            "fine",
            "problem",
        ),
        (
            "SELECT SUM(o.total) FROM orders o LEFT JOIN customers c ON c.id = o.customer_id"
            " WHERE c.id IS NULL",
            "fine",
            "fine",
        ),
        # The query's own filter leaves no repeats, or leaves no order without a match.
        (f"SELECT SUM(o.total) {JOIN_ITEMS} WHERE i.category = 'Kitchen'", "fine", "problem"),
        (f"SELECT SUM(o.total) {JOIN_ITEMS} WHERE o.id = 2", "fine", "fine"),
        (f"SELECT SUM(o.total) {JOIN_ITEMS} AND o.id = 2", "fine", "fine"),
        # A self join.
        (
            "SELECT SUM(a.total) FROM orders a JOIN orders b ON b.customer_id = a.customer_id",
            "problem",
            "fine",
        ),
        ("SELECT SUM(a.total) FROM orders a JOIN orders b ON b.id = a.id", "fine", "fine"),
        # CASE and FILTER choose which rows are added.
        (
            f"SELECT SUM(CASE WHEN i.category = 'Kitchen' THEN o.total ELSE 0 END) {JOIN_ITEMS}",
            "fine",
            "problem",
        ),
        (f"SELECT SUM(o.total) FILTER (WHERE i.category = 'Kitchen') {JOIN_ITEMS}",)
        + ("fine", "problem"),
        (f"SELECT SUM(CASE WHEN o.id > 0 THEN o.total END) {JOIN_ITEMS}", "problem", "problem"),
        (f"SELECT SUM(CASE WHEN i.qty > 1 THEN o.total ELSE 1 END) {JOIN_ITEMS}",)
        + ("not_checked", "problem"),
        # COUNT(*) doesn't say what it counts.
        ("SELECT COUNT(*) FROM order_items i JOIN orders o ON o.id = i.order_id",)
        + ("fine", "fine"),
        (f"SELECT COUNT(*) {JOIN_ITEMS}", "not_checked", "fine"),
        (f"SELECT COUNT(1) {JOIN_ITEMS}", "not_checked", "fine"),
        (
            f"SELECT COUNT(*) {JOIN_ITEMS} JOIN payments y ON y.order_id = o.id",
            "problem",
            "problem",
        ),
        (
            "SELECT c.id, COUNT(*) FROM customers c LEFT JOIN orders o ON o.customer_id = c.id"
            " GROUP BY c.id",
            "problem",
            "fine",
        ),
        # Nested queries and WITH.
        ("WITH x AS (SELECT o.total " + JOIN_ITEMS + ") SELECT SUM(total) FROM x",)
        + ("problem", "problem"),
        (
            "SELECT SUM(m) FROM (SELECT SUM(total) AS m FROM orders GROUP BY customer_id)",
            "fine",
            None,
        ),
        (f"SELECT AVG(m) FROM (SELECT SUM(o.total) AS m {JOIN_ITEMS} GROUP BY o.id)",)
        + ("problem", "problem"),
        (
            "WITH per AS (SELECT order_id, SUM(price) AS p FROM order_items GROUP BY 1)"
            " SELECT SUM(o.total), SUM(per.p) FROM orders o JOIN per ON per.order_id = o.id",
            "fine",
            "problem",
        ),
        (
            "WITH per AS (SELECT customer_id, SUM(total) AS t FROM orders GROUP BY 1)"
            " SELECT SUM(t) FROM per JOIN orders o ON o.customer_id = per.customer_id",
            "problem",
            "fine",
        ),
        (f"SELECT SUM(total) FROM (SELECT DISTINCT o.id, o.total {JOIN_ITEMS})", "fine", "problem"),
        (f"SELECT SUM(total) FROM (SELECT DISTINCT o.id, i.id, o.total {JOIN_ITEMS})",)
        + ("problem", "problem"),
        (
            "SELECT SUM(total) FROM orders WHERE customer_id IN"
            " (SELECT id FROM customers WHERE city = 'Mumbai')",
            "fine",
            None,
        ),
        ("SELECT SUM(total) / COUNT(id) FROM orders", "fine", None),
        (
            "SELECT city, SUM(t) FROM (SELECT (SELECT city FROM customers c"
            " WHERE c.id = o.customer_id) AS city, total AS t FROM orders o) GROUP BY city",
            "fine",
            None,
        ),
        # Shapes that aren't understood must never be called fine.
        ("SELECT SUM(total) OVER () FROM orders", "not_checked", None),
        (f"SELECT SUM(o.total) OVER () {JOIN_ITEMS}", "not_checked", None),
        ("SELECT SUM(x) FROM (SELECT SUM(total) OVER () AS x FROM orders)", *["not_checked"] * 2),
        (f"SELECT SUM(DISTINCT o.total) {JOIN_ITEMS}", "not_checked", "problem"),
        ("SELECT SUM(total) FROM (SELECT DISTINCT status, total FROM orders WHERE id < 0)", "fine")
        + (None,),
        (f"SELECT SUM(total) FROM (SELECT o.total {JOIN_ITEMS} LIMIT 3)", "not_checked", "problem"),
        (f"SELECT SUM(o.total) {JOIN_ITEMS} UNION ALL SELECT 1", *["not_checked"] * 2),
        ("SELECT SUM(x) FROM (SELECT total AS x FROM orders UNION ALL SELECT 1)",)
        + ("not_checked", "not_checked"),
        (
            "SELECT c.id, (SELECT SUM(o.total) FROM orders o JOIN order_items i"
            " ON i.order_id = o.id WHERE o.customer_id = c.id) FROM customers c",
            "not_checked",
            "not_checked",
        ),
        (
            "WITH RECURSIVE n AS (SELECT 1 AS x UNION ALL SELECT x + 1 FROM n WHERE x < 3)"
            " SELECT SUM(x) FROM n",
            "not_checked",
            "not_checked",
        ),
        ("SELECT SUM(o.total) FROM orders o SEMI JOIN customers c ON c.id = o.customer_id",)
        + ("not_checked", "not_checked"),
        ("SELECT SUM(total) FROM orders USING SAMPLE 3", "not_checked", "not_checked"),
    ],
)
def test_counting(look: Look, sql: str, twice: str, left_out: str | None) -> None:
    inspection = look(sql)
    assert inspection.error is None
    found = states(inspection)
    assert (found.get("counted_twice"), found.get("left_out")) == (twice, left_out), [
        (c.id, c.finding) for c in inspection.checks
    ]


def test_merged_rows_are_not_called_fine(look: Look) -> None:
    """Two delivered orders of the same value would be added once."""
    sql = "SELECT SUM(price) FROM (SELECT DISTINCT price FROM order_items)"
    assert states(look(sql))["counted_twice"] == "not_checked"


def test_two_mistakes_that_cancel_out_are_not_called_fine(tmp_path: Path) -> None:
    """Orders 1 and 2 merge into one row while order 3 is split in two: 3 rows, 3 orders."""
    dataset = make(
        tmp_path,
        "cancel",
        "CREATE TABLE orders (id INTEGER, total DOUBLE);"
        "INSERT INTO orders VALUES (1, 5), (2, 5), (3, 9);"
        "CREATE TABLE items (order_id INTEGER, kind TEXT);"
        "INSERT INTO items VALUES (1, 'a'), (2, 'a'), (3, 'a'), (3, 'b');",
    )
    sql = (
        "SELECT SUM(total) FROM"
        " (SELECT DISTINCT o.total, i.kind FROM orders o JOIN items i ON i.order_id = o.id)"
    )
    assert states(inspect(dataset, sql, []))["counted_twice"] == "not_checked"


def test_random_joins_against_a_simple_count(look: Look, shop: Dataset) -> None:
    """Join tables at random, then list the ids that were added and look for one that repeats."""
    tables = {"o": "orders", "i": "order_items", "c": "customers", "y": "payments"}
    links = {
        "o": {
            "i": "i.order_id = o.id",
            "c": "c.id = o.customer_id",
            "y": "y.order_id = o.id",
        }
    }
    values = {"o": "total", "i": "price", "c": "id", "y": "amount"}
    filters = ["o.id < 4", "o.total > 250", "i.qty = 1", "c.city = 'Pune'", "y.method = 'card'"]
    choose = random.Random(3)
    with engine.connect(shop) as db:
        for _ in range(60):
            others = choose.sample(list(links["o"]), choose.randint(1, 3))
            source = "orders o"
            for other in others:
                side = choose.choice(["", "", "LEFT ", "RIGHT ", "FULL "])
                source += f" {side}JOIN {tables[other]} {other} ON {links['o'][other]}"
            usable = [f for f in filters if f[0] in ["o", *others]]
            where = f" WHERE {choose.choice(usable)}" if choose.random() < 0.6 else ""
            owner = choose.choice(["o", *others])
            ids = engine.run(db, f"SELECT {owner}.id FROM {source}{where}").rows
            real = [row[0] for row in ids if row[0] is not None]
            expected = "problem" if len(real) > len(set(real)) else "fine"
            sql = f"SELECT SUM({owner}.{values[owner]}) FROM {source}{where}"
            assert states(look(sql))["counted_twice"] == expected, sql


def test_left_out_counts_only_rows_the_query_wanted(look: Look, shop: Dataset) -> None:
    left_out = check(look(f"SELECT SUM(o.total) {JOIN_ITEMS} WHERE o.total < 250"), "left_out")
    assert left_out.counts == {"left_out": 1}
    assert evidence(shop, left_out).rows == [[7, 99, "2026-05-10", "delivered", 100.0]]
    both = check(look(f"SELECT SUM(o.total) {JOIN_ITEMS}"), "left_out")
    assert both.finding == (
        "2 orders have no match in the joined table, so they were silently dropped."
    )


def test_order_totals_by_category_are_explained_and_never_corrected(look: Look) -> None:
    sql = f"SELECT i.category, SUM(o.total) AS sales {JOIN_ITEMS}"
    for where in ("", " WHERE o.status <> 'cancelled'"):
        inspection = look(f"{sql}{where} GROUP BY i.category", SALES)
        twice = check(inspection, "counted_twice")
        assert "One order can sit in several groups, so its full value is added" in twice.finding
        assert inspection.correction is None


def test_repeats_are_shown_side_by_side_in_stable_pages(look: Look, shop: Dataset) -> None:
    sql = f"SELECT SUM(o.total) {JOIN_ITEMS} JOIN customers c ON c.id = o.customer_id"
    twice = check(look(sql), "counted_twice")
    everything = evidence(shop, twice)
    assert everything.columns[0].name == "times_counted"
    assert "i.category" in [column.name for column in everything.columns]
    assert [row[:2] for row in everything.rows] == [[2, 1], [2, 1]]
    pages = [evidence(shop, twice, offset=n, max_rows=1).rows[0] for n in range(2)]
    assert pages == everything.rows


# Blank values


@pytest.mark.parametrize(
    ("sql", "state", "finding"),
    [
        ("SELECT SUM(total) FROM orders", "fine", "No blanks in total."),
        (
            "SELECT AVG(score) FROM visits",
            "problem",
            "1 visit has no score and was skipped, which changes the average.",
        ),
        ("SELECT SUM(score) FROM visits", "problem", "1 visit has no score and was skipped."),
        ("SELECT COUNT(score) FROM visits", "problem", "1 visit has no score and was skipped."),
        ("SELECT SUM(score) FROM visits WHERE id <> 2", "fine", None),
        ("SELECT SUM(COALESCE(score, 0)) FROM visits", "fine", None),
        ("SELECT SUM(CASE WHEN id = 1 THEN score END) FROM visits", "fine", None),
        ("SELECT SUM(CASE WHEN id = 2 THEN score ELSE 1 END) FROM visits", "problem", None),
        # Not blanks in the data: a customer without orders, and a text that isn't a number.
        (
            "SELECT c.id, COUNT(o.id) FROM customers c LEFT JOIN orders o"
            " ON o.customer_id = c.id GROUP BY c.id",
            "fine",
            None,
        ),
        ("SELECT SUM(TRY_CAST(day_text AS DOUBLE)) FROM visits", "problem", None),
        # An item whose product is missing has no cost.
        (
            "SELECT SUM(i.qty * p.cost) FROM order_items i"
            " LEFT JOIN products p ON p.id = i.product_id AND p.id = 1",
            "problem",
            "2 order items have a blank in the sum and were skipped.",
        ),
        ("SELECT SUM(score) OVER () FROM visits", None, None),
        ("SELECT COUNT(*) FROM visits", None, None),
        ("SELECT MAX(score) FROM visits", None, None),
        (
            "SELECT o.id, (SELECT SUM(v.score) FROM visits v WHERE v.id = o.id) FROM orders o",
            "not_checked",
            None,
        ),
    ],
)
def test_blanks(look: Look, sql: str, state: str | None, finding: str | None) -> None:
    inspection = look(sql)
    assert states(inspection).get("blanks") == state
    if finding:
        assert check(inspection, "blanks").finding == finding


def test_blank_rows_are_shown(look: Look, shop: Dataset) -> None:
    blanks = check(look("SELECT SUM(score) FROM visits"), "blanks")
    assert [row[0] for row in evidence(shop, blanks).rows] == [2]


RUNWAYS = """
CREATE TABLE runways (id INTEGER, airport_id INTEGER, length INTEGER, width INTEGER);
INSERT INTO runways VALUES (1, 1, 100, 10), (2, 1, NULL, 10), (3, 2, 300, NULL), (4, 2, NULL, 20);
CREATE TABLE depths (id INTEGER, metres INTEGER);
INSERT INTO depths VALUES (1, -50), (2, NULL), (3, -20);
CREATE TABLE airports (id INTEGER); INSERT INTO airports VALUES (1), (2), (3);
"""


@pytest.fixture(scope="module")
def runways(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Dataset]:
    dataset = make(tmp_path_factory.mktemp("checker"), "runways", RUNWAYS)
    with engine.connect(dataset):
        yield dataset


TWO = "2 runways have no length and were counted as"


@pytest.mark.parametrize(
    ("sql", "state", "finding"),
    [
        *(
            (f"SELECT AVG({value}) FROM runways", "problem", f"{TWO} 0, which lowers the average.")
            for value in (
                "COALESCE(length, 0)",
                "IFNULL(length, 0)",
                "COALESCE(length, 0) * 2",
                "CASE WHEN length IS NULL THEN 0 ELSE length END",
                "CASE WHEN length IS NOT NULL THEN length ELSE 0 END",
                "IF(length IS NULL, 0, length)",
            )
        ),
        (
            "SELECT AVG(COALESCE(length, 900)) FROM runways",
            "problem",
            f"{TWO} 900, which raises the average.",
        ),
        (
            "SELECT AVG(COALESCE(length, 200)) FROM runways",
            "fine",
            f"{TWO} 200, which doesn't change the average.",
        ),
        # Lower for one airport and higher for the other.
        (
            "SELECT airport_id, AVG(COALESCE(length, 200)) FROM runways GROUP BY 1",
            "problem",
            f"{TWO} 200, which changes the average.",
        ),
        (
            "SELECT AVG(COALESCE(metres, 0)) FROM depths",
            "problem",
            "1 depth has no metres and was counted as 0, which raises the average.",
        ),
        (
            "SELECT MIN(COALESCE(length, 0)) FROM runways",
            "problem",
            f"{TWO} 0, which lowers the lowest value.",
        ),
        (
            "SELECT MIN(COALESCE(metres, 0)) FROM depths",
            "fine",
            "1 depth has no metres and was counted as 0, which doesn't change the lowest value.",
        ),
        (
            "SELECT MAX(COALESCE(metres, 0)) FROM depths",
            "problem",
            "1 depth has no metres and was counted as 0, which raises the highest value.",
        ),
        (
            "SELECT SUM(COALESCE(length, 0)) FROM runways",
            "fine",
            f"{TWO} 0, which doesn't change the total.",
        ),
        (
            "SELECT SUM(COALESCE(length, 100)) FROM runways",
            "problem",
            f"{TWO} 100, which raises the total.",
        ),
        ("SELECT AVG(v) FROM (SELECT COALESCE(length, 0) AS v FROM runways)", "problem", None),
        # No blanks among the rows used, or another column takes its place.
        ("SELECT AVG(COALESCE(length, 0)) FROM runways WHERE id = 1", "fine", None),
        ("SELECT AVG(COALESCE(length, width)) FROM runways", "fine", None),
        # The share of runways that have a length.
        ("SELECT AVG(CASE WHEN length IS NULL THEN 0 ELSE 1 END) FROM runways", None, None),
        # Airport 3 has no runways. That isn't a blank in the data.
        (
            "SELECT AVG(COALESCE(n, 0)) FROM airports a LEFT JOIN"
            " (SELECT airport_id, COUNT(*) AS n FROM runways GROUP BY 1) r ON r.airport_id = a.id",
            "fine",
            None,
        ),
    ],
)
def test_blanks_counted_as_a_fixed_value(
    runways: Dataset, sql: str, state: str | None, finding: str | None
) -> None:
    inspection = inspect(runways, sql, [])
    assert states(inspection).get("blanks") == state, inspection.checks
    if finding:
        assert check(inspection, "blanks").finding == finding


def test_rows_counted_as_zero_are_shown(runways: Dataset) -> None:
    blanks = check(inspect(runways, "SELECT AVG(COALESCE(length, 0)) FROM runways", []), "blanks")
    assert blanks.counts == {"blank": 2}
    assert [row[0] for row in evidence(runways, blanks).rows] == [2, 4]


# Dates


@pytest.mark.parametrize(
    ("where", "state"),
    [
        ("order_date >= '2026-01-01' AND order_date < '2026-05-11'", "fine"),
        ("order_date BETWEEN '2026-01-01' AND '2026-05-13'", "fine"),
        ("order_date BETWEEN '2026-01-01' AND '2026-05-14'", "problem"),
        ("order_date < '2026-05-14'", "fine"),
        ("order_date <= '2026-05-14'", "problem"),
        ("'2026-05-14' >= order_date", "problem"),
        ("NOT (order_date > '2026-05-14')", "problem"),
        ("order_date >= '2026-03-01'", "fine"),
        ("order_date >= '2025-12-29'", "fine"),
        ("order_date >= '2025-12-28'", "problem"),
        ("order_date > '2025-06-01'", "problem"),
        ("order_date = '2026-02-10'", "fine"),
        ("order_date = '2027-02-10'", "problem"),
        ("order_date > '2030-01-01'", "problem"),
        ("order_date <> '2026-02-10'", "fine"),
        ("order_date IS NOT NULL", "fine"),
        ("order_date IN ('2026-02-10', '2026-08-10')", "problem"),
        ("year(order_date) = 2025", "problem"),
        ("EXTRACT(year FROM order_date) = 2026 AND EXTRACT(month FROM order_date) = 2", "fine"),
        ("year(order_date) = 2026 AND month(order_date) = 7", "problem"),
        ("strftime(order_date, '%Y-%m') = '2026-02'", "fine"),
        ("strftime('%Y-%m', order_date) = '2026-07'", "problem"),
        ("date_trunc('month', order_date) = DATE '2026-02-01'", "fine"),
        ("date_trunc('quarter', order_date) = DATE '2026-07-01'", "problem"),
        ("CAST(order_date AS VARCHAR) LIKE '2026-02%'", "fine"),
        ("order_date >= DATE '2026-03-01' - INTERVAL 1 MONTH", "fine"),
        ("order_date >= (SELECT MAX(order_date) FROM orders)", "fine"),
        ("(order_date < '2026-02-01' OR order_date >= '2026-04-01')", "fine"),
        # No year is named, but all the data is in 2026.
        ("month(order_date) = 2", "fine"),
        ("month(order_date) IN (4, 5)", "problem"),
        # Separate days with no year don't name a period.
        ("month(order_date) IN (2, 4)", "not_checked"),
        ("dayofweek(order_date) = 1", "not_checked"),
        ("month(order_date) = 9", "problem"),
        ("(status = 'delivered' OR order_date > '2026-09-01')", "not_checked"),
        ("order_date > '2026-02-01' AND order_date < '2026-01-01'", "not_checked"),
        # Asking for blank dates doesn't ask about a period.
        ("order_date IS NULL", None),
        ("(order_date IS NULL OR status = 'cancelled')", None),
        ("(order_date IS NULL OR order_date < '2026-02-01')", "fine"),
        ("(order_date IS NULL OR order_date > '2026-09-01')", "problem"),
        ("total > 5", None),
        ("status = 'delivered'", None),
    ],
)
def test_dates(look: Look, where: str, state: str | None) -> None:
    inspection = look(f"SELECT COUNT(*) FROM orders WHERE {where}")
    assert inspection.error is None
    assert states(inspection).get("dates") == state


def test_a_month_without_a_year_is_unclear_when_the_data_covers_several(tmp_path: Path) -> None:
    dataset = make(
        tmp_path,
        "years",
        "CREATE TABLE orders AS SELECT CAST(range AS DATE) AS order_date"
        " FROM range(DATE '2025-01-01', DATE '2026-12-31', INTERVAL 1 DAY)",
    )
    inspection = inspect(dataset, "SELECT COUNT(*) FROM orders WHERE month(order_date) = 2", [])
    assert states(inspection)["dates"] == "not_checked"


def test_date_findings_name_the_days(look: Look) -> None:
    sql = "SELECT COUNT(*) FROM orders WHERE order_date BETWEEN '{}' AND '{}'"
    stops = check(look(sql.format("2026-05-01", "2026-06-30")), "dates")
    assert stops.finding == (
        "Your data stops on 10 May 2026, but the question goes up to 30 Jun 2026."
    )
    starts = check(look(sql.format("2025-06-01", "2026-02-01")), "dates")
    assert starts.finding == (
        "Your data starts on 1 Jan 2026, but the question starts on 1 Jun 2025."
    )


@pytest.mark.parametrize(
    ("sql", "state"),
    [
        ("SELECT COUNT(*) FROM visits WHERE seen_at < '2026-02-01'", "fine"),
        ("SELECT COUNT(*) FROM visits WHERE seen_at < '2026-03-01'", "problem"),
        ("SELECT COUNT(*) FROM visits WHERE seen_at > '2026-01-10 08:00:00'", "fine"),
        ("SELECT COUNT(*) FROM visits WHERE day_text >= '2026-01-10'", "fine"),
        ("SELECT COUNT(*) FROM visits WHERE day_text <= '2026-02-28'", "problem"),
        ("SELECT COUNT(*) FROM visits WHERE day_text LIKE '2026-02%'", "problem"),
        ("SELECT COUNT(*) FROM visits WHERE CAST(day_text AS DATE) > '2025-01-01'", "problem"),
        # Days written the other way round aren't understood.
        ("SELECT COUNT(*) FROM visits WHERE day_first >= '2026-01-10'", "not_checked"),
        (
            "SELECT COUNT(*) FROM visits WHERE strptime(day_first, '%d/%m/%Y') < '2026-03-01'",
            "not_checked",
        ),
        # A filter on a nested query's column, on a CASE, on FILTER and in ON.
        (
            "SELECT SUM(total) FROM (SELECT total, order_date AS d FROM orders)"
            " WHERE d >= '2026-07-01'",
            "problem",
        ),
        (
            "SELECT * FROM (SELECT strftime(order_date, '%Y-%m') AS m, SUM(total) FROM orders"
            " GROUP BY 1) WHERE m = '2026-07'",
            "problem",
        ),
        ("SELECT SUM(CASE WHEN order_date > '2026-07-01' THEN total END) FROM orders", "problem"),
        ("SELECT SUM(total) FILTER (WHERE order_date > '2026-07-01') FROM orders", "problem"),
        (
            "SELECT customer_id FROM orders GROUP BY 1 HAVING MAX(order_date) < '2026-02-01'",
            "not_checked",
        ),
        # Comparing two date columns doesn't ask for a period.
        ("SELECT COUNT(*) FROM orders a JOIN orders b ON a.order_date > b.order_date", None),
        (
            "SELECT SUM(total) FROM orders WHERE customer_id IN"
            " (SELECT customer_id FROM orders WHERE order_date >= '2026-09-01')",
            "problem",
        ),
    ],
)
def test_dates_in_other_places(look: Look, sql: str, state: str | None) -> None:
    inspection = look(sql)
    assert states(inspection).get("dates") == state, inspection.checks


# Spelling


@pytest.mark.parametrize(
    ("sql", "state"),
    [
        ("SELECT COUNT(id) FROM customers WHERE city = 'Delhi'", "fine"),
        ("SELECT COUNT(id) FROM customers WHERE city = 'Mumbai'", "problem"),
        ("SELECT COUNT(id) FROM customers WHERE city <> 'Mumbai'", "problem"),
        ("SELECT COUNT(id) FROM customers WHERE city NOT IN ('Mumbai', 'mumbai')", "problem"),
        ("SELECT COUNT(id) FROM customers WHERE city IN ('Mumbai', 'mumbai', 'Mumbai ')", "fine"),
        (
            "SELECT COUNT(id) FROM customers"
            " WHERE city <> 'Mumbai' AND city <> 'mumbai' AND city <> 'Mumbai '",
            "fine",
        ),
        ("SELECT COUNT(id) FROM customers WHERE lower(city) = 'mumbai'", "problem"),
        ("SELECT COUNT(id) FROM customers WHERE lower(trim(city)) = 'mumbai'", "fine"),
        ("SELECT COUNT(id) FROM customers WHERE city LIKE 'Mumbai%'", "problem"),
        ("SELECT COUNT(id) FROM customers WHERE city ILIKE '%mumbai%'", "fine"),
        ("SELECT COUNT(id) FROM customers WHERE city = 'Surat'", "problem"),
        ("SELECT COUNT(id) FROM customers WHERE city IN ('Delhi', 'Surat')", "problem"),
        ("SELECT COUNT(id) FROM customers WHERE city LIKE 'Sur%'", "problem"),
        ("SELECT COUNT(id) FROM customers WHERE city <> 'Surat'", "fine"),
        ("SELECT COUNT(id) FROM customers WHERE city <> 'Dehli'", "problem"),
        ("SELECT COUNT(id) FROM customers WHERE city = 'Mumbai' OR id = 4", "problem"),
        ("SELECT COUNT(id) FROM customers WHERE id = 4", None),
        ("SELECT city, COUNT(id) FROM customers GROUP BY city", "problem"),
        ("SELECT city, COUNT(id) FROM customers GROUP BY ALL", "problem"),
        ("SELECT city AS c, COUNT(id) FROM customers GROUP BY c", "problem"),
        ("SELECT DISTINCT city FROM customers", "problem"),
        ("SELECT COUNT(DISTINCT city) FROM customers", "problem"),
        ("SELECT upper(trim(city)), COUNT(id) FROM customers GROUP BY 1", "fine"),
        ("SELECT id, city, COUNT(name) FROM customers GROUP BY id, city", "fine"),
        ("SELECT city, COUNT(id) FROM customers WHERE id > 2 GROUP BY city", "fine"),
        ("SELECT customer_id, COUNT(id) FROM orders GROUP BY 1", None),
        ("SELECT * FROM (SELECT city AS c FROM customers) WHERE c = 'Mumbai'", "problem"),
        (
            "SELECT COUNT(id) FROM orders WHERE customer_id IN"
            " (SELECT id FROM customers WHERE city = 'Mumbai')",
            "problem",
        ),
        ("SELECT SUM(CASE WHEN city = 'Mumbai' THEN 1 ELSE 0 END) FROM customers", "problem"),
        (
            "SELECT customer_id FROM orders GROUP BY 1 HAVING MAX(status) = 'cancelled'",
            "not_checked",
        ),
    ],
)
def test_spelling(look: Look, sql: str, state: str | None) -> None:
    inspection = look(sql)
    assert states(inspection).get("spelling") == state, inspection.checks


def test_spelling_findings_and_evidence(look: Look, shop: Dataset) -> None:
    kept = check(look("SELECT COUNT(id) FROM customers WHERE city = 'Mumbai'"), "spelling")
    assert kept.finding == (
        "“Mumbai” is also written as “Mumbai ” (1 row) and “mumbai” (1 row)."
        " Those rows were left out."
    )
    assert sorted(str(row[0]) for row in evidence(shop, kept).rows) == ["2", "5"]
    grouped = check(look("SELECT city, COUNT(id) FROM customers GROUP BY city"), "spelling")
    assert "are shown as separate groups but look like the same thing" in grouped.finding
    assert len(evidence(shop, grouped).rows) == 3
    missing = check(look("SELECT COUNT(id) FROM customers WHERE city = 'Surat'"), "spelling")
    assert missing.finding == "No row says “Surat”."


# Definitions


@pytest.mark.parametrize(
    ("sql", "state"),
    [
        ("SELECT SUM(total) FROM orders", "problem"),
        ("SELECT AVG(total) FROM orders", "problem"),
        ("SELECT SUM(total) FROM orders WHERE status <> 'cancelled'", "fine"),
        ("SELECT SUM(total) FROM orders WHERE status != 'cancelled'", "fine"),
        ("SELECT SUM(total) FROM orders WHERE NOT status = 'cancelled'", "fine"),
        ("SELECT SUM(total) FROM orders WHERE status = 'delivered'", "fine"),
        ("SELECT SUM(total) FROM orders WHERE status IN ('delivered', 'sent')", "fine"),
        ("SELECT SUM(total) FROM orders WHERE status NOT IN ('cancelled', 'x')", "fine"),
        ("SELECT SUM(total) FROM orders WHERE status = 'cancelled'", "problem"),
        # It mentions status, but doesn't apply the rule.
        ("SELECT SUM(total) FROM orders WHERE status IS NOT NULL", "problem"),
        ("SELECT SUM(total) FROM orders WHERE status <> 'cancelled' OR id > 0", "problem"),
        ("SELECT SUM(CASE WHEN status <> 'cancelled' THEN total ELSE 0 END) FROM orders", "fine"),
        ("SELECT SUM(CASE WHEN status = 'cancelled' THEN 0 ELSE total END) FROM orders", "fine"),
        ("SELECT SUM(total) FILTER (WHERE status <> 'cancelled') FROM orders", "fine"),
        ("SELECT SUM(total) / COUNT(id) FROM orders", "problem"),
        ("SELECT SUM(x) FROM (SELECT total AS x FROM orders)", "problem"),
        ("WITH x AS (SELECT * FROM orders) SELECT SUM(total) FROM x WHERE status <> 'cancelled'",)
        + ("fine",),
        ("SELECT SUM(m) FROM (SELECT SUM(total) AS m FROM orders GROUP BY customer_id)", "problem"),
        (
            "SELECT c.name, s.t FROM customers c JOIN (SELECT customer_id, SUM(total) AS t"
            " FROM orders GROUP BY 1) s ON s.customer_id = c.id",
            "problem",
        ),
        # The rule may be applied after adding up.
        ("SELECT status, SUM(total) FROM orders GROUP BY status", "not_checked"),
        (
            "SELECT SUM(m) FROM (SELECT status, SUM(total) AS m FROM orders GROUP BY 1)"
            " WHERE status <> 'cancelled'",
            "not_checked",
        ),
        ("SELECT COUNT(id) FROM orders", None),
        ("SELECT MAX(total) FROM orders", None),
        ("SELECT SUM(price) FROM order_items", None),
        ("SELECT COUNT(*) FROM orders WHERE total > (SELECT AVG(total) FROM orders)", "problem"),
        # Some SUMs follow the rule and some don't.
        (
            "SELECT (SELECT SUM(total) FROM orders WHERE status <> 'cancelled'),"
            " (SELECT SUM(total) FROM orders)",
            "problem",
        ),
    ],
)
def test_definitions(look: Look, sql: str, state: str | None) -> None:
    inspection = look(sql, SALES)
    assert states(inspection).get("definition") == state, inspection.checks


def test_definition_finding_evidence_and_correction(look: Look, shop: Dataset) -> None:
    inspection = look("SELECT SUM(total) FROM orders", SALES)
    found = check(inspection, "definition")
    assert found.name == "Follows “sales”"
    assert found.finding == (
        "Your definition keeps only orders where status isn't “cancelled”."
        " This query includes 1 order that doesn't fit."
    )
    assert [row[0] for row in evidence(shop, found).rows] == [5]
    assert inspection.correction
    corrected = inspection.correction.inspection
    assert corrected.sql == "SELECT SUM(total) FROM orders WHERE status <> 'cancelled'"
    assert corrected.result and corrected.result.rows == [[2100.0]]


def test_a_definition_that_is_off_or_from_another_dataset_is_ignored(look: Look) -> None:
    off = SALES.model_copy(update={"on": False})
    elsewhere = SALES.model_copy(update={"table": "refunds"})
    assert "definition" not in states(look("SELECT SUM(total) FROM orders", off, elsewhere))


def test_each_definition_gets_its_own_check(look: Look) -> None:
    big = Definition(
        id="2",
        word="big sales",
        table="orders",
        column="total",
        rule=Rule(column="total", op=">=", value=500),
    )
    inspection = look("SELECT SUM(total) FROM orders WHERE total >= 500", SALES, big)
    named = {c.name: c.state for c in inspection.checks if c.id == "definition"}
    assert named == {"Follows “sales”": "problem", "Follows “big sales”": "fine"}
    neither = look("SELECT SUM(total) FROM orders", SALES, big)
    assert neither.correction
    assert neither.correction.inspection.sql == (
        "SELECT SUM(total) FROM orders WHERE status <> 'cancelled' AND total >= 500"
    )


def test_a_blank_status_is_neither_in_nor_out(tmp_path: Path) -> None:
    dataset = make(
        tmp_path,
        "blank",
        "CREATE TABLE orders (id INTEGER, status TEXT, total DOUBLE);"
        "INSERT INTO orders VALUES (1, 'delivered', 5), (2, NULL, 7);",
    )
    found = check(inspect(dataset, "SELECT SUM(total) FROM orders", [SALES]), "definition")
    assert found.state == "not_checked"
    assert found.finding == (
        "1 order has no status, so it isn't clear whether they count as “sales”."
    )


# Corrections


def corrected_sql(inspection: Inspection) -> str | None:
    return inspection.correction.inspection.sql if inspection.correction else None


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        # The layout, comments and capitals stay.
        (
            "select sum(o.total) as sales  -- money\nfrom orders o\n"
            "  join order_items i on i.order_id = o.id\n"
            "where o.id < 7\n  and o.total > 0\norder by 1",
            "select sum(o.total) as sales  -- money\nfrom orders o\n"
            "where o.id < 7\n  and o.total > 0\n  AND o.status <> 'cancelled'\norder by 1",
        ),
        (
            "SELECT SUM(o.total)\nFROM order_items i\nJOIN orders o ON o.id = i.order_id",
            "SELECT SUM(o.total)\nFROM orders o\nWHERE o.status <> 'cancelled'",
        ),
        # Only the join that isn't used goes.
        (
            "SELECT c.city, SUM(o.total) FROM orders o JOIN customers c ON c.id = o.customer_id "
            "LEFT JOIN order_items i ON i.order_id = o.id "
            "WHERE o.status <> 'cancelled' AND o.id < 7 AND c.id = 1 GROUP BY c.city",
            "SELECT c.city, SUM(o.total) FROM orders o JOIN customers c ON c.id = o.customer_id "
            "WHERE o.status <> 'cancelled' AND o.id < 7 AND c.id = 1 GROUP BY c.city",
        ),
        # Two joins that lean on each other go together.
        (
            "SELECT SUM(o.total) FROM orders o JOIN order_items i ON i.order_id = o.id "
            "JOIN products p ON p.id = i.product_id WHERE o.status <> 'cancelled'",
            "SELECT SUM(o.total) FROM orders o WHERE o.status <> 'cancelled'",
        ),
        (
            "SELECT SUM(total) FROM orders WHERE id = 5 OR id = 1",
            "SELECT SUM(total) FROM orders WHERE (id = 5 OR id = 1) AND status <> 'cancelled'",
        ),
        (
            "SELECT customer_id, SUM(total) FROM orders GROUP BY 1 LIMIT 5",
            "SELECT customer_id, SUM(total) FROM orders WHERE status <> 'cancelled' "
            "GROUP BY 1 LIMIT 5",
        ),
        (
            "SELECT SUM(m) FROM (\n  SELECT SUM(total) AS m\n  FROM orders\n"
            "  GROUP BY customer_id\n) AS per",
            "SELECT SUM(m) FROM (\n  SELECT SUM(total) AS m\n  FROM orders\n"
            "  WHERE status <> 'cancelled'\n  GROUP BY customer_id\n) AS per",
        ),
        (
            "WITH x AS (SELECT total FROM orders) SELECT SUM(total) FROM x",
            "WITH x AS (SELECT total FROM orders WHERE status <> 'cancelled') "
            "SELECT SUM(total) FROM x",
        ),
        # Never corrected: the join is used, filters, or may be the point of the question.
        (f"SELECT SUM(o.total) {JOIN_ITEMS} AND i.qty = 1 WHERE o.status <> 'cancelled'", None),
        (f"SELECT SUM(o.total), MAX(i.qty) {JOIN_ITEMS}", None),
        (f"SELECT COUNT(DISTINCT o.id) {JOIN_ITEMS}", None),
        ("SELECT SUM(o.total) FROM orders o, order_items i WHERE i.order_id = o.id", None),
        # Adding this rule would leave no rows, which adds a problem.
        ("SELECT SUM(total) FROM orders WHERE status = 'cancelled'", None),
        # In WHERE this rule would drop customers without orders.
        (
            "SELECT c.id, SUM(o.total) FROM customers c LEFT JOIN orders o"
            " ON o.customer_id = c.id AND o.customer_id < 90 GROUP BY c.id",
            None,
        ),
        ("SELECT SUM(total) FROM orders WHERE status <> 'cancelled'", None),
    ],
)
def test_corrections(look: Look, sql: str, expected: str | None) -> None:
    inspection = look(sql, SALES)
    assert corrected_sql(inspection) == expected
    if inspection.correction:
        assert inspection.correction.explanation
        fixed = inspection.correction.inspection
        assert fixed.result is not None and fixed.correction is None
        kept = [line.text for line in inspection.correction.diff if line.kind != "added"]
        added = [line.text for line in inspection.correction.diff if line.kind != "removed"]
        assert "\n".join(kept) == sql and "\n".join(added) == expected


REMOVED = "Nothing in the query uses {}, so the join to it was removed."


@pytest.mark.parametrize(
    ("sql", "explanation"),
    [
        (
            f"SELECT SUM(o.total) {JOIN_ITEMS}",
            REMOVED.format("order_items") + " This also brings back 2 orders that have no"
            " order_items. If you left them out on purpose, keep your own query.",
        ),
        # A filter on another table: only order 3 is in this city, so only it comes back.
        (
            f"SELECT SUM(o.total) {JOIN_ITEMS} JOIN customers c ON c.id = o.customer_id"
            " WHERE c.city IN ('Mumbai', 'mumbai') AND o.id < 7",
            REMOVED.format("order_items") + " This also brings back 1 order that has no"
            " order_items. If you left it out on purpose, keep your own query.",
        ),
        # Nothing was dropped, so there's nothing to warn about.
        (f"SELECT SUM(o.total) {JOIN_ITEMS} WHERE o.id < 3", REMOVED.format("order_items")),
        (
            "SELECT SUM(o.total) FROM orders o LEFT JOIN order_items i ON i.order_id = o.id",
            REMOVED.format("order_items"),
        ),
    ],
)
def test_a_correction_says_which_rows_come_back(look: Look, sql: str, explanation: str) -> None:
    inspection = look(sql)
    assert inspection.correction
    assert inspection.correction.explanation == explanation


def test_rows_that_the_definition_keeps_out_do_not_come_back(tmp_path: Path) -> None:
    """Orders 3 and 4 were never paid. Order 3 is cancelled, so only order 4 comes back."""
    dataset = make(
        tmp_path,
        "unpaid",
        "CREATE TABLE orders (id INTEGER, status TEXT, total DOUBLE);"
        "INSERT INTO orders VALUES (1, 'delivered', 5), (2, 'cancelled', 6),"
        " (3, 'cancelled', 7), (4, 'delivered', 8);"
        "CREATE TABLE payments (order_id INTEGER); INSERT INTO payments VALUES (1), (1), (2);",
    )
    sql = "SELECT SUM(o.total) FROM orders o JOIN payments y ON y.order_id = o.id"
    fixed = inspect(dataset, sql, [SALES]).correction
    assert fixed and fixed.inspection.result and fixed.inspection.result.rows == [[13.0]]
    assert fixed.explanation == (
        REMOVED.format("payments") + " Your definition of “sales” was added: only rows where"
        " status isn't “cancelled”. This also brings back 1 order that has no payments."
        " If you left it out on purpose, keep your own query."
    )


def test_a_correction_may_leave_other_problems(look: Look) -> None:
    sql = f"SELECT SUM(o.total) {JOIN_ITEMS} WHERE o.order_date < '2026-12-01'"
    inspection = look(sql)
    assert inspection.correction
    assert states(inspection.correction.inspection)["dates"] == "problem"
    assert states(inspection.correction.inspection)["counted_twice"] == "fine"


# Has an answer, stopped queries, errors and awkward names


@pytest.mark.parametrize(
    ("sql", "state"),
    [
        ("SELECT id FROM orders WHERE id = 1", "fine"),
        ("SELECT COUNT(*) FROM orders WHERE id = 999", "fine"),
        ("SELECT id FROM orders WHERE id = 999", "problem"),
        ("SELECT SUM(total) FROM orders WHERE id = 999", "problem"),
        ("SELECT NULL, NULL", "problem"),
        ("SELECT 'a', NULL", "fine"),
    ],
)
def test_has_answer(look: Look, sql: str, state: str) -> None:
    assert states(look(sql))["has_answer"] == state


def test_a_stopped_query_has_no_other_checks_and_never_runs(look: Look) -> None:
    inspection = look("SELECT 1; DROP TABLE orders", SALES)
    assert states(inspection) == {"only_reads": "stopped"}
    assert (inspection.result, inspection.error, inspection.correction) == (None, None, None)


def test_a_query_that_fails_keeps_the_databases_words(look: Look) -> None:
    inspection = look("SELECT missing FROM orders")
    assert inspection.error and "missing" in inspection.error
    assert states(inspection) == {"only_reads": "fine"}


def test_a_query_that_is_not_understood_lists_every_check(look: Look) -> None:
    inspection = look("SELECT COLUMNS('tot.*') FROM orders", SALES)
    found = states(inspection)
    assert found.pop("only_reads") == "fine"
    assert found.pop("has_answer") == "fine"
    assert set(found) == {
        *("counted_twice", "left_out", "suspect_rows"),
        *("blanks", "dates", "spelling", "definition"),
    }
    assert set(found.values()) == {"not_checked"}


def test_code_fences_are_removed(look: Look) -> None:
    inspection = look("```sql\nSELECT SUM(total) FROM orders;\n```")
    assert inspection.sql == "SELECT SUM(total) FROM orders"
    assert inspection.result and inspection.result.rows == [[3000.0]]


def test_names_with_spaces_and_quotes(look: Look, shop: Dataset) -> None:
    rule = Definition(
        id="3",
        word="income",
        table="My Sales",
        column="Total Amount",
        rule=Rule(column="it's", op="=", value="x"),
    )
    sql = 'SELECT "group", SUM("Total Amount") FROM "My Sales" WHERE "Order Date" < \'2026-09-01\''
    inspection = look(sql + " GROUP BY 1", rule)
    found = states(inspection)
    assert (found["blanks"], found["dates"], found["spelling"]) == ("problem",) * 3
    assert found["definition"] == "problem"
    for name in ("blanks", "spelling", "definition"):
        assert evidence(shop, check(inspection, name)).rows
    assert "\"it's\" = 'x'" in str(corrected_sql(inspection))


def test_every_problem_with_evidence_can_be_paged_the_same_way_twice(
    look: Look, shop: Dataset
) -> None:
    sources = [
        JOIN_ITEMS,
        "FROM orders o LEFT JOIN order_items i ON i.order_id = o.id",
        "FROM (SELECT * FROM orders WHERE id > 0 LIMIT 50) o"
        " JOIN (SELECT * FROM order_items LIMIT 50) i ON i.order_id = o.id",
        f"{JOIN_ITEMS} JOIN customers c ON c.id = o.customer_id AND c.city = 'Mumbai'",
    ]
    values = ["SUM(o.total)", "i.category, AVG(o.total)", "SUM(o.total - i.price)"]
    seen = 0
    for source, value in itertools.product(sources, values):
        group = " GROUP BY 1" if "category" in value else ""
        for found in look(f"SELECT {value} {source}{group}", SALES).checks:
            if found.evidence_sql:
                rows = evidence(shop, found).rows
                assert rows, found
                pages = [
                    evidence(shop, found, offset=n, max_rows=1).rows[0] for n in range(len(rows))
                ]
                assert pages == rows
                seen += 1
    assert seen > 15


def test_a_hidden_row_number_column_cannot_fool_the_counts(tmp_path: Path) -> None:
    """A dataset may have its own column called rowid."""
    dataset = make(
        tmp_path,
        "rowid",
        "CREATE TABLE orders (rowid INTEGER, total DOUBLE);"
        "INSERT INTO orders VALUES (1, 5), (1, 6);"
        "CREATE TABLE items (order_id INTEGER); INSERT INTO items VALUES (1), (1);",
    )
    sql = "SELECT SUM(o.total) FROM orders o JOIN items i ON i.order_id = o.rowid"
    assert check(inspect(dataset, sql, []), "counted_twice").state == "not_checked"
