"""Suggests a corrected query, for the only two mistakes that have one certain repair.

1. A joined table that repeats or drops rows, but isn't used for anything: remove the join.
2. A definition's rule that is missing: add it to the filter.

The person sees the change line by line, so their own text is edited in place and keeps its
layout. The edit is also made on the parsed query. If the two don't match, the parsed one is
written out afresh instead, so a clumsy text edit can never change the meaning.
"""

import difflib
from collections.abc import Sequence
from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.tokenizer_core import Token, TokenType

from queryproof import naming
from queryproof.checker.definitions import MissingRule, rule_in_words, rule_sql
from queryproof.checker.reading import DIALECT, own_nodes, split_and
from queryproof.checker.wording import has, in_quotes, it, listed, things
from queryproof.models import DiffLine

PARTS_AFTER_JOINS = {
    TokenType.WHERE,
    TokenType.GROUP_BY,
    TokenType.HAVING,
    TokenType.QUALIFY,
    TokenType.WINDOW,
    TokenType.ORDER_BY,
    TokenType.LIMIT,
    TokenType.OFFSET,
    TokenType.FETCH,
}
ENDS_SELECT = {TokenType.UNION, TokenType.EXCEPT, TokenType.INTERSECT, TokenType.SEMICOLON}
BEFORE_JOIN = {
    TokenType.LEFT,
    TokenType.RIGHT,
    TokenType.FULL,
    TokenType.INNER,
    TokenType.OUTER,
    TokenType.CROSS,
    TokenType.NATURAL,
}


@dataclass(frozen=True)
class Suggestion:
    sql: str
    explanation: str
    # The tables whose joins were removed.
    removed: tuple[str, ...]
    # The same query with those joins still in, to count the rows that removing them brings back.
    with_joins_sql: str


@dataclass(frozen=True)
class _Edit:
    start: int
    end: int
    text: str


@dataclass
class _Draft:
    """One suggestion in the making: the same change to the text and to the parsed query."""

    tree: exp.Expr
    edits: list[_Edit] | None = field(default_factory=list)
    explanations: list[str] = field(default_factory=list)

    def add_edits(self, edits: list[_Edit] | None) -> None:
        self.edits = None if edits is None or self.edits is None else self.edits + edits


def suggest(
    sql: str,
    tree: exp.Expr,
    qualified: exp.Expr,
    *,
    counting_is_wrong: bool,
    may_remove_joins: bool,
    missing_rules: Sequence[MissingRule],
) -> list[Suggestion]:
    """Possible corrections, best first. The caller must run every check on one before using it."""
    joins = _unused_joins(tree, qualified) if counting_is_wrong and may_remove_joins else []
    if counting_is_wrong and not joins:
        return []  # The repeats would stay, so a half-repaired number would still be wrong.
    choices: list[list[_UnusedJoin]] = [[]]
    if joins:
        choices = [[join] for join in joins if join.can_go_alone]
        if len(joins) > 1:
            choices.append(joins)
    suggestions = []
    for chosen in choices:
        draft = _Draft(tree.copy())
        for join in chosen:
            _remove_join(sql, draft, join)
        for rule in _unique(missing_rules):
            _add_rule(sql, draft, qualified, rule, chosen)
        with_joins = _Draft(tree.copy())
        for rule in _unique(missing_rules):
            _add_rule(sql, with_joins, qualified, rule, ())
        if draft.explanations:
            suggestions.append(
                Suggestion(
                    sql=_write(sql, draft),
                    explanation=" ".join(draft.explanations),
                    removed=tuple(join.table for join in chosen),
                    with_joins_sql=_write(sql, with_joins),
                )
            )
    return suggestions


def rows_back(before: dict[str, int], after: dict[str, int], removed: Sequence[str]) -> str | None:
    """A warning when the removed joins also kept rows out, which may have been the point.

    `before` and `after` say how many rows of each table the query uses.
    """
    more = {table: after[table] - before.get(table, 0) for table in after}
    returned = [(count, table) for table, count in more.items() if count > 0]
    if not returned:
        return None
    match = f"no {removed[0]}" if len(removed) == 1 else f"no match in {' or '.join(removed)}"
    rows = listed(f"{things(count, table)} that {has(count)} {match}" for count, table in returned)
    them = it(1) if sum(count for count, _ in returned) == 1 else "them"
    return f"This also brings back {rows}. If you left {them} out on purpose, keep your own query."


def line_diff(before: str, after: str) -> list[DiffLine]:
    old, new = before.split("\n"), after.split("\n")
    lines: list[DiffLine] = []
    for kind, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, False).get_opcodes():
        if kind == "equal":
            lines += [DiffLine(kind="same", text=line) for line in old[i1:i2]]
        else:
            lines += [DiffLine(kind="removed", text=line) for line in old[i1:i2]]
            lines += [DiffLine(kind="added", text=line) for line in new[j1:j2]]
    return lines


