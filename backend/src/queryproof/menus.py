"""Menus: builds a question and its two queries from choices, without AI."""

import calendar
import math
import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Annotated, Literal

import duckdb
from pydantic import BaseModel, Field

from queryproof import datasets, engine
from queryproof.models import Column, Dataset, Definition, Link, QueryPair, Rule, Table
from queryproof.naming import (
    clean_name,
    in_words,
    is_amount,
    is_id,
    quote_name,
    quote_text,
    singular,
    unused,
)

# How many of a text column's values to offer.
MAX_VALUES = 50
# A split into more parts than this is a list, not a breakdown.
MAX_PARTS = 40
MAX_BREAKDOWNS = 4

type How = Literal["total", "average", "count"]
# "during" is for dates only. Its value is a year or a month, such as 2026 or 2026-02.
type Op = Literal["=", "<>", "<", "<=", ">", ">=", "during"]


class MenuGroup(BaseModel):
    table: str
    column: str
    words: str


class MenuFilter(BaseModel):
    table: str
    column: str
    type: Literal["text", "number", "date", "yes_no"]
    words: str
    # The most common values of a text column. Empty for numbers and dates.
    values: list[str]


class MenuMeasure(BaseModel):
    how: How
    table: str
    column: str | None
    words: str
    groups: list[MenuGroup]
    filters: list[MenuFilter]


class MenuOptions(BaseModel):
    measures: list[MenuMeasure]


class GroupChoice(BaseModel):
    table: str
    column: str


class FilterChoice(BaseModel):
    table: str
    column: str
    op: Op
    value: str | int | float | bool


class MenuChoice(BaseModel):
    how: How
    table: str
    column: str | None = None
    group: GroupChoice | None = None
    filter: FilterChoice | None = None
    # Keep only this many groups: the highest ones, or the lowest.
    top: Annotated[int, Field(ge=1, le=100)] | None = None
    highest: bool = True


class Breakdown(BaseModel):
    """One way to split a number that has just been worked out."""

    # The split alone, such as "by customer city", and the whole question it makes.
    words: str
    question: str
    choice: MenuChoice


class BadChoice(Exception):
    """The choice isn't on the menus, or its value doesn't fit the column."""

    def __init__(self, message: str, fix: str) -> None:
        super().__init__(message)
        self.message = message
        self.fix = fix


def options(dataset: Dataset, definitions: list[Definition]) -> MenuOptions:
    """Everything the menus offer. Tables are offered together only when a link is clear."""
    with engine.connect(dataset) as db:
        tables = datasets.read_tables(db)
        links = datasets.find_links(db, tables)
        common = _common_texts(db, tables)
    measures: list[MenuMeasure] = []
    for table in tables:
        near = [table] + [other for other in tables if _link(links, table.name, other.name)]
        amounts = [c.name for c in table.columns if c.type == "number" and is_amount(c.name)]
        choices: list[tuple[How, str | None, str]] = [
            (how, amount, _amount_words(table.name, amount, definitions))
            for how in ("total", "average")
            for amount in amounts
        ]
        choices.append(("count", None, in_words(table.name)))
        measures += [
            MenuMeasure(
                how=how,
                table=table.name,
                column=column,
                words=words,
                groups=_groups(table, near),
                filters=_filters(table, near, common),
            )
            for how, column, words in choices
        ]
    return MenuOptions(measures=measures)


def build(dataset: Dataset, definitions: list[Definition], choice: MenuChoice) -> QueryPair:
    """The question in words, and two queries for it that reach the number in different ways."""
    with engine.connect(dataset) as db:
        tables = datasets.read_tables(db)
        links = datasets.find_links(db, tables)
    return write(tables, links, definitions, choice)


