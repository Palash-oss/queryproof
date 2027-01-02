"""The benchmark's own cases and scores. These say nothing about how well the product does."""

import json
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any, get_args

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))

from benchmark import run, split
from benchmark.cases import CORRECT, MISTAKES, QUESTIONS
from benchmark.score import holds, same_number
from benchmark.shapes import DEFINITIONS, Asked, Correct, DatasetName, Mistake
from benchmark.truth import csv_files, load
from queryproof import datasets, engine
from queryproof.models import CheckId, Column, Dataset, Result

type Opened = dict[str, Dataset]


@pytest.fixture(scope="module")
def opened(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Opened]:
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("QUERYPROOF_DATA_DIR", str(tmp_path_factory.mktemp("benchmark")))
        yield {name: run.open_dataset(name) for name in DEFINITIONS}


def _run(dataset: Dataset, sql: str) -> Result:
    with engine.connect(dataset) as db:
        return engine.run(db, sql)


def _table(*rows: list[Any]) -> Result:
    return Result(
        columns=[Column(name=f"c{i}", type="text") for i in range(len(rows[0]))], rows=list(rows)
    )


def test_the_counts_the_spec_asks_for() -> None:
    assert (len(MISTAKES), len(CORRECT), len(QUESTIONS)) == (60, 60, 100)
    assert sum(q.truth is None for q in QUESTIONS) == 20


def test_names_are_unique_and_everything_is_filled_in() -> None:
    for cases in (MISTAKES, CORRECT, QUESTIONS):
        assert max(Counter(case.name for case in cases).values()) == 1
    assert all(m.why and m.asks and m.sql for m in MISTAKES)
    # The cases were frozen before this check was added, so the published scores don't cover it.
    covered = {*get_args(CheckId.__value__)} - {"suspect_rows"}
    assert {m.expect for m in MISTAKES} == {None, *covered}
    assert {c.theme for c in CORRECT} == {None, *covered}
    assert {q.dataset for q in QUESTIONS} == set(get_args(DatasetName.__value__))


def test_the_data_loads_with_the_same_rows_and_names_as_plain_python(opened: Opened) -> None:
    for name, dataset in opened.items():
        tables = {table.name: table for table in datasets.describe(dataset)}
        plain = load(name).tables
        assert tables.keys() == plain.keys()
        for table, rows in plain.items():
            assert tables[table].row_count == len(rows)
            assert [column.name for column in tables[table].columns] == list(rows[0])


@pytest.mark.parametrize("case", MISTAKES, ids=lambda case: case.name)
def test_each_mistake_gives_its_wrong_number_and_not_the_truth(
    case: Mistake, opened: Opened
) -> None:
    if case.wrong is None or case.truth is None:
        assert case.expect == "only_reads"
        return
    data = load(case.dataset)
    wrong, truth = case.wrong(data), case.truth(data)
    result = _run(opened[case.dataset], case.sql)
    assert holds(result, wrong, partly=True), (wrong, result.rows[:5])
    assert wrong != truth or truth is None
    if truth is not None:
        assert not holds(result, truth), (truth, result.rows[:5])


@pytest.mark.parametrize("case", CORRECT, ids=lambda case: case.name)
def test_each_correct_query_gives_the_truth(case: Correct, opened: Opened) -> None:
    truth = case.truth(load(case.dataset))
    result = _run(opened[case.dataset], case.sql)
    assert holds(result, truth, partly=True), (truth, result.rows[:5])


def test_every_answerable_question_has_an_answer() -> None:
    for question in QUESTIONS:
        if question.truth is not None:
            answers = [work(load(question.dataset)) for work in (question.truth, *question.also)]
            assert all(answer not in (None, "", set(), {}) for answer in answers), question.name


def test_the_halves_are_equal_and_never_overlap() -> None:
    everything: list[list[Mistake | Correct | Asked]] = [[*MISTAKES], [*CORRECT], [*QUESTIONS]]
    for cases in everything:
        tune, publish = split.half(cases, "tune"), split.half(cases, "publish")
        assert len(tune) == len(publish) == len(cases) // 2
        assert not {c.name for c in tune} & {c.name for c in publish}


def test_the_scorer_accepts_fair_shapes() -> None:
    assert holds(_table([2328.6]), 2328.6)
    assert holds(_table(["Helena", "Holý", 49.62]), "Helena Holý")
    assert holds(_table(["2021-01-01", 5], ["2022-01-01", 6]), {"2021": 5, "2022": 6})
    assert holds(_table(["1997-01", 33], ["1997-02", 29]), {1: 33, 2: 29})
    assert holds(_table(["b"], ["a"]), {"a", "b"})
    assert same_number(3707, 3706.6986) and same_number(4.4, 4.4462) and same_number("8.49", 8.492)


def test_the_scorer_turns_away_wrong_answers() -> None:
    assert not holds(None, 5)
    assert not holds(_table([5], [6]), 5)
    assert not holds(_table(["Rock"], ["Jazz"]), "Jazz")
    assert not holds(_table(["a"]), {"a", "b"})
    assert not holds(_table(["a", 1], ["b", 2]), {"a": 2, "b": 1})
    assert not same_number(8, 8.49) and not same_number(18, 19) and not same_number(None, 0)


@pytest.mark.skipif(not run.RESULTS.exists(), reason="no benchmark has been published yet")
def test_the_published_results_match_the_frozen_cases_and_add_up() -> None:
    results = json.loads(run.RESULTS.read_text(encoding="utf-8"))
    assert results["cases_hash"] == split.cases_hash()
    assert results["half"] == "publish"
    planted, correct = results["planted_mistakes"], results["correct_queries"]
    assert planted["total"] == planted["caught"] + planted["only_not_checked"] + planted["missed"]
    assert planted["total"] == len(split.half(MISTAKES, "publish"))
    assert correct["total"] == len(split.half(CORRECT, "publish"))
    kinds = Counter(miss["kind"] for miss in results["misses"])
    assert kinds["missed mistake"] == planted["total"] - planted["caught"]
    assert kinds["false alarm"] == correct["false_alarms"]
    if "with_checking" in results:
        asked = split.half(QUESTIONS, "publish")
        refusable = sum(question.truth is None for question in asked)
        assert results["refusals"]["total"] == refusable
        assert results["with_checking"]["total"] == len(asked) - refusable
        assert results["without_checking"]["total"] == len(asked) - refusable
        assert kinds["wrong answer marked Verified"] == results["with_checking"]["wrong_verified"]


def test_the_data_stays_small() -> None:
    assert sum(path.stat().st_size for name in DEFINITIONS for path in csv_files(name)) < 2_000_000