# Removing a join


@dataclass(frozen=True)
class _UnusedJoin:
    # Which SELECT of the query, counted in the order the parser finds them.
    select_index: int
    # Which join of that SELECT, or None when the unused table is the one after FROM.
    join_index: int | None
    table: str
    can_go_alone: bool


def _unused_joins(tree: exp.Expr, qualified: exp.Expr) -> list[_UnusedJoin]:
    """Joined tables that no output, filter, group or order uses.

    Only the outermost SELECT and SELECTs with their own join are looked at, one at a time. If
    more than one SELECT has a removable join it isn't clear which is at fault, so none is.
    """
    found = []
    selects = list(qualified.find_all(exp.Select))
    if len(selects) != len(list(tree.find_all(exp.Select))):
        return []
    for index, select in enumerate(selects):
        unused = _unused_in(select, index)
        if unused:
            found.append(unused)
    return found[0] if len(found) == 1 else []


def _unused_in(select: exp.Select, index: int) -> list[_UnusedJoin]:
    joins = select.args.get("joins") or []
    from_clause = select.args.get("from_")
    if not joins or not from_clause:
        return []
    removed: list[int] = []
    unused = []
    # Last join first: a table may only be used by the join after it.
    changed = True
    while changed:
        changed = False
        for number in reversed(range(len(joins))):
            join = joins[number]
            if number in removed or not _only_links(join):
                continue
            alias = join.this.alias_or_name
            if _uses(select, alias, ignoring=[joins[n] for n in (*removed, number)]):
                continue
            unused.append(_UnusedJoin(index, number, join.this.name, can_go_alone=not removed))
            removed.append(number)
            changed = True
    if unused:
        return unused

    # `FROM order_items i JOIN orders o`: the unused table comes first, so orders takes its place.
    first = from_clause.this
    if (
        isinstance(first, exp.Table)
        and _only_links(joins[0])
        and not joins[0].side
        and not _uses(select, first.alias_or_name, ignoring=[joins[0]])
    ):
        return [_UnusedJoin(index, None, first.name, can_go_alone=True)]
    return []


def _only_links(join: exp.Join) -> bool:
    """True for a join to a whole table that only matches rows, with no filter of its own."""
    if not isinstance(join.this, exp.Table) or not isinstance(join.this.this, exp.Identifier):
        return False
    if join.side not in ("", "LEFT") or join.kind not in ("", "INNER", "OUTER"):
        return False
    condition = join.args.get("on")
    if condition is None:
        return False
    alias = join.this.alias_or_name
    for part in split_and(condition):
        tables = {column.table for column in part.find_all(exp.Column)}
        if part.find(exp.Query) or alias not in tables or len(tables) < 2:
            return False
    return True


def _uses(select: exp.Select, alias: str, ignoring: list[exp.Join]) -> bool:
    ignored = {id(column) for join in ignoring for column in join.find_all(exp.Column)}
    return any(
        column.table == alias and id(column) not in ignored
        for column in select.find_all(exp.Column)
    )


def _remove_join(sql: str, draft: _Draft, unused: _UnusedJoin) -> None:
    select = list(draft.tree.find_all(exp.Select))[unused.select_index]
    layout = _layout(sql, unused.select_index, draft.tree)
    draft.explanations.append(
        f"Nothing in the query uses {unused.table}, so the join to it was removed."
    )
    if unused.join_index is None:
        join = select.args["joins"][0]
        select.args["from_"].set("this", join.this.copy())
        join.set("_removed", True)
        if layout is None or not layout.joins:
            draft.add_edits(None)
        else:
            start, end = layout.joins[0]
            inside = layout.tokens[start : end + 1]
            depth = 0
            table_from = table_to = None
            for position, token in enumerate(inside):
                depth += _depth_change(token)
                if token.token_type == TokenType.JOIN and depth == 0:
                    table_from = position + 1
                if depth == 0 and token.token_type in (TokenType.ON, TokenType.USING):
                    table_to = position - 1
                    break
            if table_from is None or table_to is None:
                draft.add_edits(None)
            else:
                table = sql[inside[table_from].start : inside[table_to].end + 1]
                first = layout.tokens[layout.from_at + 1].start
                draft.add_edits([_Edit(first, layout.tokens[end].end + 1, table)])
    else:
        select.args["joins"][unused.join_index].set("_removed", True)
        if layout is None or unused.join_index >= len(layout.joins):
            draft.add_edits(None)
        else:
            start, end = layout.joins[unused.join_index]
            before = layout.tokens[start - 1].end + 1
            draft.add_edits([_Edit(before, layout.tokens[end].end + 1, "")])


# Adding a rule


