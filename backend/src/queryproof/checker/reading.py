"""Works out what a query is made of, so the checks can reason about it.

The parsed query is rewritten into an equal but simpler one: every column says which table it
comes from, WITH parts are put where they're used, and nested queries that only pick columns
are merged into the query around them. `Reading.agrees_with` then runs the rewritten query, so
a mistake in our reading shows up as a different result instead of a wrong claim.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field

from sqlglot import exp
from sqlglot.optimizer.merge_subqueries import merge_subqueries
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import Scope, traverse_scope
from sqlglot.schema import MappingSchema

from queryproof.checker.database import Database

DIALECT = "duckdb"
MOST_PARTS = 5_000

# Aggregates that sqlglot has no class for. Without this list they would look like plain functions.
OTHER_AGGREGATES = {
    *("arbitrary", "bitstring_agg", "entropy", "favg", "fsum", "geomean", "geometric_mean"),
    *("histogram", "kahan_sum", "kurtosis", "kurtosis_pop", "listagg", "mad", "mean", "mode"),
    *("product", "quantile", "quantile_cont", "quantile_disc", "reservoir_quantile", "sem"),
    *("skewness", "sum_no_overflow", "sumkahan", "wavg", "weighted_avg", "approx_top_k"),
    *("list", "array_agg", "max_by", "min_by", "arg_max_null", "arg_min_null"),
}


class NotUnderstood(Exception):
    """This part of the query can't be checked. The message says why, in plain words."""


@dataclass
class Source:
    """One table, or one nested query, that a block reads from."""

    alias: str
    node: exp.Expr
    # The dataset's table, or None for a nested query.
    table: str | None
    # The nested query's own block, when it is a plain SELECT.
    inner: "Block | None" = None


@dataclass
class Block:
    """One SELECT with its tables, joins and filters."""

    select: exp.Select
    sources: dict[str, Source] = field(default_factory=dict)
    # The block that reads from this one, when this is a nested query in FROM or JOIN.
    outer: "Block | None" = None

    @property
    def joins(self) -> list[exp.Join]:
        return self.select.args.get("joins") or []

    @property
    def where(self) -> list[exp.Expr]:
        """The conditions in WHERE. All of them must hold."""
        where = self.select.args.get("where")
        return split_and(where.this) if where else []

    @property
    def groups(self) -> list[exp.Expr]:
        group = self.select.args.get("group")
        return list(group.expressions) if group else []

    @property
    def merges_rows(self) -> bool:
        """True when one row of the result can stand for several rows."""
        return bool(
            self.select.args.get("group")
            or self.select.args.get("distinct")
            or any(is_aggregate(node) for node in own_nodes(self.select))
        )

    def aliases_in(self, node: exp.Expr) -> set[str]:
        """Which of this block's sources an expression uses, even from a nested query."""
        return {
            column.table
            for column in node.find_all(exp.Column)
            if column.table in self.sources and _select_that_owns(column) is self.select
        }

    def uses_outer_query(self, node: exp.Expr) -> bool:
        """True when an expression needs a value from a query around this one."""
        for column in node.find_all(exp.Column):
            owner = _select_that_owns(column)
            # No owner means a condition that a check made up itself, for this block.
            if owner is not None and owner is not self.select and _is_inside(self.select, owner):
                return True
        return False


@dataclass
class Reading:
    tree: exp.Expr
    # The person's own query with every column's table filled in. Corrections start from this.
    qualified: exp.Expr
    blocks: list[Block]

    @property
    def main(self) -> Block | None:
        return next((block for block in self.blocks if block.select is self.tree), None)


