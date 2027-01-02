"""Answerer: turns a question, pasted SQL or a menu choice into an answer, one step at a time.

`answer` is a plain generator. Each step yields an event as soon as it's ready, and the last
event is `done` with the whole answer. Errors are raised, and the API turns them into events.
"""

import time
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel

from queryproof import checker, datasets, labels, menus, plain_questions, samples
from queryproof.ai import (
    Ai,
    AiUnavailable,
    FailedQuery,
    NotInData,
    Unclear,
    WrittenQuery,
    scrub_error,
    strip_code_fence,
)
from queryproof.answers import Answer, Kind, SecondQuery, WrittenBy
from queryproof.checker.safety import UNREADABLE
from queryproof.errors import AiNotConnected
from queryproof.menus import MenuChoice
from queryproof.models import (
    Check,
    Correction,
    Dataset,
    Definition,
    Inspection,
    Label,
    QueryPair,
    Result,
    Table,
)
from queryproof.plain_questions import NotUnderstood, Understood


@dataclass(frozen=True)
class Question:
    text: str
    # One of the choices offered when the question was unclear.
    choice: str | None = None


@dataclass(frozen=True)
class PastedSql:
    sql: str


@dataclass(frozen=True)
class Build:
    choice: MenuChoice


type Request = Question | PastedSql | Build


class Reading(BaseModel):
    step: str


class Query(BaseModel):
    sql: str


class Checks(BaseModel):
    checks: list[Check]
    result: Result | None


type EventData = Reading | Query | Checks | Correction | SecondQuery | Answer


@dataclass(frozen=True)
class Event:
    name: Literal["reading", "query", "checks", "correction", "second", "done"]
    data: EventData


@dataclass(frozen=True)
class Helpers:
    ai: Ai
    # Held while the database works, and never while waiting for the AI.
    query_slot: Callable[[], AbstractContextManager[None]]
    # Counts one AI call. Raises a kind of AiUnavailable when none are left.
    count_ai_call: Callable[[], None]


type Known = samples.SampleQuestion | Understood | NotUnderstood


def look_up(dataset: Dataset, definitions: list[Definition], question: Question) -> Known:
    """What is known about a question without AI. Only NotUnderstood still needs the AI."""
    if dataset.id == datasets.SAMPLE_ID:
        prewritten = samples.find(question.text, question.choice)
        if prewritten is not None:
            return prewritten
    known = plain_questions.read(question.text, dataset, definitions)
    if question.choice is None:
        return known
    # The person picked one of the questions offered instead. Any other choice is the AI's, and
    # reading the question without it would ignore what they picked.
    offered = known.closest if isinstance(known, NotUnderstood) else []
    picked = next((one for one in offered if one.words == question.choice), None)
    return picked or NotUnderstood(offered)


def answer(
    dataset: Dataset,
    definitions: list[Definition],
    request: Request,
    helpers: Helpers,
    known: Known | None = None,
) -> Iterator[Event]:
    """`known` is what `look_up` gave, when the caller has already looked. The benchmark gives
    an empty NotUnderstood, so that the AI gets every question."""
    started = time.monotonic()
    inspect = _inspector(dataset, definitions, helpers)
    kind: Kind = "question"
    question: str | None = None
    written_by: WrittenBy = "ai"
    model: str | None = None
    understood: str | None = None

    def done(*, label: Label | None, reason: str, **rest: Any) -> Event:
        return Event(
            "done",
            Answer(
                id=str(uuid4()),
                dataset_id=dataset.id,
                dataset_name=dataset.name,
                currency=dataset.currency,
                kind=kind,
                question=question,
                written_by=written_by,
                understood=understood,
                model=model,
                label=label,
                reason=reason,
                ms=round((time.monotonic() - started) * 1000),
                created_at=datetime.now(UTC),
                **rest,
            ),
        )

    # 1. Get the first query, or a reason there can't be one.
    writer: _AiWriter | None = None
    pair: QueryPair | None = None
    match request:
        case PastedSql():
            kind, written_by = "sql", "person"
            yield _reading("Reading your query")
            sql = strip_code_fence(request.sql)
        case Build():
            kind, written_by = "menu", "menu"
            yield _reading("Building the query")
            with helpers.query_slot():
                pair = menus.build(dataset, definitions, request.choice)
            question, sql = pair.question, pair.first_sql
        case Question():
            question = request.text
            yield _reading("Reading the question")
            if known is None:
                with helpers.query_slot():
                    known = look_up(dataset, definitions, request)
            reply: WrittenQuery | Unclear | NotInData
            if isinstance(known, NotUnderstood):
                try:
                    if not helpers.ai.configured:
                        raise AiNotConnected
                    yield _reading("Writing the query")
                    with helpers.query_slot():
                        tables = datasets.describe(dataset)
                    writer = _AiWriter(helpers, tables, definitions, request)
                    reply, model = writer.first()
                except AiUnavailable:
                    if not known.closest:
                        raise
                    written_by = "rules"
                    yield done(**_offer_instead(known))
                    return
            elif isinstance(known, Understood):
                written_by, understood, pair = "rules", known.words, known.pair
                reply = _as_reply(pair)
            else:
                written_by = "prewritten"
                if isinstance(known, QueryPair):
                    pair = known
                reply = _as_reply(known)
            if not isinstance(reply, WrittenQuery):
                yield done(**_without_a_query(reply))
                return
            sql = reply.sql

    # 2. Check it. If it didn't run, the AI gets one more try, told what went wrong.
    yield Event("query", Query(sql=sql))
    yield _reading("Checking the query")
    first = inspect(sql)
    yield _checks(first)
    if writer and (first.error or _unreadable(first)):
        yield _reading("That query didn't run. Trying once more")
        try:
            reply, model = writer.first(failed=first)
        except AiUnavailable:
            pass  # The failed query stands, and its label says so.
        else:
            if not isinstance(reply, WrittenQuery):
                yield done(**_without_a_query(reply))
                return
            yield Event("query", Query(sql=reply.sql))
            first = inspect(reply.sql)
            yield _checks(first)
    if first.correction:
        yield Event("correction", first.correction)

    # 3. Answer it again with a separate query. Pasted SQL has no question to answer twice.
    second: Inspection | None = None
    compared: SecondQuery | None = None
    pasted = isinstance(request, PastedSql)
    used = first if pasted else _judged(first)
    if used.result is not None and not pasted:
        yield _reading("Answering again with a second query")
        second_sql = pair.second_sql if pair else writer.second() if writer else None
        if second_sql:
            second = inspect(second_sql)
            agrees = second.result is not None and labels.results_agree(used.result, second.result)
            compared = SecondQuery(sql=second.sql, result=second.result, agrees=agrees)
            yield Event("second", compared)

    # 4. Only the rule in `labels` decides how far to trust it.
    label, reason = labels.decide(first, second, pasted=pasted)
    yield done(outcome="answered", first=first, second=compared, label=label, reason=reason)


