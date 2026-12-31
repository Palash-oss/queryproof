"""Runs the benchmark. From backend/:

uv run python -m benchmark.run --checks-only                 the planted mistakes, no AI
uv run --env-file ../.env python -m benchmark.run            everything, then publishes it
uv run --env-file ../.env python -m benchmark.run --questions --half tune

Only a run of both parts on the publish half writes benchmark_results.json. AI replies are kept in
data/benchmark_ai_replies.json, so a run that stops carries on, and a repeat costs no AI calls.
"""

import argparse
import json
import logging
import os
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from benchmark import split
from benchmark.cases import CORRECT, MISTAKES, QUESTIONS
from benchmark.patient_ai import PatientAi, QuotaRanOut
from benchmark.score import holds
from benchmark.shapes import DEFINITIONS, Asked, Correct, Mistake
from benchmark.truth import csv_files, load
from queryproof import answerer, checker, datasets
from queryproof.ai import AiSettings, AiUnavailable
from queryproof.answers import Answer
from queryproof.models import Dataset, Inspection, Result
from queryproof.plain_questions import NotUnderstood

HERE = Path(__file__).parent
RESULTS = Path(datasets.__file__).with_name("benchmark_results.json")
# git ignores backend/data/.
REPLIES = HERE.parent / "data" / "benchmark_ai_replies.json"
WRITTEN_BY = "An AI agent, not hand-checked by a person"

type Report = dict[str, Any]


def open_dataset(name: str) -> Dataset:
    files = [(path.name, path.read_bytes()) for path in csv_files(name)]
    return datasets.create(f"benchmark-{name}", files).dataset


# --- Planted mistakes and correct queries ---


def _outcome(inspection: Inspection) -> str:
    states = {check.state for check in inspection.checks}
    if states & {"problem", "stopped"}:
        return "flagged"
    return "not_checked" if "not_checked" in states or inspection.error else "fine"


def _states(inspection: Inspection) -> dict[str, str]:
    return {check.id: check.state for check in inspection.checks if check.state != "fine"}


def _findings(inspection: Inspection, *states: str) -> str:
    return " ".join(check.finding for check in inspection.checks if check.state in states)


def run_checks(opened: dict[str, Dataset], half: split.Half) -> Report:
    mistakes = split.half(MISTAKES, half)
    corrects = split.half(CORRECT, half)
    misses: list[Report] = []
    details: list[Report] = []
    caught = Counter[str]()
    by_check: dict[str, Counter[str]] = {}
    corrections = Counter[str]()

    for mistake in mistakes:
        inspection = checker.inspect(
            opened[mistake.dataset], mistake.sql, DEFINITIONS[mistake.dataset]
        )
        outcome, states = _outcome(inspection), _states(inspection)
        as_expected = states.get(str(mistake.expect)) in ("problem", "stopped")
        caught[outcome] += 1
        caught["as_expected"] += as_expected
        group = by_check.setdefault(mistake.expect or "none_of_them", Counter(total=0, caught=0))
        group["total"] += 1
        group["caught"] += outcome == "flagged"
        if inspection.correction and mistake.truth:
            truth = mistake.truth(load(mistake.dataset))
            corrections["offered"] += 1
            corrections["right"] += holds(inspection.correction.inspection.result, truth)
        details.append(_detail("mistake", mistake, mistake.expect, outcome, inspection))
        if outcome != "flagged":
            label = "Checks passed" if outcome == "fine" else "Check this"
            misses.append(_miss("missed mistake", mistake, f"{mistake.why} Labelled {label}."))

    alarms = Counter[str]()
    for correct in corrects:
        inspection = checker.inspect(
            opened[correct.dataset], correct.sql, DEFINITIONS[correct.dataset]
        )
        outcome = _outcome(inspection)
        alarms[outcome] += 1
        details.append(_detail("correct", correct, correct.theme, outcome, inspection))
        if outcome == "flagged":
            found = _findings(inspection, "problem", "stopped")
            misses.append(_miss("false alarm", correct, f"False alarm on a correct query. {found}"))

    return {
        "planted_mistakes": {
            "caught": caught["flagged"],
            "total": len(mistakes),
            "only_not_checked": caught["not_checked"],
            "missed": caught["fine"],
            "caught_by_expected_check": caught["as_expected"],
            "by_expected_check": {name: dict(counts) for name, counts in by_check.items()},
            "corrections_offered": corrections["offered"],
            "corrections_right": corrections["right"],
        },
        "correct_queries": {
            "false_alarms": alarms["flagged"],
            "total": len(corrects),
            "only_not_checked": alarms["not_checked"],
            "all_fine": alarms["fine"],
        },
        "misses": misses,
        "checked_queries": details,
    }