def read(database: Database, tree: exp.Expr) -> Reading:
    """Understand a query, or raise `NotUnderstood`."""
    if tree.find(exp.With) and any(w.args.get("recursive") for w in tree.find_all(exp.With)):
        raise NotUnderstood("This query repeats itself with WITH RECURSIVE")
    if tree.find(exp.Columns):
        raise NotUnderstood("This query picks its columns with COLUMNS")
    if any("rowid" in database.columns.get(t.name.lower(), {}) for t in tree.find_all(exp.Table)):
        # The checks tell rows apart by the database's own hidden rowid.
        raise NotUnderstood("A table has its own column called rowid")
    qualified = qualified_copy(database, tree)
    simple = qualified.copy()
    _put_with_parts_in_place(simple)
    _write_if_as_case(simple)
    simple = merge_subqueries(simple)
    _spell_out_group_by_all(simple)
    if sum(1 for _ in simple.walk()) > MOST_PARTS:
        raise NotUnderstood("This query is too long")
    # Building again sets every parent link afresh.
    simple = simple.copy()
    return Reading(tree=simple, qualified=qualified, blocks=_blocks_of(simple))


def qualified_copy(database: Database, tree: exp.Expr) -> exp.Expr:
    copy = tree.copy()
    for table in copy.find_all(exp.Table):
        table.set("db", None)  # Only main is allowed, and the schema below doesn't name it.
    schema = MappingSchema(
        {table: dict(columns) for table, columns in database.columns.items()}, dialect=DIALECT
    )
    try:
        return qualify(copy, schema=schema, dialect=DIALECT, validate_qualify_columns=True)
    except Exception as error:
        raise NotUnderstood("This query is written in a way the checks can't follow") from error


def split_and(condition: exp.Expr) -> list[exp.Expr]:
    condition = condition.unnest()
    if isinstance(condition, exp.And):
        return split_and(condition.left) + split_and(condition.right)
    return [condition]


def own_nodes(node: exp.Expr) -> Iterator[exp.Expr]:
    """Every part of a query, without going into the queries nested inside it."""
    for part in node.walk(prune=lambda n: n is not node and isinstance(n, exp.Query)):
        if part is node or not isinstance(part, exp.Query):
            yield part


def own_columns(node: exp.Expr) -> list[exp.Column]:
    """The columns of an expression, leaving out those inside a nested query."""
    return [part for part in own_nodes(node) if isinstance(part, exp.Column)]


def is_aggregate(node: exp.Expr) -> bool:
    if isinstance(node, exp.Anonymous):
        return node.name.lower() in OTHER_AGGREGATES
    return isinstance(node, exp.AggFunc)


def why_not_understood(block: Block) -> str | None:
    """The first thing in a block that would make counting its rows a guess, if any."""
    select = block.select
    if any(isinstance(node, exp.Window) for node in own_nodes(select)):
        return "This query uses a window function (OVER)"
    if select.args.get("qualify"):
        return "This query uses QUALIFY"
    if select.args.get("sample") or select.args.get("laterals") or select.args.get("pivots"):
        return "This query changes its tables with SAMPLE, LATERAL or PIVOT"
    for source in block.sources.values():
        if source.node.find(exp.Pivot, exp.TableSample):
            return "This query changes its tables with SAMPLE or PIVOT"
    for join in block.joins:
        if join.args.get("method") or join.kind in ("SEMI", "ANTI") or join.args.get("using"):
            return "This query uses a kind of join that the checks can't follow"
    return None


def nested_in_set_operation(block: Block) -> bool:
    """True when a block's rows are combined with others by UNION, EXCEPT or INTERSECT."""
    node: exp.Expr | None = block.select
    while node is not None:
        if isinstance(node, exp.SetOperation):
            return True
        node = node.parent
    return False


def base_expression(block: Block, expression: exp.Expr) -> exp.Expr | None:
    """Rewrite an expression so each column names the dataset table it was read from.

    Follows columns down through nested queries. Returns None when a column is worked out in
    a way that hides where it came from, such as an aggregate.
    """
    if any(column.table not in block.sources for column in own_columns(expression)):
        return None
    nested_queries = [node for node in expression.walk() if isinstance(node, exp.Query)]
    if any(block.aliases_in(q) or block.uses_outer_query(q) for q in nested_queries):
        return None
    result = expression.copy()
    for column in own_columns(result):
        source = block.sources[column.table]
        if source.table:
            column.set("table", exp.to_identifier(source.table, quoted=True))
            continue
        inner_value = projection_of(source, column.name)
        if inner_value is None or source.inner is None:
            return None
        if any(is_aggregate(n) or isinstance(n, exp.Window) for n in inner_value.walk()):
            return None
        deeper = base_expression(source.inner, inner_value)
        if deeper is None:
            return None
        if column is result:
            return deeper
        column.replace(exp.paren(deeper) if isinstance(deeper, exp.Binary) else deeper)
    return result


