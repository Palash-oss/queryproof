from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from queryproof.api import create_app


@pytest.fixture(autouse=True)
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Every test gets its own empty data folder and no built web page."""
    folder = tmp_path / "data"
    monkeypatch.setenv("QUERYPROOF_DATA_DIR", str(folder))
    monkeypatch.delenv("QUERYPROOF_WEB_DIR", raising=False)
    return folder


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client
