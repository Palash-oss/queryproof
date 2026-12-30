"""Check: Spelling is consistent.

Two spellings are the same word if they match after trimming and ignoring capitals, such as
"Mumbai" and " mumbai". They cause two mistakes:

- In a filter, some spellings pass and others don't. The database tries the filter on every
  value in the column, and we look for a word whose spellings got different answers.
- In a group, one thing is shown as two lines.
"""

from sqlglot import exp

from queryproof.checker.aggregates import aggregates_in
from queryproof.checker.database import Database
from queryproof.checker.dates import ISO_DATE
from queryproof.checker.filters import ColumnFilter, Filters, columns_of, filters_in, simple_parts
from queryproof.checker.observation import Observation, combine, fine, not_checked, observe, problem
from queryproof.checker.reading import Block, NotUnderstood, Reading, why_not_understood
from queryproof.checker.rows import joined, quoted, text
from queryproof.checker.wording import has, in_quotes, listed, things
from queryproof.models import Check
from queryproof.naming import quote_text

NAME = "Spelling is consistent"
MOST_SHOWN = 3


def check_spelling(database: Database, reading: Reading) -> Check | None:
    seen: list[Observation] = []
    for block in reading.blocks:
        for filters in filters_in(block):

            def look_at_filters(filters: Filters = filters) -> list[Observation]:
                return _in_filters(database, filters)

            seen += observe(look_at_filters, "spelling wasn't checked")

        def look_at_groups(block: Block = block) -> list[Observation]:
            return _in_groups(database, block)

        seen += observe(look_at_groups, "spelling in the groups wasn't checked")
    return combine("spelling", NAME, seen)


def _plain(value: str) -> str:
    """One form for every spelling of a word."""
    return f"lower(trim({value}))"


# Filters


def _in_filters(database: Database, filters: Filters) -> list[Observation]:
    seen = []
    to_try = [f for f in filters.by_column if _is_words(database, f.table, f.column)]
    for part in filters.mixed:
        table, column = next(iter(columns_of(part)))
        if _is_words(database, table, column):
            to_try.append(ColumnFilter(table, column, [part]))
    for on_column in to_try:
        seen.append(_try_filter(database, on_column))
    for condition in filters.untraced:
        if any(literal.is_string for literal in condition.find_all(exp.Literal)):
            seen.append(
                not_checked("A filter uses a value the query worked out, so it wasn't checked.")
            )
    return seen


def _is_words(database: Database, table: str, column: str) -> bool:
    """True for text columns, except those that hold dates written as text."""
    if database.column_type(table, column) != "text":
        return False
    name = quoted(column)
    return bool(
        database.number(
            f"SELECT COUNT(*) FROM {quoted(table)}"
            f" WHERE {name} IS NOT NULL AND NOT regexp_matches({name}, '{ISO_DATE}')"
        )
    )


def _try_filter(database: Database, on_column: ColumnFilter) -> Observation:
    table, column = quoted(on_column.table), quoted(on_column.column)
    test = " AND ".join(f"({text(condition)})" for condition in on_column.conditions)
    tried = (
        f"SELECT {column} AS written_as, COUNT(*) AS times, COALESCE({test}, false) AS passes"
        f" FROM {table} WHERE {column} IS NOT NULL GROUP BY {column}"
    )
    split = database.rows(
        f"WITH tried AS ({tried}) SELECT written_as, times, passes FROM tried"
        f" WHERE {_plain('written_as')} IN (SELECT {_plain('written_as')} FROM tried"
        " GROUP BY 1 HAVING bool_or(passes) AND NOT bool_and(passes))"
        f" ORDER BY {_plain('written_as')}, times DESC, written_as"
    )
    excludes = _excludes(on_column.conditions)
    if split:
        return _split_finding(on_column, split, excludes)

    named = _named_values(on_column.conditions)
    for value, is_excluded in named:
        exists = database.number(
            f"SELECT COUNT(*) FROM {table} WHERE {column} = {quote_text(value)}"
        )
        if exists:
            continue
        if is_excluded:
            close = database.rows(
                f"SELECT {column} FROM {table} WHERE damerau_levenshtein({_plain(column)},"
                f" {_plain(quote_text(value))}) <= {2 if len(value) > 5 else 1}"
                f" GROUP BY {column} ORDER BY COUNT(*) DESC, {column} LIMIT 1"
            )
            if not close:
                continue
            return problem(
                f"No row says {in_quotes(value)}, so this filter leaves nothing out."
                f" There is {in_quotes(close[0][0])}."
            )
        return problem(f"No row says {in_quotes(value)}.")
    passing = database.number(f"SELECT COUNT(*) FROM {table} WHERE {test}")
    if passing == 0:
        return problem(f"No row has a {on_column.column} that passes this filter.")
    if len(named) == 1:
        return fine(f"{in_quotes(named[0][0])} is written one way.")
    return fine(f"Each {on_column.column} in the filter is written one way.")


