"""Names: cleans the ones people bring, writes them safely in SQL, and says them in words."""

import re
import unicodedata
from functools import cache

import duckdb

MAX_NAME = 60

_PLAIN_NAME = re.compile(r"[a-z_][a-z0-9_]*")
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
# Rows counted 1, 2, 3. The same number in two files means nothing.
_ROW_COUNTERS = {
    *("id", "no", "number", "sno", "s_no", "sr_no", "sl_no", "serial", "serial_no"),
    *("serial_number", "row_no", "row_id", "row_number", "index_no", "line_no", "line_number"),
}
_CONTACTS = re.compile(r"(^|_)(e_?mail|phone|mobile|phone_(no|number)|mobile_(no|number))$")
_IDS = re.compile(r"(^|_)(id|uuid|no|number|code|sku)$")
_NOT_AMOUNTS = re.compile(r"(^|_)(year|month|day|zip|pin|pincode|postcode|latitude|longitude)$")


def clean_name(text: str, *, prefix: str, fallback: str) -> str:
    """Turn a header or file name into a name that works in SQL without quotes.

    Letters of every language stay. A name SQL keeps for itself gets the prefix.
    """
    text = _CAMEL.sub("_", unicodedata.normalize("NFKC", text)).lower()
    # A vowel sign, as in Hindi, is a mark rather than a letter. Without it the word breaks.
    kept = (c if c.isalnum() or unicodedata.category(c)[0] == "M" else "_" for c in text)
    name = re.sub("_+", "_", "".join(kept)).strip("_")[:MAX_NAME].strip("_")
    if not name:
        return fallback
    if (
        name[0].isdigit()
        or name in _kept_by_sql()
        or name.startswith(("duckdb_", "pg_", "sqlite_"))
    ):
        return prefix + name
    return name


def unused(name: str, taken: set[str]) -> str:
    """The name, or the name with the first free number after it."""
    if name not in taken:
        return name
    number = 2
    while f"{name}_{number}" in taken:
        number += 1
    return f"{name}_{number}"


def quote_name(name: str) -> str:
    """The name as SQL, quoted only when it has to be."""
    if _PLAIN_NAME.fullmatch(name) and name not in _kept_by_sql():
        return name
    return '"' + name.replace('"', '""') + '"'


def quote_text(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def in_words(name: str) -> str:
    return name.replace("_", " ")


def singular(name: str) -> str:
    if name.endswith("ies") and len(name) > 4:
        return name[:-3] + "y"
    if name.endswith(("sses", "xes", "ches", "shes")):
        return name[:-2]
    if name.endswith("s") and not name.endswith(("ss", "us", "is")):
        return name[:-1]
    return name


def is_id(name: str) -> bool:
    """True for a column that names one thing, such as `id`, `order_id` or `product_code`."""
    return bool(_IDS.search(name)) and not _CONTACTS.search(name)


def can_link(name: str) -> bool:
    """True when two tables that both have this column may be about the same things."""
    return name not in _ROW_COUNTERS and bool(_IDS.search(name) or _CONTACTS.search(name))


def is_amount(name: str) -> bool:
    """False for numbers that make no sense added up, such as ids, phones and years."""
    return not (_IDS.search(name) or _CONTACTS.search(name) or _NOT_AMOUNTS.search(name))


@cache
def _kept_by_sql() -> frozenset[str]:
    with duckdb.connect() as db:
        rows = db.execute(
            "SELECT keyword_name FROM duckdb_keywords() WHERE keyword_category <> 'unreserved'"
        ).fetchall()
    # DuckDB numbers every row in a hidden column called rowid. The checks need it.
    kept = {row[0] for row in rows} | {"rowid"}
    # On this list, but common as column names and safe to use as they are.
    return frozenset(kept - {"time", "timestamp", "position"})