def _miss(kind: str, case: Mistake | Correct, what: str) -> Report:
    return {
        "kind": kind,
        "name": case.name,
        "dataset": case.dataset,
        "question": case.asks,
        "what": what,
        "sql": case.sql,
    }


def _detail(
    kind: str,
    case: Mistake | Correct,
    check: str | None,
    outcome: str,
    inspection: Inspection,
) -> Report:
    return {
        "kind": kind,
        "name": case.name,
        "dataset": case.dataset,
        "check": check,
        "outcome": outcome,
        "states": _states(inspection),
    }


# --- Questions ---


def run_questions(opened: dict[str, Dataset], half: split.Half, ai: PatientAi) -> Report:
    """Raises QuotaRanOut if the free quota runs out. The replies so far are kept."""
    helpers = answerer.Helpers(ai=ai, query_slot=lambda: nullcontext(), count_ai_call=lambda: None)
    asked = split.half(QUESTIONS, half)
    marked = []
    for number, question in enumerate(asked, start=1):
        print(f"{number}/{len(asked)} {question.name}", file=sys.stderr, flush=True)
        ai.models_used.clear()
        request = answerer.Question(question.question)
        try:
            events = list(
                answerer.answer(
                    opened[question.dataset],
                    DEFINITIONS[question.dataset],
                    request,
                    helpers,
                    # The AI answers every question here, also those the product can read itself.
                    known=NotUnderstood(),
                )
            )
            final = events[-1].data
            assert isinstance(final, Answer)
        except AiUnavailable:
            final = None
        marked.append(_mark(question, final, list(ai.models_used)))
    return _add_up(marked) | {"questions": marked}


def _mark(question: Asked, answer: Answer | None, models: list[tuple[str, str]]) -> Report:
    first = answer.first if answer else None
    before = first.result if first else None
    after = _shown(first)
    return {
        "name": question.name,
        "dataset": question.dataset,
        "question": question.question,
        "answerable": question.truth is not None,
        "outcome": answer.outcome if answer else "ai_failed",
        "label": answer.label if answer else None,
        "right_without_checking": _is_right(question, before),
        "right_with_checking": _is_right(question, after),
        # Right only by the second-best reading of the question. See `also` and `note` in the case.
        "by_another_reading": _is_right(question, after) and not _is_plainly_right(question, after),
        "corrected": first is not None and after is not before,
        "second_agrees": answer.second.agrees if answer and answer.second else None,
        "states": _states(first) if first else {},
        "first_sql": first.sql if first else None,
        "second_sql": answer.second.sql if answer and answer.second else None,
        "shown": after.rows[:5] if after else None,
        "reason": (answer.ask or answer.reason) if answer else "The AI gave no usable reply.",
        "models": [f"{which} query: {model}" for which, model in models],
    }


def _shown(first: Inspection | None) -> Result | None:
    """What the person sees: the corrected result when the correction passes every check."""
    corrected = first.correction.inspection if first and first.correction else None
    if corrected and corrected.result and all(c.state == "fine" for c in corrected.checks):
        return corrected.result
    return first.result if first else None


def _is_right(question: Asked, result: Result | None) -> bool:
    if question.truth is None:
        return False
    data = load(question.dataset)
    return any(holds(result, work(data)) for work in (question.truth, *question.also))


def _is_plainly_right(question: Asked, result: Result | None) -> bool:
    return question.truth is not None and holds(result, question.truth(load(question.dataset)))


