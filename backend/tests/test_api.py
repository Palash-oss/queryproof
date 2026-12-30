import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from queryproof.api import create_app

TOTAL_SALES = {"dataset_id": "sample", "question": "What are our total sales?"}


def assert_error(response: Response, status: int, code: str) -> None:
    body = response.json()
    assert response.status_code == status
    assert set(body) == {"code", "message", "fix"}
    assert body["code"] == code
    assert body["message"] and body["fix"]


def test_total_sales_is_answered_from_the_sample_shop(client: TestClient) -> None:
    response = client.post("/api/answers", json=TOTAL_SALES)

    assert response.status_code == 200
    assert response.json() == {
        "dataset_id": "sample",
        "dataset_name": "Sample shop",
        "question": "What are our total sales?",
        "first_sql": ("SELECT SUM(o.total) AS sales\nFROM orders o\nWHERE o.status <> 'cancelled'"),
        "columns": ["sales"],
        "rows": [[832054.0]],
        "currency": "INR",
        "label": "check_this",
        "reason": "The checks aren't built yet, so nothing has tested this query.",
    }


def test_health_is_ok_when_the_sample_shop_can_be_queried(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_an_unusable_data_folder_is_reported_in_plain_words(
    client: TestClient, data_dir: Path
) -> None:
    data_dir.write_text("a file where the folder should be")

    assert_error(client.get("/api/health"), 503, "dataset_unavailable")
    assert_error(client.post("/api/answers", json=TOTAL_SALES), 503, "dataset_unavailable")


def test_unknown_dataset(client: TestClient) -> None:
    response = client.post("/api/answers", json={**TOTAL_SALES, "dataset_id": "nope"})

    assert_error(response, 404, "dataset_not_found")


def test_question_without_a_prewritten_query(client: TestClient) -> None:
    response = client.post("/api/answers", json={**TOTAL_SALES, "question": "Who won the IPL?"})

    assert_error(response, 422, "question_not_available")


@pytest.mark.parametrize("body", ["{}", "not json", '{"dataset_id": "sample", "question": 5}'])
def test_malformed_requests(client: TestClient, body: str) -> None:
    response = client.post(
        "/api/answers", content=body, headers={"content-type": "application/json"}
    )

    assert_error(response, 422, "invalid_request")


@pytest.mark.parametrize("method", ["GET", "POST", "DELETE"])
def test_unknown_api_path(client: TestClient, method: str) -> None:
    assert_error(client.request(method, "/api/nope"), 404, "not_found")


def test_unexpected_failures_keep_the_error_shape(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(dataset_id: str, question: str) -> None:
        raise RuntimeError("private detail")

    monkeypatch.setattr("queryproof.api.answer", fail)
    client = TestClient(create_app(), raise_server_exceptions=False)
    response = client.post("/api/answers", json=TOTAL_SALES)

    assert_error(response, 500, "internal_error")
    assert "private detail" not in response.text


def test_the_question_and_the_number_are_not_logged(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    client.post("/api/answers", json=TOTAL_SALES)

    assert "total sales" not in caplog.text
    assert "832054" not in caplog.text


@pytest.fixture
def site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """The API with a built web page beside it."""
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<h1>QueryProof</h1>")
    (web / "assets" / "app.js").write_text("let page;")
    monkeypatch.setenv("QUERYPROOF_WEB_DIR", str(web))
    return TestClient(create_app())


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
