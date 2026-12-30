"""Rebuilds the joined rows of a query, with a row number for every table in it.

The row numbers are what let the checks tell "one order, seen twice" from "two orders".
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlglot import exp

from queryproof.checker.database import Database
from queryproof.checker.reading import DIALECT, Block, Source, split_and

ROW = "__queryproof_row"


@dataclass(frozen=True)
class RowCounts:
    """How many rows the joins and filters leave, and how each table's rows appear in them."""

    total: int
    # Per table: rows of the result that hold a row of this table.
    present: dict[str, int]
    # Per table: how many different rows of this table appear.
    different: dict[str, int]

    def repeats(self, alias: str) -> bool:
        return self.present[alias] > self.different[alias]

    def is_one_per_row(self, alias: str) -> bool:
        """True when every joined row holds its own row of this table."""
        return self.total == self.present[alias] == self.different[alias]


def text(node: exp.Expr) -> str:
    return node.sql(dialect=DIALECT)


def quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def row_of(alias: str) -> str:
    return f"{quoted(alias)}.{ROW}"


def numbered(source: Source) -> str:
    """A table or nested query as SQL, with a hidden column that numbers its rows."""
    if source.table:
        return f"(SELECT *, rowid AS {ROW} FROM {quoted(source.table)}) AS {quoted(source.alias)}"
    if isinstance(source.node, exp.Subquery):
        inside = f"({text(source.node.this)})"
    else:
        inside = text(source.node)
    return f"(SELECT *, row_number() OVER () AS {ROW} FROM {inside}) AS {quoted(source.alias)}"


def all_of(conditions: Sequence[str]) -> str:
    return " WHERE " + " AND ".join(f"({c})" for c in conditions) if conditions else ""


def joined(block: Block, extra: Sequence[exp.Expr] = (), *, ignore_outer: bool = False) -> str:
    """`FROM ... WHERE ...` for a block. `ignore_outer` drops filters that need a query around it,
    which can only leave more rows, never fewer."""
    conditions = [*block.where, *extra]
    if ignore_outer:
        conditions = [c for c in conditions if not block.uses_outer_query(c)]
    return _from_with_joins(block) + all_of([text(c) for c in conditions])


def _from_with_joins(block: Block) -> str:
    sources = list(block.sources.values())
    if not sources:
        return "FROM (SELECT 1)"
    parts = ["FROM " + numbered(sources[0])]
    for join, source in zip(block.joins, sources[1:], strict=True):
        condition = join.args.get("on")
        parts.append(_join(join.side, numbered(source), text(condition) if condition else None))
    return " ".join(parts)


def _join(side: str, source: str, condition: str | None) -> str:
    if condition is None and not side:
        return f"CROSS JOIN {source}"
    return f"{side} JOIN {source} ON {condition or 'true'}".strip()


def count_rows(database: Database, block: Block, extra: Sequence[exp.Expr] = ()) -> RowCounts:
    aliases = list(block.sources)
    counts = ["COUNT(*)"]
    for alias in aliases:
        counts += [f"COUNT({row_of(alias)})", f"COUNT(DISTINCT {row_of(alias)})"]
    numbers = database.numbers(f"SELECT {', '.join(counts)} {joined(block, extra)}")
    return RowCounts(
        total=numbers[0],
        present=dict(zip(aliases, numbers[1::2], strict=True)),
        different=dict(zip(aliases, numbers[2::2], strict=True)),
    )


@dataclass(frozen=True)
class LeftOut:
    count: int
    evidence_sql: str
    # False when another filter mixes tables, so some of these rows may have been filtered anyway.
    certain: bool


