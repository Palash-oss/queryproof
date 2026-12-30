"""Check: No blank values.

SUM, AVG and COUNT(column) silently skip a blank. Over the same joined and filtered rows that
the query uses, count the rows whose value is blank.
"""

from sqlglot import exp

from queryproof.checker.aggregates import Aggregate, aggregates_in
from queryproof.checker.database import Database
from queryproof.checker.observation import Observation, combine, fine, observe, problem
from queryproof.checker.reading import Block, NotUnderstood, Reading, why_not_understood
from queryproof.checker.rows import count_rows, joined, not_blank_row, row_of, rows_of_table_sql
from queryproof.checker.wording import has, things, was
from queryproof.models import Check

NAME = "No blank values"


def check_blanks(database: Database, reading: Reading) -> Check | None:
    seen: list[Observation] = []
    for block in reading.blocks:
        for aggregate in aggregates_in(block):
            if aggregate.kind in ("sum", "average", "count", "sum_different"):

                def look(aggregate: Aggregate = aggregate) -> list[Observation]:
                    return _blank_values(database, aggregate)

                seen += observe(look, "blanks weren't checked")
    return combine("blanks", NAME, seen)


def _blank_values(database: Database, aggregate: Aggregate) -> list[Observation]:
    block, value = aggregate.block, aggregate.value
    reason = why_not_understood(block)
    if reason:
        raise NotUnderstood(reason)
    aliases = aggregate.value_aliases()
    if value is None or not aliases:
        return []
    owner = _most_detailed(database, block, aliases, aggregate.conditions)

    # An empty match from a LEFT JOIN isn't a blank in the data, so only real rows count.
    conditions = [*aggregate.conditions, not_blank_row(owner), _is_blank(aggregate, value)]
    source = block.sources[owner]
    rows = f"SELECT COUNT(DISTINCT {row_of(owner)}) {joined(block, conditions, ignore_outer=True)}"
    count = database.number(rows)
    name = value.name if isinstance(value, exp.Column) else None
    if count == 0:
        return [fine(f"No blanks in {name}." if name else "No blank values.", {"blank": 0})]
    if any(block.uses_outer_query(condition) for condition in block.where):
        raise NotUnderstood("This part runs once for each row of the query around it")

    table = source.table
    if name:
        finding = f"{things(count, table)} {has(count)} no {name} and {was(count)} skipped"
    else:
        finding = f"{things(count, table)} {has(count)} a blank in the sum and {was(count)} skipped"
    if aggregate.kind == "average":
        finding += ", which changes the average"
    evidence = rows_of_table_sql(source, joined(block, conditions))
    return [problem(f"{finding}.", {"blank": count}, evidence)]


def _most_detailed(
    database: Database, block: Block, aliases: set[str], conditions: list[exp.Expr]
) -> str:
    """For `i.qty * p.price` a blank belongs to the item, even when no product matched it."""
    if len(aliases) == 1:
        return next(iter(aliases))
    counts = count_rows(database, block, conditions)
    return min(sorted(aliases), key=lambda alias: (counts.repeats(alias), -counts.different[alias]))


def _is_blank(aggregate: Aggregate, value: exp.Expr) -> exp.Expr:
    blank: exp.Expr = exp.Is(this=exp.paren(value.copy()), expression=exp.null())
    if value.find(exp.Case, exp.If, exp.Nullif):
        # The query may leave a value out on purpose. It's only a blank if the data was blank.
        columns = [
            exp.Is(this=column.copy(), expression=exp.null())
            for column in aggregate.value_columns()
        ]
        blank = exp.and_(blank, exp.or_(*columns))
    return blank
