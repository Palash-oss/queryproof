import pytest

from queryproof import engine, samples
from queryproof.checker import inspect
from queryproof.labels import decide, results_agree
from queryproof.models import Dataset, Label, QueryPair
from queryproof.samples import Refusal, Unclear

DEFINITIONS = samples.starting_definitions()


def pair_for(question: str, choice: str | None = None) -> QueryPair:
    found = samples.find(question, choice)
    assert isinstance(found, QueryPair)
    return found


def label(dataset: Dataset, pair: QueryPair) -> Label:
    """The label the product gives, with a correction used when it passes."""
    first = inspect(dataset, pair.first_sql, DEFINITIONS)
    second = inspect(dataset, pair.second_sql, DEFINITIONS)
    judged = first.correction.inspection if first.correction else first
    return decide(judged, second, pasted=False)[0]


def problems(dataset: Dataset, sql: str) -> list[str]:
    checks = inspect(dataset, sql, DEFINITIONS).checks
    return [check.id for check in checks if check.state != "fine"]


@pytest.mark.parametrize(
    "question",
    ["What are our total sales?", "  what are  our TOTAL sales", "What are our total sales ?!"],
)
def test_questions_are_found_however_they_are_typed(question: str) -> None:
    assert pair_for(question).question == "What are our total sales?"


def test_questions_that_were_not_written() -> None:
    assert samples.find("What are our total sales in Pune?") is None
    assert samples.find("") is None


def test_every_suggested_question_has_an_answer() -> None:
    assert len(samples.suggested_questions()) == 9
    assert all(samples.find(question) for question in samples.suggested_questions())


def test_the_total_is_caught_corrected_and_agreed(sample: Dataset) -> None:
    pair = pair_for("What are our total sales?")
    first = inspect(sample, pair.first_sql, DEFINITIONS)

    assert first.result and first.result.rows == [[1940358]]
    assert "counted_twice" in problems(sample, pair.first_sql)
    assert first.correction and first.correction.inspection.result
    assert first.correction.inspection.result.rows == [[832054]]
    assert label(sample, pair) == "verified"


@pytest.mark.parametrize(
    ("question", "choice", "expected"),
    [
        ("Which city sold the most?", None, "check_this"),  # Mumbai and mumbai.
        ("What is our average order value?", None, "verified"),
        ("How much did we sell in Mumbai?", None, "check_this"),
        ("What are sales by category?", None, "check_this"),  # Orders repeat per item.
        ("How did sales go from March to June?", None, "check_this"),  # No June.
        ("Who are our best customers?", "Total sales", "verified"),
        ("Who are our best customers?", "Number of orders", "verified"),
    ],
)
def test_labels_on_the_sample_shop(
    sample: Dataset, question: str, choice: str | None, expected: Label
) -> None:
    assert label(sample, pair_for(question, choice)) == expected


@pytest.mark.parametrize(
    "question",
    [
        "Which city sold the most?",
        "What is our average order value?",
        "How much did we sell in Mumbai?",
        "How did sales go from March to June?",
        "Who are our best customers by total sales?",
        "Who are our best customers by number of orders?",
    ],
)
def test_the_two_queries_agree(sample: Dataset, question: str) -> None:
    pair = pair_for(question)
    with engine.connect(sample) as db:
        assert results_agree(engine.run(db, pair.first_sql), engine.run(db, pair.second_sql))


def test_an_unclear_question() -> None:
    found = samples.find("Who are our best customers?")

    assert isinstance(found, Unclear)
    assert found.ask == "Best by what?"
    assert [choice.words for choice in found.choices] == ["Total sales", "Number of orders"]
    assert samples.find("who are our best customers", "Tallest") == found
    assert pair_for("who are our best customers", "total sales") == found.choices[0].pair


def test_a_question_the_data_cannot_answer() -> None:
    found = samples.find("What was our profit?")

    assert isinstance(found, Refusal)
    assert "no costs" in found.reason and "cost" in found.add


def test_each_trick_is_caught_except_the_one_that_fools_it(sample: Dataset) -> None:
    found = {trick.name: problems(sample, trick.sql) for trick in samples.TRICKS}
    expected = {
        "Count some orders twice": "counted_twice",
        "Include cancelled orders": "definition",
        "Ask for a month that isn't there": "dates",
        "Miss a spelling": "spelling",
        "Delete the orders": "only_reads",
    }

    assert [trick.name for trick in samples.TRICKS if trick.fools_it] == ["Fool it"]
    assert found.pop("Fool it") == []
    assert found.keys() == expected.keys()
    assert all(expected[name] in checks for name, checks in found.items())


def test_the_practice_totals_in_the_answer_key(practice: Dataset) -> None:
    joined = (
        "SELECT SUM(amount) FROM practice_orders JOIN practice_payments "
        "ON practice_payments.order_id = practice_orders.order_id"
    )
    with engine.connect(practice) as db:
        true = engine.run(db, "SELECT SUM(amount) FROM practice_orders").rows
        wrong = engine.run(db, joined).rows

    assert true == [[samples.PRACTICE_KEY.true_total]]
    assert wrong == [[samples.PRACTICE_KEY.joined_total]]


def test_practice_files_can_be_downloaded_by_name() -> None:
    content = samples.practice_file("practice_orders.csv")

    assert content is not None and content.startswith(b"Order ID,")
    assert samples.practice_file("../samples.py") is None