def _add_up(marked: list[Report]) -> Report:
    answerable = [m for m in marked if m["answerable"]]
    hopeless = [m for m in marked if not m["answerable"]]
    wrong_verified = [
        m for m in marked if m["label"] == "verified" and not m["right_with_checking"]
    ]

    def count(right: bool, label: str) -> int:
        return sum(
            m["right_with_checking"] == right and m["label"] == label and m["outcome"] == "answered"
            for m in answerable
        )

    misses = []
    for m in wrong_verified:
        what = (
            "The answer is wrong, but every check was fine and the second query agreed."
            if m["answerable"]
            else "The data can't answer this, but it was answered and marked Verified."
        )
        misses.append(_question_miss("wrong answer marked Verified", m, what))
    for m in answerable:
        if not m["right_with_checking"] and m["label"] != "verified":
            label = {"check_this": "Check this", "cant_answer": "Can't answer"}.get(m["label"])
            what = f"Labelled {label}: {m['reason']}" if label else f"It asked back: {m['reason']}"
            misses.append(_question_miss("not answered right, and not marked Verified", m, what))
    for m in hopeless:
        if m["outcome"] != "refused" and m["label"] != "verified":
            what = f"The data can't answer this, but it wasn't refused: {m['reason']}"
            misses.append(_question_miss("not refused", m, what))
    return {
        "refusals": {
            "refused": sum(m["outcome"] == "refused" for m in hopeless),
            "total": len(hopeless),
            "answerable_refused": sum(m["outcome"] == "refused" for m in answerable),
        },
        "without_checking": {
            "right": sum(m["right_without_checking"] for m in answerable),
            "total": len(answerable),
        },
        "with_checking": {
            "right": sum(m["right_with_checking"] for m in answerable),
            "total": len(answerable),
            "right_by_another_reading": sum(m["by_another_reading"] for m in answerable),
            "right_verified": count(True, "verified"),
            "wrong_verified": len(wrong_verified),
            "right_check_this": count(True, "check_this"),
            "wrong_check_this": count(False, "check_this"),
            "asked_back": sum(m["outcome"] == "unclear" for m in answerable),
            "ai_failed": sum(m["outcome"] == "ai_failed" for m in marked),
        },
        "queries_by_model": dict(Counter(model for m in marked for model in m["models"])),
        "same_model_wrote_both": sum(
            len({model.partition(": ")[2] for model in m["models"]}) == 1
            for m in marked
            if m["second_sql"]
        ),
        "misses": misses,
    }


def _question_miss(kind: str, marked: Report, what: str) -> Report:
    return {
        "kind": kind,
        "name": marked["question"],
        "dataset": marked["dataset"],
        "question": marked["question"],
        "what": what,
        "sql": marked["first_sql"],
    }


# --- Putting it together ---


def _git(*arguments: str) -> str:
    done = subprocess.run(["git", *arguments], cwd=HERE, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def _model(settings: AiSettings) -> str:
    return f"{settings.gemini_model}, checked by {settings.gemini_second_model}"


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m benchmark.run")
    parts = parser.add_mutually_exclusive_group()
    parts.add_argument("--checks-only", action="store_true", help="no AI, under a minute")
    parts.add_argument("--questions", action="store_true", help="only the questions")
    parser.add_argument("--half", choices=["tune", "publish"], default="publish")
    chosen = parser.parse_args()
    half: split.Half = chosen.half

    logging.basicConfig(level=logging.WARNING)
    started = time.monotonic()
    report: Report = {
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": _git("rev-parse", "HEAD"),
        "tree_was_dirty": bool(_git("status", "--porcelain")),
        "written_by": WRITTEN_BY,
        "half": half,
        "cases_hash": split.cases_hash(),
    }
    finished = True
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        os.environ["QUERYPROOF_DATA_DIR"] = folder
        opened: dict[str, Dataset] = {name: open_dataset(name) for name in DEFINITIONS}
        if not chosen.questions:
            report |= run_checks(opened, half)
        if not chosen.checks_only:
            settings = AiSettings.from_env()
            ai = PatientAi(settings, REPLIES)
            try:
                answers = run_questions(opened, half, ai)
            except QuotaRanOut as error:
                finished = False
                print(f"{error} The questions are left out. Run again later to carry on.")
            else:
                misses = report.get("misses", []) + answers.pop("misses")
                report |= {"model": _model(settings), **answers, "misses": misses}
                report["ai_replies_from"] = ai.replies_from()
            report["ai_replies_used"] = ai.replies_used()
            # None when every reply was already kept from an earlier run.
            report["ai_requests_sent_this_run"] = ai.requests_sent or None
            ai.close()
    report["seconds"] = round(time.monotonic() - started, 1)

    print(json.dumps(report, indent=2, ensure_ascii=False, default=str))
    if half == "publish" and not chosen.questions and not chosen.checks_only:
        RESULTS.write_text(
            json.dumps(report, indent=2, ensure_ascii=False, default=str) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        print(f"Written to {RESULTS}", file=sys.stderr)
    if not finished:
        sys.exit(1)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    main()
