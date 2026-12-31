"""The Answerer with a fake AI and the real Checker, labels and database."""

from collections.abc import Callable
from contextlib import nullcontext

import pytest

from queryproof import datasets, samples
from queryproof.ai import (
    Ai,
    AiSettings,
    AiUnavailable,
    FailedQuery,
    NotInData,
    Reply,
    Unclear,
    Written,
    WrittenQuery,
)
from queryproof.answerer import Build, Event, Helpers, PastedSql, Question, Request, answer
from queryproof.answers import Answer
from queryproof.errors import AiCapReached
from queryproof.menus import MenuChoice
from queryproof.models import Dataset, Definition, Table
from queryproof.plain_questions import NotUnderstood

GOOD = "SELECT SUM(o.total) AS sales FROM orders o WHERE o.status <> 'cancelled'"
ALSO_GOOD = (
    "SELECT SUM(t.sales) AS s FROM (SELECT customer_id, SUM(total) AS sales FROM orders "
    "WHERE status <> 'cancelled' GROUP BY customer_id) AS t"
)
DOUBLE_COUNT = (
    "SELECT SUM(o.total) AS sales FROM orders o JOIN order_items i ON i.order_id = o.id "
    "WHERE o.status <> 'cancelled'"
)
SALES = 832054


class FakeAi(Ai):
    """Gives prepared replies, and remembers everything it was told."""

    def __init__(self, *first: Reply | str | Exception, second: Reply | str | Exception) -> None:
        super().__init__(AiSettings(gemini_key="fake"))
        self.first_replies = list(first)
        self.second_reply = second
        self.told: list[tuple[str, str]] = []
        self.failures: list[FailedQuery] = []

    def write_query(
        self,
        schema: list[Table],
        definitions: list[Definition],
        question: str,
        *,
        choice: str | None = None,
        failed: FailedQuery | None = None,
    ) -> Written:
        self.told.append(("first", repr((schema, definitions, question, choice, failed))))
        if failed:
            self.failures.append(failed)
        return written(self.first_replies.pop(0))

    def write_second_query(
        self,
        schema: list[Table],
        definitions: list[Definition],
        question: str,
        *,
        choice: str | None = None,
    ) -> Written:
        self.told.append(("second", repr((schema, definitions, question, choice))))
        return written(self.second_reply)


def written(reply: Reply | str | Exception) -> Written:
    if isinstance(reply, Exception):
        raise reply
    if isinstance(reply, str):
        reply = WrittenQuery(kind="query", sql=reply)
    return Written(reply, "fake-model")


def run(
    dataset: Dataset,
    request: Request,
    ai: Ai | None = None,
    definitions: list[Definition] | None = None,
    count: Callable[[], None] = lambda: None,
) -> tuple[list[Event], Answer]:
    helpers = Helpers(ai=ai or Ai(AiSettings()), query_slot=nullcontext, count_ai_call=count)
    saved = samples.starting_definitions() if definitions is None else definitions
    events = list(answer(dataset, saved, request, helpers))
    last = events[-1].data
    assert isinstance(last, Answer)
    return events, last


def names(events: list[Event]) -> list[str]:
    return [event.name for event in events if event.name != "reading"]


ASKED = Question("How much money came in altogether?")


def test_two_agreeing_queries_are_verified(sample: Dataset) -> None:
    ai = FakeAi(GOOD, second=ALSO_GOOD)
    events, done = run(sample, ASKED, ai)

    assert events[0].name == "reading"
    assert names(events) == ["query", "checks", "second", "done"]
    assert done.label == "verified"
    assert (done.written_by, done.model, done.kind) == ("ai", "fake-model", "question")
    assert done.first and done.first.result and done.first.result.rows == [[SALES]]
    assert done.second and done.second.agrees


def test_the_second_call_is_never_told_the_first_query(sample: Dataset) -> None:
    ai = FakeAi(GOOD, second=ALSO_GOOD)
    run(sample, ASKED, ai)

    assert [which for which, _ in ai.told] == ["first", "second"]
    assert "SELECT" not in ai.told[1][1]
    assert "sales" in ai.told[1][1]  # It does get the definitions.


def test_a_correction_is_followed_and_compared(sample: Dataset) -> None:
    events, done = run(sample, ASKED, FakeAi(DOUBLE_COUNT, second=ALSO_GOOD))

    assert names(events) == ["query", "checks", "correction", "second", "done"]
    assert done.label == "verified"
    assert done.first and done.first.correction
    corrected = done.first.correction.inspection.result
    assert corrected and corrected.rows == [[SALES]]
    assert done.second and done.second.agrees


def test_disagreeing_queries_need_a_check(sample: Dataset) -> None:
    _, done = run(sample, ASKED, FakeAi(GOOD, second="SELECT COUNT(id) AS n FROM orders"))

    assert done.label == "check_this"
    assert done.second and not done.second.agrees