def breakdowns(
    dataset: Dataset, definitions: list[Definition], choice: MenuChoice
) -> list[Breakdown]:
    """Ways to split the same number further. A split is offered only when it has a few parts
    and no row can land in two of them, so the parts always belong to the whole."""
    found: list[Breakdown] = []
    with engine.connect(dataset) as db:
        tables = {table.name: table for table in datasets.read_tables(db)}
        links = datasets.find_links(db, list(tables.values()))
        table = tables.get(choice.table)
        if table is None:
            return []
        near = [table] + [t for t in tables.values() if _link(links, table.name, t.name)]
        for offered in _groups(table, near):
            group = GroupChoice(table=offered.table, column=offered.column)
            if choice.filter and _fixes(choice.filter, group):
                continue
            if choice.top is None and choice.group == group:
                continue
            split = choice.model_copy(update={"group": group, "top": None, "highest": True})
            plan = _plan(tables, links, definitions, split)
            if _repeating_link(plan) or not 2 <= _parts(db, plan) <= MAX_PARTS:
                continue
            found.append(Breakdown(words=_by(plan), question=_question(plan), choice=split))
            if len(found) == MAX_BREAKDOWNS:
                break
    return found


def write(
    tables: list[Table], links: list[Link], definitions: list[Definition], choice: MenuChoice
) -> QueryPair:
    """`build` for tables and links that are already known."""
    plan = _plan({table.name: table for table in tables}, links, definitions, choice)
    return QueryPair(
        question=_question(plan),
        first_sql=_first_query(plan),
        second_sql=_second_query(plan),
    )


# --- What to offer --------------------------------------------------------------------


def _common_texts(
    db: duckdb.DuckDBPyConnection, tables: list[Table]
) -> dict[tuple[str, str], list[str]]:
    common: dict[tuple[str, str], list[str]] = {}
    for table in tables:
        for column in table.columns:
            if column.type != "text":
                continue
            c = quote_name(column.name)
            rows = db.execute(
                f"SELECT {c} FROM {quote_name(table.name)} WHERE {c} IS NOT NULL "
                f"GROUP BY {c} ORDER BY COUNT(*) DESC, {c} LIMIT {MAX_VALUES}"
            ).fetchall()
            common[table.name, column.name] = [row[0] for row in rows]
    return common


def _groups(table: Table, near: list[Table]) -> list[MenuGroup]:
    groups = []
    for other in near:
        for column in other.columns:
            if not _can_group(column):
                continue
            words = _column_words(table, other, column.name)
            if column.type == "date":
                words = f"month of {words}"
            groups.append(MenuGroup(table=other.name, column=column.name, words=words))
    return groups


def _filters(
    table: Table, near: list[Table], common: dict[tuple[str, str], list[str]]
) -> list[MenuFilter]:
    return [
        MenuFilter(
            table=other.name,
            column=column.name,
            type=column.type,
            words=_column_words(table, other, column.name),
            values=["true", "false"]
            if column.type == "yes_no"
            else common.get((other.name, column.name), []),
        )
        for other in near
        for column in other.columns
        if _can_filter(table, other, column)
    ]


def _can_group(column: Column) -> bool:
    return column.type != "number" and not is_id(column.name)


def _can_filter(table: Table, other: Table, column: Column) -> bool:
    # Another table's ids say nothing that this table's own columns don't.
    return other.name == table.name or not is_id(column.name)


def _link(links: list[Link], table: str, other: str) -> Link | None:
    """The link between two tables, whichever way it points."""
    return next((x for x in links if {x.table, x.to_table} == {table, other}), None)


# --- Working out one choice -----------------------------------------------------------


@dataclass(frozen=True)
class _Plan:
    how: How
    table: Table
    column: str | None
    # The word a definition gives the column, such as "sales" for orders.total.
    word: str | None
    rules: list[Rule]
    group: Column | None
    group_table: str
    group_link: Link | None
    filter: Column | None
    filter_table: str
    filter_link: Link | None
    op: Op
    value: str | int | float | bool
    top: int | None
    highest: bool


