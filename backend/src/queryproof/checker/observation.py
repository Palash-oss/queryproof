"""What a check saw in one part of a query, and how several of those become one result."""

from collections.abc import Callable
from dataclasses import dataclass, field

from queryproof.checker.reading import NotUnderstood
from queryproof.engine import QueryFailed, QueryTimedOut
from queryproof.models import Check, CheckId, CheckState


@dataclass
class Observation:
    state: CheckState
    finding: str
    counts: dict[str, int] = field(default_factory=dict)
    evidence_sql: str | None = None


def fine(finding: str, counts: dict[str, int] | None = None) -> Observation:
    return Observation("fine", finding, counts or {})


def problem(
    finding: str, counts: dict[str, int] | None = None, evidence_sql: str | None = None
) -> Observation:
    return Observation("problem", finding, counts or {}, evidence_sql)


def not_checked(reason: str) -> Observation:
    return Observation("not_checked", reason)


def observe(look: Callable[[], list[Observation]], not_done: str) -> list[Observation]:
    """Run one look at the query. Anything it can't finish becomes *not checked*, never *fine*.

    `not_done` ends the sentence, such as "repeats weren't checked".
    """
    try:
        return look()
    except NotUnderstood as reason:
        return [not_checked(f"{reason}, so {not_done}.")]
    except QueryTimedOut:
        return [not_checked(f"This took too long to work out, so {not_done}.")]
    except (QueryFailed, RecursionError):
        return [not_checked(f"This query has a shape that couldn't be followed, so {not_done}.")]


def combine(check_id: CheckId, name: str, observations: list[Observation]) -> Check | None:
    """One result for the whole query. The worst thing seen wins. None when nothing applied."""
    for state in ("problem", "not_checked", "fine"):
        seen = [o for o in observations if o.state == state]
        if seen:
            worst = seen[0]
            return Check(
                id=check_id,
                name=name,
                state=worst.state,
                finding=worst.finding,
                counts=worst.counts,
                evidence_sql=worst.evidence_sql,
            )
    return None
