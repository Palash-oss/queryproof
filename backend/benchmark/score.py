"""Decides whether a result holds the expected answer, whatever shape the query gave it."""

import calendar
import re
from collections.abc import Iterable
from typing import Any

from benchmark.shapes import Expected
from queryproof.models import Cell, Result

type ResultRow = list[Cell]


def holds(result: Result | None, expected: Expected, *, partly: bool = False) -> bool:
    """`partly` allows groups that `expected` doesn't mention.

    A number must stand in a result of one row. Text, such as who came top, must be in the first
    row. Every name in a set needs its own row, with no rows left over. For groups, each name must
    share a row with its number, with room for one more row such as blanks.
    """
    if result is None or result.truncated:
        return False
    rows = result.rows
    if expected is None:
        return not rows or rows[0][0] is None
    if isinstance(expected, set):
        return len(rows) == len(expected) and _each_has_a_row(expected, rows)
    if isinstance(expected, dict):
        return (partly or len(rows) <= len(expected) + 1) and all(
            any(_has_pair(row, name, number) for row in rows) for name, number in expected.items()
        )
    if isinstance(expected, str):
        return bool(rows) and _mentions(rows[0], expected)
    return len(rows) == 1 and any(same_number(cell, float(expected)) for cell in rows[0])


def same_number(cell: Cell, expected: float) -> bool:
    """Equal, or `expected` rounded. Rounding to a whole number is fine only from 100 up."""
    value = _number(cell)
    if value is None:
        return False
    if abs(value - expected) <= 0.005 + abs(expected) * 1e-9:
        return True
    if value == int(value):
        return abs(expected) >= 100 and expected != int(expected) and abs(value - expected) <= 0.5
    decimals = len(repr(value).split(".")[-1])
    return abs(value - expected) <= 0.5 * 10.0**-decimals + 1e-9


def _number(cell: Cell) -> float | None:
    if cell is None or isinstance(cell, bool):
        return None
    try:
        return float(cell)
    except ValueError:
        return None


def _words(text: Any) -> set[str]:
    return set(re.findall(r"[^\W_]+", str(text).casefold()))


def _mentions(row: Iterable[Cell], name: str) -> bool:
    """A person's name may be split over two columns."""
    text = " ".join(str(cell) for cell in row if cell is not None)
    if name.casefold() in text.casefold():
        return True
    words = _words(name)
    return bool(words) and words <= _words(text)


def _each_has_a_row(names: set[Any], rows: list[ResultRow]) -> bool:
    free = list(rows)
    # Longest first, so a short name can't take the row of a longer one that contains it.
    for name in sorted(names, key=lambda name: -len(str(name))):
        match = next((row for row in free if _mentions(row, str(name))), None)
        if match is None:
            return False
        free.remove(match)
    return True


def _has_pair(row: ResultRow, name: Any, number: float) -> bool:
    return any(
        _is_name(cell, name)
        and any(same_number(other, number) for j, other in enumerate(row) if j != i)
        for i, cell in enumerate(row)
    )


def _is_name(cell: Cell, name: Any) -> bool:
    if cell is None:
        return name is None
    text = str(cell).strip().casefold()
    if isinstance(name, int):
        return _number(cell) == name or _is_month(text, name)
    wanted = str(name).strip().casefold()
    # A year may arrive as 2021, 2021.0 or 2021-01-01.
    if re.fullmatch(r"\d{4}(-\d\d)?", wanted):
        return re.fullmatch(rf"{wanted}(\.0|-01(-01)?([t ].*)?)?", text) is not None
    return text == wanted or (bool(_words(wanted)) and _words(wanted) <= _words(text))


def _is_month(text: str, month: int) -> bool:
    if not 1 <= month <= 12:
        return False
    name = calendar.month_name[month].casefold()
    starts = re.match(r"\d{4}-(\d\d)(?!\d)", text)
    return (starts is not None and int(starts[1]) == month) or text.split(" ")[0] in (
        name,
        name[:3],
    )