def _plan(
    tables: dict[str, Table],
    links: list[Link],
    definitions: list[Definition],
    choice: MenuChoice,
) -> _Plan:
    table = tables.get(choice.table)
    if table is None:
        raise _not_on_the_menu(f"The table {choice.table}")
    column = None
    if choice.how != "count":
        column = choice.column
        kinds = {c.name: c.type for c in table.columns}
        if column is None or kinds.get(column) != "number" or not is_amount(column):
            raise _not_on_the_menu("What you chose to add up or average")

    def find(name: str, table_name: str) -> tuple[Column, Link | None]:
        link = _link(links, table.name, table_name)
        found = tables.get(table_name)
        if found is not None and (found is table or link is not None):
            for column in found.columns:
                if column.name == name:
                    return column, link
        raise _not_on_the_menu(f"{name} in {table_name}")

    group = filter_column = group_link = filter_link = None
    if choice.group:
        group, group_link = find(choice.group.column, choice.group.table)
        if not _can_group(group):
            raise _not_on_the_menu(f"{group.name} as a group")
    if choice.top and not choice.group:
        raise BadChoice("Only groups can be cut to the highest or lowest few.", "Choose a group.")
    value: str | int | float | bool = ""
    if choice.filter:
        filter_column, filter_link = find(choice.filter.column, choice.filter.table)
        if not _can_filter(table, tables[choice.filter.table], filter_column):
            raise _not_on_the_menu(f"{filter_column.name} as a filter")
        value = _value(filter_column, choice.filter)

    active = [d for d in definitions if d.on and (d.table, d.column) == (table.name, column)]
    names = {c.name for c in table.columns}
    return _Plan(
        how=choice.how,
        table=table,
        column=column,
        word=active[0].word if len(active) == 1 else None,
        rules=[d.rule for d in active if d.rule.column in names],
        group=group,
        group_table=choice.group.table if choice.group else "",
        group_link=group_link,
        filter=filter_column,
        filter_table=choice.filter.table if choice.filter else "",
        filter_link=filter_link,
        op=choice.filter.op if choice.filter else "=",
        value=value,
        top=choice.top,
        highest=choice.highest,
    )


def _fixes(chosen: FilterChoice, group: GroupChoice) -> bool:
    """Whether the filter leaves the group only one part: one value, or one month."""
    if (chosen.table, chosen.column) != (group.table, group.column):
        return False
    return chosen.op == "=" or (chosen.op == "during" and "-" in str(chosen.value))


def _parts(db: duckdb.DuckDBPyConnection, plan: _Plan) -> int:
    assert plan.group is not None
    name = quote_name(plan.group_table)
    row = db.execute(
        f"SELECT COUNT(DISTINCT {_group_sql(plan.group, name)}) FROM {name}"
    ).fetchone()
    return int(row[0]) if row else 0


def _not_on_the_menu(what: str) -> BadChoice:
    return BadChoice(f"{what} isn't on the menus for this dataset.", "Choose again from the menus.")


def _value(column: Column, choice: FilterChoice) -> str | int | float | bool:
    """The value in the column's own type."""
    words = in_words(column.name)
    if column.type in ("text", "yes_no") and choice.op not in ("=", "<>"):
        raise BadChoice(
            f"{words} can only be compared with “is” or “is not”.", "Choose one of those two."
        )
    text = str(choice.value).strip()
    if choice.op == "during":
        month = re.fullmatch(r"(?!0000)[0-9]{4}(-(0[1-9]|1[0-2]))?", text)
        if column.type != "date" or not month or text.startswith("9999"):
            raise BadChoice(
                f"{words} can't be compared with a year or a month like that.",
                "Use a date column, and write the month like 2026-01.",
            )
        return text
    match column.type:
        case "yes_no":
            if text.lower() not in ("true", "false"):
                raise BadChoice(f"{words} is either true or false.", "Choose one of the two.")
            return text.lower() == "true"
        case "number":
            try:
                number = float(text.replace(",", ""))
            except ValueError:
                number = math.nan
            if isinstance(choice.value, bool) or not math.isfinite(number):
                raise BadChoice(
                    f"{words} holds numbers, so the value must be a number.",
                    "Type a number, such as 500.",
                )
            return int(number) if number.is_integer() and abs(number) < 1e15 else number
        case "date":
            try:
                day = date.fromisoformat(text)
                day + timedelta(days=1)
                return day.isoformat()
            except (ValueError, OverflowError) as error:
                raise BadChoice(
                    f"{words} holds dates, so the value must be a date.",
                    "Write the date like 2026-01-31.",
                ) from error
        case "text":
            if text == "":
                raise BadChoice(f"There is no value to compare {words} with.", "Choose a value.")
            return str(choice.value)


