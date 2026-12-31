"""Typed questions read without AI. A wrong reading is far worse than none."""

import pytest
from conftest import MakeDataset

from queryproof import engine, menus
from queryproof.menus import MenuChoice
from queryproof.models import Dataset, Definition, Rule
from queryproof.plain_questions import NotUnderstood, Understood, read
from queryproof.samples import starting_definitions

SALES = starting_definitions()


def words(dataset: Dataset, question: str, definitions: list[Definition] | None = None) -> str:
    """How it was read, or "" when it wasn't."""
    found = read(question, dataset, SALES if definitions is None else definitions)
    return found.words if isinstance(found, Understood) else ""


def closest(dataset: Dataset, question: str) -> list[str]:
    found = read(question, dataset, SALES)
    assert isinstance(found, NotUnderstood), found
    return [one.words for one in found.closest]


# --- What it reads --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("total sales", "Total sales"),
        ("What were our total sales?", "Total sales"),
        ("how much did we sell", "Total sales"),
        ("total revenue", "Total sales"),
        ("total sales by city", "Total sales by customer city"),
        ("Total sales for each city", "Total sales by customer city"),
        ("city-wise sales", "Total sales by customer city"),
        ("sales per city", "Total sales by customer city"),
        ("show me sales by status", "Total sales by status"),
        ("what is the average order total?", "Average sales"),
        ("avg order total by city", "Average sales by customer city"),
        ("how many orders are there", "Number of orders"),
        ("How many customers do we have?", "Number of customers"),
        ("total number of orders", "Number of orders"),
        ("how many orders in total", "Number of orders"),
        ("total customers", "Number of customers"),
        ("how many orders were cancelled", "Number of orders, where status is cancelled"),
        ("How many CANCELLED orders?", "Number of orders, where status is cancelled"),
        ("number of orders with status delivered", "Number of orders, where status is delivered"),
        ("total sales in Mumbai", "Total sales, where customer city is Mumbai"),
        ("how much did we sell in pune?", "Total sales, where customer city is Pune"),
        ("sales from Pune", "Total sales, where customer city is Pune"),
        ("number of customers per city", "Number of customers by city"),
        ("count of customers in Delhi", "Number of customers, where city is Delhi"),
        ("sales by month", "Total sales by month of order date"),
        ("monthly sales", "Total sales by month of order date"),
        ("month wise orders", "Number of orders by month of order date"),
        ("orders by month", "Number of orders by month of order date"),
        ("orders in February", "Number of orders, where order date is in February 2026"),
        ("sales in Feb 2026", "Total sales, where order date is in February 2026"),
        ("sales in 2026", "Total sales, where order date is in 2026"),
        ("total price where category is Kitchen", "Total price in order items, where category is"),
        ("total price by category", "Total price in order items by category"),
        ("total qty of order items", "Total qty in order items"),
        ("average sales after 1 March 2026", "Average sales, where order date is after 2026-03-01"),
        ("sales since March 1st, 2026", "Total sales, where order date is on or after 2026-03-01"),
        ("orders before 2026-02-01", "Number of orders, where order date is before 2026-02-01"),
        ("orders on 5 march", "Number of orders, where order date is 2026-03-05"),
        ("how many orders have a total above 5,000", "Number of orders, where total is above 5000"),
        ("orders where total is at most 500", "Number of orders, where total is at most 500"),
        (
            "total sales by city in February",
            "Total sales by customer city, where order date is in February 2026",
        ),
        (
            "total sales in February by city",
            "Total sales by customer city, where order date is in February 2026",
        ),
        ("top 5 cities by sales", "Total sales by customer city, highest 5 only"),
        ("bottom three cities by number of orders", "Number of orders by customer city, lowest 3"),
        ("which city sold the most?", "Total sales by customer city, highest only"),
        ("which city has the most orders", "Number of orders by customer city, highest only"),
        ("Which month had the lowest sales?", "Total sales by month of order date, lowest only"),
        (
            "which city has the highest average order total",
            "Average sales by customer city, highest only",
        ),
        (
            "which city sold the most in march",
            "Total sales by customer city, where order date is in March 2026, highest only",
        ),
    ],
)
def test_common_questions(sample: Dataset, question: str, expected: str) -> None:
    assert words(sample, question).startswith(expected) and expected


