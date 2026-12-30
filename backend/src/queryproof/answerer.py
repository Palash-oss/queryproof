"""Answerer: turns a question about a dataset into an answer."""

from typing import Literal

from pydantic import BaseModel

from queryproof.datasets import DATASET_NAMES, SAMPLE_ID, open_dataset

# First queries written in advance, by dataset and then by question.
FIRST_QUERIES = {
    SAMPLE_ID: {
        "What are our total sales?": (
            "SELECT SUM(o.total) AS sales\nFROM orders o\nWHERE o.status <> 'cancelled'"
        ),
    },
}


class Answer(BaseModel):
    dataset_id: str
    dataset_name: str
    question: str
    first_sql: str
    columns: list[str]
    rows: list[list[str | int | float | None]]
    currency: Literal["INR"]
    label: Literal["check_this"]
    reason: str


class QuestionNotAvailable(Exception):
    """No first query has been written for this question."""


def answer(dataset_id: str, question: str) -> Answer:
    """Run the first query written for this question and return its result."""
    with open_dataset(dataset_id) as db:
        first_sql = FIRST_QUERIES[dataset_id].get(question)
        if first_sql is None:
            raise QuestionNotAvailable
        result = db.execute(first_sql)
        columns = [column[0] for column in result.description or []]
        rows = [list(row) for row in result.fetchall()]

    return Answer(
        dataset_id=dataset_id,
        dataset_name=DATASET_NAMES[dataset_id],
        question=question,
        first_sql=first_sql,
        columns=columns,
        rows=rows,
        currency="INR",
        # No checks exist yet, so no answer has earned a better label.
        label="check_this",
        reason="The checks aren't built yet, so nothing has tested this query.",
    )
