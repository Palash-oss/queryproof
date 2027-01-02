"""The HTTP API as a browser meets it. docs/CONTRACT.md is what these check."""

import json
import logging
import re
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from httpx import Response

from queryproof import api, datasets, samples
from queryproof.ai import Ai, AiSettings, Written, WrittenQuery
from queryproof.api import create_app
from queryproof.library import Library
from queryproof.limits import Limit, Limits

SQL = "SELECT SUM(o.total) AS sales FROM orders o WHERE o.status <> 'cancelled'"
TOTAL_SALES = {"dataset_id": "sample", "question": "What are our total sales?"}
MY_SQL = {"dataset_id": "sample", "sql": SQL}
SHOP = b"id,city,amount\n1,Mumbai,10\n2,Zanzibarville,20\n3,Pune,30\n"
PARTS = b"part_id,part_name\n1,Bolt\n2,Nut\n"


class WritingAi(Ai):
    """Always writes the same query."""

    def __init__(self, sql: str = SQL) -> None:
        super().__init__(AiSettings(gemini_key="fake"))
        self.sql = sql
        self.calls = 0

    def write_query(self, *args: Any, **kwargs: Any) -> Written:
        self.calls += 1
        return Written(WrittenQuery(kind="query", sql=self.sql), "fake-model")

    write_second_query = write_query


type Start = Callable[..., TestClient]


@pytest.fixture
def start() -> Iterator[Start]:
    """Starts the app. Each client is its own browser, with its own cookies."""
    opened: list[TestClient] = []

    def start_app(**options: Any) -> TestClient:
        client = TestClient(create_app(**options))
        client.__enter__()
        opened.append(client)
        return client

    yield start_app
    for client in opened:
        client.__exit__(None, None, None)


@pytest.fixture
def client(start: Start) -> TestClient:
    return start()


@pytest.fixture
def other(client: TestClient) -> TestClient:
    """Someone else, on the same site."""
    return TestClient(client.app)


def assert_error(response: Response, status: int, code: str) -> None:
    body = response.json()
    assert response.status_code == status, body
    assert set(body) == {"code", "message", "fix"}
    assert body["code"] == code
    assert body["message"] and body["fix"]


def events(response: Response) -> list[tuple[str, Any]]:
    assert response.status_code == 200, response.text
    found = []
    for block in response.text.strip().split("\n\n"):
        name, data = block.split("\n")
        found.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return found


