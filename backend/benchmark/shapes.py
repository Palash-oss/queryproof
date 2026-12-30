"""What a case is, and the definitions each dataset comes with."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from benchmark.truth import Data
from queryproof.models import CheckId, Definition, Rule

type DatasetName = Literal["chinook", "northwind", "airports"]
# A number or text; a set of names; or {name: number}.
type Expected = Any
type Work = Callable[[Data], Expected]

DEFINITIONS: dict[DatasetName, list[Definition]] = {
    "chinook": [
        # Every 1.99 track is a video: an episode of a TV show or a film. Songs are 0.99.
        Definition(
            id="song-length",
            word="song length",
            table="tracks",
            column="milliseconds",
            rule=Rule(column="unit_price", op="<", value=1),
        )
    ],
    "northwind": [
        Definition(
            id="stock",
            word="stock",
            table="products",
            column="units_in_stock",
            rule=Rule(column="discontinued", op="=", value=0),
        ),
        Definition(
            id="list-price",
            word="list price",
            table="products",
            column="unit_price",
            rule=Rule(column="discontinued", op="=", value=0),
        ),
    ],
    "airports": [
        Definition(
            id="runway-length",
            word="runway length",
            table="runways",
            column="length_ft",
            rule=Rule(column="closed", op="=", value=0),
        )
    ],
}


@dataclass(frozen=True)
class Mistake:
    name: str
    dataset: DatasetName
    # The check that ought to catch it. None when no check in the spec can.
    expect: CheckId | None
    asks: str
    why: str
    sql: str
    # What the query gives and what it should give. Both None when it isn't a read at all.
    wrong: Work | None = None
    # Gives None when the data can't say.
    truth: Work | None = None


@dataclass(frozen=True)
class Correct:
    name: str
    dataset: DatasetName
    # The check this query could trip by accident. None for an ordinary query.
    theme: CheckId | None
    asks: str
    sql: str
    truth: Work


@dataclass(frozen=True)
class Asked:
    name: str
    dataset: DatasetName
    question: str
    # None when the data can't answer it.
    truth: Work | None
    # Other readings a reasonable person could take, each also counted as right.
    also: tuple[Work, ...] = ()
    note: str = ""