# --- Writing the two queries ----------------------------------------------------------


def _first_query(plan: _Plan) -> str:
    """Joins the tables, then adds up. The way most people and most AI tools write it."""
    t = quote_name(plan.table.name)
    joins: list[str] = []
    many = _repeating_link(plan)
    if plan.group_link:
        # LEFT keeps the rows without a match. They show as a blank group.
        joins.append(f"LEFT JOIN {_join(plan.group_link, plan.group_table)}")
    where = [_condition(t, rule.column, rule.op, rule.value) for rule in plan.rules]
    if plan.filter:
        condition = _filter_condition(plan, quote_name(plan.filter_table))
        if plan.filter_link is None or plan.filter_table == plan.group_table:
            where.append(condition)
        elif plan.filter_link.table == plan.table.name:
            joins.append(f"JOIN {_join(plan.filter_link, plan.filter_table)}")
            where.append(condition)
        else:
            # Joining here would repeat rows, so only ask whether there is a match.
            key, other_key = _keys(plan.filter_link, plan.table.name)
            where.append(
                f"{t}.{key} IN (SELECT {other_key} FROM {quote_name(plan.filter_table)} "
                f"WHERE {_filter_condition(plan, None)})"
            )

    if plan.how == "count":
        # Once a join can repeat rows, say which table's rows are being counted.
        measure = f"COUNT({t}.{_keys(many, plan.table.name)[0]})" if many else "COUNT(*)"
    else:
        measure = f"{'SUM' if plan.how == 'total' else 'AVG'}({t}.{quote_name(plan.column or '')})"
    name = _result_name(plan)
    lines = [f"SELECT {measure} AS {name}", f"FROM {t}", *joins]
    if where:
        lines.append("WHERE " + "\n  AND ".join(where))
    if plan.group:
        group = _group_sql(plan.group, quote_name(plan.group_table))
        label = quote_name(_group_label(plan))
        lines[0] = f"SELECT {group} AS {label}, {measure} AS {name}"
        lines.append(f"GROUP BY {group}")
        if plan.top:
            lines.append(f"ORDER BY {name} {_direction(plan)}, {label}\nLIMIT {plan.top}")
        elif plan.group.type == "date":
            lines.append(f"ORDER BY {label}")
        else:
            lines.append(f"ORDER BY {name} DESC")
    return "\n".join(lines)


