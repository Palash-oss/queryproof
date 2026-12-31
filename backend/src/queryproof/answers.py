"""The shape of a finished answer, as it is stored and as it is sent."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, TypeAdapter

from queryproof.models import Inspection, Label, Result

type Kind = Literal["question", "sql", "menu"]
# "rules" is a typed question read without AI, by `plain_questions`.
type WrittenBy = Literal["ai", "prewritten", "person", "menu", "rules"]
type Outcome = Literal["answered", "unclear", "refused"]


class SecondQuery(BaseModel):
    sql: str
    # Null when it was stopped or failed to run.
    result: Result | None
    agrees: bool


class Answer(BaseModel):
    """Holds each check's evidence_sql, which stays on the server. Send it with `public`."""

    id: str
    dataset_id: str
    dataset_name: str
    currency: str | None
    kind: Kind
    question: str | None
    written_by: WrittenBy
    # For "rules": how the question was read, such as "Total sales by customer city".
    understood: str | None = None
    outcome: Outcome
    first: Inspection | None = None
    second: SecondQuery | None = None
    # Null only when the outcome is unclear.
    label: Label | None
    reason: str
    ask: str | None = None
    choices: list[str] = []
    add: str | None = None
    model: str | None = None
    ms: int
    created_at: datetime


class AnswerSummary(BaseModel):
    id: str
    dataset_id: str
    dataset_name: str
    question: str | None
    sql: str | None
    label: Label | None
    created_at: datetime


_ANYTHING: TypeAdapter[Any] = TypeAdapter(Any)


def public(value: Any) -> Any:
    """Plain JSON for the browser, with every evidence_sql replaced by has_evidence."""
    return _without_evidence_sql(_ANYTHING.validate_json(_ANYTHING.dump_json(value)))


def _without_evidence_sql(value: Any) -> Any:
    if isinstance(value, list):
        return [_without_evidence_sql(item) for item in value]
    if isinstance(value, dict):
        kept = {k: _without_evidence_sql(v) for k, v in value.items() if k != "evidence_sql"}
        if "evidence_sql" in value:
            kept["has_evidence"] = bool(value["evidence_sql"])
        return kept
    return value
