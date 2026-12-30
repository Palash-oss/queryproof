import time
from datetime import date

import pytest
from conftest import MakeDataset

from queryproof import datasets, engine
from queryproof.file_check import check_files
from queryproof.models import Dataset, FileFinding
from queryproof.samples import PRACTICE_KEY

TODAY = date(2026, 6, 15)


def evidence(dataset: Dataset, finding: FileFinding) -> list[list[object]]:
    with engine.connect(dataset) as db:
        return [list(row) for row in engine.run(db, finding.evidence_sql).rows]


def only(dataset: Dataset) -> tuple[str, str, list[list[object]]]:
    """The one finding: its kind, its sentence and its rows."""
    [finding] = check_files(dataset, today=TODAY)
    return finding.kind, finding.finding, evidence(dataset, finding)


def test_practice_files_give_exactly_the_answer_key(practice: Dataset) -> None:
    findings = check_files(practice)

    assert [(f.kind, f.table, f.column, f.counts["rows"]) for f in findings] == [
        (e.kind, e.table, e.column, e.rows) for e in PRACTICE_KEY.findings
    ]
    assert [f.finding for f in findings] == [
        "“Mumbai” and “mumbai” in city will be treated as different.",
        "1 row has nothing in amount. Totals and averages skip it.",
        "1 row has a value in order_id that isn't in practice_orders. Joining the two drops it.",
    ]
    assert [evidence(practice, f) for f in findings] == [
        [["Mumbai", 3], ["mumbai", 1]],
        [[7, "Farah", "Delhi", None, "2026-01-20"]],
        [[11, 99, 400]],
    ]


def test_the_sample_shop_has_one_finding(sample: Dataset) -> None:
    assert only(sample)[:2] == (
        "mixed_spelling",
        "“Mumbai” and “mumbai” in city will be treated as different.",
    )


@pytest.mark.parametrize(
    ("text", "kind", "sentence", "rows"),
    [
        (
            "a,b\n1,x\n1,x\n2,x",
            "repeated_rows",
            "1 row is an exact copy of another row. They would be added up more than once.",
            [[2, 1, "x"]],
        ),
        (
            "a,b\n1,\n1,\n1,\n2,x\n2,x",
            "repeated_rows",
            "3 rows are exact copies of another row. They would be added up more than once.",
            [[3, 1, None], [2, 2, "x"]],
        ),
        (
            "a\n5\n",
            "",
            "",
            [],
        ),
    ],
)
def test_repeated_rows(
    make: MakeDataset, text: str, kind: str, sentence: str, rows: list[list[object]]
) -> None:
    made = make(t=text)
    found = [f for f in check_files(made, today=TODAY) if f.kind != "blanks"]

    assert [(f.kind, f.finding) for f in found] == ([(kind, sentence)] if kind else [])
    assert [evidence(made, f) for f in found] == ([rows] if kind else [])


def numbered(ids: list[int]) -> str:
    return "order_id,row\n" + "\n".join(f"{value},{row}" for row, value in enumerate(ids))


def test_repeated_id(make: MakeDataset) -> None:
    kind, sentence, rows = only(make(t=numbered([*range(1, 20), 5])))

    assert kind == "repeated_id"
    assert sentence == (
        "Most values in order_id appear once, but 1 row repeats one that's already used."
    )
    assert rows == [[5, 4], [5, 19]]


@pytest.mark.parametrize("ids", [list(range(20)), [*range(1, 10), 5], [n % 4 for n in range(20)]])
def test_ids_that_are_unique_or_often_repeat_are_fine(make: MakeDataset, ids: list[int]) -> None:
    # Ten rows with nine values is exactly 90%, and the rule needs more than that.
    assert check_files(make(t=numbered(ids)), today=TODAY) == []


def test_a_repeated_number_that_is_not_an_id_is_fine(make: MakeDataset) -> None:
    text = numbered([*range(1, 20), 5]).replace("order_id", "price")

    assert check_files(make(t=text), today=TODAY) == []


def test_blanks(make: MakeDataset) -> None:
    assert only(make(t="a,b\n1,\n2,x\n3,"))[1:] == (
        "2 rows have nothing in b.",
        [[1, None], [3, None]],
    )


def test_a_column_that_is_all_blank(make: MakeDataset) -> None:
    assert only(make(t="a,b\n1,\n2,"))[1] == "Every row is blank in b."