def _split_finding(
    on_column: ColumnFilter, split: list[list[str | int | float | bool | None]], excludes: bool
) -> Observation:
    """`split` holds spellings of the same words, some that pass the filter and some that don't."""
    # With `= 'Mumbai'` the odd ones out don't pass. With `<> 'cancelled'` they do.
    odd = [row for row in split if row[2] == excludes]
    usual = [row for row in split if row[2] != excludes]
    rows = sum(int(row[1] or 0) for row in odd)
    others = listed(
        f"{in_quotes(row[0])} ({things(int(row[1] or 0), None)})" for row in odd[:MOST_SHOWN]
    )
    result = "weren't filtered out" if excludes else "were left out"
    if rows == 1:
        result = "wasn't filtered out" if excludes else "was left out"
    those = "That row" if rows == 1 else "Those rows"
    values = ", ".join(quote_text(str(row[0])) for row in odd)
    column = quoted(on_column.column)
    return problem(
        f"{in_quotes(usual[0][0])} is also written as {others}. {those} {result}.",
        {"rows": rows},
        f"SELECT * FROM {quoted(on_column.table)} WHERE {column} IN ({values})"
        f" ORDER BY {column}, rowid",
    )


def _excludes(conditions: list[exp.Expr]) -> bool:
    """True for a filter that says what to leave out, such as <> or NOT IN."""
    return all(isinstance(c, exp.NEQ | exp.Not) for c in conditions)


def _named_values(conditions: list[exp.Expr]) -> list[tuple[str, bool]]:
    """Words compared directly with the column, and whether they're being left out."""
    named = []
    for condition in conditions:
        for part in simple_parts(condition):
            is_excluded = isinstance(part, exp.NEQ) or _is_negated(part, condition)
            if isinstance(part, exp.EQ | exp.NEQ):
                sides = [part.left, part.right]
            elif isinstance(part, exp.In):
                sides = [part.this, *part.expressions]
            else:
                continue
            if any(isinstance(side, exp.Column) for side in sides):
                named += [
                    (side.name, is_excluded)
                    for side in sides
                    if isinstance(side, exp.Literal) and side.is_string
                ]
    return named


def _is_negated(part: exp.Expr, condition: exp.Expr) -> bool:
    negated = False
    node: exp.Expr | None = part
    while node is not None:
        if isinstance(node, exp.Not):
            negated = not negated
        if node is condition:
            break
        node = node.parent
    return negated


# Groups


def _in_groups(database: Database, block: Block) -> list[Observation]:
    seen = []
    select = block.select
    keys = block.groups
    if not keys and select.args.get("distinct"):
        keys = [projection.unalias() for projection in select.expressions]
    if keys:
        seen += _same_word_twice(database, block, keys, [], "shown as separate groups")
    for aggregate in aggregates_in(block):
        if aggregate.kind == "different" and aggregate.value is not None:
            seen += _same_word_twice(
                database, block, [aggregate.value], aggregate.conditions, "counted separately"
            )
    return seen


def _same_word_twice(
    database: Database, block: Block, keys: list[exp.Expr], conditions: list[exp.Expr], done: str
) -> list[Observation]:
    """Rows of the result that would be one row if spelling didn't matter.

    All group columns count together, so two customers with the same name stay apart when the
    query also groups by their id.
    """
    if not any(_may_be_words(database, block, key) for key in keys):
        return []
    reason = why_not_understood(block)
    if reason:
        raise NotUnderstood(reason)
    if any(block.uses_outer_query(condition) for condition in block.where):
        raise NotUnderstood("This part runs once for each row of the query around it")
    names = [f"k{number}" for number in range(len(keys))]
    written = ", ".join(
        f"CAST({text(key)} AS VARCHAR) AS {name}" for key, name in zip(keys, names, strict=True)
    )
    plain = ", ".join(_plain(name) for name in names)
    groups = (
        f"SELECT {', '.join(names)}, COUNT(*) AS times FROM"
        f" (SELECT {written} {joined(block, conditions)}) GROUP BY {', '.join(names)}"
    )
    doubles = (
        f"SELECT *, COUNT(*) OVER (PARTITION BY {plain}) AS spellings FROM ({groups})"
        f" QUALIFY spellings > 1"
    )
    found = database.rows(f"{doubles} ORDER BY {plain}, times DESC, {', '.join(names)}")
    if not found:
        return [fine("No group appears twice under different spellings.")]

    # Show only the columns whose spelling differs.
    columns = len(keys)
    first = [row for row in found if _same(row[:columns], found[0][:columns])]
    differs = [i for i in range(columns) if len({row[i] for row in first}) > 1]
    words = [listed(in_quotes(row[i]) for i in differs) for row in first]
    more = len({tuple(str(cell).strip().lower() for cell in row[:columns]) for row in found}) - 1
    finding = f"{listed(words)} are {done} but look like the same thing."
    if more:
        finding += f" {more:,} more {has(more)} the same problem."
    shown = ", ".join(
        f"{name} AS {quoted(_label(key))}" for name, key in zip(names, keys, strict=True)
    )
    return [
        problem(
            finding,
            {"spellings": len(found)},
            f"SELECT {shown}, times AS rows FROM ({doubles})"
            f" ORDER BY {plain}, times DESC, {', '.join(names)}",
        )
    ]


def _may_be_words(database: Database, block: Block, key: exp.Expr) -> bool:
    """False when every column in a group is known not to be text."""
    columns = list(key.find_all(exp.Column))
    if not columns:
        return False
    for column in columns:
        source = block.sources.get(column.table)
        if source is None or source.table is None:
            return True
        if database.column_type(source.table, column.name) == "text":
            return True
    return False


def _same(
    one: list[str | int | float | bool | None], other: list[str | int | float | bool | None]
) -> bool:
    return [str(c).strip().lower() for c in one] == [str(c).strip().lower() for c in other]


def _label(key: exp.Expr) -> str:
    return key.name if isinstance(key, exp.Column) else text(key)
