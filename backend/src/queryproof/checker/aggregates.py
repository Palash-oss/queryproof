"""Finds what a query adds up, averages or counts, and which table's rows those values belong to."""

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Literal

from sqlglot import exp

from queryproof.checker.reading import Block, NotUnderstood, is_aggregate, own_nodes

type Kind = Literal[
    "sum",
    "average",
    "count",  # COUNT(column)
    "count_rows",  # COUNT(*), or adding up a fixed number such as SUM(1)
    "different",  # COUNT(DISTINCT column): repeats don't change it
    "sum_different",  # SUM(DISTINCT column)
    "one_value",  # MIN, MAX and similar: repeats don't change it
    "other",
]

# These give the same answer however often a row is repeated.
UNCHANGED_BY_REPEATS = (
    exp.Max,
    exp.Min,
    exp.AnyValue,
    exp.First,
    exp.Last,
    exp.ArgMax,
    exp.ArgMin,
    exp.LogicalAnd,
    exp.LogicalOr,
    exp.ApproxDistinct,
)


@dataclass
class Aggregate:
    """One SUM, AVG, COUNT and so on, taken apart."""

    block: Block
    node: exp.Expr
    kind: Kind
    # The value for each row. None when only rows are counted.
    value: exp.Expr | None
    # Extra conditions a row must meet to be included, from FILTER or from CASE WHEN.
    conditions: list[exp.Expr] = field(default_factory=list)

    def value_aliases(self) -> set[str]:
        """The tables whose values are used. A table that only appears in a CASE test isn't."""
        return value_aliases(self.block, self.value) if self.value else set()

    def value_columns(self) -> list[exp.Column]:
        return [] if self.value is None else list(_value_columns(self.value))


def aggregates_in(block: Block) -> list[Aggregate]:
    found = []
    for node in own_nodes(block.select):
        if is_aggregate(node) and not _is_inside_window(node):
            found.append(_take_apart(block, node))
    return found


def value_aliases(block: Block, value: exp.Expr) -> set[str]:
    if value.find(exp.Query):
        raise NotUnderstood("This query adds up the result of another query")
    return {column.table for column in _value_columns(value) if column.table in block.sources}


def terms_of(value: exp.Expr) -> list[exp.Expr]:
    """Split `a + b - c` into its terms, because each can belong to a different table."""
    value = value.unnest()
    if isinstance(value, exp.Add | exp.Sub):
        return terms_of(value.left) + terms_of(value.right)
    if isinstance(value, exp.Neg):
        return terms_of(value.this)
    return [value]


def _is_inside_window(node: exp.Expr) -> bool:
    parent = node.parent
    if isinstance(parent, exp.Filter):
        parent = parent.parent
    return isinstance(parent, exp.Window) and parent.this is not None


def _take_apart(block: Block, node: exp.Expr) -> Aggregate:
    conditions: list[exp.Expr] = []
    if isinstance(node.parent, exp.Filter):
        conditions.append(node.parent.expression.this)

    value = node.this if isinstance(node.this, exp.Expr) else None
    if isinstance(node, exp.Anonymous):
        value = node.expressions[0] if node.expressions else None
    # COUNT(x ORDER BY y) keeps its value one level down.
    if isinstance(value, exp.Order):
        value = value.this

    kind: Kind = "other"
    if isinstance(node, exp.CountIf):
        return Aggregate(block, node, "count_rows", None, [*conditions, value] if value else [])
    if isinstance(node, UNCHANGED_BY_REPEATS):
        kind = "one_value"
    elif isinstance(node, exp.Count):
        kind = "count"
    elif isinstance(node, exp.Sum):
        kind = "sum"
    elif isinstance(node, exp.Avg):
        kind = "average"

    if isinstance(value, exp.Distinct):
        if kind == "count":
            kind = "different"
        elif kind != "one_value":
            kind = "sum_different"
        value = value.expressions[0] if len(value.expressions) == 1 else value
    elif kind in ("sum", "average", "count") and value is not None:
        value, conditions = _case_as_condition(kind, value, conditions)

    if kind == "count" and (value is None or isinstance(value, exp.Star | exp.Literal)):
        return Aggregate(block, node, "count_rows", None, conditions)
    if kind in ("sum", "average") and value is not None and not value.find(exp.Column, exp.Query):
        return Aggregate(block, node, "count_rows", None, conditions)
    return Aggregate(block, node, kind, value, conditions)


def _case_as_condition(
    kind: Kind, value: exp.Expr, conditions: list[exp.Expr]
) -> tuple[exp.Expr, list[exp.Expr]]:
    """Read `SUM(CASE WHEN x THEN y ELSE 0 END)` as adding up y for the rows where x holds."""
    case = value.unnest()
    if not isinstance(case, exp.Case) or case.this is not None or len(case.args["ifs"]) != 1:
        return value, conditions
    test, then = case.args["ifs"][0].this, case.args["ifs"][0].args["true"]
    otherwise = case.args.get("default")
    if _adds_nothing(kind, otherwise):
        return then, [*conditions, test]
    if otherwise is not None and _adds_nothing(kind, then):
        # CASE WHEN x THEN 0 ELSE y END adds y where x doesn't hold. The test stays in its
        # place in the query, so that the checks can still tell whose columns it uses.
        return otherwise, [*conditions, _not_true(test)]
    return value, conditions


def _not_true(test: exp.Expr) -> exp.Expr:
    opposite = exp.Not(this=exp.Is(this=exp.paren(test.copy()), expression=exp.true()))
    opposite.parent = test.parent
    return opposite


def _adds_nothing(kind: Kind, value: exp.Expr | None) -> bool:
    if value is None or isinstance(value, exp.Null):
        return True
    return kind == "sum" and isinstance(value, exp.Literal) and _is_zero(value)


def _is_zero(literal: exp.Literal) -> bool:
    try:
        return float(literal.name) == 0
    except ValueError:
        return False


def _value_columns(value: exp.Expr) -> Iterator[exp.Column]:
    """Columns that give the value, leaving out those that are only tested in a CASE."""
    tested: set[int] = set()
    for case in value.find_all(exp.Case):
        if case.this is not None:
            tested.update(id(column) for column in case.this.find_all(exp.Column))
    for branch in value.find_all(exp.If):
        tested.update(id(column) for column in branch.this.find_all(exp.Column))
    for column in value.find_all(exp.Column):
        if id(column) not in tested:
            yield column


def tested_aliases(block: Block, value: exp.Expr) -> set[str]:
    """Tables that decide, inside a CASE, which value is used."""
    values = {id(column) for column in _value_columns(value)}
    return {
        column.table
        for column in value.find_all(exp.Column)
        if id(column) not in values and column.table in block.sources
    }