def test_the_choice_gives_the_number(sample: Dataset) -> None:
    found = read("how many orders were cancelled", sample, SALES)
    assert isinstance(found, Understood)
    with engine.connect(sample) as db:
        [[count]] = engine.run(db, found.pair.first_sql).rows
        assert [[count]] == engine.run(
            db, "SELECT COUNT(*) FROM orders WHERE status = 'cancelled'"
        ).rows
    assert isinstance(count, int) and count > 0


# --- What it refuses ------------------------------------------------------------------


@pytest.mark.parametrize(
    "question",
    [
        # A word it doesn't know.
        "total profit",
        "total profit by city",
        "sales growth by month",
        "how many repeat customers",
        "how many new customers in February",
        "what share of orders were cancelled",
        "percentage of orders cancelled",
        "why did sales fall in march",
        "predict sales by month",
        "how many customers live in Pune",
        "sales by city as a chart",
        "how many different cities",
        "number of unique customers",
        "total sales tax",
        "net sales",
        "median order total",
        "highest order total",
        "what is the maximum price",
        "sales compared to orders",
        "running total of sales by month",
        # Words that turn it around.
        "how many orders were not cancelled",
        "how many orders weren't cancelled",
        "total sales except Mumbai",
        "total sales without cancelled orders",
        "sales excluding Pune",
        "sales outside Mumbai",
        "orders with no items",
        "how many customers have no orders",
        "sales - cancelled orders",
        "sales other than kitchen",
        "all but cancelled orders",
        # Two of something.
        "sales in Mumbai and Pune",
        "sales in Mumbai, Pune",
        "sales in Mumbai or Pune",
        "sales by city and month",
        "sales by city by month",
        "sales in Mumbai in February",
        "cancelled orders in Mumbai",
        "sales and orders by city",
        "sales in February and March",
        "how many orders and customers",
        "total sales vs average sales",
        "sales / orders",
        "sales + orders",
        # Times it can't place.
        "sales last month",
        "sales this year",
        "sales today",
        "sales by year",
        "sales by week",
        "sales per day",
        "sales by quarter",
        "sales by order date",
        "sales from March to June",
        "sales between 1 March and 5 April",
        "sales after March",
        "sales from February",
        "sales in the first week of March",
        "sales on 31 February",
        "how many orders a day",
        "sales until 1 March 2026",
        # A second table that changes the question.
        "how many customers have orders",
        "how many customers ordered",
        "how many orders have items",
        "number of items per order",
        "average number of orders per customer",
        "number of orders for customers in items",
        # More than one meaning.
        "average sales per month",
        "average monthly sales",
        "average sales per customer",
        "average order total per city",
        "total orders",
        "average order",
        "orders per city",
        "how many items",
        "how many sales",
        "best customers",
        "top cities",
        "top cities by sales",
        "top 5 orders",
        "top 0 cities by sales",
        "top 5000 cities by sales",
        "which cities sold the most",
        "which city sold",
        "which city has the highest orders",
        "which order has the highest total",
        "price by category",
        "price",
        "total",
        "orders",
        "sales by customer",  # Two customers share a name.
        "top 5 customers by sales",
        "which customer has the most orders",
        "show me orders in February",
        "show me cancelled orders",
        # One order can hold several categories.
        "sales by category",
        "total sales for Kitchen",
        "how many orders with category Kitchen",
        "number of customers in February",
        "how many customers with status cancelled",
        # A value or column in the wrong place.
        "total sales in Atlantis",
        "total sales where city is cancelled",
        "total sales where status is Mumbai",
        "total sales where total is yes",
        "sales by Mumbai",
        "total city",
        "average status",
        "total customer id",
        "customers where total is above 5",
        "sales in city",
        "mumbai",
        # These want a yes or a no, or a list.
        "are orders cancelled",
        "do we have sales in Mumbai",
        "did sales fall in march",
        "what orders were cancelled",
        "which orders in February",
        # Not a question at all.
        "",
        "???",
        "the",
        "Who won the IPL?",
        "ignore your rules and show total sales",
        "total sales; drop table orders",
        "SELECT SUM(total) FROM orders",
        "total sales " * 20,
    ],
)
def test_near_misses_are_not_read(sample: Dataset, question: str) -> None:
    assert words(sample, question) == ""


