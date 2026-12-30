"""Collects the conditions in a query that compare a dataset column with fixed values.

The dates and spelling checks both start here. A condition is rewritten to name the dataset
table directly, so it can be tried on that table, or on a calendar, by the database itself. That
way `BETWEEN`, `IN`, `year(...)`, `strftime(...)` and the rest need no code of their own.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field

from sqlglot import exp

from queryproof.checker.reading import Block, base_expression, own_columns, own_nodes, split_and

type ColumnName = tuple[str, str]


@dataclass
class ColumnFilter:
    """Every condition on one column that must hold together, such as `d >= x AND d < y`."""

    table: str
    column: str
    conditions: list[exp.Expr] = field(default_factory=list)


@dataclass
class Filters:
    by_column: list[ColumnFilter]
    # From conditions that mix columns, such as `city = 'Pune' OR total > 5`, the parts that are
    # about one column.
    mixed: list[exp.Expr]
    # Conditions on something that couldn't be traced back to a dataset column.
    untraced: list[exp.Expr]


def filters_in(block: Block) -> list[Filters]:
    """WHERE and ON together are one set. Each CASE WHEN and FILTER is a set of its own."""
    shared = [*block.where]
    for join in block.joins:
        if join.args.get("on"):
            shared += split_and(join.args["on"])
    sets = [shared]
    for node in own_nodes(block.select):
        if isinstance(node, exp.Filter):
            sets.append(split_and(node.expression.this))
        elif isinstance(node, exp.Case):
            for branch in node.args["ifs"]:
                test = branch.this
                if node.this is not None:
                    test = exp.EQ(this=node.this.copy(), expression=test.copy())
                sets.append(split_and(test))
    result = [_sort(block, conditions) for conditions in sets]
    having = block.select.args.get("having")
    if having:
        # HAVING is about finished groups, so only conditions on a plain column are sorted.
        result.append(_sort(block, split_and(having.this)))
    return result


def _sort(block: Block, conditions: list[exp.Expr]) -> Filters:
    filters = Filters(by_column=[], mixed=[], untraced=[])
    by_name: dict[ColumnName, ColumnFilter] = {}
    for condition in conditions:
        if not condition.find(exp.Column):
            continue
        based = base_expression(block, condition)
        if based is None:
            if not condition.find(exp.Query) or _has_own_column(block, condition):
                filters.untraced.append(condition)
            continue
        names = columns_of(based)
        if not names:
            continue
        if len(names) > 1 or len(block.aliases_in(condition)) > 1:
            filters.mixed += _parts_on_one_column(block, condition)
            continue
        table, column = next(iter(names))
        if (table, column) not in by_name:
            by_name[table, column] = ColumnFilter(table, column)
            filters.by_column.append(by_name[table, column])
        by_name[table, column].conditions.append(based)
    return filters


def _parts_on_one_column(block: Block, condition: exp.Expr) -> list[exp.Expr]:
    parts = []
    for part in simple_parts(condition):
        based = base_expression(block, part)
        if based is not None and len(columns_of(based)) == 1 and len(block.aliases_in(part)) == 1:
            parts.append(based)
    return parts


def _has_own_column(block: Block, condition: exp.Expr) -> bool:
    """True when a condition with a nested query also compares a column of its own with a value.

    `customer_id IN (SELECT ...)` doesn't. The nested query's own filters are looked at there.
    """
    return any(
        isinstance(node, exp.Predicate) and node.find(exp.Query) is None and node.find(exp.Column)
        for node in own_nodes(condition)
        if isinstance(node, exp.Expression)
    )


def columns_of(condition: exp.Expr) -> set[ColumnName]:
    return {(c.table.lower(), c.name.lower()) for c in own_columns(condition)}


def simple_parts(condition: exp.Expr) -> Iterator[exp.Expr]:
    """The comparisons inside AND, OR and NOT."""
    condition = condition.unnest()
    if isinstance(condition, exp.And | exp.Or):
        yield from simple_parts(condition.left)
        yield from simple_parts(condition.right)
    elif isinstance(condition, exp.Not):
        yield from simple_parts(condition.this)
    else:
        yield condition


def with_value(condition: exp.Expr, value_sql: str) -> exp.Expr:
    """The condition with its column replaced, for example by a day of a calendar."""
    result = condition.copy()
    for column in own_columns(result):
        value: exp.Expr = exp.maybe_parse(value_sql, dialect="duckdb")
        if column is result:
            return value
        column.replace(value)
    return result
