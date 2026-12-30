"""Checks: Nothing counted twice, and Nothing left out.

Both ask what a join did to the rows being added up. First find the table that owns the value:
in `SUM(o.total)` that is orders. Then rebuild the joined rows with a row number for every order.

- Counted twice: more joined rows than different orders means some orders were added again.
- Left out: orders that pass the query's own filters but that no join matched.

They are separate on purpose. Of three orders worth 1000, 500 and 300, where the first has two
items and the last has none, a join gives 2500. Removing repeats gives 1500, still wrong.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlglot import exp

from queryproof.checker.aggregates import (
    Aggregate,
    aggregates_in,
    terms_of,
    tested_aliases,
    value_aliases,
)
from queryproof.checker.database import Database
from queryproof.checker.observation import Observation, combine, fine, not_checked, observe, problem
from queryproof.checker.reading import (
    Block,
    NotUnderstood,
    Reading,
    Source,
    is_aggregate,
    nested_in_set_operation,
    projection_of,
    why_not_understood,
)
from queryproof.checker.rows import (
    RowCounts,
    count_rows,
    joined,
    left_out_rows,
    not_blank_row,
    repeated_rows_sql,
    row_of,
    text,
)
from queryproof.checker.wording import has, it, names_for, things, was
from queryproof.models import Check

TWICE = "Nothing counted twice"
LEFT_OUT = "Nothing left out"


@dataclass
class _Owner:
    """The table that a value belongs to, in the block that reads it."""

    block: Block
    alias: str
    conditions: Sequence[exp.Expr]

    @property
    def table(self) -> str | None:
        return _table_behind(self.block.sources[self.alias])


def check_counting(database: Database, reading: Reading) -> list[Check]:
    twice: list[Observation] = []
    left_out: list[Observation] = []
    blocks_with_aggregates = [(b, aggregates_in(b)) for b in reading.blocks]
    blocks_with_aggregates = [(b, found) for b, found in blocks_with_aggregates if found]

    for block, aggregates in blocks_with_aggregates:
        reason = _cannot_follow(block)
        if reason:
            twice.append(not_checked(f"{reason}, so repeats weren't checked."))
            left_out.append(not_checked(f"{reason}, so left-out rows weren't checked."))
            continue
        for aggregate in aggregates:
            owners: list[_Owner] = []

            def look_twice(
                aggregate: Aggregate = aggregate, owners: list[_Owner] = owners
            ) -> list[Observation]:
                return _counted_twice(database, aggregate, owners)

            seen = observe(look_twice, "repeats weren't checked")
            twice += seen
            if any(o.state == "not_checked" for o in seen) and not owners:
                left_out.append(not_checked("It isn't clear which rows were meant to be counted."))
            for owner in owners:

                def look_left_out(owner: _Owner = owner) -> list[Observation]:
                    return _left_out(database, owner)

                left_out += observe(look_left_out, "left-out rows weren't checked")

    if not blocks_with_aggregates:
        if any(_has_window(block) for block in reading.blocks):
            twice.append(
                not_checked("This query uses a window function (OVER), so repeats weren't checked.")
            )
        else:
            twice.append(fine("This query lists rows and doesn't add anything up."))
    checks = [
        combine("counted_twice", TWICE, twice),
        combine("left_out", LEFT_OUT, left_out),
    ]
    return [check for check in checks if check]


def _cannot_follow(block: Block) -> str | None:
    if nested_in_set_operation(block):
        return "This query joins several results together with UNION or similar"
    reason = why_not_understood(block)
    if reason:
        return reason
    for source in block.sources.values():
        if isinstance(source.node, exp.Subquery) and source.inner is None:
            return "This query adds up several results that were put together"
        if source.inner and _has_window(source.inner):
            return "This query uses a window function (OVER)"
    return None


def _has_window(block: Block) -> bool:
    return (why_not_understood(block) or "").endswith("(OVER)")


def _table_behind(source: Source) -> str | None:
    """The table whose rows a source gives, or None when its rows are groups or mixtures."""
    if source.table:
        return source.table
    inner = source.inner
    if inner and len(inner.sources) == 1 and not inner.merges_rows:
        return _table_behind(next(iter(inner.sources.values())))
    return None


# Counted twice


def _counted_twice(
    database: Database, aggregate: Aggregate, owners: list[_Owner]
) -> list[Observation]:
    """Look at one aggregate. Also collects the owners, for the left-out check."""
    if aggregate.kind == "count_rows":
        return _rows_counted(database, aggregate, owners)
    if aggregate.value is None:
        raise NotUnderstood("This query uses an aggregate that the checks don't know")

    block = aggregate.block
    observations = []
    terms = terms_of(aggregate.value) if aggregate.kind in ("sum", "average") else []
    for term in terms or [aggregate.value]:
        aliases = value_aliases(block, term)
        if aliases:
            observations += _value_repeated(database, aggregate, term, aliases, owners)
    return observations


def _value_repeated(
    database: Database,
    aggregate: Aggregate,
    value: exp.Expr,
    aliases: set[str],
    owners: list[_Owner],
) -> list[Observation]:
    block = aggregate.block
    conditions = aggregate.conditions
    counts = count_rows(database, block, conditions) if block.joins else None
    owner = _owner_of(aliases, counts)
    owners.append(_Owner(block, owner, conditions))
    source = block.sources[owner]

    observations = _repeated_inside(database, aggregate, source, value, owners)
    if aggregate.kind in ("different", "one_value"):
        observations = [o for o in observations if o.state != "problem"]
        observations.append(fine("Repeated rows can't change this kind of total."))
        return observations
    if aggregate.kind == "sum_different":
        observations.append(
            not_checked(
                "Adding up only the different values counts two rows with the same value once,"
                " so this wasn't checked."
            )
        )
        return observations
    if counts is None:
        observations.append(fine("One table, no joins. Nothing can repeat."))
        return observations

    if not counts.repeats(owner):
        observations.append(_each_once(source, counts.different[owner], counts.present[owner]))
        return observations
    if len(aliases) > 1:
        observations.append(_mixture_repeated(database, block, aliases, owner, counts, conditions))
    elif tested_aliases(block, value) - {owner}:
        raise NotUnderstood("A CASE on another table decides which rows are added up")
    else:
        observations.append(_repeated(database, aggregate, owner, counts))
    return observations


def _owner_of(aliases: set[str], counts: RowCounts | None) -> str:
    """The table whose rows the values follow. In `i.qty * p.price` that's items, not products:
    one product's price is meant to be used for many items."""
    ordered = sorted(aliases)
    if counts is None:
        return ordered[0]
    return min(ordered, key=lambda alias: (counts.repeats(alias), -counts.different[alias]))


