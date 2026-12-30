"""Small helpers that put findings into plain English."""

from collections.abc import Iterable
from datetime import date

from queryproof import naming


def things(count: int, table: str | None) -> str:
    """ "1 order", "7 orders", "1,200 order items". Rows, when there's no better word."""
    one, several = names_for(table)
    return f"{count:,} {one if count == 1 else several}"


def names_for(table: str | None) -> tuple[str, str]:
    """What to call one row, and several rows, of a table: ("order", "orders")."""
    if not table:
        return "row", "rows"
    one = naming.singular(table)
    if one == table or any(character.isdigit() for character in table):
        return "row", "rows"  # `sales_2024` or `inventory` doesn't name one of its rows.
    return naming.in_words(one), naming.in_words(table)


def was(count: int) -> str:
    return "was" if count == 1 else "were"


def has(count: int) -> str:
    return "has" if count == 1 else "have"


def it(count: int) -> str:
    return "it" if count == 1 else "they"


def in_quotes(value: object) -> str:
    return f"“{value}”"


def listed(words: Iterable[str]) -> str:
    """ "a", "a and b", "a, b and c"."""
    words = list(words)
    if len(words) < 2:
        return "".join(words)
    return f"{', '.join(words[:-1])} and {words[-1]}"


def day(value: date) -> str:
    return f"{value.day} {value:%b %Y}"