def left_out_rows(
    database: Database, block: Block, owner: str, extra: Sequence[exp.Expr] = ()
) -> LeftOut:
    """Rows of `owner` that pass the filters on their own columns, but that no join matched.

    Conditions are sorted into three kinds. Those that link two tables decide what matches.
    Those about the owner alone decide which rows were wanted. Those about other tables alone
    are the person's own filters, so failing one of them isn't being left out by a join.
    """
    filters = [*block.where, *extra]
    has_bare_join = any(not join.args.get("on") for join in block.joins)
    sources = list(block.sources.values())

    def as_owner(source: Source) -> str:
        return f"owner_rows AS {quoted(owner)}" if source.alias == owner else numbered(source)

    links: list[str] = []
    parts = ["FROM " + as_owner(sources[0])]
    for join, source in zip(block.joins, sources[1:], strict=True):
        on = split_and(join.args["on"]) if join.args.get("on") else []
        on_links = [c for c in on if len(block.aliases_in(c)) > 1]
        side = join.side
        if side == "LEFT" and _drops_unmatched(database, block, source.alias):
            side = ""
        if not side:
            filters += [c for c in on if c not in on_links]
        condition = " AND ".join(f"({text(c)})" for c in on_links) if on_links else None
        parts.append(_join(side, as_owner(source), condition))

    owner_filters = []
    certain = True
    for condition_node in filters:
        aliases = block.aliases_in(condition_node)
        if has_bare_join and _is_link(condition_node) and len(aliases) == 2:
            links.append(text(condition_node))
        elif aliases <= {owner}:
            owner_filters.append(text(condition_node))
        elif owner in aliases:
            certain = False

    matched = f"SELECT {row_of(owner)} {' '.join(parts)}"
    matched += all_of([*links, f"{row_of(owner)} IS NOT NULL"])
    lost = f"FROM owner_rows AS {quoted(owner)}"
    lost += all_of([*owner_filters, f"{row_of(owner)} NOT IN ({matched})"])
    source = block.sources[owner]
    owner_rows = f"WITH owner_rows AS MATERIALIZED (SELECT * FROM {numbered(source)}) "
    order = row_of(owner) if source.table else "ALL"
    return LeftOut(
        count=database.number(f"{owner_rows}SELECT COUNT(*) {lost}"),
        evidence_sql=(
            f"{owner_rows}SELECT {quoted(owner)}.* EXCLUDE ({ROW}) {lost} ORDER BY {order}"
        ),
        certain=certain,
    )


def _is_link(condition: exp.Expr) -> bool:
    return (
        isinstance(condition, exp.EQ)
        and isinstance(condition.left, exp.Column)
        and isinstance(condition.right, exp.Column)
    )


def _drops_unmatched(database: Database, block: Block, alias: str) -> bool:
    """True when WHERE undoes a LEFT JOIN, because an empty match can't pass it.

    For example `LEFT JOIN items i ... WHERE i.category = 'Toys'`: an order without items has a
    blank category, which isn't 'Toys'. The database works it out by trying a blank.
    """
    for condition in block.where:
        if block.aliases_in(condition) != {alias} or block.uses_outer_query(condition):
            continue
        blank = condition.copy()
        for column in list(blank.find_all(exp.Column)):
            if column.table == alias:
                if column is blank:
                    blank = exp.null()
                else:
                    column.replace(exp.null())
        if database.rows(f"SELECT ({text(blank)}) IS TRUE") != [[True]]:
            return True
    return False


def columns_of(source: Source, database: Database) -> list[str]:
    if source.table:
        return list(database.columns[source.table.lower()])
    if source.inner:
        return [p.alias_or_name for p in source.inner.select.expressions if p.alias_or_name]
    return []


def repeated_rows_sql(
    database: Database, block: Block, owner: str, extra: Sequence[exp.Expr] = ()
) -> str:
    """The joined rows of everything that was counted more than once, repeats side by side."""
    columns = [f"COUNT(*) OVER (PARTITION BY {row_of(owner)}) AS times_counted"]
    order = ["times_counted DESC"]
    others = [source for alias, source in block.sources.items() if alias != owner]
    for source in [block.sources[owner], *others]:
        is_owner = source.alias == owner
        for name in columns_of(source, database):
            value = f"{quoted(source.alias)}.{quoted(name)}"
            columns.append(value if is_owner else f"{value} AS {quoted(f'{source.alias}.{name}')}")
            if not source.table:
                order.append(value)
        if source.table:
            order.append(row_of(source.alias))
    return (
        f"SELECT {', '.join(columns)} {joined(block, [*extra, not_blank_row(owner)])}"
        f" QUALIFY times_counted > 1 ORDER BY {', '.join(order)}"
    )


def not_blank_row(alias: str) -> exp.Expr:
    """True for joined rows that really hold a row of this table, not an empty match."""
    column = exp.column(exp.to_identifier(ROW), table=exp.to_identifier(alias, quoted=True))
    return exp.Not(this=exp.Is(this=column, expression=exp.null()))


def rows_of_table_sql(source: Source, joined_rows: str) -> str | None:
    """The rows of one table that appear in some joined rows, each listed once."""
    if not source.table:
        return None
    return (
        f"SELECT {quoted(source.alias)}.* EXCLUDE ({ROW}) FROM {numbered(source)}"
        f" WHERE {row_of(source.alias)} IN (SELECT {row_of(source.alias)} {joined_rows})"
        f" ORDER BY {row_of(source.alias)}"
    )