def _each_once(source: Source, different: int, rows: int) -> Observation:
    table = _table_behind(source)
    return fine(
        f"{things(different, table)}, {things(rows, None)}. Each one is counted once.",
        {"rows": rows, "different": different},
    )


def _repeated(
    database: Database, aggregate: Aggregate, owner: str, counts: RowCounts
) -> Observation:
    block, conditions = aggregate.block, aggregate.conditions
    source = block.sources[owner]
    table = _table_behind(source)
    one, several = names_for(table)
    different, rows = counts.different[owner], counts.present[owner]
    done = "added" if aggregate.kind == "sum" else "counted"
    became = f"{things(different, table)} became {things(rows, None)}"
    if _sits_in_several_groups(database, block, owner, conditions):
        finding = (
            f"{became}. One {one} can sit in several groups,"
            " so its full value is added to each of them."
        )
    elif different == 1:
        finding = f"{became} after joining, so it was {done} more than once."
    else:
        finding = f"{became} after joining, so some {several} were {done} more than once."
    return problem(
        finding,
        {"rows": rows, "different": different},
        repeated_rows_sql(database, block, owner, conditions),
    )


def _sits_in_several_groups(
    database: Database, block: Block, owner: str, conditions: Sequence[exp.Expr]
) -> bool:
    if not any(block.aliases_in(group) - {owner} for group in block.groups):
        return False
    key = ", ".join(text(group) for group in block.groups)
    return bool(
        database.number(
            f"SELECT COUNT(*) FROM (SELECT 1 {joined(block, [*conditions, not_blank_row(owner)])}"
            f" GROUP BY {row_of(owner)} HAVING COUNT(DISTINCT ({key}, 1)) > 1)"
        )
    )


