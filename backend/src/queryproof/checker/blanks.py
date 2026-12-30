"""Check: No blank values.

SUM, AVG and COUNT(column) silently skip a blank. Over the same joined and filtered rows that
the query uses, count the rows whose value is blank.

A query can also hide its blanks: `AVG(COALESCE(total, 0))` counts each one as 0, which lowers
the average. Then the total is worked out with and without those rows, to see what they did.
"""

from sqlglot import exp

from queryproof.checker.aggregates import Aggregate, aggregates_in
from queryproof.checker.database import Database
from queryproof.checker.observation import Observation, combine, fine, observe, problem
from queryproof.checker.reading import Block, NotUnderstood, Reading, why_not_understood
from queryproof.checker.rows import (
    count_rows,
    joined,
    not_blank_row,
    row_of,
    rows_of_table_sql,
    text,
)
from queryproof.checker.wording import has, things, was
from queryproof.models import Check

NAME = "No blank values"

# How to say what an aggregate works out.
TOTALS: dict[type[exp.Expr], tuple[str, str]] = {
    exp.Sum: ("SUM", "the total"),
    exp.Avg: ("AVG", "the average"),
    exp.Min: ("MIN", "the lowest value"),
    exp.Max: ("MAX", "the highest value"),
    exp.Median: ("MEDIAN", "the middle value"),
}


def check_blanks(database: Database, reading: Reading) -> Check | None:
    seen: list[Observation] = []
    for block in reading.blocks:
        for aggregate in aggregates_in(block):
            if aggregate.kind in ("sum", "average", "count", "sum_different"):

                def look(aggregate: Aggregate = aggregate) -> list[Observation]:
                    return _blank_values(database, aggregate)

                seen += observe(look, "blanks weren't checked")
            if isinstance(aggregate.node, tuple(TOTALS)):

                def look_at_filled(aggregate: Aggregate = aggregate) -> list[Observation]:
                    return _filled_values(database, aggregate)

                # First, so that "counted as 0" is said instead of "no blank values".
                seen = observe(look_at_filled, "blanks weren't checked") + seen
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


# Blanks that the query counts as a fixed value


def _filled_values(database: Database, aggregate: Aggregate) -> list[Observation]:
    block, value = aggregate.block, aggregate.value
    if value is None or isinstance(value, exp.Distinct) or value.find(exp.Query):
        return []
    unfilled, fixed_values = _without_fixed_values(value)
    aliases = aggregate.value_aliases()
    if not fixed_values or not aliases:
        return []
    reason = why_not_understood(block)
    if reason:
        raise NotUnderstood(reason)

    owner = _most_detailed(database, block, aliases, aggregate.conditions)
    was_filled = exp.and_(
        exp.Is(this=exp.paren(unfilled), expression=exp.null()),
        exp.Not(this=exp.Is(this=exp.paren(value.copy()), expression=exp.null())),
        not_blank_row(owner),
    )
    conditions = [*aggregate.conditions, was_filled]
    count = database.number(
        f"SELECT COUNT(DISTINCT {row_of(owner)}) {joined(block, conditions, ignore_outer=True)}"
    )
    if count == 0:
        return []
    if any(block.uses_outer_query(condition) for condition in block.where):
        raise NotUnderstood("This part runs once for each row of the query around it")

    function, words = next(
        names for kind, names in TOTALS.items() if isinstance(aggregate.node, kind)
    )
    effect = _effect(database, aggregate, function, was_filled)
    table = block.sources[owner].table
    columns = {column.name for column in aggregate.value_columns()}
    missing = f"no {columns.pop()}" if len(columns) == 1 else "a blank value"
    counted_as = fixed_values.pop() if len(fixed_values) == 1 else "a fixed value"
    finding = (
        f"{things(count, table)} {has(count)} {missing} and {was(count)} counted as {counted_as},"
        f" which {effect or "doesn't change"} {words}."
    )
    if effect is None:
        return [fine(finding, {"blank": count})]
    evidence = rows_of_table_sql(block.sources[owner], joined(block, conditions))
    return [problem(finding, {"blank": count}, evidence)]


def _effect(
    database: Database, aggregate: Aggregate, function: str, was_filled: exp.Expr
) -> str | None:
    """What the filled rows do to the answer: lowers, raises or changes it. None for nothing."""
    block = aggregate.block
    assert aggregate.value is not None
    value = text(aggregate.value)
    with_them = f"{function}({value})"
    without = f"{function}({value}) FILTER (WHERE ({text(was_filled)}) IS NOT TRUE)"
    if function == "SUM":
        without = f"COALESCE({without}, 0)"
    # Adding up in another order can change the last digits, so tiny differences don't count.
    differs = "a <> b"
    if function in ("SUM", "AVG"):
        differs = "abs(a - b) > 1e-9 * greatest(1, abs(b))"
    groups = f" GROUP BY {', '.join(text(group) for group in block.groups)}" if block.groups else ""
    lower, higher, only_blanks = database.numbers(
        f"SELECT COUNT(*) FILTER (WHERE a < b AND {differs}),"
        f" COUNT(*) FILTER (WHERE a > b AND {differs}),"
        " COUNT(*) FILTER (WHERE a IS NOT NULL AND b IS NULL)"
        f" FROM (SELECT {with_them} AS a, {without} AS b"
        f" {joined(block, aggregate.conditions)}{groups})"
    )
    if not (lower or higher or only_blanks):
        return None
    if lower and not (higher or only_blanks):
        return "lowers"
    if higher and not (lower or only_blanks):
        return "raises"
    return "changes"


def _without_fixed_values(value: exp.Expr) -> tuple[exp.Expr, set[str]]:
    """The value as it would be if blanks stayed blank, and the fixed values used for them.

    `COALESCE(x, 0)` and `CASE WHEN x IS NULL THEN 0 ELSE x END` both become plain `x`.
    """
    fixed: set[str] = set()

    def leave_blank(node: exp.Expr) -> exp.Expr:
        if isinstance(node, exp.Coalesce):
            others = [part for part in node.expressions if not _is_fixed(part)]
            fixed.update(text(part) for part in node.expressions if _is_fixed(part))
            if not others:
                return exp.paren(node.this)
            node.set("expressions", others)
        elif isinstance(node, exp.Case) and node.this is None:
            branches = []
            for branch in node.args["ifs"]:
                if _tests_blank(branch.this) and _is_fixed(branch.args["true"]):
                    fixed.add(text(branch.args["true"]))
                else:
                    branches.append(branch)
            otherwise = node.args.get("default")
            only_not_blank = len(branches) == 1 and _tests_not_blank(branches[0].this)
            if only_not_blank and otherwise is not None and _is_fixed(otherwise):
                fixed.add(text(otherwise))
                node.set("default", None)
            if not branches:
                return exp.paren(otherwise) if otherwise is not None else exp.null()
            node.set("ifs", branches)
        return node

    return value.copy().transform(leave_blank), fixed


def _is_fixed(value: exp.Expr) -> bool:
    return not isinstance(value, exp.Null) and value.find(exp.Column, exp.Query) is None


def _tests_blank(test: exp.Expr) -> bool:
    test = test.unnest()
    return isinstance(test, exp.Is) and isinstance(test.expression, exp.Null)


def _tests_not_blank(test: exp.Expr) -> bool:
    test = test.unnest()
    return isinstance(test, exp.Not) and _tests_blank(test.this)
