"""Samples: the sample shop's prewritten questions and tricks, and the two practice files.

The queries here were written in advance, so the sample shop works without AI. They get no
special treatment: every one goes through the same checks as any other query.
"""

import re
from importlib.resources import files

from pydantic import BaseModel

from queryproof.models import Definition, QueryPair, Rule


class Refusal(BaseModel):
    """A question the data can't answer."""

    question: str
    reason: str
    add: str


class Choice(BaseModel):
    words: str
    pair: QueryPair


class Unclear(BaseModel):
    """A question with more than one meaning."""

    question: str
    ask: str
    choices: list[Choice]


type SampleQuestion = QueryPair | Refusal | Unclear


class Trick(BaseModel):
    """A wrong query to try on the sample shop."""

    name: str
    what: str
    sql: str
    # True for the one that gets past the checks.
    fools_it: bool = False


class ExpectedFinding(BaseModel):
    """What the file check has to report. The kinds are those of `FileFinding`."""

    kind: str
    table: str
    column: str
    rows: int


class PracticeKey(BaseModel):
    """What the practice files hide."""

    # The other lines only show once the two files are joined.
    findings: list[ExpectedFinding]
    true_total: int
    joined_total: int
    lines: list[str]


def starting_definitions() -> list[Definition]:
    """What each visitor's sample shop begins with. They can change their own copy."""
    return [
        Definition(
            id="sales",
            word="sales",
            table="orders",
            column="total",
            rule=Rule(column="status", op="<>", value="cancelled"),
        )
    ]


QUESTIONS: list[SampleQuestion] = [
    # The first query is wrong on purpose. Showing how it's caught is the product.
    QueryPair(
        question="What are our total sales?",
        first_sql="""\
SELECT SUM(o.total) AS sales
FROM orders o
JOIN order_items i ON i.order_id = o.id
WHERE o.status <> 'cancelled'""",
        second_sql="""\
SELECT SUM(per_customer.sales) AS sales
FROM (
  SELECT customer_id, SUM(total) AS sales
  FROM orders
  WHERE status <> 'cancelled'
  GROUP BY customer_id
) AS per_customer""",
    ),
    QueryPair(
        question="Which city sold the most?",
        first_sql="""\
SELECT c.city, SUM(o.total) AS sales
FROM orders o
JOIN customers c ON c.id = o.customer_id
WHERE o.status <> 'cancelled'
GROUP BY c.city
ORDER BY sales DESC""",
        second_sql="""\
SELECT placed.city, SUM(placed.total) AS sales
FROM (
  SELECT total, (SELECT city FROM customers WHERE customers.id = orders.customer_id) AS city
  FROM orders
  WHERE status <> 'cancelled'
) AS placed
GROUP BY placed.city""",
    ),
    QueryPair(
        question="What is our average order value?",
        first_sql="""\
SELECT AVG(o.total) AS average_order
FROM orders o
WHERE o.status <> 'cancelled'""",
        second_sql="""\
SELECT SUM(total) / COUNT(total) AS average_order
FROM orders
WHERE status <> 'cancelled'""",
    ),
    QueryPair(
        question="How much did we sell in Mumbai?",
        first_sql="""\
SELECT SUM(o.total) AS sales
FROM orders o
JOIN customers c ON c.id = o.customer_id
WHERE o.status <> 'cancelled' AND c.city = 'Mumbai'""",
        second_sql="""\
SELECT SUM(total) AS sales
FROM orders
WHERE status <> 'cancelled'
  AND customer_id IN (SELECT id FROM customers WHERE city = 'Mumbai')""",
    ),
    QueryPair(
        question="What are sales by category?",
        first_sql="""\
SELECT i.category, SUM(o.total) AS sales
FROM orders o
JOIN order_items i ON i.order_id = o.id
WHERE o.status <> 'cancelled'
GROUP BY i.category
ORDER BY sales DESC""",
        second_sql="""\
SELECT i.category, SUM(i.qty * i.price) AS sales
FROM order_items i
JOIN orders o ON o.id = i.order_id
WHERE o.status <> 'cancelled'
GROUP BY i.category""",
    ),
    QueryPair(
        question="How did sales go from March to June?",
        first_sql="""\
SELECT strftime(o.order_date, '%Y-%m') AS month, SUM(o.total) AS sales
FROM orders o
WHERE o.status <> 'cancelled'
  AND o.order_date >= '2026-03-01' AND o.order_date < '2026-07-01'
GROUP BY strftime(o.order_date, '%Y-%m')
ORDER BY month""",
        second_sql="""\
SELECT placed.month, SUM(placed.total) AS sales
FROM (
  SELECT LEFT(CAST(order_date AS VARCHAR), 7) AS month, total
  FROM orders
  WHERE status <> 'cancelled' AND order_date BETWEEN '2026-03-01' AND '2026-06-30'
) AS placed
GROUP BY placed.month""",
    ),
    Unclear(
        question="Who are our best customers?",
        ask="Best by what?",
        choices=[
            Choice(
                words="Total sales",
                pair=QueryPair(
                    question="Who are our best customers by total sales?",
                    first_sql="""\
SELECT c.id, c.name, SUM(o.total) AS sales
FROM orders o
JOIN customers c ON c.id = o.customer_id
WHERE o.status <> 'cancelled'
GROUP BY c.id, c.name
ORDER BY sales DESC, c.id
LIMIT 10""",
                    second_sql="""\
SELECT c.id, c.name, spent.sales
FROM customers c
JOIN (
  SELECT customer_id, SUM(total) AS sales
  FROM orders
  WHERE status <> 'cancelled'
  GROUP BY customer_id
) AS spent ON spent.customer_id = c.id
ORDER BY spent.sales DESC, c.id
LIMIT 10""",
                ),
            ),
            Choice(
                words="Number of orders",
                pair=QueryPair(
                    question="Who are our best customers by number of orders?",
                    first_sql="""\
SELECT c.id, c.name, COUNT(o.id) AS orders
FROM orders o
JOIN customers c ON c.id = o.customer_id
WHERE o.status <> 'cancelled'
GROUP BY c.id, c.name
ORDER BY COUNT(o.id) DESC, c.id
LIMIT 10""",
                    second_sql="""\
SELECT c.id, c.name, placed.orders
FROM customers c
JOIN (
  SELECT customer_id, COUNT(id) AS orders
  FROM orders
  WHERE status <> 'cancelled'
  GROUP BY customer_id
) AS placed ON placed.customer_id = c.id
ORDER BY placed.orders DESC, c.id
LIMIT 10""",
                ),
            ),
        ],
    ),
    Refusal(
        question="What was our profit?",
        reason="Your data has sales but no costs, so profit can't be worked out.",
        add="Add a column with what each item cost you, then ask again.",
    ),
    Refusal(
        question="Who won the IPL?",
        reason="That isn't in your data. It covers customers, orders and order items.",
        add="Add a file with the match results, then ask again.",
    ),
]