def test_mixed_spelling(make: MakeDataset) -> None:
    kind, sentence, rows = only(make(t="city\nPune\npune\n Pune\nDelhi"))

    assert kind == "mixed_spelling"
    assert sentence == "“ Pune”, “Pune” and “pune” in city will be treated as different."
    assert rows == [[" Pune", 1], ["Pune", 1], ["pune", 1]]


def test_many_mixed_spellings_are_shortened(make: MakeDataset) -> None:
    text = "city\n" + "\n".join(f"{c}x\n{c}X" for c in "abcde")

    assert ", and 2 more values, in city" in only(make(t=text))[1]


def test_text_among_numbers(make: MakeDataset) -> None:
    kind, sentence, rows = only(make(t="v\n5\n₹1200\nn/a\n7"))

    assert (kind, rows) == ("text_among_numbers", [["n/a"]])
    assert sentence == (
        "1 row has text in v instead of a number, so this column can't be added up."
    )


@pytest.mark.parametrize("text", ["v\n1\n2\n3\nx\ny", "v\na\nb\nc", "v\n1\n2\n3", "v\n007\n008"])
def test_columns_of_mostly_text_or_only_numbers_are_fine(make: MakeDataset, text: str) -> None:
    # Three numbers in five rows is exactly 60%, and the rule needs more than that.
    assert check_files(make(t=text), today=TODAY) == []


def listed(values: list[int], name: str = "price") -> str:
    return f"{name},row\n" + "\n".join(f"{value},{row}" for row, value in enumerate(values))


def test_unusual_values(make: MakeDataset) -> None:
    kind, sentence, rows = only(make(t=listed([*range(10, 21), 9000, -9000])))

    assert (kind, rows) == ("unusual_values", [[9000, 11], [-9000, 12]])
    assert sentence == ("2 values in price are very far from the rest. Check for typing mistakes.")


@pytest.mark.parametrize(
    "text",
    [
        listed([*range(10, 20), 9000]),  # Eleven rows are too few to say.
        listed([*range(10, 22), 40]),  # Far, but not four middle spreads away.
        listed([5] * 12 + [9000]),  # No middle spread at all.
        listed([*range(10, 21), 9000, -9000], "order_id"),  # Ids aren't amounts.
    ],
)
def test_values_that_are_not_called_unusual(make: MakeDataset, text: str) -> None:
    assert check_files(make(t=text), today=TODAY) == []


def test_future_dates(make: MakeDataset) -> None:
    kind, sentence, rows = only(make(t="d\n2026-06-15\n2026-06-16"))

    assert (kind, rows) == ("future_dates", [["2026-06-16"]])
    assert sentence == "1 row has a date after today in d."


def test_today_is_not_the_future(make: MakeDataset) -> None:
    assert check_files(make(t="d\n2026-06-15 23:59\n2026-06-14 08:00"), today=TODAY) == []


def test_no_match(make: MakeDataset) -> None:
    made = make(customers="id\n1\n2", orders="customer_id,total\n1,5\n8,6\n9,7\n,8")
    found = [f for f in check_files(made, today=TODAY) if f.kind != "blanks"]

    assert [f.finding for f in found] == [
        "2 rows have a value in customer_id that isn't in customers. Joining the two drops them."
    ]
    assert evidence(made, found[0]) == [[8, 6], [9, 7]]


def test_ids_that_all_match_are_fine(make: MakeDataset) -> None:
    made = make(customers="id\n1\n2", orders="customer_id,total\n1,5\n2,6")

    assert check_files(made, today=TODAY) == []


def test_odd_names_and_values_are_safe(make: MakeDataset) -> None:
    made = make(t='शहर,it\'s\nO\'Brien,1\no\'brien,2\n"x""y",')

    assert [f.kind for f in check_files(made, today=TODAY)] == ["mixed_spelling", "blanks"]
    assert all(evidence(made, f) for f in check_files(made, today=TODAY))


def test_a_hundred_thousand_rows_finish_quickly(make: MakeDataset) -> None:
    lines = ["Order ID,Customer,City,Amount,Order Date"]
    lines += [
        f"{n},Name {n},City {n % 50},{n % 900},2026-03-{n % 28 + 1:02}" for n in range(100_000)
    ]
    made = make(orders="\n".join(lines))
    started = time.perf_counter()

    assert check_files(made, today=TODAY) == []
    assert time.perf_counter() - started < 5
    assert datasets.describe(made)[0].row_count == 100_000
