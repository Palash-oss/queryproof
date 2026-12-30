"""Check: Follows your definition.

A definition says, for example, that "sales" is orders.total only where status isn't cancelled.
Whenever a query adds up or averages that column, look at the rows that reach the sum and count
those that break the rule. Looking at rows, not at how the filter is written, means that
`status <> 'cancelled'`, `status = 'delivered'` and `status IN (...)` are all understood.
"""

from dataclasses import dataclass

from sqlglot import exp

from queryproof import naming
from queryproof.checker.aggregates import Aggregate, aggregates_in
from queryproof.checker.database import Database
from queryproof.checker.observation import Observation, combine, fine, not_checked, observe, problem
from queryproof.checker.reading import (
    Block,
    NotUnderstood,
    Reading,
    is_aggregate,
    nested_in_set_operation,
    origin_of,
    projection_of,
    why_not_understood,
)
from queryproof.checker.rows import joined, not_blank_row, quoted, row_of, rows_of_table_sql
from queryproof.checker.wording import has, in_quotes, names_for, things
from queryproof.models import Check, Definition, Rule

IN_WORDS = {
    "=": "is",
    "<>": "isn't",
    "<": "is less than",
    "<=": "is at most",
    ">": "is more than",
    ">=": "is at least",
}


@dataclass(frozen=True)
class MissingRule:
    """Where a correction could add a definition's rule."""

    definition: Definition
    # The column being added up, as it stands in the person's own query.
    column: exp.Column


def check_definitions(
    database: Database, reading: Reading, definitions: list[Definition]
) -> tuple[list[Check], list[MissingRule]]:
    """One check for each definition the query uses, and the places where a rule is missing."""
    checks, missing = [], []
    for definition in definitions:
        if not applies_to(database, definition):
            continue
        seen: list[Observation] = []
        for block in reading.blocks:
            for aggregate in aggregates_in(block):
                if aggregate.kind not in ("sum", "average", "sum_different"):
                    continue
                for origin, column in _uses(aggregate, definition):

                    def look(
                        aggregate: Aggregate = aggregate,
                        origin: Block = origin,
                        column: exp.Column = column,
                        definition: Definition = definition,
                    ) -> list[Observation]:
                        return _follows(database, aggregate, origin, column, definition)

                    found = observe(look, "the definition wasn't checked")
                    if any(o.state == "problem" for o in found):
                        missing.append(MissingRule(definition, column))
                    seen += found
        check = combine("definition", check_name(definition), seen)
        if check:
            checks.append(check)
    return checks, missing


def check_name(definition: Definition) -> str:
    return f"Follows {in_quotes(definition.word)}"


def applies_to(database: Database, definition: Definition) -> bool:
    """False when it's switched off, or its table or columns aren't in this dataset."""
    columns = database.columns.get(definition.table.lower(), {})
    names = {definition.column.lower(), definition.rule.column.lower()}
    return definition.on and names <= set(columns)


def rule_sql(rule: Rule, alias: str | None) -> str:
    """The rule as a condition. Names are quoted only when they have to be."""
    value = naming.quote_text(rule.value) if isinstance(rule.value, str) else str(rule.value)
    column = naming.quote_name(rule.column)
    return f"{alias}.{column} {rule.op} {value}" if alias else f"{column} {rule.op} {value}"


def rule_in_words(rule: Rule) -> str:
    value = in_quotes(rule.value) if isinstance(rule.value, str) else str(rule.value)
    return f"{rule.column} {IN_WORDS[rule.op]} {value}"


def _uses(aggregate: Aggregate, definition: Definition) -> list[tuple[Block, exp.Column]]:
    """Where the defined column enters this aggregate, looking down into nested queries."""
    found = []
    for column in aggregate.value_columns():
        origin = origin_of(aggregate.block, column)
        if origin is None:
            continue
        block, base = origin
        table = block.sources[base.table].table or ""
        if (table.lower(), base.name.lower()) == (
            definition.table.lower(),
            definition.column.lower(),
        ):
            found.append((block, base))
    return found


def _follows(
    database: Database,
    aggregate: Aggregate,
    origin: Block,
    column: exp.Column,
    definition: Definition,
) -> list[Observation]:
    for block in {id(b): b for b in (aggregate.block, origin)}.values():
        reason = why_not_understood(block)
        if reason:
            raise NotUnderstood(reason)
    alias = column.table
    rule = definition.rule
    test = f"({rule_sql(rule, quoted(alias))})"
    conditions = aggregate.conditions if origin is aggregate.block else []
    rows = joined(origin, [*conditions, not_blank_row(alias)], ignore_outer=True)
    outside, unclear = database.numbers(
        f"SELECT COUNT(DISTINCT {row_of(alias)}) FILTER (WHERE {test} IS FALSE),"
        f" COUNT(DISTINCT {row_of(alias)}) FILTER (WHERE {test} IS NULL) {rows}"
    )
    table = definition.table
    if outside == 0 and unclear == 0:
        return [fine(f"Only {names_for(table)[1]} where {rule_in_words(rule)}.", {"outside": 0})]
    if outside == 0:
        return [
            not_checked(
                f"{things(unclear, table)} {has(unclear)} no {rule.column}, so it isn't clear"
                f" whether they count as {in_quotes(definition.word)}."
            )
        ]
    if _may_be_filtered_later(aggregate, origin, rule):
        raise NotUnderstood(f"The {rule.column} is handled in another part of the query")
    dont = "doesn't" if outside == 1 else "don't"
    evidence = rows_of_table_sql(origin.sources[alias], f"{rows} AND {test} IS FALSE")
    return [
        problem(
            f"Your definition keeps only {names_for(table)[1]} where {rule_in_words(rule)}."
            f" This query includes {things(outside, table)} that {dont} fit.",
            {"outside": outside},
            evidence,
        )
    ]


def _may_be_filtered_later(aggregate: Aggregate, origin: Block, rule: Rule) -> bool:
    """True when rows that break the rule reach this sum, but may not reach the final answer."""
    if nested_in_set_operation(aggregate.block):
        return True
    if aggregate.value is not None and aggregate.value.find(exp.Case):
        return True
    if any(origin.uses_outer_query(condition) for condition in origin.where):
        return True
    # Grouped by the rule's own column, each kind of row has its own line in the result.
    if any(
        isinstance(group, exp.Column) and group.name.lower() == rule.column.lower()
        for group in aggregate.block.groups
    ):
        return True
    inner, block = origin, origin.outer
    while block is not None:
        if _may_remove_rows(block, inner, origin):
            return True
        inner, block = block, block.outer
    return False


def _may_remove_rows(block: Block, inner: Block, origin: Block) -> bool:
    """True when a block's joins or filters could drop rows of the nested query by the rule.

    A filter on a finished total can't, because by then the rows are already added together.
    """
    defined_tables = {source.table for source in origin.sources.values()}
    for source in block.sources.values():
        if source.inner is inner:
            nested = source
        elif any(table.name in defined_tables for table in source.node.find_all(exp.Table)):
            return True
    having = block.select.args.get("having")
    for condition in [*block.where, *([having.this] if having else [])]:
        if condition.find(exp.Query):
            return True
        for column in condition.find_all(exp.Column):
            value = projection_of(nested, column.name) if column.table == nested.alias else None
            if value is not None and not any(is_aggregate(node) for node in value.walk()):
                return True
    return False
