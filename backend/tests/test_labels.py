"""Every row of the trust label table in docs/SPEC.md, and what counts as the same result."""

import pytest

from queryproof.labels import decide, results_agree
from queryproof.models import (
    Cell,
    Check,
    CheckState,
    Column,
    Correction,
    Inspection,
    Result,
)


def result(*rows: list[Cell], truncated: bool = False) -> Result:
    width = len(rows[0]) if rows else 1
    columns = [Column(name=f"c{i}", type="text") for i in range(width)]
    return Result(columns=columns, rows=list(rows), truncated=truncated)


def inspected(
    *states: CheckState,
    rows: Result | None = None,
    error: str | None = None,
    corrected: Inspection | None = None,
) -> Inspection:
    checks = [
        Check(id="blanks", name="No blank values", state=s, finding=f"It is {s}.") for s in states
    ]
    correction = Correction(explanation="", diff=[], inspection=corrected) if corrected else None
    answer = rows or (None if error or "stopped" in states else result([5]))
    return Inspection(sql="", checks=checks, result=answer, error=error, correction=correction)


GOOD = inspected("fine")
OTHER = inspected("fine", rows=result([6]))
STOPPED = inspected("stopped")
FAILED = inspected("fine", error="No such column.")


@pytest.mark.parametrize(
    ("first", "second", "pasted", "label", "reason"),
    [
        # Can't answer.
        (STOPPED, None, True, "cant_answer", "It is stopped."),
        (STOPPED, GOOD, False, "cant_answer", "It is stopped."),
        (FAILED, None, True, "cant_answer", "No such column."),
        (FAILED, GOOD, False, "cant_answer", "No such column."),
        # Check this: a problem remains.
        (inspected("fine", "problem"), GOOD, False, "check_this", "Look at the problem"),
        (inspected("problem", "problem"), None, True, "check_this", "Look at the 2 problems"),
        # A problem outranks a check that couldn't be done.
        (inspected("problem", "not_checked"), GOOD, False, "check_this", "Look at the problem"),
        # Check this: a check returned not checked.
        (inspected("fine", "not_checked"), GOOD, False, "check_this", "couldn't be checked"),
        (inspected("fine", "not_checked"), None, True, "check_this", "couldn't be checked"),
        # Check this: the two queries disagree, or the second gave nothing to compare.
        (GOOD, OTHER, False, "check_this", "different numbers"),
        (GOOD, STOPPED, False, "check_this", "couldn't be run"),
        (GOOD, FAILED, False, "check_this", "couldn't be run"),
        (GOOD, None, False, "check_this", "no second query"),
        (
            GOOD,
            inspected("fine", rows=result([5], truncated=True)),
            False,
            "check_this",
            "too long",
        ),
        # Check this: a pasted query needed a correction, even one that passes.
        (inspected("problem", corrected=GOOD), None, True, "check_this", "suggested correction"),
        # Check this: the correction passes some checks, but not all.
        (
            inspected("problem", "problem", corrected=inspected("fine", "problem")),
            GOOD,
            False,
            "check_this",
            "suggested correction",
        ),
        (
            inspected("problem", corrected=inspected("not_checked")),
            GOOD,
            False,
            "check_this",
            "suggested correction",
        ),
        # Check this: the corrected query passes, but the second query disagrees with it.
        (inspected("problem", corrected=GOOD), OTHER, False, "check_this", "different numbers"),
        # Verified.
        (GOOD, GOOD, False, "verified", "Two separate queries agree"),
        (inspected("problem", corrected=GOOD), GOOD, False, "verified", "first query was wrong"),
        (GOOD, inspected("problem"), False, "verified", "Two separate queries agree"),
        # Checks passed.
        (GOOD, None, True, "checks_passed", "No mistakes found"),
    ],
)
def test_every_row_of_the_label_table(
    first: Inspection, second: Inspection | None, pasted: bool, label: str, reason: str
) -> None:
    decided, why = decide(first, second, pasted=pasted)
    assert decided == label
    assert reason in why


@pytest.mark.parametrize(
    ("a", "b", "agree"),
    [
        ([["Pune", 5], ["Delhi", 7]], [["Delhi", 7.0], ["Pune", 5.004]], True),
        ([["Pune", 5]], [["Pune", 5.01]], False),
        ([[0.125]], [[0.125000000001]], True),
        ([[1e12 + 0.001]], [[1e12]], True),
        ([[None]], [[None]], True),
        ([[None]], [[0]], False),
        ([[None, 1], ["a", 1]], [["a", 1], [None, 1]], True),
        ([["2026-03-01"]], [["2026-03-01T00:00:00"]], True),
        ([["2026-03-01"]], [["2026-03-01T10:00:00"]], False),
        ([["2026"]], [[2026]], True),
        ([["007"]], [[7]], False),
        ([[True]], [[1]], False),
        ([["Pune"]], [["pune"]], False),
        # A repeated row matters, and so do extra rows and columns.
        ([[1], [1], [2]], [[1], [2], [2]], False),
        ([[1]], [[1], [1]], False),
        ([[1]], [[1, 1]], False),
        ([["a", 1.001], ["a", 2]], [["a", 2], ["a", 0.999]], True),
    ],
)
def test_results_agree(a: list[list[Cell]], b: list[list[Cell]], agree: bool) -> None:
    assert results_agree(result(*a), result(*b)) is agree
    assert results_agree(result(*b), result(*a)) is agree


def test_no_rows_agree_with_no_rows_but_a_cut_result_agrees_with_nothing() -> None:
    assert results_agree(result(), result())
    cut = result([1], truncated=True)
    assert not results_agree(cut, cut)


def test_column_names_do_not_matter() -> None:
    other = Result(columns=[Column(name="total", type="number")], rows=[[5]])
    assert results_agree(result([5]), other)
