"""The sample shop's rows. Invented data, the same every time."""

import math
from collections.abc import Callable, Sequence
from datetime import date, timedelta

import duckdb

# Change the version whenever the rows change, so an old file is never reused.
SAMPLE_VERSION = 1
SAMPLE_TABLES = ["customers", "orders", "order_items"]

FIRST_NAMES = "Asha Ravi Meera Imran Neha Joseph Kavya Arjun Farah Dev".split()
LAST_NAMES = "Nair Shah Khan Rao Dsouza Iyer".split()
# Repeated cities are picked more often.
CITIES = "Mumbai Mumbai Mumbai Pune Pune Bengaluru Bengaluru Delhi Chennai".split()
PRICES = {
    "Kitchen": [450, 899, 1299, 2199],
    "Lighting": [650, 1150, 1850],
    "Bedding": [990, 1650, 2790],
    "Storage": [350, 780, 1450],
}


def fill_sample_shop(db: duckdb.DuckDBPyConnection) -> None:
    """Add 60 customers and 240 orders.

    Each random draw depends on the one before it, so changing the order of the draws
    changes every row after them.
    """
    draw = _random_numbers(seed=7)

    def pick[T](choices: Sequence[T]) -> T:
        return choices[math.floor(draw() * len(choices))]

    customers: list[tuple[int, str, str]] = []
    for customer_id in range(1, 61):
        name = f"{pick(FIRST_NAMES)} {pick(LAST_NAMES)}"
        # Every 11th city is misspelt on purpose, for a later check to find.
        city = "mumbai" if customer_id % 11 == 0 else pick(CITIES)
        customers.append((customer_id, name, city))

    orders: list[tuple[int, int, date, str, int]] = []
    items: list[tuple[int, int, str, int, int]] = []
    for order_id in range(1, 241):
        # Spread the 240 orders evenly over 151 days.
        order_date = date(2026, 1, 1) + timedelta(days=(order_id - 1) * 151 // 240)
        status = "cancelled" if draw() < 0.07 else "delivered"
        if order_id % 30 == 0:
            total = 1000  # A gift card: an order with no items.
        else:
            total = 0
            for _ in range(1 + math.floor(draw() * 3)):
                category = pick(list(PRICES))
                price = pick(PRICES[category])
                qty = 1 + math.floor(draw() * 2)
                total += price * qty
                items.append((len(items) + 1, order_id, category, qty, price))
        customer_id = 1 + math.floor(draw() * 60)
        orders.append((order_id, customer_id, order_date, status, total))

    db.begin()
    db.execute("CREATE TABLE customers (id INTEGER, name TEXT, city TEXT)")
    db.execute(
        "CREATE TABLE orders "
        "(id INTEGER, customer_id INTEGER, order_date DATE, status TEXT, total DOUBLE)"
    )
    db.execute(
        "CREATE TABLE order_items "
        "(id INTEGER, order_id INTEGER, category TEXT, qty INTEGER, price DOUBLE)"
    )
    _insert(db, "customers", customers)
    _insert(db, "orders", orders)
    _insert(db, "order_items", items)
    db.commit()


def _insert(
    db: duckdb.DuckDBPyConnection, table: str, rows: Sequence[tuple[int | str | date, ...]]
) -> None:
    """All rows in one statement. One statement per row took over a second, and a new server
    has to build this before its first answer."""
    row = f"({', '.join('?' * len(rows[0]))})"
    values = [value for one in rows for value in one]
    db.execute(f"INSERT INTO {table} VALUES {', '.join([row] * len(rows))}", values)


def _random_numbers(seed: int) -> Callable[[], float]:
    """Repeatable numbers from 0 to 1 (a Lehmer generator): the same seed, the same list."""
    state = seed

    def draw() -> float:
        nonlocal state
        state = state * 16807 % 2147483647
        return state / 2147483647

    return draw