def _unique(rules: Sequence[MissingRule]) -> list[MissingRule]:
    """Each rule once per place. `SUM(total) / AVG(total)` misses the same rule twice."""
    seen: dict[tuple[str, int | None], MissingRule] = {}
    for rule in rules:
        seen.setdefault((rule.definition.id, _position(rule.column)), rule)
    return list(seen.values())


def _position(column: exp.Column) -> int | None:
    start = column.this.meta.get("start")
    return start if isinstance(start, int) else None


def _add_rule(
    sql: str,
    draft: _Draft,
    qualified: exp.Expr,
    missing: MissingRule,
    removed_joins: Sequence[_UnusedJoin],
) -> None:
    place = _find_select(qualified, missing)
    if place is None:
        return
    index, alias = place
    qualified_select = list(qualified.find_all(exp.Select))[index]
    select = list(draft.tree.find_all(exp.Select))[index]
    if _may_be_empty_match(qualified_select, alias):
        return  # In WHERE the rule would also drop rows of the other table. Leave it to them.

    joins = select.args.get("joins") or []
    has_joins = any(not join.args.get("_removed") for join in joins) or bool(removed_joins)
    name = _as_written(qualified_select, select, alias)
    if name is None:
        return
    rule = rule_sql(missing.definition.rule, name if has_joins or _has_alias(select) else None)
    condition = sqlglot.parse_one(rule, read=DIALECT, into=exp.Condition)
    where = select.args.get("where")
    if where and rule in [part.sql(dialect=DIALECT) for part in split_and(where.this)]:
        return  # Added already, for another aggregate in the same SELECT.

    layout = _layout(sql, index, draft.tree)
    needs_brackets = where is not None and isinstance(where.this, exp.Or)
    if where is not None:
        before = exp.paren(where.this.copy()) if needs_brackets else where.this.copy()
        select.set("where", exp.Where(this=exp.And(this=before, expression=condition)))
    else:
        select.set("where", exp.Where(this=condition))
    draft.explanations.append(
        f"Your definition of {in_quotes(missing.definition.word)} was added:"
        f" only rows where {rule_in_words(missing.definition.rule)}."
    )
    draft.add_edits(_rule_edits(sql, layout, rule, needs_brackets, draft.edits))


def _rule_edits(
    sql: str,
    layout: "_Layout | None",
    rule: str,
    needs_brackets: bool,
    earlier: list[_Edit] | None,
) -> list[_Edit] | None:
    if layout is None:
        return None
    many_lines = "\n" in sql[layout.tokens[layout.start].start : layout.tokens[layout.end].end]
    if layout.where:
        first, last = layout.where
        end = layout.tokens[last].end + 1
        text = f" AND {rule}"
        if "\n" in sql[layout.tokens[first].start : end]:
            line = sql[: layout.tokens[last].start].split("\n")[-1]
            indent = line[: len(line) - len(line.lstrip())]
            text = f"\n{indent}AND {rule}"
        if needs_brackets:
            start = layout.tokens[first + 1].start
            return [_Edit(start, start, "("), _Edit(end, end, f"){text}")]
        return [_Edit(end, end, text)]
    end = layout.tokens[layout.joins[-1][1] if layout.joins else layout.from_end].end + 1
    line = sql[: layout.tokens[layout.from_at].start].split("\n")[-1]
    indent = line if not line.strip() else ""
    # A second rule in the same place continues the WHERE that the first one started.
    word = "AND" if any(e.start == e.end == end and e.text for e in earlier or []) else "WHERE"
    return [_Edit(end, end, f"\n{indent}{word} {rule}" if many_lines else f" {word} {rule}")]


def _find_select(qualified: exp.Expr, missing: MissingRule) -> tuple[int, str] | None:
    """The SELECT in the person's query that reads the column, and its name for the table."""
    position = _position(missing.column)
    for index, select in enumerate(qualified.find_all(exp.Select)):
        for node in own_nodes(select):
            if (
                isinstance(node, exp.Column)
                and node.name.lower() == missing.definition.column.lower()
                and position is not None
                and _position(node) == position
            ):
                for source in _sources(select):
                    is_the_table = source.name.lower() == missing.definition.table.lower()
                    if source.alias_or_name == node.table and is_the_table:
                        return index, node.table
    return None


def _sources(select: exp.Select) -> list[exp.Expr]:
    from_clause = select.args.get("from_")
    nodes = [from_clause.this] if from_clause else []
    nodes += [join.this for join in select.args.get("joins") or []]
    return [node for node in nodes if isinstance(node, exp.Table)]


def _may_be_empty_match(select: exp.Select, alias: str) -> bool:
    """True when a LEFT, RIGHT or FULL JOIN can leave this table's columns empty."""
    from_clause = select.args["from_"]
    before = {from_clause.this.alias_or_name}
    for join in select.args.get("joins") or []:
        name = join.this.alias_or_name
        if name == alias and join.side in ("LEFT", "FULL"):
            return True
        if alias in before and join.side in ("RIGHT", "FULL"):
            return True
        before.add(name)
    return False


