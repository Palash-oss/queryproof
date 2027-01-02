"""Repairs, through the API: add a messy file, press one button, and ask again."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

ROWS = "\n".join(f"{n},2026-01-{n:02},Mumbai,{100 + n}" for n in range(1, 29))
HEAD = "order_id,order_date,city,amount\n"
TRUE_TOTAL = sum(100 + n for n in range(1, 29))


def add(client: TestClient, text: str) -> dict[str, Any]:
    response = client.post("/api/datasets", files=[("files", ("sales.csv", text.encode()))])
    assert response.status_code == 200, response.text
    return dict(response.json())


def findings(client: TestClient, dataset_id: str) -> list[dict[str, Any]]:
    return list(client.get(f"/api/datasets/{dataset_id}/file-check").json())


def ask(client: TestClient, dataset_id: str, question: str) -> tuple[str, list[list[Any]]]:
    client.post("/api/answers", json={"dataset_id": dataset_id, "question": question})
    answer = client.get(f"/api/answers/{client.get('/api/answers').json()[0]['id']}").json()
    assert answer["question"] == question
    return answer["label"], answer["first"]["result"]["rows"]


@pytest.mark.parametrize(
    ("more", "kind", "done"),
    [
        ("\n3,2026-01-03,Mumbai,103", "repeated_rows", "Deleted 1 copied row from sales."),
        (f"\nTotal,,,{TRUE_TOTAL}", "total_row", "Deleted 1 total row from sales."),
    ],
)
def test_deleting_rows_makes_the_total_right(
    client: TestClient, more: str, kind: str, done: str
) -> None:
    made = add(client, HEAD + ROWS + more)
    assert ask(client, made["id"], "total amount")[0] == "check_this"
    [found] = [f for f in findings(client, made["id"]) if f["kind"] == kind]
    assert found["repair"]

    url = f"/api/datasets/{made['id']}/repairs"
    wanted = {"kind": kind, "table": "sales", "column": None}
    repaired = client.post(url, json=wanted)

    assert repaired.status_code == 200, repaired.text
    assert repaired.json()["notes"][-1] == done
    assert repaired.json()["tables"][0]["row_count"] == 28
    assert kind not in [f["kind"] for f in findings(client, made["id"])]
    assert ask(client, made["id"], "total amount") == ("verified", [[TRUE_TOTAL]])
    assert client.post(url, json=wanted).json()["code"] == "nothing_to_repair"


@pytest.mark.parametrize(
    ("more", "kind", "column", "question", "rows"),
    [
        (
            "\n29,2026-01-29,mumbai,50\n30,2026-01-30,Mumbai ,50",
            "mixed_spelling",
            "city",
            "total amount by city",
            [["Mumbai", TRUE_TOTAL + 100]],
        ),
        (
            "\n29,2026-01-29,Mumbay,50",
            "misspelling",
            "city",
            "total amount by city",
            [["Mumbai", TRUE_TOTAL + 50]],
        ),
        (
            "\n29,2026-01-29,Mumbai,N/A",
            "text_among_numbers",
            "amount",
            "total amount",
            [[TRUE_TOTAL]],
        ),
        (
            "\n29,2026-01-29,Mumbai,99999999",
            "unusual_values",
            "amount",
            "total amount",
            [[TRUE_TOTAL]],
        ),
        (
            "\n29,31/01/2026,Mumbai,50\n30,02/02/2026,Mumbai,70",
            "mixed_dates",
            "order_date",
            "total amount in February",
            [[70]],
        ),
    ],
)
def test_repairing_a_column(
    client: TestClient, more: str, kind: str, column: str, question: str, rows: list[list[Any]]
) -> None:
    made = add(client, HEAD + ROWS + more)
    found = next(f for f in findings(client, made["id"]) if f["kind"] == kind)
    assert (found["column"], bool(found["repair"])) == (column, True)

    repaired = client.post(
        f"/api/datasets/{made['id']}/repairs",
        json={"kind": kind, "table": "sales", "column": column},
    )

    assert repaired.status_code == 200, repaired.text
    assert kind not in [f["kind"] for f in findings(client, made["id"])]
    label, answer = ask(client, made["id"], question)
    assert answer == rows
    # A value that became blank is still missing, so the total must not be called Verified.
    if kind in ("text_among_numbers", "unusual_values"):
        assert label == "check_this"


def test_dates_that_could_mean_two_days_have_no_repair(client: TestClient) -> None:
    made = add(client, HEAD + ROWS + "\n29,05/01/2026,Mumbai,50")

    found = next(f for f in findings(client, made["id"]) if f["kind"] == "mixed_dates")
    assert found["repair"] is None
    assert "two different days" in found["finding"]


def test_blanks_have_no_repair(client: TestClient) -> None:
    made = add(client, HEAD + ROWS + "\n29,2026-01-29,Mumbai,")

    [found] = findings(client, made["id"])
    assert (found["kind"], found["repair"]) == ("blanks", None)


def test_only_the_owner_can_repair_and_never_the_sample_shop(client: TestClient) -> None:
    made = add(client, HEAD + ROWS + "\n3,2026-01-03,Mumbai,103")
    wanted = {"kind": "repeated_rows", "table": "sales", "column": None}

    stranger = TestClient(client.app)
    assert stranger.post(f"/api/datasets/{made['id']}/repairs", json=wanted).status_code == 404
    assert client.post("/api/datasets/sample/repairs", json=wanted).status_code == 403


def test_title_lines_above_the_headings_are_skipped(client: TestClient) -> None:
    made = add(client, "My Shop Report,,\nJanuary 2026,,\n\nProduct,City,Amount\nRice,Pune,100\n")

    assert [c["name"] for c in made["tables"][0]["columns"]] == ["product", "city", "amount"]
    assert made["tables"][0]["row_count"] == 1
    assert "like a title" in made["notes"][0]


def test_a_column_that_held_the_word_total_can_be_added_up_again(client: TestClient) -> None:
    made = add(
        client, "qty,day,amount\n2,2026-01-01,10\n3,2026-01-02,20\n4,2026-01-03,40\nTotal,,70"
    )
    wanted = {"kind": "total_row", "table": "sales", "column": None}

    repaired = client.post(f"/api/datasets/{made['id']}/repairs", json=wanted).json()

    assert [c["type"] for c in repaired["tables"][0]["columns"]] == ["number", "date", "number"]
    assert ask(client, made["id"], "total qty") == ("verified", [[9]])


MESSY = "Order ID,City,Amount\n1,Mumbai,1000\n2,Pune,2000\n2,Pune,2000\n3,mumbai,500\n"


def test_a_total_row_has_one_button_and_it_cannot_be_hidden(client: TestClient) -> None:
    """Making its "Total" blank once left the row in, and the wrong total was called Verified."""
    made = add(client, MESSY + "Total,,5500")
    url = f"/api/datasets/{made['id']}/repairs"

    found = [f["kind"] for f in findings(client, made["id"])]
    assert found == ["total_row", "repeated_rows", "mixed_spelling"]
    blank = {"kind": "text_among_numbers", "table": "sales", "column": "order_id"}
    assert client.post(url, json=blank).json()["code"] == "nothing_to_repair"

    for kind, column in (("repeated_rows", None), ("mixed_spelling", "city"), ("total_row", None)):
        assert ask(client, made["id"], "total amount")[0] == "check_this"
        sent = client.post(url, json={"kind": kind, "table": "sales", "column": column})
        assert sent.status_code == 200, sent.text
    assert ask(client, made["id"], "total amount") == ("verified", [[3500]])


def test_an_amount_with_nothing_beside_it_is_never_verified(client: TestClient) -> None:
    made = add(client, MESSY + ",,7777")

    assert "total_row" in [f["kind"] for f in findings(client, made["id"])]
    assert ask(client, made["id"], "total amount")[0] == "check_this"
