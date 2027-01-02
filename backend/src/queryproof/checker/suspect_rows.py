"""Check: No suspicious rows.

A query can be right while the rows it reads aren't: the same order entered twice, a "Total" line
left at the end of a report, or 99999999 typed by mistake. `suspects` finds such rows. This
check asks whether the query used any, so a filter that leaves them out is fine.
"""

from sqlglot import exp

from queryproof import suspects
from queryproof.checker.aggregates import Aggregate, aggregates_in
from queryproof.checker.database import Database
from queryproof.checker.observation import Observation, combine, fine, observe, problem
from queryproof.checker.reading import (
    Block,
    NotUnderstood,
    Reading,
    Source,
    own_columns,
    why_not_understood,
)
from queryproof.checker.rows import ROW, joined, numbered, quoted, row_of
from queryproof.checker.wording import things, was
from queryproof.engine import ColumnType
from queryproof.models import Check
from queryproof.naming import is_id

NAME = "No suspicious rows"
FIX_IT = "You can fix this on the Data page."
NOT_DONE = "suspicious rows weren't looked for"


def check_suspect_rows(database: Database, reading: Reading) -> Check | None:
    seen: list[Observation] = []
    for block in reading.blocks:

        def look(block: Block = block) -> list[Observation]:
            return _in_block(database, reading, block)

        seen += observe(look, NOT_DONE)
    return combine("suspect_rows", NAME, seen)


def _in_block(database: Database, reading: Reading, block: Block) -> list[Observation]:
    tables = [source for source in block.sources.values() if source.table]
    if not tables:
        return []
    aggregates = aggregates_in(block)
    found: list[Observation] = []
    for source in tables:
        found += _total_rows(database, block, source)
    for source, conditions in _added_up(reading, block, aggregates):
        found += _copies(database, block, source, conditions)
    for column, conditions in _amounts(reading, block, aggregates):
        found += _far_values(database, block, column, conditions)
    for source, name in _named(block):
        found += _misspellings(database, block, source, name)
    return found or [fine("No copies, total rows, misspellings or values far from the rest.")]


def _added_up(
    reading: Reading, block: Block, aggregates: list[Aggregate]
) -> list[tuple[Source, list[exp.Expr]]]:
    """The tables whose rows are added up or counted, so that a copy changes the answer."""
    if not aggregates:
        feeds_another = block is not reading.main and not _only_tested(block)
        if not feeds_another or block.select.args.get("distinct"):
            return []
        return [(source, []) for source in block.sources.values() if source.table]
    found = []
    for aggregate in aggregates:
        if aggregate.kind in ("sum", "average", "count"):
            aliases = aggregate.value_aliases()
        elif aggregate.kind == "count_rows":
            aliases = set(block.sources)
        elif aggregate.kind == "other":
            aliases = {column.table for column in aggregate.value_columns()}
        else:
            continue  # MIN, MAX and DISTINCT don't change when a row repeats.
        sources = [source for alias, source in block.sources.items() if alias in aliases]
        found += [(source, aggregate.conditions) for source in sources if source.table]
    return found


def _amounts(
    reading: Reading, block: Block, aggregates: list[Aggregate]
) -> list[tuple[exp.Column, list[exp.Expr]]]:
    """The columns whose size matters to the answer."""
    if aggregates:
        return [
            (column, aggregate.conditions)
            for aggregate in aggregates
            if aggregate.kind in ("sum", "average", "sum_different", "one_value", "other")
            for column in aggregate.value_columns()
        ]
    select = block.select
    order = select.args.get("order")
    if order and select.args.get("limit"):
        return [(column, []) for column in own_columns(order)]
    if block is not reading.main and not _only_tested(block):
        return [(column, []) for part in select.expressions for column in own_columns(part)]
    return []


def _only_tested(block: Block) -> bool:
    """True for a query inside IN or EXISTS, where a copied row changes nothing."""
    around = block.select.find_ancestor(exp.In, exp.Exists, exp.Select)
    return isinstance(around, exp.In | exp.Exists)


def _total_rows(database: Database, block: Block, source: Source) -> list[Observation]:
    rows = suspects.totals(source.table or "", _types(database, source))
    count = _used(database, block, source, [], rows) if rows else 0
    if not rows or not count:
        return []
    looks = "1 row looks like a total" if count == 1 else f"{count:,} rows look like totals"
    return [
        problem(
            f"{looks} of other rows, so the same amounts may be counted again. {FIX_IT}",
            {"rows": count},
            _evidence(block, source, [], rows),
        )
    ]