def _second_query(plan: _Plan) -> str:
    """Looks up the group for each row first, then adds up, so a join can't repeat a row."""
    t = quote_name(plan.table.name)
    source = f"FROM {t}"
    distinct = ""
    columns: list[str] = []
    where = [_condition(t, rule.column, rule.op, rule.value) for rule in plan.rules]
    many = _repeating_link(plan)

    if plan.group:
        other = quote_name(plan.group_table)
        group = _group_sql(plan.group, other)
        if plan.group_link is None:
            columns.append(f"{group} AS picked_group")
        elif many:
            # A row can belong to several groups. DISTINCT counts it once in each.
            distinct = "DISTINCT "
            key, _ = _keys(many, plan.table.name)
            columns += [f"{t}.{key} AS picked_row", f"{group} AS picked_group"]
            source += f"\n  LEFT JOIN {_join(many, plan.group_table)}"
        else:
            key, other_key = _keys(plan.group_link, plan.table.name)
            columns.append(
                f"(SELECT {group} FROM {other} WHERE {other}.{other_key} = {t}.{key})"
                " AS picked_group"
            )
    if plan.column:
        columns.append(f"{t}.{quote_name(plan.column)} AS picked_value")
    elif not columns:
        columns.append("1 AS picked_row")

    if plan.filter:
        other = quote_name(plan.filter_table)
        if plan.filter_link is None or (many and plan.filter_table == plan.group_table):
            where.append(_filter_condition(plan, other))
        else:
            key, other_key = _keys(plan.filter_link, plan.table.name)
            where.append(
                f"EXISTS (SELECT 1 FROM {other} WHERE {other}.{other_key} = {t}.{key} "
                f"AND {_filter_condition(plan, other)})"
            )

    measure = {
        "total": "SUM(picked.picked_value)",
        "average": "SUM(picked.picked_value) / NULLIF(COUNT(picked.picked_value), 0)",
        "count": "COUNT(*)",
    }[plan.how]
    lines = [f"SELECT {measure} AS {_result_name(plan)}", "FROM ("]
    lines += [f"  SELECT {distinct}{', '.join(columns)}", f"  {source}"]
    if where:
        lines.append("  WHERE " + "\n    AND ".join(where))
    lines.append(") AS picked")
    if plan.group:
        label = quote_name(_group_label(plan))
        lines[0] = f"SELECT picked.picked_group AS {label}, {measure} AS {_result_name(plan)}"
        lines.append("GROUP BY picked.picked_group")
        if plan.top:
            # When groups are level at the cut, this keeps other ones than the first query does.
            # Then the two disagree and nobody is told that an arbitrary choice was Verified.
            lines.append(
                f"ORDER BY {_result_name(plan)} {_direction(plan)}, {label} DESC NULLS FIRST"
                f"\nLIMIT {plan.top}"
            )
    return "\n".join(lines)


def _direction(plan: _Plan) -> str:
    return "DESC" if plan.highest else "ASC"


def _repeating_link(plan: _Plan) -> Link | None:
    """The link to the group's table, when one counted row can match several rows there."""
    link = plan.group_link
    return link if link and link.table != plan.table.name else None


def _join(link: Link, other: str) -> str:
    """Joins `other` to the table at the opposite end of the link."""
    table = link.table if other == link.to_table else link.to_table
    key, other_key = _keys(link, table)
    return f"{quote_name(other)} ON {quote_name(other)}.{other_key} = {quote_name(table)}.{key}"


def _keys(link: Link, table: str) -> tuple[str, str]:
    """The linking column in this table, then the one in the other table."""
    here, there = quote_name(link.column), quote_name(link.to_column)
    return (here, there) if link.table == table else (there, here)


def _group_sql(column: Column, table: str) -> str:
    name = f"{table}.{quote_name(column.name)}"
    return f"strftime({name}, '%Y-%m')" if column.type == "date" else name


def _filter_condition(plan: _Plan, table: str | None) -> str:
    assert plan.filter is not None
    name = plan.filter.name
    if plan.filter.type == "date":
        column = quote_name(name) if table is None else f"{table}.{quote_name(name)}"
        if plan.op == "during":
            start, end = _period(str(plan.value))
            return f"{column} >= DATE '{start}' AND {column} < DATE '{end}'"
        return _date_condition(column, plan.op, date.fromisoformat(str(plan.value)))
    return _condition(table, name, plan.op, plan.value)


