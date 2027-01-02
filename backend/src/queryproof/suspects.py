"""Finds rows that don't look like real records: copies, totals and likely typing mistakes.

The file check warns about them, and the Checker asks whether a query used them. Both use the
same SQL from here, so they can't disagree. All but `misspellings` list a table's `rowid`s.
"""

from collections.abc import Iterable, Mapping

from queryproof.engine import ColumnType
from queryproof.naming import is_id, quote_name, quote_text

type Columns = Mapping[str, ColumnType]

# A value this many times bigger than the next one down is probably a typing mistake.
FAR_TIMES = 10
MIN_ROWS_FOR_FAR = 12
# A misspelling is rare, and one letter away from a word that is common.
TIMES_MORE_COMMON = 20
MIN_LETTERS = 5
MOST_WORDS = 500

# "Grand total" and "Subtotal" are never the name of a product or a person.
_SURELY_TOTAL = r"(grand|overall|sub)[\s-]*totals?\s*:?"
# "Total" could be a name, and so could "Mumbai Total". These need a second sign.
_MAYBE_TOTAL = r"(.*\s)?totals?\s*:?|sum\s*:?"


def copies(table: str, columns: Columns) -> str:
    """Every row that repeats an earlier row exactly."""
    t = quote_name(table)
    names = ", ".join(quote_name(name) for name in columns)
    return f"SELECT rowid FROM {t} WHERE rowid NOT IN (SELECT MIN(rowid) FROM {t} GROUP BY {names})"


def totals(table: str, columns: Columns) -> str | None:
    """Rows such as "Total" at the end of a report. None when no row could be one.

    A row that only says "Total" also needs a blank, or an amount equal to all the others
    added up. So does a row with an amount and nothing else, unless several columns are empty.
    """
    t = quote_name(table)
    amounts = [n for n, kind in columns.items() if kind == "number" and not is_id(n)]
    labels = [n for n in columns if n not in amounts]
    words = [n for n, kind in columns.items() if kind == "text"]
    if not labels:
        return None

    def says(pattern: str) -> str:
        return _any(
            f"regexp_full_match(LOWER(TRIM(t.{quote_name(n)})), {quote_text(pattern)})"
            for n in words
        )

    adds_up = _any(
        f"(t.{quote_name(n)} <> 0 AND ABS(2 * t.{quote_name(n)}::DOUBLE - s.sum_{i})"
        f" <= 1e-6 * GREATEST(1, ABS(s.sum_{i})))"
        for i, n in enumerate(amounts)
    )
    sums = ", ".join(
        [
            "COUNT(*) AS n",
            *(f"SUM({quote_name(n)}::DOUBLE) AS sum_{i}" for i, n in enumerate(amounts)),
        ]
    )
    has_blank = _any(f"t.{quote_name(n)} IS NULL" for n in columns)
    has_amount = _any(f"t.{quote_name(n)} IS NOT NULL" for n in amounts)
    nothing_else = has_amount if len(labels) > 1 else adds_up
    no_words = " AND ".join(f"t.{quote_name(n)} IS NULL" for n in labels)
    return (
        f"SELECT t.rowid FROM {t} AS t, (SELECT {sums} FROM {t}) AS s WHERE s.n > 1 AND ("
        f"{says(_SURELY_TOTAL)} OR ({says(_MAYBE_TOTAL)} AND ({has_blank} OR {adds_up}))"
        f" OR (s.n > 3 AND {no_words} AND {nothing_else}))"
    )


def far_values(table: str, column: str) -> str:
    """Rows whose amount is many times bigger than every ordinary one, such as 99999999.

    Only a clear gap counts, because real sales often have a few large orders.
    """
    t, size = quote_name(table), f"ABS({quote_name(column)}::DOUBLE)"
    return (
        f"WITH sizes AS (SELECT {size} AS size, COUNT(*) AS n FROM {t}"
        f" WHERE {size} IS NOT NULL GROUP BY 1),"
        " steps AS (SELECT size, LAG(size) OVER (ORDER BY size) AS below,"
        " SUM(n) OVER (ORDER BY size DESC) AS this_big, SUM(n) OVER () AS n FROM sizes),"
        " gap AS (SELECT MIN(size) AS size FROM steps"
        f" WHERE n >= {MIN_ROWS_FOR_FAR} AND below > 0 AND size >= {FAR_TIMES} * below"
        " AND this_big <= GREATEST(2, n // 100)"
        f" AND (SELECT quantile_cont({size}, 0.75) > quantile_cont({size}, 0.25) FROM {t}))"
        f" SELECT rowid FROM {t} WHERE {size} >= (SELECT size FROM gap)"
    )


def misspellings(table: str, column: str) -> str:
    """Values such as "Mumbay" beside many of "Mumbai": written, meant and the number of rows."""
    t, c = quote_name(table), quote_name(column)
    return (
        f"WITH words AS (SELECT LOWER(TRIM({c})) AS word, COUNT(*) AS n, MODE(TRIM({c})) AS usual"
        f" FROM {t} WHERE {c} IS NOT NULL GROUP BY 1),"
        f" pairs AS (SELECT rare.word, rare.usual AS written, common.usual AS meant, rare.n"
        " FROM words AS rare JOIN words AS common"
        f" ON rare.n * {TIMES_MORE_COMMON} <= common.n"
        f" AND LENGTH(rare.word) >= {MIN_LETTERS} AND LENGTH(common.word) >= {MIN_LETTERS}"
        " AND NOT regexp_matches(rare.word || common.word, '[0-9]')"
        " AND damerau_levenshtein(rare.word, common.word) = 1"
        f" WHERE (SELECT COUNT(*) FROM words) <= {MOST_WORDS}"
        " QUALIFY ROW_NUMBER() OVER"
        " (PARTITION BY rare.word ORDER BY common.n DESC, common.word) = 1)"
        " SELECT word, written, meant, n FROM pairs"
    )


def _any(conditions: Iterable[str]) -> str:
    parts = list(conditions)
    return f"COALESCE({' OR '.join(parts)}, false)" if parts else "false"
