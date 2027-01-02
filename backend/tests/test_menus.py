from typing import Any

import pytest
from conftest import MakeDataset

from queryproof import engine, menus
from queryproof.checker import inspect
from queryproof.labels import results_agree
from queryproof.menus import BadChoice, FilterChoice, GroupChoice, MenuChoice
from queryproof.models import Dataset, Definition, QueryPair, Result, Rule
from queryproof.samples import starting_definitions

SALES = starting_definitions()


def run_both(dataset: Dataset, pair: QueryPair) -> tuple[Result, Result]:
    with engine.connect(dataset) as db:
        return engine.run(db, pair.first_sql), engine.run(db, pair.second_sql)


def answer(
    dataset: Dataset, choice: dict[str, Any], definitions: list[Definition] | None = None
) -> list[list[Any]]:
    """The rows both queries give, in a fixed order. Fails when they disagree."""
    pair = menus.build(dataset, definitions or [], MenuChoice.model_validate(choice))
    first, second = run_both(dataset, pair)
    assert results_agree(first, second), pair
    return sorted(first.rows, key=str)


# --- What is offered ------------------------------------------------------------------


def test_options_on_the_sample_shop(sample: Dataset) -> None:
    measures = {(m.how, m.table, m.column): m for m in menus.options(sample, SALES).measures}

    assert list(measures) == [
        ("count", "customers", None),
        ("total", "orders", "total"),
        ("average", "orders", "total"),
        ("count", "orders", None),
        ("total", "order_items", "qty"),
        ("total", "order_items", "price"),
        ("average", "order_items", "qty"),
        ("average", "order_items", "price"),
        ("count", "order_items", None),
    ]
    sales = measures["total", "orders", "total"]
    assert sales.words == "sales (total in orders)"
    assert [group.words for group in sales.groups] == [
        "month of order date",
        "status",
        "name in customers",
        "city in customers",
        "category in order items",
    ]
    cities = next(f for f in sales.filters if f.column == "city")
    assert (cities.table, cities.type, cities.values[0]) == ("customers", "text", "Mumbai")
    # Customers and items only meet through orders, which isn't a direct link.
    assert {g.table for g in measures["count", "customers", None].groups} == {"customers", "orders"}


def test_tables_without_a_clear_link_are_not_offered_together(make: MakeDataset) -> None:
    made = make(shops="id,city\n1,Pune\n2,Delhi", staff="id,name,pay\n1,Asha,5\n2,Ravi,6")
    offered = menus.options(made, []).measures

    assert all(g.table == m.table for m in offered for g in m.groups)
    assert all(f.table == m.table for m in offered for f in m.filters)
    with pytest.raises(BadChoice):
        choice = MenuChoice(
            how="total",
            table="staff",
            column="pay",
            group=GroupChoice(table="shops", column="city"),
        )
        menus.build(made, [], choice)


def test_ids_phones_and_years_are_not_offered_to_add_up(make: MakeDataset) -> None:
    made = make(t="id,phone,year,pin_code,price\n1,98,2025,411,5")

    assert [(m.how, m.column) for m in menus.options(made, []).measures] == [
        ("total", "price"),
        ("average", "price"),
        ("count", None),
    ]


def test_at_most_fifty_values_the_most_common_first(make: MakeDataset) -> None:
    made = make(t="v\n" + "\n".join(f"v{n}" for n in range(80)) + "\nv79")
    values = menus.options(made, []).measures[0].filters[0].values

    assert (len(values), values[0]) == (50, "v79")


# --- Every combination on the sample shop ---------------------------------------------


def test_every_offered_combination_runs_and_is_right(sample: Dataset) -> None:
    """The two queries may differ only where the group's table repeats the rows."""
    repeating = {("customers", "orders"), ("orders", "order_items")}
    example: dict[str, Any] = {"number": 2, "date": "2026-03-10"}
    tried = 0
    with engine.connect(sample) as db:
        for measure in menus.options(sample, SALES).measures:
            for group in [None, *measure.groups]:
                for filtered in [None, *measure.filters]:
                    ops: list[Any] = ["="] if filtered else [None]
                    # How to compare is independent of the group, so try those once.
                    if filtered and group is None:
                        ops += ["<>"]
                        ops += ["<", "<=", ">", ">="] if filtered.type in example else []
                    for op in ops:
                        choice = MenuChoice(
                            how=measure.how,
                            table=measure.table,
                            column=measure.column,
                            group=GroupChoice(table=group.table, column=group.column)
                            if group
                            else None,
                            filter=FilterChoice(
                                table=filtered.table,
                                column=filtered.column,
                                op=op,
                                value=example.get(filtered.type) or filtered.values[0],
                            )
                            if filtered
                            else None,
                        )
                        pair = menus.build(sample, SALES, choice)
                        first = engine.run(db, pair.first_sql)
                        second = engine.run(db, pair.second_sql)
                        if group is None or (measure.table, group.table) not in repeating:
                            assert results_agree(first, second), pair
                        tried += 1
    assert tried > 400