def _copies(
    database: Database, block: Block, source: Source, conditions: list[exp.Expr]
) -> list[Observation]:
    rows = suspects.copies(source.table or "", _types(database, source))
    count = _used(database, block, source, conditions, rows)
    if not count:
        return []
    what = "is an exact copy" if count == 1 else "are exact copies"
    used = f"SELECT {row_of(source.alias)} {joined(block, conditions)}"
    return [
        problem(
            f"{things(count, source.table)} {what} of another row and {was(count)} counted again."
            f" {FIX_IT}",
            {"rows": count},
            f"SELECT COUNT(*) AS copies, * FROM (SELECT * EXCLUDE ({ROW}) FROM {numbered(source)}"
            f" WHERE {row_of(source.alias)} IN ({used}))"
            " GROUP BY ALL HAVING COUNT(*) > 1 ORDER BY ALL",
        )
    ]


def _far_values(
    database: Database, block: Block, column: exp.Column, conditions: list[exp.Expr]
) -> list[Observation]:
    source = block.sources.get(column.table)
    if source is None or not source.table or is_id(column.name):
        return []
    if database.column_type(source.table, column.name) != "number":
        return []
    rows = suspects.far_values(source.table, column.name)
    count = _used(database, block, source, conditions, rows)
    if not count:
        return []
    what = (
        f"1 value in {column.name} is" if count == 1 else f"{count:,} values in {column.name} are"
    )
    return [
        problem(
            f"{what} at least {suspects.FAR_TIMES} times bigger than all the others."
            f" Check for a typing mistake. {FIX_IT}",
            {"rows": count},
            _evidence(block, source, conditions, rows),
        )
    ]


def _named(block: Block) -> list[tuple[Source, str]]:
    """The columns that decide which rows are grouped together, or kept."""
    parts = [*block.groups, *block.where]
    named = {(column.table, column.name) for part in parts for column in own_columns(part)}
    return [
        (block.sources[alias], name)
        for alias, name in sorted(named)
        if alias in block.sources and block.sources[alias].table
    ]


def _misspellings(
    database: Database, block: Block, source: Source, column: str
) -> list[Observation]:
    table = source.table or ""
    if database.column_type(table, column) != "text":
        return []
    likely = suspects.misspellings(table, column)
    pairs = database.rows(f"SELECT word, written, meant, n FROM ({likely}) ORDER BY n DESC, word")
    asked = {
        str(literal.this).strip().lower()
        for condition in block.where
        for literal in condition.find_all(exp.Literal)
        if literal.is_string
    }
    grouped = any(
        (c.table, c.name) == (source.alias, column) for g in block.groups for c in own_columns(g)
    )
    for word, written, meant, rows in pairs:
        # A filter for "Mumbai" misses "Mumbay", unless the person asked for both.
        missed = str(meant).lower() in asked and word not in asked
        if not (missed or (grouped and not asked)):
            continue
        effect = "left out" if missed else "shown as a separate group"
        t, c = quoted(table), quoted(column)
        return [
            problem(
                f"“{written}” in {column} may mean “{meant}”, and is {effect}. {FIX_IT}",
                {"rows": int(rows or 0)},
                f"SELECT * FROM {t} WHERE LOWER(TRIM({c})) IN"
                f" (SELECT word FROM ({likely})) ORDER BY rowid",
            )
        ]
    return []


def _used(
    database: Database, block: Block, source: Source, conditions: list[exp.Expr], rows: str
) -> int:
    """How many of these rows the query really used."""
    if database.number(f"SELECT COUNT(*) FROM ({rows})") == 0:
        return 0  # A clean table needs no understanding of the query around it.
    reason = why_not_understood(block)
    if reason:
        raise NotUnderstood(reason)
    count = database.number(
        f"SELECT COUNT(DISTINCT {row_of(source.alias)})"
        f" FROM (SELECT {row_of(source.alias)}"
        f" {joined(block, conditions, ignore_outer=True)}) AS {quoted(source.alias)}"
        f" WHERE {row_of(source.alias)} IN ({rows})"
    )
    if count and any(block.uses_outer_query(condition) for condition in block.where):
        raise NotUnderstood("This part runs once for each row of the query around it")
    return count


def _evidence(block: Block, source: Source, conditions: list[exp.Expr], rows: str) -> str:
    row = row_of(source.alias)
    return (
        f"SELECT * EXCLUDE ({ROW}) FROM {numbered(source)}"
        f" WHERE {row} IN (SELECT {row} {joined(block, conditions)}) AND {row} IN ({rows})"
        f" ORDER BY {row}"
    )


def _types(database: Database, source: Source) -> dict[str, ColumnType]:
    table = (source.table or "").lower()
    kinds = {name: database.column_type(table, name) for name in database.columns[table]}
    return {name: kind or "text" for name, kind in kinds.items()}
