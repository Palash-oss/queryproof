"""Plain Python over the CSV files. No SQL and nothing from the product, so it can prove either
wrong.

A blank cell is None. A column holding only numbers becomes numbers; dates stay as text such as
1997-05-01, which sort correctly as they are.
"""

import csv
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from functools import cache
from pathlib import Path
from typing import Any

type Row = dict[str, Any]

DATA = Path(__file__).parent / "data"


class Data:
    """One dataset. `d.orders` is a list of rows, with the column names the product gives them."""

    def __init__(self, tables: dict[str, list[Row]]) -> None:
        self.tables = tables

    def __getattr__(self, name: str) -> list[Row]:
        return self.tables[name]


@cache
def load(dataset: str) -> Data:
    return Data({path.stem: _rows(path) for path in csv_files(dataset)})


def csv_files(dataset: str) -> list[Path]:
    return sorted((DATA / dataset).glob("*.csv"))


def _rows(path: Path) -> list[Row]:
    with path.open(encoding="utf-8", newline="") as file:
        header, *lines = csv.reader(file)
    columns = [_typed([line[i] for line in lines]) for i in range(len(header))]
    return [dict(zip(map(_snake, header), row, strict=True)) for row in zip(*columns, strict=True)]


def _snake(name: str) -> str:
    """CustomerID and CustomerId both become customer_id."""
    name = name.replace("ID", "Id")
    return "".join(
        f"_{c.lower()}" if c.isupper() and i and name[i - 1] != "_" else c.lower()
        for i, c in enumerate(name)
    )


def _typed(cells: list[str]) -> list[Any]:
    for number in (int, float):
        try:
            return [None if cell == "" else number(cell) for cell in cells]
        except ValueError:
            continue
    return [None if cell == "" else cell for cell in cells]


def mean(values: Iterable[float]) -> float:
    numbers = list(values)
    return sum(numbers) / len(numbers)


def index(rows: Iterable[Row], key: str) -> dict[Any, Row]:
    return {row[key]: row for row in rows}


def group(rows: Iterable[Row], key: str | Callable[[Row], Any]) -> dict[Any, list[Row]]:
    groups: dict[Any, list[Row]] = defaultdict(list)
    for row in rows:
        groups[row[key] if isinstance(key, str) else key(row)].append(row)
    return dict(groups)


def add(rows: Iterable[Row], value: str | Callable[[Row], float]) -> float:
    return sum(row[value] if isinstance(value, str) else value(row) for row in rows)


def add_by(
    rows: Iterable[Row], key: str | Callable[[Row], Any], value: str | Callable[[Row], float]
) -> dict[Any, float]:
    return {name: add(members, value) for name, members in group(rows, key).items()}


def count_by(rows: Iterable[Row], key: str | Callable[[Row], Any]) -> dict[Any, int]:
    return {name: len(members) for name, members in group(rows, key).items()}


def top(scores: Mapping[Any, float], how_many: int = 1) -> list[Any]:
    """The names with the highest scores. A tie at the edge would make a question unfair."""
    order = sorted(scores, key=lambda name: -scores[name])
    if len(order) > how_many and abs(scores[order[how_many - 1]] - scores[order[how_many]]) < 0.005:
        raise ValueError(f"A tie: {order[how_many - 1]} and {order[how_many]}")
    return order[:how_many]


def line_value(line: Row) -> float:
    """What a Northwind order line came to after its discount."""
    value: float = line["unit_price"] * line["quantity"] * (1 - line["discount"])
    return value