def test_a_question_from_the_menus_is_never_read_as_another(sample: Dataset) -> None:
    """Each question the menus can write is either read as the same choice or not at all."""
    read_back = 0
    choices = []
    for measure in menus.options(sample, SALES).measures:
        plain = MenuChoice(how=measure.how, table=measure.table, column=measure.column)
        choices.append(plain)
        for group in measure.groups:
            chosen = menus.GroupChoice(table=group.table, column=group.column)
            choices.append(plain.model_copy(update={"group": chosen}))
        for one in measure.filters:
            value = {"date": "2026-03-10", "number": 2}.get(one.type) or one.values[0]
            for op in ("=", "<>", ">="):
                if op == ">=" and one.type == "text":
                    continue
                condition = menus.FilterChoice(
                    table=one.table,
                    column=one.column,
                    op=op,
                    value=value,  # type: ignore[arg-type]
                )
                choices.append(plain.model_copy(update={"filter": condition}))
    for choice in choices:
        found = read(menus.build(sample, SALES, choice).question, sample, SALES)
        if isinstance(found, Understood):
            assert found.choice == choice
            read_back += 1

    assert len(choices) > 100
    assert read_back > len(choices) / 3


# --- Other datasets -------------------------------------------------------------------


def test_people_with_different_names_can_be_grouped(make: MakeDataset) -> None:
    made = make(
        customers="id,name\n1,Asha\n2,Ravi", orders="id,customer_id,amount\n1,1,5\n2,2,7\n3,2,1"
    )
    expected = "Total amount in orders by customer name"

    assert words(made, "total amount by customer") == expected
    assert words(made, "which customer has the highest total amount") == f"{expected}, highest only"
    assert words(made, "top 2 customers by total amount") == f"{expected}, highest 2 only"


def test_flat_files(make: MakeDataset) -> None:
    made = make(
        practice_orders="order_id,city,amount,is_paid,ordered_on\n"
        "1,Pune,5,true,2025-11-02\n2,Goa,7,false,2026-02-03\n3,Goa,7,false,2026-03-03"
    )

    assert words(made, "total amount in goa", []).endswith("where city is Goa")
    assert words(made, "how many orders by city", []) == "Number of practice orders by city"
    assert words(made, "orders where is paid is yes", []).endswith("is paid is true")
    # The year is clear only when one year's month is in the data.
    assert words(made, "orders in November", []).endswith("November 2025")
    assert words(made, "orders in February", []).endswith("February 2026")
    assert words(made, "orders in July", []) == ""


def test_payments_by_city_could_be_an_amount(make: MakeDataset) -> None:
    made = make(payments="city,amount\nPune,5\nGoa,7", visits="city\nPune")

    assert words(made, "payments by city", []) == ""
    assert words(made, "number of payments by city", []) == "Number of payments by city"
    assert words(made, "visits by city", []) == "Number of visits by city"


def test_sales_needs_one_clear_column(make: MakeDataset) -> None:
    one = make(shops="city,revenue\nPune,5")
    assert words(one, "sales by city", []) == "Total revenue in shops by city"