@pytest.mark.parametrize(
    "second", [AiUnavailable(), "SELECT nope FROM orders", "DROP TABLE orders"]
)
def test_without_a_working_second_query_nothing_is_verified(
    sample: Dataset, second: str | Exception
) -> None:
    _, done = run(sample, ASKED, FakeAi(GOOD, second=second))

    assert done.label == "check_this"
    assert done.first and done.first.result


def test_unclear_and_not_in_data_end_early(sample: Dataset) -> None:
    unclear = Unclear(kind="unclear", ask="Which?", choices=["a", "b"])
    events, done = run(sample, ASKED, FakeAi(unclear, second=GOOD))
    assert names(events) == ["done"]
    assert (done.outcome, done.label, done.ask, done.choices) == (
        "unclear",
        None,
        "Which?",
        ["a", "b"],
    )

    missing = NotInData(kind="not_in_data", reason="No costs.", add="Costs.")
    _, done = run(sample, ASKED, FakeAi(missing, second=GOOD))
    assert (done.outcome, done.label, done.reason, done.add) == (
        "refused",
        "cant_answer",
        "No costs.",
        "Costs.",
    )


def test_the_choice_reaches_both_calls(sample: Dataset) -> None:
    ai = FakeAi(GOOD, second=ALSO_GOOD)
    run(sample, Question(ASKED.text, choice="By value"), ai)

    assert all("By value" in told for _, told in ai.told)


def test_a_query_that_fails_is_tried_once_more_with_the_error(sample: Dataset) -> None:
    ai = FakeAi("SELECT SUM(totl) FROM orders", GOOD, second=ALSO_GOOD)
    events, done = run(sample, ASKED, ai)

    assert names(events) == ["query", "checks", "query", "checks", "second", "done"]
    assert "totl" in ai.failures[0].error
    assert done.label == "verified"


def test_sql_with_a_typing_mistake_is_tried_once_more(sample: Dataset) -> None:
    ai = FakeAi("SELECT SUM(total FROM orders WHERE", GOOD, second=ALSO_GOOD)
    _, done = run(sample, ASKED, ai)

    assert "couldn't be read" in ai.failures[0].error
    assert done.label == "verified"


def test_failing_twice_cannot_be_answered(sample: Dataset) -> None:
    ai = FakeAi("SELECT nope FROM orders", "SELECT nope2 FROM orders", second=GOOD)
    _, done = run(sample, ASKED, ai)

    assert done.label == "cant_answer"
    assert [which for which, _ in ai.told] == ["first", "first"]


def test_a_cell_value_in_a_database_error_never_reaches_the_ai(sample: Dataset) -> None:
    # The database's error quotes the first name it couldn't turn into a number.
    ai = FakeAi("SELECT SUM(CAST(name AS INTEGER)) AS n FROM customers", GOOD, second=GOOD)
    events, _ = run(sample, ASKED, ai)

    people = datasets.column_profile(sample, "customers", "name").common
    words = {word for person in people for word in str(person.value).split()}
    assert ai.failures and "convert" in ai.failures[0].error.lower()
    assert not any(word in told for word in words for _, told in ai.told)


@pytest.mark.parametrize(
    "attack",
    [
        "DROP TABLE orders",
        "SELECT * FROM read_csv('/etc/passwd')",
        "SELECT 1; DELETE FROM orders",
        "COPY orders TO 'out.csv'",
    ],
)
def test_a_malicious_reply_is_stopped(sample: Dataset, attack: str) -> None:
    ai = FakeAi(attack, second=GOOD)
    events, done = run(sample, ASKED, ai)

    assert done.label == "cant_answer"
    assert done.first and done.first.result is None
    assert done.first.checks[0].state == "stopped"
    assert len(ai.told) == 1  # No second try: this wasn't a slip.
    assert datasets.describe(sample)[1].row_count == 240


def test_the_first_event_comes_before_the_ai_is_called(sample: Dataset) -> None:
    ai = FakeAi(GOOD, second=GOOD)
    helpers = Helpers(ai=ai, query_slot=nullcontext, count_ai_call=lambda: None)
    events = answer(sample, [], ASKED, helpers)

    assert next(events).name == "reading"
    assert ai.told == []


def test_without_ai_a_question_is_an_error_but_samples_and_sql_work(sample: Dataset) -> None:
    with pytest.raises(AiUnavailable):
        run(sample, ASKED)

    _, asked = run(sample, Question("what are our total sales"))
    assert (asked.label, asked.written_by, asked.model) == ("verified", "prewritten", None)
    _, checked = run(sample, PastedSql(GOOD))
    assert checked.label == "checks_passed"


def test_calls_are_counted_and_an_empty_quota_only_loses_the_second_query(sample: Dataset) -> None:
    left = [1]

    def count() -> None:
        if not left[0]:
            raise AiCapReached
        left[0] -= 1

    ai = FakeAi(GOOD, second=ALSO_GOOD)
    _, done = run(sample, ASKED, ai, count=count)
    assert done.label == "check_this"
    assert [which for which, _ in ai.told] == ["first"]

    with pytest.raises(AiCapReached):
        run(sample, ASKED, ai, count=count)