def test_order_totals_by_item_category_are_caught(sample: Dataset) -> None:
    choice = MenuChoice(
        how="total",
        table="orders",
        column="total",
        group=GroupChoice(table="order_items", column="category"),
    )
    pair = menus.build(sample, SALES, choice)
    states = {check.id: check.state for check in inspect(sample, pair.first_sql, SALES).checks}

    assert states["counted_twice"] == "problem"
    assert not results_agree(*run_both(sample, pair))


@pytest.mark.parametrize(
    "choice",
    [
        {"how": "total", "table": "orders", "column": "total"},
        {"how": "average", "table": "orders", "column": "total"},
        {
            "how": "total",
            "table": "orders",
            "column": "total",
            "group": {"table": "orders", "column": "order_date"},
        },
        {"how": "count", "table": "order_items", "group": {"table": "orders", "column": "status"}},
    ],
)
def test_simple_questions_pass_every_check(sample: Dataset, choice: dict[str, Any]) -> None:
    pair = menus.build(sample, SALES, MenuChoice.model_validate(choice))

    for sql in (pair.first_sql, pair.second_sql):
        checks = inspect(sample, sql, SALES).checks
        assert [(c.id, c.finding) for c in checks if c.state != "fine"] == []


# --- The numbers ----------------------------------------------------------------------


def test_the_definition_is_applied(sample: Dataset) -> None:
    total = {"how": "total", "table": "orders", "column": "total"}
    off = [SALES[0].model_copy(update={"on": False})]

    assert answer(sample, total, SALES) == [[832054]]
    assert answer(sample, total, off) == answer(sample, total)
    assert answer(sample, total)[0][0] > 832054


def test_counts_ignore_definitions(sample: Dataset) -> None:
    assert answer(sample, {"how": "count", "table": "orders"}, SALES) == [[240]]


def shop(make: MakeDataset) -> Dataset:
    return make(
        customers="id,city\n1,Pune\n2,Delhi",
        orders="id,customer_id,total,placed\n1,1,10,2026-01-31 23:30\n2,1,20,2026-02-01 08:00\n"
        "3,2,,2026-02-02 08:00\n4,9,40,2026-03-01 08:00",
        items="order_id,kind\n1,a\n1,a\n1,b\n2,b",
    )


@pytest.mark.parametrize(
    ("choice", "rows"),
    [
        # An order whose customer is unknown keeps its place, as a blank group.
        (
            {"group": {"table": "customers", "column": "city"}},
            [["Delhi", None], ["Pune", 30], [None, 40]],
        ),
        (
            {"group": {"table": "orders", "column": "placed"}},
            [["2026-01", 10], ["2026-02", 20], ["2026-03", 40]],
        ),
        # Order 1 has two items of kind a, and is still added once.
        ({"filter": {"table": "items", "column": "kind", "op": "=", "value": "a"}}, [[10]]),
        ({"filter": {"table": "customers", "column": "city", "op": "=", "value": "Pune"}}, [[30]]),
        (
            {"filter": {"table": "orders", "column": "placed", "op": "=", "value": "2026-01-31"}},
            [[10]],
        ),
        (
            {"filter": {"table": "orders", "column": "placed", "op": "<>", "value": "2026-01-31"}},
            [[60]],
        ),
        (
            {"filter": {"table": "orders", "column": "placed", "op": "<=", "value": "2026-02-01"}},
            [[30]],
        ),
        (
            {"filter": {"table": "orders", "column": "placed", "op": ">", "value": "2026-02-01"}},
            [[40]],
        ),
        ({"filter": {"table": "orders", "column": "total", "op": ">=", "value": "20"}}, [[60]]),
    ],
)
def test_numbers_by_hand(make: MakeDataset, choice: dict[str, Any], rows: list[list[Any]]) -> None:
    total = {"how": "total", "table": "orders", "column": "total"}

    assert answer(shop(make), total | choice) == rows


def test_an_average_skips_blanks(make: MakeDataset) -> None:
    [[average]] = answer(shop(make), {"how": "average", "table": "orders", "column": "total"})

    assert average == pytest.approx(70 / 3)


def test_true_and_false_can_be_grouped_and_filtered(make: MakeDataset) -> None:
    made = make(t="paid,price\ntrue,5\nfalse,6\ntrue,7")
    total = {"how": "total", "table": "t", "column": "price"}
    paid = {"table": "t", "column": "paid"}

    assert answer(made, total | {"group": paid}) == [[False, 6], [True, 12]]
    assert answer(made, total | {"filter": paid | {"op": "=", "value": "true"}}) == [[12]]