def _as_written(qualified: exp.Select, select: exp.Select, alias: str) -> str | None:
    for full, written in zip(_sources(qualified), _sources(select), strict=False):
        if full.alias_or_name == alias:
            return naming.quote_name(written.alias_or_name)
    return None


def _has_alias(select: exp.Select) -> bool:
    return any(source.alias for source in _sources(select))


# Editing the text


@dataclass(frozen=True)
class _Layout:
    """Where the parts of one SELECT are in the text, as positions in the list of tokens."""

    tokens: list[Token]
    start: int
    end: int
    from_at: int
    from_end: int
    joins: list[tuple[int, int]]
    where: tuple[int, int] | None


def _layout(sql: str, select_index: int, tree: exp.Expr) -> _Layout | None:
    """Find the SELECT that the parser counted as number `select_index`."""
    try:
        tokens = sqlglot.tokenize(sql, read=DIALECT)
    except SqlglotError:
        return None
    starts = [i for i, token in enumerate(tokens) if token.token_type == TokenType.SELECT]
    selects = list(tree.find_all(exp.Select))
    if len(starts) != len(selects):
        return None  # For example `FROM orders`, which has no SELECT word.
    if len(starts) == 1:
        return _layout_from(tokens, starts[0])
    # The parser counts from the outside in, so match on a name that stands in this SELECT only.
    positions = [
        node.meta["start"]
        for node in own_nodes(selects[select_index])
        if isinstance(node, exp.Identifier) and "start" in node.meta
    ]
    if not positions:
        return None
    for start in reversed(starts):
        layout = _layout_from(tokens, start)
        if layout and tokens[start].start < min(positions) <= tokens[layout.end].end:
            return layout
    return None


def _depth_change(token: Token) -> int:
    if token.token_type in (TokenType.L_PAREN, TokenType.L_BRACKET, TokenType.L_BRACE):
        return 1
    if token.token_type in (TokenType.R_PAREN, TokenType.R_BRACKET, TokenType.R_BRACE):
        return -1
    return 0


def _layout_from(tokens: list[Token], start: int) -> _Layout | None:
    depth = 0
    from_at: int | None = None
    join_starts: list[int] = []
    where_at: int | None = None
    marks: list[int] = []  # Where each part begins, so that a part ends where the next begins.
    end = len(tokens) - 1
    for i in range(start, len(tokens)):
        kind = tokens[i].token_type
        depth += _depth_change(tokens[i])
        if depth < 0 or (depth == 0 and kind in ENDS_SELECT):
            end = i - 1
            break
        if depth != 0:
            continue
        if kind == TokenType.FROM and from_at is None:
            if tokens[i - 1].token_type == TokenType.DISTINCT:
                continue  # `a IS DISTINCT FROM b` isn't the start of FROM.
            from_at = i
            marks.append(i)
        elif kind == TokenType.JOIN:
            first = i
            while tokens[first - 1].token_type in BEFORE_JOIN:
                first -= 1
            join_starts.append(first)
            marks.append(first)
        elif kind == TokenType.COMMA and from_at is not None and where_at is None:
            if not any(tokens[m].token_type in PARTS_AFTER_JOINS for m in marks):
                join_starts.append(i)
                marks.append(i)
        elif kind in PARTS_AFTER_JOINS:
            marks.append(i)
            if kind == TokenType.WHERE:
                where_at = i
    if from_at is None:
        return None

    def end_of(mark: int) -> int:
        return min((m for m in marks if m > mark), default=end + 1) - 1

    return _Layout(
        tokens=tokens,
        start=start,
        end=end,
        from_at=from_at,
        from_end=end_of(from_at),
        joins=[(first, end_of(first)) for first in join_starts],
        where=(where_at, end_of(where_at)) if where_at is not None else None,
    )


def _write(sql: str, draft: _Draft) -> str:
    """Apply the text edits if they give exactly the parsed correction, or write that out."""
    for select in draft.tree.find_all(exp.Select):
        joins = [j for j in select.args.get("joins") or [] if not j.args.get("_removed")]
        select.set("joins", joins or None)
    if draft.edits is not None:
        edited = sql
        # From the end backwards, so earlier positions stay true. Text added where a join is cut
        # must go in first, and several additions in one place must keep their order.
        ordered = sorted(enumerate(draft.edits), key=lambda e: (e[1].end, e[1].start, e[0]))
        for _, edit in reversed(ordered):
            edited = edited[: edit.start] + edit.text + edited[edit.end :]
        try:
            if sqlglot.parse_one(edited, read=DIALECT) == draft.tree:
                return edited
        except SqlglotError:
            pass
    return draft.tree.sql(dialect=DIALECT, pretty=True)
