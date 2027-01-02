"""The shapes every module shares. The API sends these as JSON, so names match GLOSSARY.md."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

type Cell = str | int | float | bool | None
type CheckId = Literal[
    "only_reads",
    "counted_twice",
    "left_out",
    "suspect_rows",
    "blanks",
    "dates",
    "spelling",
    "definition",
    "has_answer",
]
type CheckState = Literal["fine", "problem", "stopped", "not_checked"]
type Label = Literal["verified", "checks_passed", "check_this", "cant_answer"]


@dataclass(frozen=True)
class Dataset:
    """A dataset on disk. Only `engine` opens the file."""

    id: str
    name: str
    path: Path
    currency: str | None = None


class Column(BaseModel):
    name: str
    type: Literal["text", "number", "date", "yes_no"]


class Table(BaseModel):
    name: str
    columns: list[Column]
    row_count: int


class Result(BaseModel):
    columns: list[Column]
    rows: list[list[Cell]]
    # True when the row limit cut the result short.
    truncated: bool = False


class Rule(BaseModel):
    column: str
    op: Literal["=", "<>", "<", "<=", ">", ">="]
    value: str | int | float


class Definition(BaseModel):
    """For example: "sales" is orders.total where status <> 'cancelled'."""

    id: str
    on: bool = True
    word: str
    table: str
    column: str
    rule: Rule


class Check(BaseModel):
    id: CheckId
    name: str
    state: CheckState
    finding: str
    counts: dict[str, int] = {}
    # Lists the rows responsible. Null when there is nothing to show.
    evidence_sql: str | None = None


class DiffLine(BaseModel):
    kind: Literal["same", "removed", "added"]
    text: str


class Inspection(BaseModel):
    sql: str
    checks: list[Check]
    result: Result | None = None
    # The database's own error, when the query was allowed but failed to run.
    error: str | None = None
    correction: "Correction | None" = None


class Correction(BaseModel):
    explanation: str
    diff: list[DiffLine]
    # The corrected query after every check ran again. Its own correction is always null.
    inspection: Inspection


class FileFinding(BaseModel):
    kind: Literal[
        "repeated_rows",
        "repeated_id",
        "total_row",
        "blanks",
        "mixed_spelling",
        "misspelling",
        "mixed_dates",
        "text_among_numbers",
        "unusual_values",
        "future_dates",
        "no_match",
    ]
    table: str
    column: str | None
    finding: str
    counts: dict[str, int] = {}
    # What the button that repairs every one of these rows says. None when only a person can tell.
    repair: str | None = None
    evidence_sql: str


class Link(BaseModel):
    """A clear link: each row of `table` points to at most one row of `to_table`."""

    table: str
    column: str
    to_table: str
    to_column: str


class QueryPair(BaseModel):
    """Two queries for one question, written with different structures."""

    question: str
    first_sql: str
    second_sql: str