CITY = {"group": {"table": "customers", "column": "city"}}


@pytest.mark.parametrize(
    ("choice", "rows"),
    [
        (CITY | {"top": 1}, [[None, 40]]),
        (CITY | {"top": 2}, [["Pune", 30], [None, 40]]),
        (CITY | {"top": 1, "highest": False}, [["Pune", 30]]),  # Delhi has only a blank.
        ({"group": {"table": "orders", "column": "placed"}, "top": 1}, [["2026-03", 40]]),
        ({"group": {"table": "orders", "column": "placed"}, "top": 99}, 3),
        (
            {"filter": {"table": "orders", "column": "placed", "op": "during", "value": "2026-02"}},
            [[20]],
        ),
        (
            {"filter": {"table": "orders", "column": "placed", "op": "during", "value": 2026}},
            [[70]],
        ),
        (
            {"filter": {"table": "orders", "column": "placed", "op": "during", "value": "2025-12"}},
            [[None]],
        ),
    ],
)
def test_the_highest_few_and_periods_by_hand(
    make: MakeDataset, choice: dict[str, Any], rows: list[list[Any]] | int
) -> None:
    found = answer(shop(make), {"how": "total", "table": "orders", "column": "total"} | choice)

    assert (len(found) if isinstance(rows, int) else found) == rows


def test_level_groups_at_the_cut_make_the_two_queries_disagree(make: MakeDataset) -> None:
    made = make(t="city,price\nPune,5\nDelhi,5\nGoa,1")
    group = GroupChoice(table="t", column="city")
    choice = MenuChoice(how="total", table="t", column="price", group=group, top=1)

    assert not results_agree(*run_both(made, menus.build(made, [], choice)))
    both = choice.model_copy(update={"top": 2})
    assert results_agree(*run_both(made, menus.build(made, [], both)))


def test_the_highest_few_can_pass_every_check(sample: Dataset) -> None:
    choice = MenuChoice(
        how="count",
        table="orders",
        group=GroupChoice(table="orders", column="status"),
        filter=FilterChoice(table="orders", column="order_date", op="during", value="2026-02"),
        top=1,
    )
    pair = menus.build(sample, SALES, choice)

    assert {check.state for check in inspect(sample, pair.first_sql, SALES).checks} == {"fine"}
    assert results_agree(*run_both(sample, pair))


# --- Safety ---------------------------------------------------------------------------


def test_odd_names_and_values_are_quoted(make: MakeDataset) -> None:
    made = make(orders="शहर,select,it's total\nO'Brien,x,5\n'; DROP TABLE orders; --,y,7")
    name = "it_s_total"

    for value, expected in [("O'Brien", 5), ("'; DROP TABLE orders; --", 7)]:
        chosen = {"table": "orders", "column": "शहर", "op": "=", "value": value}
        total = {"how": "total", "table": "orders", "column": name, "filter": chosen}
        assert answer(made, total) == [[expected]]


@pytest.mark.parametrize(
    "choice",
    [
        {"how": "total", "table": "nope", "column": "total"},
        {"how": "total", "table": "orders", "column": None},
        {"how": "total", "table": "orders", "column": "status"},
        {"how": "total", "table": "orders", "column": "customer_id"},
        {"how": "total", "table": "orders", "column": 'total) FROM orders; --"'},
        {"how": "count", "table": "orders", "group": {"table": "orders", "column": "total"}},
        {"how": "count", "table": "orders", "top": 3},
        {
            "how": "count",
            "table": "customers",
            "group": {"table": "order_items", "column": "category"},
        },
        *(
            {
                "how": "count",
                "table": "orders",
                "filter": {"table": "orders", "column": column, "op": op, "value": value},
            }
            for column, op, value in [
                ("nope", "=", "x"),
                ("total", "=", "lots"),
                ("total", ">", "nan"),
                ("total", ">", True),
                ("order_date", ">", "31/01/2026"),
                ("order_date", ">", "9999-12-31"),
                ("status", ">", "a"),
                ("status", "=", " "),
                ("status", "during", "2026"),
                ("order_date", "during", "2026-13"),
                ("order_date", "during", "March"),
                ("order_date", "during", "9999"),
            ]
        ),
    ],
)
def test_choices_that_are_not_on_the_menus(sample: Dataset, choice: dict[str, Any]) -> None:
    with pytest.raises(BadChoice) as raised:
        menus.build(sample, SALES, MenuChoice.model_validate(choice))

    assert raised.value.message and raised.value.fix


# --- The question in words ------------------------------------------------------------


