"""Decides how far to trust an answer. The rules are the table in docs/SPEC.md, in its order."""

import math
from datetime import datetime

from queryproof.models import Cell, Inspection, Label, Result


def decide(inspection: Inspection, second: Inspection | None, *, pasted: bool) -> tuple[Label, str]:
    """The label for an answer and the reason for it. The first rule that matches wins.

    For a question or a menu choice, a correction that passes every check is part of the answer,
    so it is judged instead of the first query. For pasted SQL nothing is replaced without a
    click, so the pasted query itself is judged.
    """
    stopped = next((c for c in inspection.checks if c.state == "stopped"), None)
    if stopped:
        return "cant_answer", stopped.finding
    if inspection.result is None:
        return "cant_answer", inspection.error or "The query couldn't be run."

    judged, was_corrected = inspection, False
    if inspection.correction and not pasted and _all_fine(inspection.correction.inspection):
        judged, was_corrected = inspection.correction.inspection, True

    problems = [check for check in judged.checks if check.state == "problem"]
    if problems:
        if inspection.correction:
            return "check_this", (
                "The query looks wrong. There is a suggested correction, so confirm it's what"
                " you meant."
            )
        if len(problems) == 1:
            return "check_this", "Look at the problem below before you use this."
        return "check_this", f"Look at the {len(problems)} problems below before you use this."
    if any(check.state == "not_checked" for check in judged.checks):
        return "check_this", "Part of this query couldn't be checked."

    if second is None:
        if pasted:
            return "checks_passed", "No mistakes found. There's no second query to compare with."
        return "check_this", "There's no second query to compare with."
    if second.result is None or judged.result is None:
        return "check_this", "The second query couldn't be run, so there's nothing to compare with."
    if judged.result.truncated or second.result.truncated:
        return "check_this", "The result is too long to compare with a second query."
    if not results_agree(judged.result, second.result):
        return "check_this", "A second query gave different numbers."
    if was_corrected:
        return "verified", (
            "The first query was wrong. This is the corrected answer, and a second query agrees."
        )
    return "verified", "Two separate queries agree and every check is fine."


def _all_fine(inspection: Inspection) -> bool:
    return inspection.result is not None and all(c.state == "fine" for c in inspection.checks)


def results_agree(a: Result, b: Result) -> bool:
    """True when two results hold the same rows in any order, with numbers equal to 2 decimals.

    Column names don't matter. A result that was cut short can't be compared, because the
    missing rows could be different.
    """
    if a.truncated or b.truncated:
        return False
    if len(a.columns) != len(b.columns) or len(a.rows) != len(b.rows):
        return False
    first = sorted((_comparable(row) for row in a.rows), key=_sort_key)
    second = sorted((_comparable(row) for row in b.rows), key=_sort_key)
    return all(
        _same_cell(x, y)
        for row, other in zip(first, second, strict=True)
        for x, y in zip(row, other, strict=True)
    )


def _comparable(row: list[Cell]) -> list[Cell]:
    return [_plain(cell) for cell in row]


def _plain(cell: Cell) -> Cell:
    """One form for values that mean the same but that two queries may return differently."""
    if isinstance(cell, bool) or cell is None or isinstance(cell, int | float):
        return cell
    # year(d) gives 2026 and strftime(d, '%Y') gives '2026'. But '007' isn't 7.
    if cell.isascii() and cell.isdigit() and str(int(cell)) == cell:
        return int(cell)
    if len(cell) == 19 and cell.endswith("T00:00:00") and _is_time(cell):
        return cell[:10]
    return cell


def _is_time(cell: str) -> bool:
    try:
        datetime.fromisoformat(cell)
    except ValueError:
        return False
    return True


def _sort_key(row: list[Cell]) -> tuple[list[tuple[int, str]], list[float]]:
    """Words first, so tiny differences in the numbers can't change which rows are paired."""
    words, numbers = [], []
    for cell in row:
        if isinstance(cell, int | float) and not isinstance(cell, bool):
            numbers.append(round(cell, 2))
            words.append((0, ""))
        else:
            words.append((1, "") if cell is None else (2, f"{type(cell).__name__}{cell}"))
    return words, numbers


def _same_cell(x: Cell, y: Cell) -> bool:
    if isinstance(x, bool) or isinstance(y, bool) or x is None or y is None:
        return x is y
    if isinstance(x, int | float) and isinstance(y, int | float):
        # The second test forgives rounding noise, such as 0.125 against 0.12500000001.
        return round(x, 2) == round(y, 2) or math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-6)
    return x == y