def _period(value: str) -> tuple[date, date]:
    """The first day of a year or month, and the first day after it."""
    year = int(value[:4])
    if len(value) == 4:
        return date(year, 1, 1), date(year + 1, 1, 1)
    month = int(value[5:])
    return date(year, month, 1), date(year + month // 12, month % 12 + 1, 1)


def _date_condition(column: str, op: str, day: date) -> str:
    """Compares whole days, also when the column holds times."""
    start = f"DATE '{day.isoformat()}'"
    end = f"DATE '{(day + timedelta(days=1)).isoformat()}'"
    return {
        "=": f"{column} >= {start} AND {column} < {end}",
        "<>": f"({column} < {start} OR {column} >= {end})",
        "<": f"{column} < {start}",
        "<=": f"{column} < {end}",
        ">": f"{column} >= {end}",
        ">=": f"{column} >= {start}",
    }[op]


def _condition(table: str | None, column: str, op: str, value: str | int | float | bool) -> str:
    if isinstance(value, bool):
        literal = "TRUE" if value else "FALSE"
    elif isinstance(value, str):
        literal = quote_text(value)
    else:
        literal = repr(value)
    return f"{f'{table}.' if table else ''}{quote_name(column)} {op} {literal}"


def _result_name(plan: _Plan) -> str:
    if plan.how == "count":
        name = f"number_of_{plan.table.name}"
    else:
        what = clean_name(plan.word or plan.column or "", prefix="", fallback="amount")
        name = what if what.startswith(plan.how) else f"{plan.how}_{what}"
    taken = {_group_label(plan)} if plan.group else set()
    return quote_name(unused(name, taken))


def _group_label(plan: _Plan) -> str:
    assert plan.group is not None
    return "month" if plan.group.type == "date" else plan.group.name


# --- Saying it in words ---------------------------------------------------------------


def _amount_words(table: str, column: str, definitions: list[Definition]) -> str:
    words = f"{in_words(column)} in {in_words(table)}"
    active = [d.word for d in definitions if d.on and (d.table, d.column) == (table, column)]
    return f"{active[0]} ({words})" if len(active) == 1 else words


def _column_words(table: Table, other: Table, column: str) -> str:
    if other.name == table.name:
        return in_words(column)
    return f"{in_words(column)} in {in_words(other.name)}"


_OP_WORDS = {"=": "is", "<>": "is not", "<": "is below", "<=": "is at most"}
_OP_WORDS |= {">": "is above", ">=": "is at least"}
_DATE_WORDS = {"<": "is before", "<=": "is on or before"}
_DATE_WORDS |= {">": "is after", ">=": "is on or after", "during": "is in"}


def _question(plan: _Plan) -> str:
    table = in_words(plan.table.name)
    column = in_words(plan.column or "")
    if plan.how == "count":
        text = f"Number of {table}"
    elif plan.word:
        text = f"{plan.how.capitalize()} {plan.word}"
    elif column == "total":
        # "Total total in orders" reads badly.
        one = in_words(singular(plan.table.name))
        text = f"Total of all {table}" if plan.how == "total" else f"Average {one} total"
    elif column.startswith(plan.how):
        text = f"{column.capitalize()} in {table}"
    else:
        text = f"{plan.how.capitalize()} {column} in {table}"

    if plan.group:
        text += f" {_by(plan)}"
    if plan.filter:
        words = _OP_WORDS | (_DATE_WORDS if plan.filter.type == "date" else {})
        value = str(plan.value).lower() if isinstance(plan.value, bool) else str(plan.value)
        value = value if len(value) <= 60 else value[:59] + "…"
        if plan.op == "during" and len(value) > 4:
            value = f"{calendar.month_name[int(value[5:])]} {value[:4]}"
        name = _said(plan, plan.filter_table, plan.filter.name)
        text += f", where {name} {words[plan.op]} {value}"
    if plan.top:
        which = "highest" if plan.highest else "lowest"
        text += f", {which} only" if plan.top == 1 else f", {which} {plan.top} only"
    return text


def _by(plan: _Plan) -> str:
    """The group in words, such as "by customer city"."""
    assert plan.group is not None
    name = _said(plan, plan.group_table, plan.group.name)
    return f"by month of {name}" if plan.group.type == "date" else f"by {name}"


def _said(plan: _Plan, table: str, column: str) -> str:
    """The column's name, with its table's when that isn't the one being counted."""
    words, one = in_words(column), in_words(singular(table))
    if table == plan.table.name or words.startswith(one):
        return words
    return f"{one} {words}"