@pytest.mark.parametrize(
    ("choice", "definitions", "question"),
    [
        ({"how": "total", "column": "total"}, SALES, "Total sales"),
        ({"how": "total", "column": "total"}, [], "Total of all orders"),
        ({"how": "average", "column": "total"}, [], "Average order total"),
        (
            {
                "how": "count",
                "group": {"table": "orders", "column": "order_date"},
                "filter": {"table": "customers", "column": "city", "op": "<>", "value": "Pune"},
            },
            SALES,
            "Number of orders by month of order date, where customer city is not Pune",
        ),
        (
            {
                "how": "count",
                "table": "order_items",
                "group": {"table": "orders", "column": "order_date"},
            },
            SALES,
            "Number of order items by month of order date",
        ),
        (
            {"how": "total", "table": "order_items", "column": "price"},
            SALES,
            "Total price in order items",
        ),
        (
            {
                "how": "total",
                "column": "total",
                "filter": {
                    "table": "orders",
                    "column": "order_date",
                    "op": "<=",
                    "value": "2026-03-31",
                },
            },
            SALES,
            "Total sales, where order date is on or before 2026-03-31",
        ),
        (
            {
                "how": "total",
                "column": "total",
                "group": {"table": "customers", "column": "city"},
                "filter": {
                    "table": "orders",
                    "column": "order_date",
                    "op": "during",
                    "value": "2026-02",
                },
                "top": 5,
            },
            SALES,
            "Total sales by customer city, where order date is in February 2026, highest 5 only",
        ),
    ],
)
def test_questions(
    sample: Dataset, choice: dict[str, Any], definitions: list[Definition], question: str
) -> None:
    full = MenuChoice.model_validate({"table": "orders"} | choice)

    assert menus.build(sample, definitions, full).question == question


def test_two_definitions_of_one_column_both_apply(sample: Dataset) -> None:
    march = Definition(
        id="late",
        word="late sales",
        table="orders",
        column="total",
        rule=Rule(column="order_date", op=">=", value="2026-03-01"),
    )
    total = {"how": "total", "table": "orders", "column": "total"}
    both = answer(sample, total, [*SALES, march])

    assert both[0][0] < answer(sample, total, SALES)[0][0]


# --- Breaking a number down -------------------------------------------------------------


def split_by(dataset: Dataset, **choice: Any) -> list[str]:
    found = menus.breakdowns(dataset, starting_definitions(), MenuChoice(**choice))
    return [one.words for one in found]


ALL_SALES: dict[str, Any] = {"how": "total", "table": "orders", "column": "total"}


def test_a_total_can_be_split_by_what_it_is_linked_to(sample: Dataset) -> None:
    words = split_by(sample, **ALL_SALES)
    assert "by month of order date" in words
    assert "by customer city" in words


def test_a_split_that_would_repeat_rows_is_never_offered(sample: Dataset) -> None:
    # One order has items in several categories, so its total belongs to none of them alone.
    assert not [words for words in split_by(sample, **ALL_SALES) if "category" in words]


def test_the_split_already_shown_is_not_offered_again(sample: Dataset) -> None:
    city = {"table": "customers", "column": "city"}
    assert "by customer city" not in split_by(sample, **ALL_SALES, group=city)
    # But a single winner can be opened up into the whole list.
    assert "by customer city" in split_by(sample, **ALL_SALES, group=city, top=1)


def test_a_column_fixed_by_the_filter_is_not_a_split(sample: Dataset) -> None:
    mumbai = {"table": "customers", "column": "city", "op": "=", "value": "Mumbai"}
    words = split_by(sample, **ALL_SALES, filter=mumbai)
    assert "by customer city" not in words
    assert "by month of order date" in words


def test_one_month_is_not_split_by_month_but_a_year_is(sample: Dataset) -> None:
    when = {"table": "orders", "column": "order_date", "op": "during"}
    by_month = "by month of order date"
    assert by_month not in split_by(sample, **ALL_SALES, filter={**when, "value": "2026-02"})
    assert by_month in split_by(sample, **ALL_SALES, filter={**when, "value": "2026"})


def test_a_column_with_one_value_or_very_many_is_not_a_split(make: MakeDataset) -> None:
    rows = "\n".join(f"{i},name {i},India,{'a' if i % 2 else 'b'},{i}" for i in range(1, 80))
    dataset = make(sales=f"id,person,country,kind,amount\n{rows}")
    found = menus.breakdowns(dataset, [], MenuChoice(how="total", table="sales", column="amount"))
    assert [one.words for one in found] == ["by kind"]


def test_every_split_offered_adds_up_and_counts_nothing_twice(sample: Dataset) -> None:
    definitions = starting_definitions()
    for one in menus.breakdowns(sample, definitions, MenuChoice(**ALL_SALES)):
        pair = menus.build(sample, definitions, one.choice)
        first = inspect(sample, pair.first_sql, definitions)
        second = inspect(sample, pair.second_sql, definitions)
        assert first.result is not None and second.result is not None
        assert results_agree(first.result, second.result)
        assert "counted_twice" not in [c.id for c in first.checks if c.state == "problem"]