def _mixture_repeated(
    database: Database,
    block: Block,
    aliases: set[str],
    owner: str,
    counts: RowCounts,
    conditions: Sequence[exp.Expr],
) -> Observation:
    """A value made from several tables: is the same combination of rows used more than once?"""
    key = ", ".join(row_of(alias) for alias in sorted(aliases))
    combinations = database.number(
        f"SELECT COUNT(DISTINCT ({key})) {joined(block, [*conditions, not_blank_row(owner)])}"
    )
    rows = counts.present[owner]
    if rows == combinations:
        return not_checked(
            "This adds up a mix of columns from several tables, so repeats weren't checked."
        )
    return problem(
        f"{things(combinations, None)} became {things(rows, None)} after joining,"
        " so some values were added more than once.",
        {"rows": rows, "different": combinations},
        repeated_rows_sql(database, block, owner, conditions),
    )


def _rows_counted(
    database: Database, aggregate: Aggregate, owners: list[_Owner]
) -> list[Observation]:
    """COUNT(*) counts joined rows, and doesn't say which table was meant.

    If every row holds a different row of the first table, it counts that table. If only another
    table fits, the count is right for that one, but it may not be the one that was meant.
    """
    block, conditions = aggregate.block, aggregate.conditions
    if not block.sources:
        return []
    first = next(iter(block.sources))
    if not block.joins:
        owners.append(_Owner(block, first, conditions))
        return _rows_of_nested_query(database, block, block.sources[first], owners)

    counts = count_rows(database, block, conditions)
    tested = {alias for condition in conditions for alias in block.aliases_in(condition)}
    wanted = tested.pop() if len(tested) == 1 else first
    if counts.is_one_per_row(wanted):
        owners.append(_Owner(block, wanted, conditions))
        return [_each_once(block.sources[wanted], counts.different[wanted], counts.total)]

    for alias, source in block.sources.items():
        if counts.is_one_per_row(alias):
            owners.append(_Owner(block, alias, conditions))
            counted = things(counts.total, _table_behind(source))
            meant = things(counts.different[wanted], _table_behind(block.sources[wanted]))
            return [
                not_checked(
                    f"This counts {counted}, which belong to {meant}."
                    " It isn't clear which of the two was meant."
                )
            ]

    owners.append(_Owner(block, wanted, conditions))
    if counts.repeats(wanted):
        return [_repeated(database, aggregate, wanted, counts)]
    unmatched = counts.total - counts.present[wanted]
    return [
        not_checked(
            f"This also counts {things(unmatched, None)} without a match,"
            " so it isn't clear what was meant to be counted."
        )
    ]


def _rows_of_nested_query(
    database: Database, block: Block, source: Source, owners: list[_Owner]
) -> list[Observation]:
    inner = source.inner
    if inner is None or not inner.joins:
        return [fine("One table, no joins. Nothing can repeat.")]
    aliases = {a for p in inner.select.expressions for a in inner.aliases_in(p)}
    has_aggregate = any(is_aggregate(n) for p in inner.select.expressions for n in p.walk())
    if has_aggregate and inner.groups:
        # The joined rows behind each group are looked at where they are added up.
        return [fine("Each group is counted once.")]
    if inner.merges_rows and len(aliases) == 1:
        owners.append(_Owner(inner, aliases.pop(), ()))
        return [fine("Repeated rows are merged before they're counted.")]
    raise NotUnderstood("This query counts the rows of a nested query that joins tables")