def test_every_sample_question_works_without_ai(sample: Dataset) -> None:
    outcomes = {}
    for text in samples.suggested_questions():
        _, done = run(sample, Question(text))
        outcomes[text] = (done.outcome, done.label)

    assert outcomes["Who are our best customers?"] == ("unclear", None)
    assert outcomes["What was our profit?"] == ("refused", "cant_answer")
    assert outcomes["What are sales by category?"] == ("answered", "check_this")

    _, done = run(sample, Question("Who are our best customers?", "Total sales"))
    assert done.outcome == "answered"


def test_a_sample_question_follows_changed_definitions(sample: Dataset) -> None:
    # The person now says sales means delivered orders only over 1,000. The query doesn't.
    changed = samples.starting_definitions()[0]
    changed.rule.op, changed.rule.column, changed.rule.value = ">", "total", 1000
    _, done = run(sample, Question("What is our average order value?"), definitions=[changed])

    states = {check.id: check.state for check in done.first.checks} if done.first else {}
    assert states["definition"] == "problem"


def test_pasted_sql_has_no_second_query_and_keeps_the_persons_query(sample: Dataset) -> None:
    events, done = run(sample, PastedSql(f"```sql\n{DOUBLE_COUNT}\n```"))

    assert names(events) == ["query", "checks", "correction", "done"]
    assert (done.kind, done.written_by, done.question) == ("sql", "person", None)
    assert done.label == "check_this"
    assert done.first and done.first.sql == DOUBLE_COUNT


def test_a_question_built_from_menus(sample: Dataset) -> None:
    built = Build(MenuChoice(how="total", table="orders", column="total"))
    events, done = run(sample, built)

    assert names(events) == ["query", "checks", "second", "done"]
    assert (done.kind, done.written_by, done.label) == ("menu", "menu", "verified")
    assert done.question


def test_with_no_definitions_the_dataset_is_taken_as_it_is(sample: Dataset) -> None:
    _, done = run(sample, PastedSql("SELECT SUM(total) AS s FROM orders"), definitions=[])

    assert done.label == "checks_passed"


# --- Common questions, read without AI ------------------------------------------------


def test_a_common_question_never_reaches_the_ai(sample: Dataset) -> None:
    ai = FakeAi(second=GOOD)
    events, done = run(sample, Question("total sales by city"), ai)

    assert names(events) == ["query", "checks", "second", "done"]
    assert (done.kind, done.written_by, done.model) == ("question", "rules", None)
    assert (done.question, done.understood) == (
        "total sales by city",
        "Total sales by customer city",
    )
    assert done.second and done.second.agrees
    # "Mumbai" is also spelled "mumbai" in the sample shop, and the checks still say so.
    assert done.label == "check_this"
    assert ai.told == []


def test_the_ai_gets_what_the_rules_cannot_read(sample: Dataset) -> None:
    ai = FakeAi(GOOD, second=ALSO_GOOD)
    _, done = run(sample, Question("total sales excluding refunds"), ai)

    assert (done.written_by, done.understood) == ("ai", None)
    assert len(ai.told) == 2


@pytest.mark.parametrize("failure", [None, AiUnavailable(), AiCapReached()])
def test_without_the_ai_the_closest_questions_are_offered(
    sample: Dataset, failure: Exception | None
) -> None:
    asked = Question("total sales excluding Pune")
    ai = FakeAi(failure, second=GOOD) if failure else None
    events, done = run(sample, asked, ai)

    assert names(events) == ["done"]
    assert (done.outcome, done.label, done.written_by) == ("unclear", None, "rules")
    assert done.ask and "without the AI" in done.ask
    assert 1 <= len(done.choices) <= 3

    # Picking one needs no AI, also when it has come back.
    ai = FakeAi(second=GOOD)
    for choice in done.choices:
        _, picked = run(sample, Question(asked.text, choice), ai)
        assert (picked.outcome, picked.understood) == ("answered", choice)
    assert ai.told == []


def test_a_choice_the_ai_offered_goes_back_to_the_ai(sample: Dataset) -> None:
    ai = FakeAi(GOOD, second=ALSO_GOOD)
    _, done = run(sample, Question("total sales by city", choice="Only delivered"), ai)

    assert done.written_by == "ai"
    assert all("Only delivered" in told for _, told in ai.told)


def test_the_benchmark_can_send_every_question_to_the_ai(sample: Dataset) -> None:
    helpers = Helpers(
        ai=FakeAi(GOOD, second=ALSO_GOOD), query_slot=nullcontext, count_ai_call=lambda: None
    )
    asked = Question("total sales by city")
    last = list(answer(sample, [], asked, helpers, known=NotUnderstood()))[-1].data

    assert isinstance(last, Answer) and last.written_by == "ai"