def breakdowns(
    dataset: Dataset, definitions: list[Definition], given: Answer
) -> list[menus.Breakdown]:
    """Ways to split an answer's number further. Empty unless our own rules can read exactly what
    was asked, so a follow-up is never about a different question."""
    asked = given.understood or given.question
    if asked is None or given.outcome != "answered" or given.label == "cant_answer":
        return []
    known = plain_questions.read(asked, dataset, definitions)
    if not isinstance(known, Understood):
        return []
    return menus.breakdowns(dataset, definitions, known.choice)


class _AiWriter:
    """Asks the AI for both queries. The second is asked for without mentioning the first."""

    def __init__(
        self,
        helpers: Helpers,
        tables: list[Table],
        definitions: list[Definition],
        question: Question,
    ) -> None:
        self._helpers = helpers
        self._tables = tables
        self._definitions = definitions
        self._question = question

    def first(
        self, failed: Inspection | None = None
    ) -> tuple[WrittenQuery | Unclear | NotInData, str]:
        self._helpers.count_ai_call()
        written = self._helpers.ai.write_query(
            self._tables,
            self._definitions,
            self._question.text,
            choice=self._question.choice,
            failed=self._failed(failed) if failed else None,
        )
        return written.reply, written.model

    def second(self) -> str | None:
        """None when no second query could be had. Without one, nothing is Verified."""
        try:
            self._helpers.count_ai_call()
            written = self._helpers.ai.write_second_query(
                self._tables,
                self._definitions,
                self._question.text,
                choice=self._question.choice,
            )
        except AiUnavailable:
            return None
        return written.reply.sql if isinstance(written.reply, WrittenQuery) else None

    def _failed(self, inspection: Inspection) -> FailedQuery:
        # Unreadable SQL never ran, so its finding can't quote a cell. A database error can.
        error = _unreadable(inspection) or scrub_error(
            inspection.error or "", self._tables, inspection.sql
        )
        return FailedQuery(sql=inspection.sql, error=error)


def _unreadable(inspection: Inspection) -> str | None:
    """The finding when the SQL has a typing mistake. A query refused as unsafe isn't one."""
    findings = [c.finding for c in inspection.checks if c.state == "stopped"]
    return next((text for text in findings if text.startswith(UNREADABLE)), None)


def _as_reply(found: samples.SampleQuestion) -> WrittenQuery | Unclear | NotInData:
    match found:
        case QueryPair():
            return WrittenQuery(kind="query", sql=found.first_sql)
        case samples.Unclear():
            words = [choice.words for choice in found.choices]
            return Unclear(kind="unclear", ask=found.ask, choices=words)
        case samples.Refusal():
            return NotInData(kind="not_in_data", reason=found.reason, add=found.add)


def _without_a_query(reply: Unclear | NotInData) -> dict[str, Any]:
    if isinstance(reply, Unclear):
        return {
            "outcome": "unclear",
            "label": None,
            "reason": "This question has more than one meaning.",
            "ask": reply.ask,
            "choices": reply.choices,
        }
    return {
        "outcome": "refused",
        "label": "cant_answer",
        "reason": reply.reason,
        "add": reply.add,
    }


def _offer_instead(known: NotUnderstood) -> dict[str, Any]:
    one = len(known.closest) == 1
    return {
        "outcome": "unclear",
        "label": None,
        "reason": "This question needs the AI, and the AI isn't available right now.",
        "ask": "I couldn't read that without the AI. "
        + ("Did you mean this?" if one else "Did you mean one of these?"),
        "choices": [offer.words for offer in known.closest],
    }


def _inspector(
    dataset: Dataset, definitions: list[Definition], helpers: Helpers
) -> Callable[[str], Inspection]:
    def inspect(sql: str) -> Inspection:
        with helpers.query_slot():
            return checker.inspect(dataset, sql, definitions)

    return inspect


def _judged(first: Inspection) -> Inspection:
    """The query whose number is shown, by the same rule as `labels.decide`: the corrected one,
    but only when every check on it is fine."""
    corrected = first.correction.inspection if first.correction else None
    if corrected and corrected.result and all(c.state == "fine" for c in corrected.checks):
        return corrected
    return first


def _reading(step: str) -> Event:
    return Event("reading", Reading(step=step))


def _checks(inspection: Inspection) -> Event:
    return Event("checks", Checks(checks=inspection.checks, result=inspection.result))
