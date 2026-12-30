"""Every error a person can meet: a code, what happened, and what to do about it."""

import duckdb
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from queryproof.ai import AiUnavailable
from queryproof.csv_files import BadFile
from queryproof.datasets import DatasetUnavailable, UnknownColumn
from queryproof.engine import QueryFailed
from queryproof.limits import ServerBusy, TooMany
from queryproof.menus import BadChoice
from queryproof.records import DatasetGone


class ApiError(BaseModel):
    code: str
    message: str
    fix: str


class Refused(Exception):
    """Stops a request with this error."""

    def __init__(self, status: int, code: str, message: str, fix: str) -> None:
        super().__init__(code)
        self.status = status
        self.body = ApiError(code=code, message=message, fix=fix)


class AiNotConnected(AiUnavailable):
    """Whoever runs this site hasn't set an AI key."""


class AiCapReached(AiUnavailable):
    """Today's AI calls are used up."""


def dataset_not_found() -> Refused:
    # The same words for an unknown id, a deleted dataset and someone else's.
    return Refused(
        404,
        "dataset_not_found",
        "We couldn't find that dataset. Datasets are deleted after 24 hours.",
        "Add the file again, or open the sample shop.",
    )


def explain(error: Exception) -> Refused:
    """What to tell the person. Never includes an unexpected error's own text."""
    match error:
        case Refused():
            return error
        case DatasetGone():
            return dataset_not_found()
        case BadFile():
            return Refused(422, "bad_file", error.message, error.fix)
        case BadChoice():
            return Refused(422, "bad_choice", error.message, error.fix)
        case UnknownColumn():
            return Refused(
                404,
                "column_not_found",
                "This dataset has no such table or column.",
                "Choose one from the list of columns.",
            )
        case TooMany():
            minutes = -(-error.wait_seconds // 60)
            wait = "a minute" if minutes <= 1 else f"{minutes} minutes"
            if error.action == "ai_question":
                fix = f"Try again in {wait}. The sample questions and Check my SQL still work."
            else:
                fix = f"Try again in {wait}."
            return Refused(429, "too_many_requests", "That's a lot in a short time.", fix)
        case ServerBusy():
            return Refused(
                503, "server_busy", "The server is busy with other queries.", "Try again shortly."
            )
        case AiNotConnected():
            return Refused(
                503,
                "ai_unavailable",
                "The AI isn't connected on this site. You can still check your own SQL.",
                "Use Check my SQL, build a question from the menus, or try a sample question.",
            )
        case AiCapReached():
            return Refused(
                429,
                "ai_limit_reached",
                "The free AI limit for today is used up. You can still check your own SQL.",
                "Use Check my SQL, build a question from the menus, or come back tomorrow.",
            )
        case AiUnavailable():
            return Refused(
                503,
                "ai_unavailable",
                "The AI is busy. You can still check your own SQL.",
                "Try again in a minute, use Check my SQL, or build a question from the menus.",
            )
        case QueryFailed():
            return Refused(
                422, "query_failed", "The database couldn't finish that.", "Try a smaller request."
            )
        case DatasetUnavailable() | duckdb.Error():
            return Refused(
                503,
                "dataset_unavailable",
                "We couldn't open the dataset.",
                "Try again in a minute. If you run this site, check its data folder is writable.",
            )
        case SQLAlchemyError() | OSError():
            return Refused(
                503,
                "records_unavailable",
                "We couldn't reach our own records.",
                "Try again in a minute. If you run this site, check its database.",
            )
        case _:
            return Refused(500, "internal_error", "Something went wrong on our side.", "Try again.")