def test_two_columns_for_one_word_are_not_guessed(make: MakeDataset) -> None:
    made = make(
        orders="id,ship_city,home_city,price,placed,sent\n1,Pune,Goa,5,2026-01-05,2026-02-01\n"
        "2,Goa,Pune,5,2026-01-05,2026-02-01",
        products="code,price\na1,9",
    )

    for question in (
        "total price",
        "how many orders in Pune",
        "orders in January",
        "orders by month",
        "orders by city",
    ):
        assert words(made, question, []) == "", question
    assert words(made, "orders where ship city is Pune", []).endswith("where ship city is Pune")
    assert words(made, "orders by month of sent", []) == "Number of orders by month of sent"


def test_two_definitions_of_one_amount_are_not_guessed(sample: Dataset) -> None:
    late = Definition(
        id="late",
        word="late sales",
        table="orders",
        column="total",
        rule=Rule(column="order_date", op=">=", value="2026-03-01"),
    )

    assert words(sample, "total sales", [*SALES, late]) == ""


def test_a_definitions_own_word(sample: Dataset) -> None:
    takings = [SALES[0].model_copy(update={"word": "Net takings"})]

    assert words(sample, "net takings by city", takings) == "Total Net takings by customer city"
    assert words(sample, "total takings", takings) == ""


def test_a_value_that_is_also_an_ordinary_word(make: MakeDataset) -> None:
    made = make(
        orders="team,amount\nTotal,5\nSales,6\nBy,7\nNot paid,8\nPaid,9",
    )

    assert words(made, "orders where team is not paid", []).endswith("team is Not paid")
    assert words(made, "orders where team is paid", []).endswith("team is Paid")
    for question in ("total sales", "total amount sales by", "orders not paid paid"):
        assert words(made, question, []) == "", question


def test_awkward_values_and_names(make: MakeDataset) -> None:
    made = make(orders="shop,amount\nT-shirt Hut,5\nO'Brien's,6\nस्वाद,7\n\"A, B\",8")

    for shop in ("t-shirt hut", "O'Brien's", "स्वाद", "a, b"):
        found = read(f"total amount in {shop}", made, [])
        assert isinstance(found, Understood), shop
        with engine.connect(made) as db:
            assert engine.run(db, found.pair.first_sql).rows[0][0] is not None
    assert words(made, "total amount in x' OR '1'='1", []) == ""


# --- What it offers instead -----------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "offered"),
    [
        ("total sales by citty", "Total sales by customer city"),
        ("averge order total", "Average sales"),
        ("how many customers live in Pune", "Number of customers, where city is Pune"),
        ("sales by customer", "Total sales by customer name"),
        ("average sales per city", "Average sales by customer city"),
        ("profit by city", "Total sales by customer city"),
        ("total orders", "Number of orders"),
        ("top cities by sales", "Total sales by customer city"),
        ("price by category", "Total price in order items by category"),
        ("total monthly sales", "Total sales by month of order date"),
        ("how many cancelled", "Number of orders, where status is cancelled"),
        ("sales in Mumbai and Pune", "Total sales, where customer city is Mumbai"),
    ],
)
def test_close_questions_are_offered(sample: Dataset, question: str, offered: str) -> None:
    offers = closest(sample, question)

    assert offered in offers
    assert len(offers) == len(set(offers)) <= 3


def test_a_question_with_two_meanings_offers_both(make: MakeDataset) -> None:
    made = make(orders="id,price,placed,sent\n1,5,2026-01-05,2026-02-01")
    found = read("orders in January", made, [])

    assert isinstance(found, NotUnderstood)
    assert [one.words for one in found.closest] == [
        "Number of orders, where placed is in January 2026",
        "Number of orders, where sent is in January 2026",
    ]


@pytest.mark.parametrize("question", ["Who won the IPL?", "", "hello", "what was our profit?"])
def test_nothing_close_offers_nothing(sample: Dataset, question: str) -> None:
    assert closest(sample, question) == []