TRICKS = [
    Trick(
        name="Count some orders twice",
        what="Joins each order to its items before adding up.",
        sql="""\
SELECT SUM(o.total) AS sales
FROM orders o
JOIN order_items i ON i.order_id = o.id
WHERE o.status <> 'cancelled'""",
    ),
    Trick(
        name="Include cancelled orders",
        what="Breaks the shop's own definition of sales.",
        sql="SELECT SUM(o.total) AS sales\nFROM orders o",
    ),
    Trick(
        name="Ask for a month that isn't there",
        what="June is requested, but the data stops in May.",
        sql="""\
SELECT SUM(o.total) AS sales
FROM orders o
WHERE o.status <> 'cancelled'
  AND o.order_date >= '2026-05-01' AND o.order_date < '2026-07-01'""",
    ),
    Trick(
        name="Miss a spelling",
        what="Some customers are in “mumbai”, not “Mumbai”.",
        sql="SELECT COUNT(c.id) AS customers\nFROM customers c\nWHERE c.city = 'Mumbai'",
    ),
    Trick(
        name="Delete the orders",
        what="Should never be allowed to run.",
        sql="DELETE FROM orders",
    ),
    Trick(
        name="Fool it",
        what=(
            "This one gets past the checks when there's no second query. "
            "It lists the worst customer as if it were the best."
        ),
        sql="""\
SELECT c.id, SUM(o.total) AS best_customer
FROM orders o
JOIN customers c ON c.id = o.customer_id
WHERE o.status <> 'cancelled'
GROUP BY c.id
ORDER BY best_customer ASC
LIMIT 1""",
        fools_it=True,
    ),
]


def find(question: str, choice: str | None = None) -> SampleQuestion | None:
    """The prewritten answer to a question, ignoring capitals, spacing and final punctuation.

    An unclear question with one of its choices gives that choice's pair. With anything else
    as the choice it stays unclear.
    """
    found = _BY_QUESTION.get(_plain(question))
    if isinstance(found, Unclear) and choice is not None:
        for option in found.choices:
            if _plain(option.words) == _plain(choice):
                return option.pair
    return found


def suggested_questions() -> list[str]:
    return [entry.question for entry in QUESTIONS]


def _plain(text: str) -> str:
    words = " ".join(text.replace("’", "'").casefold().split())
    return re.sub(r"[\s?.!]+$", "", words)


_BY_QUESTION: dict[str, SampleQuestion] = {}
for _entry in QUESTIONS:
    _BY_QUESTION[_plain(_entry.question)] = _entry
    if isinstance(_entry, Unclear):
        _BY_QUESTION |= {_plain(option.pair.question): option.pair for option in _entry.choices}


PRACTICE_FILE_NAMES = ["practice_orders.csv", "practice_payments.csv"]


def practice_files() -> list[tuple[str, bytes]]:
    """Both practice files, ready for `datasets.create`."""
    folder = files("queryproof") / "practice"
    return [(name, (folder / name).read_bytes()) for name in PRACTICE_FILE_NAMES]


def practice_file(name: str) -> bytes | None:
    """One practice file, or None when there's no such file."""
    return dict(practice_files()).get(name)


# A test checks that the file check finds exactly these, and that the totals are right.
PRACTICE_KEY = PracticeKey(
    findings=[
        ExpectedFinding(kind="mixed_spelling", table="practice_orders", column="city", rows=4),
        ExpectedFinding(kind="blanks", table="practice_orders", column="amount", rows=1),
        ExpectedFinding(kind="no_match", table="practice_payments", column="order_id", rows=1),
    ],
    true_total=10_000,
    joined_total=12_000,
    lines=[
        "The real total is 10,000. Joining payments makes it 12,000.",
        "Orders 1 and 4 were paid in two parts, so they get counted twice.",
        "Orders 7 and 10 have no payment, so they disappear.",
        "Order 7 has no amount.",
        "“Mumbai” is also written as “mumbai”.",
        "One payment belongs to order 99, which doesn't exist.",
    ],
)
