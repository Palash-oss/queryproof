"""Datasets: creates the sample shop and opens datasets read-only."""

import math
import os
import tempfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

import duckdb

SAMPLE_ID = "sample"
DATASET_NAMES = {SAMPLE_ID: "Sample shop"}

# Change the version whenever the sample data changes, so an old file is never reused.
SAMPLE_FILE = "sample-v1.duckdb"
DEFAULT_DATA_DIR = Path(__file__).resolve().parents[2] / "data"


class DatasetNotFound(Exception):
    """No dataset has this id."""


class DatasetUnavailable(Exception):
    """The dataset exists, but it can't be created or opened right now."""


@contextmanager
def open_dataset(dataset_id: str) -> Iterator[duckdb.DuckDBPyConnection]:
    """Open a dataset read-only, creating the sample shop the first time it's needed."""
    if dataset_id not in DATASET_NAMES:
        raise DatasetNotFound
    path = Path(os.environ.get("QUERYPROOF_DATA_DIR") or DEFAULT_DATA_DIR) / SAMPLE_FILE
    try:
        if not path.exists():
            _create_sample(path)
        db = duckdb.connect(str(path), read_only=True)
    except (OSError, duckdb.Error) as error:
        raise DatasetUnavailable from error
    with db:
        yield db


def _create_sample(path: Path) -> None:
    """Build the file elsewhere, then move it into place, so nobody opens a half-built one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        unfinished = Path(folder) / SAMPLE_FILE
        with duckdb.connect(str(unfinished)) as db:
            _fill_sample(db)
        try:
            unfinished.replace(path)
        except PermissionError:
            # Windows won't replace a file someone has open. If it's there, another start
            # finished first, and its rows are the same as ours.
            if not path.exists():
                raise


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


def _fill_sample(db: duckdb.DuckDBPyConnection) -> None:
    """Add 60 customers and 240 orders. Invented data, the same every time.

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

    db.begin()  # One transaction: saving row by row takes seconds.
    db.execute("CREATE TABLE customers (id INTEGER, name TEXT, city TEXT)")
    db.execute(
        "CREATE TABLE orders "
        "(id INTEGER, customer_id INTEGER, order_date DATE, status TEXT, total DOUBLE)"
    )
    db.execute(
        "CREATE TABLE order_items "
        "(id INTEGER, order_id INTEGER, category TEXT, qty INTEGER, price DOUBLE)"
    )
    db.executemany("INSERT INTO customers VALUES (?, ?, ?)", customers)
    db.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?)", orders)
    db.executemany("INSERT INTO order_items VALUES (?, ?, ?, ?, ?)", items)
    db.commit()


def _random_numbers(seed: int) -> Callable[[], float]:
    """Repeatable numbers from 0 to 1 (a Lehmer generator): the same seed, the same list."""
    state = seed

    def draw() -> float:
        nonlocal state
        state = state * 16807 % 2147483647
        return state / 2147483647

    return draw