def ask(client: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    name, data = events(client.post("/api/answers", json=body))[-1]
    assert name == "done", data
    assert isinstance(data, dict)
    return data


def upload(client: TestClient, *files: tuple[str, bytes]) -> dict[str, Any]:
    sent = [("files", file) for file in files or (("shop.csv", SHOP),)]
    response = client.post("/api/datasets", files=sent)
    assert response.status_code == 200, response.text
    data = response.json()
    assert isinstance(data, dict)
    return data


# Answers


def test_the_stream_of_a_sample_question(client: TestClient) -> None:
    response = client.post("/api/answers", json=TOTAL_SALES)
    found = events(response)

    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"
    steps = [name for name, _ in found if name != "reading"]
    assert found[0][0] == "reading"
    assert steps == ["query", "checks", "correction", "second", "done"]
    done = found[-1][1]
    assert set(done) == {
        *("id", "dataset_id", "dataset_name", "currency", "kind", "question", "written_by"),
        *("outcome", "first", "second", "label", "reason", "ask", "choices", "add", "model"),
        *("ms", "created_at", "understood"),
    }
    assert done["label"] == "verified"
    assert done["first"]["correction"]["inspection"]["result"]["rows"] == [[832054]]


def test_evidence_queries_stay_on_the_server_but_their_rows_can_be_read(
    client: TestClient,
) -> None:
    response = client.post("/api/answers", json=TOTAL_SALES)
    assert "evidence_sql" not in response.text
    done = events(response)[-1][1]
    states = {check["id"]: check for check in done["first"]["checks"]}
    assert states["counted_twice"]["has_evidence"] is True

    url = f"/api/answers/{done['id']}/evidence/counted_twice"
    first = client.get(url, params={"limit": 2}).json()
    second = client.get(url, params={"limit": 2, "offset": 2}).json()
    assert len(first["rows"]) == len(second["rows"]) == 2
    assert first["rows"] != second["rows"]
    assert first["truncated"] is True

    assert_error(client.get(f"/api/answers/{done['id']}/evidence/only_reads"), 404, "no_evidence")
    assert_error(client.get(f"/api/answers/{done['id']}/evidence/nope"), 422, "invalid_request")
    assert_error(client.get(url, params={"limit": 5000}), 422, "invalid_request")


def test_history_and_reopening(client: TestClient, other: TestClient) -> None:
    done = ask(client, MY_SQL)
    ask(client, TOTAL_SALES)
    history = client.get("/api/answers").json()

    assert [entry["question"] for entry in history] == [TOTAL_SALES["question"], None]
    assert set(history[0]) == {
        *("id", "dataset_id", "dataset_name", "question", "sql", "label", "created_at"),
    }
    assert client.get(f"/api/answers/{done['id']}").json() == done

    assert other.get("/api/answers").json() == []
    theirs = other.get(f"/api/answers/{done['id']}")
    unknown = other.get("/api/answers/00000000-0000-0000-0000-000000000000")
    assert_error(theirs, 404, "answer_not_found")
    assert theirs.content == unknown.content
    assert_error(
        other.get(f"/api/answers/{done['id']}/evidence/counted_twice"), 404, "answer_not_found"
    )


def test_the_unclear_question_and_its_choice(client: TestClient) -> None:
    body = {"dataset_id": "sample", "question": "Who are our best customers?"}
    unclear = ask(client, body)
    assert (unclear["outcome"], unclear["label"]) == ("unclear", None)
    assert ask(client, body | {"choice": unclear["choices"][0]})["outcome"] == "answered"


def test_a_question_without_ai_ends_in_an_error_event(client: TestClient) -> None:
    body = {"dataset_id": "sample", "question": "Who won the league?"}
    found = events(client.post("/api/answers", json=body))

    assert [name for name, _ in found] == ["reading", "error"]
    assert found[-1][1]["code"] == "ai_unavailable"
    assert "isn't connected" in found[-1][1]["message"]
    assert client.get("/api/status").json() == {
        "ai_available": False,
        "build_commit": None,
        "max_upload_bytes": 24 * 1024 * 1024,
    }
    assert ask(client, MY_SQL)["label"] == "checks_passed"


def test_a_common_question_is_answered_without_ai(client: TestClient) -> None:
    body = {"dataset_id": "sample", "question": "How many orders were cancelled?"}
    done = ask(client, body)

    assert (done["kind"], done["written_by"], done["model"]) == ("question", "rules", None)
    assert done["understood"] == "Number of orders, where status is cancelled"
    assert (done["outcome"], done["label"]) == ("answered", "verified")
    assert client.get(f"/api/answers/{done['id']}").json() == done


def test_without_ai_close_questions_are_offered_and_can_be_picked(client: TestClient) -> None:
    body = {"dataset_id": "sample", "question": "How many customers live in Pune?"}
    unclear = ask(client, body)

    assert (unclear["outcome"], unclear["written_by"]) == ("unclear", "rules")
    assert (unclear["label"], unclear["understood"]) == (None, None)
    assert "without the AI" in unclear["ask"]
    assert "Number of customers, where city is Pune" in unclear["choices"]
    for choice in unclear["choices"]:
        picked = ask(client, body | {"choice": choice})
        assert (picked["outcome"], picked["understood"]) == ("answered", choice)
        assert picked["question"] == body["question"]


def test_a_refused_key_shows_in_the_status_and_costs_no_ai_questions(
    start: Start, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent = []

    def refuse(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(400, json={"error": {"message": "API key not valid. sk-1"}})

    ai = Ai(AiSettings(gemini_key="sk-1"), transport=httpx.MockTransport(refuse))
    limits = Limits(per_session=(Limit("ai_question", 1, 60),), per_ip=())
    client = start(ai=ai, limits=limits)
    assert client.get("/api/status").json()["ai_available"] is True

    body = {"dataset_id": "sample", "question": "Who won the league?"}
    for _ in range(3):
        response = client.post("/api/answers", json=body)
        assert events(response)[-1][1]["code"] == "ai_unavailable"
        assert "sk-1" not in response.text
    assert len(sent) == 1
    assert client.get("/api/status").json()["ai_available"] is False
    assert ask(client, body | {"question": "sales by city please"})["written_by"] == "rules"


def test_a_question_with_ai(start: Start) -> None:
    client = start(ai=WritingAi())
    done = ask(client, {"dataset_id": "sample", "question": "How much money came in?"})

    assert (done["written_by"], done["model"]) == ("ai", "fake-model")
    assert client.get("/api/status").json()["ai_available"] is True


def test_the_daily_ai_cap(start: Start, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_DAILY_LIMIT", "2")
    body = {"dataset_id": "sample", "question": "How much money came in?"}
    ask(start(ai=WritingAi()), body)

    ai = WritingAi()
    restarted = start(ai=ai)
    assert_error(restarted.post("/api/answers", json=body), 429, "ai_limit_reached")
    close = ask(restarted, body | {"question": "Profit by city"})
    assert (close["outcome"], close["written_by"]) == ("unclear", "rules")
    assert ai.calls == 0
    assert ask(restarted, TOTAL_SALES)["label"] == "verified"


def test_limits_for_a_session_and_an_address(start: Start) -> None:
    limits = Limits(per_session=(Limit("answer", 1, 60),), per_ip=(Limit("answer", 2, 60),))
    client = start(limits=limits)
    ask(client, MY_SQL)
    assert_error(client.post("/api/answers", json=MY_SQL), 429, "too_many_requests")

    ask(TestClient(client.app), MY_SQL)
    another_cookie = TestClient(client.app)
    assert_error(another_cookie.post("/api/answers", json=MY_SQL), 429, "too_many_requests")
    assert client.get("/api/datasets").status_code == 200


def test_an_unexpected_failure_ends_the_stream_with_an_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def fail(*args: Any) -> None:
        raise RuntimeError("private detail")

    monkeypatch.setattr("queryproof.answerer.checker.inspect", fail)
    response = client.post("/api/answers", json=MY_SQL)

    assert events(response)[-1][0] == "error"
    assert events(response)[-1][1]["code"] == "internal_error"
    assert "private detail" not in response.text + caplog.text
    assert "RuntimeError" in caplog.text


def test_an_unexpected_failure_elsewhere(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def fail(*args: Any) -> None:
        raise RuntimeError("private detail")

    monkeypatch.setattr(datasets, "preview", fail)
    response = client.get("/api/datasets/sample/preview/orders")

    assert_error(response, 500, "internal_error")
    assert "private detail" not in response.text + caplog.text
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize(
    "body",
    [
        "{}",
        "not json",
        '{"dataset_id": "sample"}',
        '{"dataset_id": "sample", "question": 5}',
        '{"dataset_id": "sample", "question": "a", "sql": "SELECT 1"}',
        '{"dataset_id": "sample", "question": "   "}',
        '{"dataset_id": "sample", "sql": "SELECT \\u0000"}',
        json.dumps({"dataset_id": "sample", "question": "a" * 501}),
    ],
)
def test_malformed_requests(client: TestClient, body: str) -> None:
    response = client.post(
        "/api/answers", content=body, headers={"content-type": "application/json"}
    )

    assert_error(response, 422, "invalid_request")


# Datasets


def test_the_sample_shop_comes_first(client: TestClient) -> None:
    mine = upload(client)
    listed = client.get("/api/datasets").json()

    assert [entry["id"] for entry in listed] == ["sample", mine["id"]]
    assert set(listed[0]) == {
        *("id", "name", "currency", "tables", "links", "definitions", "delete_at", "notes"),
    }
    assert listed[0]["delete_at"] is None
    assert listed[0]["definitions"][0]["word"] == "sales"
    assert listed[1] == mine == client.get(f"/api/datasets/{mine['id']}").json()


def test_a_dataset_says_when_it_goes(client: TestClient) -> None:
    left = datetime.fromisoformat(upload(client)["delete_at"]) - datetime.now(UTC)

    assert timedelta(hours=23, minutes=59) < left <= timedelta(hours=24)


def test_uploading_adding_asking_and_deleting(client: TestClient, data_dir: Path) -> None:
    mine = upload(client)
    url = f"/api/datasets/{mine['id']}"
    table = mine["tables"][0]["name"]
    added = client.post(f"{url}/files", files=[("files", ("parts.csv", PARTS))]).json()
    assert [t["row_count"] for t in added["tables"]] == [3, 2]
    assert added["delete_at"] == mine["delete_at"]

    assert len(client.get(f"{url}/preview/{table}").json()["rows"]) == 3
    profile = client.get(f"{url}/columns/{table}/amount").json()
    assert (profile["lowest"], profile["highest"], profile["blanks"]) == (10, 30, 0)
    done = ask(client, {"dataset_id": mine["id"], "sql": f"SELECT SUM(amount) AS n FROM {table}"})
    assert done["first"]["result"]["rows"] == [[60]]

    folder = data_dir / mine["id"]
    assert folder.exists()
    assert client.delete(url).status_code == 204
    assert not folder.exists()
    assert_error(client.get(url), 404, "dataset_not_found")
    assert_error(client.delete(url), 404, "dataset_not_found")
    assert_error(client.get(f"/api/answers/{done['id']}"), 404, "answer_not_found")
    assert client.get("/api/answers").json() == []


def test_someone_elses_dataset_looks_like_it_does_not_exist(
    client: TestClient, other: TestClient
) -> None:
    mine = upload(client)
    table = mine["tables"][0]["name"]
    unknown = "00000000-0000-0000-0000-000000000000"

    def try_everything(dataset_id: str) -> list[tuple[int, bytes]]:
        url = f"/api/datasets/{dataset_id}"
        body = {"dataset_id": dataset_id, "sql": f"SELECT COUNT(*) FROM {table}"}
        responses = [
            other.get(url),
            other.get(f"{url}/preview/{table}"),
            other.get(f"{url}/columns/{table}/amount"),
            other.get(f"{url}/file-check"),
            other.get(f"{url}/file-check/0/evidence"),
            other.get(f"{url}/questions"),
            other.get(f"{url}/menus"),
            other.get(f"{url}/ai-message"),
            other.put(f"{url}/definitions", json=[]),
            other.post(f"{url}/files", files=[("files", ("a.csv", PARTS))]),
            other.post("/api/answers", json=body),
            other.delete(url),
        ]
        return [(response.status_code, response.content) for response in responses]

    theirs = try_everything(mine["id"])
    assert {status for status, _ in theirs} == {404}
    assert theirs == try_everything(unknown)
    assert [entry["id"] for entry in other.get("/api/datasets").json()] == ["sample"]
    assert client.get(f"/api/datasets/{mine['id']}").status_code == 200


def test_after_24_hours_a_dataset_is_gone_with_its_answers(
    client: TestClient, data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened, swept = upload(client), upload(client, ("parts.csv", PARTS))
    answer = ask(client, {"dataset_id": opened["id"], "sql": "SELECT 1 AS one"})
    library: Library = _library(client)
    now = datetime.now(UTC)
    monkeypatch.setattr(library._records, "_now", lambda: now + timedelta(hours=24, seconds=1))

    assert_error(client.get(f"/api/datasets/{opened['id']}"), 404, "dataset_not_found")
    assert not (data_dir / opened["id"]).exists()
    assert_error(client.get(f"/api/answers/{answer['id']}"), 404, "answer_not_found")

    assert (data_dir / swept["id"]).exists()
    library.sweep()
    assert not (data_dir / swept["id"]).exists()


def _library(client: TestClient) -> Library:
    """The app's own library, reached through one of its routes."""
    for route in client.app.routes:  # type: ignore[attr-defined]
        for cell in getattr(getattr(route, "endpoint", None), "__closure__", None) or ():
            if isinstance(cell.cell_contents, Library):
                return cell.cell_contents
    raise AssertionError("no library")


def test_a_dataset_whose_file_was_lost_is_not_found(client: TestClient, data_dir: Path) -> None:
    mine = upload(client)
    for file in (data_dir / mine["id"]).iterdir():
        file.unlink()

    assert [entry["id"] for entry in client.get("/api/datasets").json()] == ["sample"]
    assert_error(client.get(f"/api/datasets/{mine['id']}"), 404, "dataset_not_found")


def test_the_sample_shop_cannot_be_deleted_or_added_to(client: TestClient) -> None:
    assert_error(client.delete("/api/datasets/sample"), 403, "sample_is_fixed")
    sent = [("files", ("parts.csv", PARTS))]
    response = client.post("/api/datasets/sample/files", files=sent)
    assert_error(response, 403, "sample_is_fixed")


def test_bad_uploads(client: TestClient) -> None:
    empty = client.post("/api/datasets", files=[("files", ("empty.csv", b""))])
    assert_error(empty, 422, "bad_file")
    assert_error(client.post("/api/datasets"), 422, "no_files")
    wrong_name = client.post("/api/datasets", files=[("other", ("a.csv", SHOP))])
    assert_error(wrong_name, 422, "no_files")
    assert_error(client.post("/api/datasets", json={}), 422, "no_files")


@pytest.mark.parametrize("says_length", [True, False])
def test_an_upload_that_is_too_big_is_stopped_while_reading(
    start: Start, monkeypatch: pytest.MonkeyPatch, says_length: bool
) -> None:
    monkeypatch.setattr(api, "MEGABYTE", 1000)
    monkeypatch.setenv("MAX_UPLOAD_MB", "100")
    client = start()
    head = (
        b'--x\r\nContent-Disposition: form-data; name="files"; filename="a.csv"\r\n'
        b"Content-Type: text/csv\r\n\r\n"
    )
    sent = 0

    def body() -> Iterator[bytes]:
        nonlocal sent
        yield head
        for _ in range(1000):
            sent += 1
            yield b"x" * 10_000

    headers = {"content-type": "multipart/form-data; boundary=x"}
    content: Any = head + b"x" * 200_000 if says_length else body()
    response = client.post("/api/datasets", content=content, headers=headers)

    assert_error(response, 413, "too_large")


def test_other_requests_have_a_small_limit(client: TestClient) -> None:
    body = {"dataset_id": "sample", "sql": "x" * 2_000_000}

    assert_error(client.post("/api/answers", json=body), 413, "too_large")


def test_the_practice_files(client: TestClient) -> None:
    made = client.post("/api/datasets/practice").json()
    assert len(made["tables"]) == 2

    name = samples.PRACTICE_FILE_NAMES[0]
    download = client.get(f"/api/practice/{name}")
    assert download.content == samples.practice_file(name)
    assert name in download.headers["content-disposition"]
    assert_error(client.get("/api/practice/secrets.csv"), 404, "not_found")

    url = f"/api/datasets/{made['id']}/file-check"
    findings = client.get(url).json()
    assert findings and all("evidence_sql" not in finding for finding in findings)
    assert client.get(f"{url}/0/evidence", params={"limit": 3}).json()["rows"]
    assert_error(client.get(f"{url}/999/evidence"), 404, "no_evidence")


def test_questions_and_menus(client: TestClient) -> None:
    texts = [entry["question"] for entry in client.get("/api/datasets/sample/questions").json()]
    assert texts == samples.suggested_questions()

    made = client.post("/api/datasets/practice").json()
    own = client.get(f"/api/datasets/{made['id']}/questions").json()
    assert own
    for entry in own:  # No AI is connected here, so these come from the menus.
        answered = ask(client, {"dataset_id": made["id"], "question": entry["question"]})
        assert (answered["question"], answered["written_by"]) == (entry["question"], "menu")

    options = client.get("/api/datasets/sample/menus").json()
    assert {measure["how"] for measure in options["measures"]} == {"total", "average", "count"}
    choice = {"how": "total", "table": "orders", "column": "total", "group": None, "filter": None}
    assert ask(client, {"dataset_id": "sample", "build": choice})["kind"] == "menu"
    bad = client.post(
        "/api/answers", json={"dataset_id": "sample", "build": choice | {"column": "nope"}}
    )
    assert events(bad)[-1][1]["code"] == "bad_choice"


def test_definitions_belong_to_one_session(client: TestClient, other: TestClient) -> None:
    url = "/api/datasets/sample/definitions"
    saved = client.get("/api/datasets/sample").json()["definitions"]
    off = [saved[0] | {"on": False}]
    assert client.put(url, json=off).json() == off

    assert client.get("/api/datasets/sample").json()["definitions"] == off
    assert other.get("/api/datasets/sample").json()["definitions"] == saved
    all_orders = {"dataset_id": "sample", "sql": "SELECT SUM(total) AS sales FROM orders"}
    assert ask(client, all_orders)["label"] == "checks_passed"
    assert ask(other, all_orders)["label"] == "check_this"


def test_bad_definitions(client: TestClient) -> None:
    url = "/api/datasets/sample/definitions"
    good = client.get("/api/datasets/sample").json()["definitions"][0]
    for bad in (
        [good, good],
        [good | {"column": "nope"}],
        [good | {"table": "nope"}],
        [good | {"word": " "}],
        [good | {"rule": good["rule"] | {"value": "x" * 300}}],
        [good | {"id": str(n)} for n in range(21)],
    ):
        assert_error(client.put(url, json=bad), 422, "bad_definition")
    rule = good["rule"] | {"op": "; DROP"}
    assert_error(client.put(url, json=[good | {"rule": rule}]), 422, "invalid_request")


def test_the_ai_message_holds_no_cell_values(client: TestClient) -> None:
    mine = upload(client)
    url = f"/api/datasets/{mine['id']}/ai-message"
    message = client.get(url, params={"question": "Total by city?"}).json()["message"]

    assert "Total by city?" in message and "amount (number)" in message
    assert not any(value in message for value in ("Mumbai", "Zanzibarville", "Pune"))


def test_unknown_columns(client: TestClient) -> None:
    for path in ("preview/nope", "columns/orders/nope", "columns/nope/total"):
        assert_error(client.get(f"/api/datasets/sample/{path}"), 404, "column_not_found")


# Sessions and safety


def test_the_session_cookie(client: TestClient) -> None:
    cookie = client.get("/api/datasets").headers["set-cookie"]
    value = re.match(r"queryproof_session=([\w-]{43});", cookie)

    assert value
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Secure" not in cookie
    assert "set-cookie" not in client.get("/api/datasets").headers


def test_the_cookie_itself_is_never_stored(client: TestClient, data_dir: Path) -> None:
    ask(client, MY_SQL)
    stored = b"".join(path.read_bytes() for path in data_dir.glob("queryproof.sqlite*"))

    assert stored
    assert client.cookies["queryproof_session"].encode() not in stored


def test_secure_cookies(client: TestClient, start: Start, monkeypatch: pytest.MonkeyPatch) -> None:
    behind_https = client.get("/api/status", headers={"x-forwarded-proto": "https"})
    assert "Secure" in behind_https.headers["set-cookie"]

    monkeypatch.setenv("QUERYPROOF_SECURE_COOKIES", "1")
    assert "Secure" in start().get("/api/status").headers["set-cookie"]


@pytest.mark.parametrize(
    "headers",
    [
        {"sec-fetch-site": "cross-site"},
        {"sec-fetch-site": "same-site"},
        {"origin": "https://evil.example"},
        {"origin": "null"},
    ],
)
def test_other_websites_cannot_make_changes(client: TestClient, headers: dict[str, str]) -> None:
    refused = client.post("/api/datasets/practice", headers=headers)

    assert_error(refused, 403, "cross_site_request")
    assert len(client.get("/api/datasets").json()) == 1


@pytest.mark.parametrize(
    "headers", [{"sec-fetch-site": "same-origin"}, {"origin": "http://testserver"}, {}]
)
def test_our_own_page_can(client: TestClient, headers: dict[str, str]) -> None:
    assert client.post("/api/answers", json=MY_SQL, headers=headers).status_code == 200


def test_security_headers(client: TestClient) -> None:
    for path in ("/api/health", "/api/nope"):
        headers = client.get(path).headers
        assert "default-src 'self'" in headers["content-security-policy"]
        assert "frame-ancestors 'none'" in headers["content-security-policy"]
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["referrer-policy"] == "no-referrer"
        assert headers["cache-control"] == "no-store"


def test_logs_hold_no_question_and_no_cell_value(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    mine = upload(client)
    table = mine["tables"][0]["name"]
    url = f"/api/datasets/{mine['id']}"
    client.get(f"{url}/ai-message", params={"question": "secret question"})
    client.get("/api/secret question")
    client.get(f"{url}/columns/{table}/city")
    client.post("/api/answers", json={"dataset_id": mine["id"], "question": "secret question"})
    # This fails with an error that quotes a cell.
    fails = f"SELECT CAST(city AS INTEGER) FROM {table} WHERE id = 2"
    done = ask(client, {"dataset_id": mine["id"], "sql": fails})
    assert "Zanzibarville" in done["first"]["error"]

    ours = "\n".join(r.getMessage() for r in caplog.records if r.name != "httpx")
    assert "label=cant_answer" in ours
    assert "GET /api/datasets/{dataset_id}/ai-message status=200" in ours
    assert "secret" not in ours and "Zanzibarville" not in ours
    assert logging.getLogger("uvicorn.access").disabled


# The rest


def test_health(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}


def test_an_unusable_data_folder_is_reported_in_plain_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, start: Start
) -> None:
    blocked = tmp_path / "blocked"
    blocked.write_text("a file where the folder should be")
    monkeypatch.setenv("QUERYPROOF_DATA_DIR", str(blocked))
    client = start()

    assert_error(client.get("/api/health"), 503, "dataset_unavailable")
    assert client.get("/api/answers").json()["code"] == "records_unavailable"
    assert client.get("/api/status").status_code == 200


def test_the_benchmark(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    file = tmp_path / "results.json"
    monkeypatch.setattr(api, "BENCHMARK_FILE", file)
    assert_error(client.get("/api/benchmark"), 404, "no_benchmark")

    file.write_text('{"model": null}')
    assert client.get("/api/benchmark").json() == {"model": None}


def test_only_a_few_queries_run_at_once(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    running = 0
    most = 0
    lock = threading.Lock()
    real = datasets.preview

    def counted(*args: Any) -> Any:
        nonlocal running, most
        with lock:
            running += 1
            most = max(most, running)
        try:
            return real(*args)
        finally:
            with lock:
                running -= 1

    monkeypatch.setattr(datasets, "preview", counted)
    threads = [
        threading.Thread(target=client.get, args=("/api/datasets/sample/preview/orders",))
        for _ in range(8)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert 1 <= most <= 2


@pytest.mark.parametrize("method", ["GET", "POST", "DELETE"])
def test_unknown_api_path(client: TestClient, method: str) -> None:
    assert_error(client.request(method, "/api/nope"), 404, "not_found")


@pytest.fixture
def site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, start: Start) -> TestClient:
    """The API with a built web page beside it."""
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<h1>QueryProof</h1>")
    (web / "assets" / "app.js").write_text("let page;")
    monkeypatch.setenv("QUERYPROOF_WEB_DIR", str(web))
    return start()


@pytest.mark.parametrize("path", ["/", "/some/page"])
def test_page_addresses_open_the_web_page(site: TestClient, path: str) -> None:
    response = site.get(path)

    assert response.status_code == 200
    assert response.text == "<h1>QueryProof</h1>"


def test_web_files_are_served_and_missing_ones_are_not_the_page(site: TestClient) -> None:
    assert site.get("/assets/app.js").text == "let page;"
    assert_error(site.get("/assets/gone.js"), 404, "not_found")


def test_the_api_wins_over_the_web_page(site: TestClient) -> None:
    assert site.get("/api/health").json() == {"status": "ok"}
    assert_error(site.get("/api/nope"), 404, "not_found")


# --- Breaking an answer down ------------------------------------------------------------


def finished(client: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    """The `done` event of a new answer."""
    text = client.post("/api/answers", json=body).text
    found = re.search(r"event: done\ndata: (.*)", text)
    assert found, text
    answer: dict[str, Any] = json.loads(found[1])
    return answer


def test_an_answer_can_be_broken_down_without_ai(client: TestClient) -> None:
    total = finished(client, TOTAL_SALES)
    offered = client.get(f"/api/answers/{total['id']}/breakdowns").json()
    by_city = next(one for one in offered if one["words"] == "by customer city")

    split = finished(client, {"dataset_id": "sample", "build": by_city["choice"]})
    assert split["question"] == by_city["question"] == "Total sales by customer city"
    assert split["written_by"] == "menu"
    # The parts add up to the number that was broken down.
    whole = total["first"]["correction"]["inspection"]["result"]["rows"][0][0]
    assert sum(row[-1] for row in split["first"]["result"]["rows"]) == pytest.approx(whole)


def test_pasted_sql_and_refusals_have_no_breakdowns(client: TestClient) -> None:
    for body in (MY_SQL, {"dataset_id": "sample", "question": "What was our profit?"}):
        answer = finished(client, body)
        assert client.get(f"/api/answers/{answer['id']}/breakdowns").json() == []


def test_someone_elses_answer_cannot_be_broken_down(client: TestClient, other: TestClient) -> None:
    answer = finished(client, TOTAL_SALES)
    response = other.get(f"/api/answers/{answer['id']}/breakdowns")
    assert_error(response, 404, "answer_not_found")