def origin_of(block: Block, column: exp.Column) -> tuple[Block, exp.Column] | None:
    """Follow a plain column down to the block that reads it from a dataset table."""
    source = block.sources.get(column.table)
    if source is None:
        return None
    if source.table:
        return block, column
    value = projection_of(source, column.name)
    if isinstance(value, exp.Column) and source.inner is not None:
        return origin_of(source.inner, value)
    return None


def projection_of(source: Source, name: str) -> exp.Expr | None:
    """What a nested query calculates for one of its output columns."""
    if source.inner is None:
        return None
    for projection in source.inner.select.expressions:
        if projection.alias_or_name.lower() == name.lower():
            value: exp.Expr = projection.unalias()
            return value
    return None


def _put_with_parts_in_place(tree: exp.Expr) -> None:
    """Replace each use of a WITH name by the query it stands for, then drop the WITH."""
    parts = 0
    # Inner scopes come first, so a part that uses another part is already complete.
    for scope in traverse_scope(tree):
        for name, (node, source) in list(scope.selected_sources.items()):
            if not isinstance(source, Scope) or not isinstance(node, exp.Table):
                continue
            nested = exp.Subquery(
                this=source.expression.copy(),
                alias=exp.TableAlias(this=exp.to_identifier(name, quoted=True)),
            )
            parts += sum(1 for _ in nested.walk())
            if parts > MOST_PARTS:
                raise NotUnderstood("This query is too long")
            node.replace(nested)
    for with_clause in list(tree.find_all(exp.With)):
        with_clause.pop()


def _write_if_as_case(tree: exp.Expr) -> None:
    """Turn `IF(x, a, b)` into `CASE WHEN x THEN a ELSE b END`, so checks meet one form only."""
    for test in list(tree.find_all(exp.If)):
        if not isinstance(test.parent, exp.Case):
            otherwise = test.args.get("false")
            branch = exp.If(this=test.this, true=test.args["true"])
            test.replace(exp.Case(ifs=[branch], default=otherwise))


def _spell_out_group_by_all(tree: exp.Expr) -> None:
    for select in tree.find_all(exp.Select):
        group = select.args.get("group")
        if group and group.args.get("all"):
            keys = [
                projection.unalias().copy()
                for projection in select.expressions
                if not any(is_aggregate(node) for node in projection.walk())
            ]
            select.set("group", exp.Group(expressions=keys) if keys else None)


def _blocks_of(tree: exp.Expr) -> list[Block]:
    blocks = {id(select): Block(select=select) for select in tree.find_all(exp.Select)}
    for block in blocks.values():
        from_clause = block.select.args.get("from_")
        nodes = [from_clause.this] if from_clause else []
        nodes += [join.this for join in block.joins]
        for node in nodes:
            alias = node.alias_or_name
            source = Source(alias=alias, node=node, table=None)
            if isinstance(node, exp.Table) and isinstance(node.this, exp.Identifier):
                source.table = node.name
            elif isinstance(node, exp.Subquery):
                source.inner = blocks.get(id(node.this))
                if source.inner:
                    source.inner.outer = block
            block.sources[alias] = source
    return list(blocks.values())


def _select_that_owns(column: exp.Column) -> exp.Select | None:
    """The nearest SELECT around a column that reads from the table the column names."""
    node = column.parent
    came_from: exp.Expr = column
    while node is not None:
        if isinstance(node, exp.Select) and not isinstance(came_from, exp.From):
            from_clause = node.args.get("from_")
            nodes = [from_clause.this] if from_clause else []
            nodes += [join.this for join in node.args.get("joins") or []]
            if column.table in {n.alias_or_name for n in nodes}:
                return node
        came_from = node
        node = node.parent
    return None


def _is_inside(inner: exp.Expr, outer: exp.Expr) -> bool:
    node = inner.parent
    while node is not None:
        if node is outer:
            return True
        node = node.parent
    return False