def _repeated_inside(
    database: Database,
    aggregate: Aggregate,
    source: Source,
    value: exp.Expr,
    owners: list[_Owner],
) -> list[Observation]:
    """The value comes out of a nested query that has its own join. Did that join repeat it?"""
    inner = source.inner
    if inner is None:
        return []
    values = [
        projection_of(source, column.name)
        for column in value.find_all(exp.Column)
        if column.table == source.alias
    ]
    if any(v is None for v in values):
        raise NotUnderstood("This query adds up a nested query that couldn't be followed")
    plain = [v for v in values if v is not None and not any(is_aggregate(n) for n in v.walk())]
    if not plain:
        return []  # The nested query's own aggregate is looked at separately.
    reason = why_not_understood(inner)
    if reason:
        raise NotUnderstood(reason)
    aliases = {alias for v in plain for alias in value_aliases(inner, v)}
    if len(aliases) != 1:
        raise NotUnderstood("This query adds up a nested query that mixes several tables")
    alias = aliases.pop()
    owners.append(_Owner(inner, alias, ()))
    inner_source = inner.sources[alias]
    deeper = []
    for v in plain:
        deeper += _repeated_inside(database, aggregate, inner_source, v, owners)
    if not inner.joins and not inner.merges_rows:
        return deeper
    if aggregate.kind in ("different", "one_value"):
        return deeper  # Repeats don't matter, and neither does merging them.

    distinct = inner.select.args.get("distinct")
    if any(inner.select.args.get(p) for p in ("limit", "offset", "having")) or (
        distinct and distinct.args.get("on")
    ):
        raise NotUnderstood("A nested query cuts its rows before they are added up")
    counts = count_rows(database, inner)
    different, rows = counts.different[alias], counts.present[alias]
    if inner.merges_rows:
        keys = inner.groups or [projection.unalias() for projection in inner.select.expressions]
        key = ", ".join(text(key) for key in keys)
        # `pairs` guards against two mistakes that cancel out: one order split, two merged.
        rows, pairs = database.numbers(
            f"SELECT COUNT(DISTINCT ({key}, 1)), COUNT(DISTINCT ({key}, {row_of(alias)}))"
            f" {joined(inner, [not_blank_row(alias)])}"
        )
        if pairs > rows:
            raise NotUnderstood("A nested query merges rows that have the same values")
    if rows == different:
        return [*deeper, _each_once(inner_source, different, rows)]
    outer_can_undo = bool(aggregate.block.where or aggregate.block.joins or aggregate.conditions)
    if rows > different and not outer_can_undo:
        found = _repeated(
            database, Aggregate(inner, aggregate.node, aggregate.kind, None), alias, counts
        )
        found.counts = {"rows": rows, "different": different}
        return [*deeper, found]
    raise NotUnderstood("A nested query merges its rows before they are added up")


# Left out


def rows_used(database: Database, reading: Reading) -> dict[str, int]:
    """For each table whose values are added up, how many of its rows the query uses."""
    places: dict[tuple[int, str], _Owner] = {}
    for block in reading.blocks:
        for aggregate in aggregates_in(block):
            owners: list[_Owner] = []
            _counted_twice(database, aggregate, owners)
            places.update({(id(owner.block), owner.alias): owner for owner in owners})
    used: dict[str, int] = {}
    for owner in places.values():
        if owner.table:
            different = count_rows(database, owner.block).different[owner.alias]
            used[owner.table] = used.get(owner.table, 0) + different
    return used


def _left_out(database: Database, owner: _Owner) -> list[Observation]:
    block = owner.block
    if not block.joins:
        return []
    lost = left_out_rows(database, block, owner.alias, owner.conditions)
    several = names_for(owner.table)[1]
    if lost.count == 0:
        return [fine(f"No {several} were dropped by the join.", {"left_out": 0})]
    if not lost.certain:
        raise NotUnderstood("A filter compares columns from two tables")
    where = "the joined table" if len(block.joins) == 1 else "a joined table"
    return [
        problem(
            f"{things(lost.count, owner.table)} {has(lost.count)} no match in {where},"
            f" so {it(lost.count)} {was(lost.count)} silently dropped.",
            {"left_out": lost.count},
            lost.evidence_sql,
        )
    ]
