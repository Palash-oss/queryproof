import os
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from queryproof import datasets, samples
from queryproof.models import Dataset
from queryproof.records import database_url

type MakeDataset = Callable[..., Dataset]


@pytest.fixture(scope="session")
def built_sample(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A data folder with the sample shop in it, built once for all tests."""
    folder = tmp_path_factory.mktemp("built")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("QUERYPROOF_DATA_DIR", str(folder))
        datasets.sample()
    return folder


@pytest.fixture(autouse=True)
def nothing_from_outside(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test may use a real key, a real database or this machine's settings."""
    for name in (
        *("GEMINI_API_KEY", "GEMINI_MODEL", "GEMINI_SECOND_MODEL"),
        *("BACKUP_AI_URL", "BACKUP_AI_KEY", "BACKUP_AI_MODEL", "AI_DAILY_LIMIT"),
        *("DATABASE_URL", "POSTGRES_URL", "STORED_FILES_MAX_MB", "MAX_UPLOAD_MB"),
        *("QUERYPROOF_SECURE_COOKIES", "TRUSTED_PROXY_COUNT", "CRON_SECRET"),
        *("BUILD_COMMIT", "RENDER_GIT_COMMIT", "VERCEL", "VERCEL_GIT_COMMIT_SHA"),
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def data_dir(tmp_path: Path, built_sample: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Every test gets its own data folder, with the sample shop ready, and no web page."""
    folder = tmp_path / "data"
    # A link instead of a copy: nothing ever writes to the sample shop's file.
    shutil.copytree(built_sample, folder, copy_function=os.link)
    monkeypatch.setenv("QUERYPROOF_DATA_DIR", str(folder))
    monkeypatch.delenv("QUERYPROOF_WEB_DIR", raising=False)
    return folder


@pytest.fixture
def postgres() -> Iterator[str]:
    """An empty PostgreSQL to use. Each test gets a schema of its own, so they can overlap."""
    address = os.environ.get("TEST_DATABASE_URL")
    if not address:
        pytest.skip("TEST_DATABASE_URL isn't set")
    schema = f"test_{uuid4().hex}"
    engine = sa.create_engine(database_url(address, Path()))
    with engine.begin() as db:
        db.execute(sa.text(f"CREATE SCHEMA {schema}"))
    yield f"{address}{'&' if '?' in address else '?'}options=-csearch_path%3D{schema}"
    with engine.begin() as db:
        db.execute(sa.text(f"DROP SCHEMA {schema} CASCADE"))
    engine.dispose()


@pytest.fixture(params=["sqlite", "postgres"])
def shared_database(request: pytest.FixtureRequest, tmp_path: Path) -> str:
    """The address of a records database that several servers can use."""
    if request.param == "postgres":
        return str(request.getfixturevalue("postgres"))
    return database_url(None, tmp_path)


@pytest.fixture
def empty_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A data folder that doesn't exist yet, as on a first start."""
    folder = tmp_path / "empty"
    monkeypatch.setenv("QUERYPROOF_DATA_DIR", str(folder))
    return folder


@pytest.fixture
def sample(data_dir: Path) -> Dataset:
    return datasets.sample()


@pytest.fixture
def practice(data_dir: Path) -> Dataset:
    return datasets.create("practice", samples.practice_files()).dataset


@pytest.fixture
def make(data_dir: Path) -> MakeDataset:
    """Makes a dataset from text: make(orders="id,total\\n1,5")."""

    def make_dataset(**files: str) -> Dataset:
        sent = [(f"{name}.csv", text.encode()) for name, text in files.items()]
        return datasets.create("made", sent).dataset

    return make_dataset


@pytest.fixture
def client(data_dir: Path) -> Iterator[TestClient]:
    from queryproof.api import create_app

    with TestClient(create_app()) as test_client:
        yield test_client
