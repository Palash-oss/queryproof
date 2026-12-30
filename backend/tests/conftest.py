import os
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from queryproof import datasets, samples
from queryproof.models import Dataset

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
def data_dir(tmp_path: Path, built_sample: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Every test gets its own data folder, with the sample shop ready, and no web page."""
    folder = tmp_path / "data"
    # A link instead of a copy: nothing ever writes to the sample shop's file.
    shutil.copytree(built_sample, folder, copy_function=os.link)
    monkeypatch.setenv("QUERYPROOF_DATA_DIR", str(folder))
    monkeypatch.delenv("QUERYPROOF_WEB_DIR", raising=False)
    return folder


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
