"""Servers that share a records database but no disk, as on Vercel."""

import gzip
import json
import os
import shutil
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from queryproof import datasets, hosting
from queryproof.api import create_app
from queryproof.guard import COOKIE
from queryproof.library import Library
from queryproof.records import Records, database_url

SHOP = b"id,city,amount\n1,Mumbai,10\n2,Pune,20\n"
PARTS = b"part_id,part_name\n1,Bolt\n2,Nut\n"
TOKEN = "a" * 43


class Server:
    """One running copy of the app, with a disk of its own. One browser uses all of them."""

    def __init__(self, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.folder = folder
        self._patch = monkeypatch
        self.client = TestClient(create_app(), cookies={COOKIE: TOKEN})

    def send(self, method: str, path: str, **options: Any) -> Any:
        self._patch.setenv("QUERYPROOF_DATA_DIR", str(self.folder))
        return self.client.request(method, f"/api{path}", **options)

    def ask(self, dataset_id: str, sql: str) -> Any:
        body = {"dataset_id": dataset_id, "sql": sql}
        text = self.send("POST", "/answers", json=body).text
        return json.loads(text.strip().split("data: ")[-1])["first"]["result"]["rows"]


type StartServer = Callable[[], Server]


@pytest.fixture
def server(
    shared_database: str, tmp_path: Path, built_sample: Path, monkeypatch: pytest.MonkeyPatch
) -> StartServer:
    monkeypatch.setenv("DATABASE_URL", shared_database)
    started = 0

    def start() -> Server:
        nonlocal started
        started += 1
        folder = tmp_path / f"disk{started}"
        shutil.copytree(built_sample, folder)
        return Server(folder, monkeypatch)

    return start


def upload(server: Server, *files: tuple[str, bytes]) -> dict[str, Any]:
    sent = [("files", file) for file in files or (("shop.csv", SHOP),)]
    response = server.send("POST", "/datasets", files=sent)
    assert response.status_code == 200, response.text
    made: dict[str, Any] = response.json()
    return made


def test_a_dataset_can_be_used_changed_and_deleted_through_any_server(server: StartServer) -> None:
    one, two = server(), server()
    made = upload(one)
    url = f"/datasets/{made['id']}"

    assert two.ask(made["id"], "SELECT SUM(amount) AS n FROM shop") == [[30]]
    added = two.send("POST", f"{url}/files", files=[("files", ("parts.csv", PARTS))])
    assert [table["name"] for table in added.json()["tables"]] == ["shop", "parts"]

    # The first server still has the old file on its disk.
    assert one.ask(made["id"], "SELECT COUNT(*) AS n FROM parts") == [[2]]
    assert len(one.send("GET", f"{url}/preview/parts").json()["rows"]) == 2
    assert [entry["id"] for entry in one.send("GET", "/datasets").json()] == ["sample", made["id"]]

    assert two.send("DELETE", url).status_code == 204
    assert one.send("GET", url).status_code == 404
    assert one.send("GET", f"{url}/preview/shop").status_code == 404


def test_a_lost_disk_is_filled_again(server: StartServer) -> None:
    one = server()
    made = upload(one)
    shutil.rmtree(one.folder)

    assert one.ask(made["id"], "SELECT COUNT(*) AS n FROM shop") == [[2]]
    names = [file.name for file in (one.folder / made["id"]).iterdir()]
    assert names == ["data.duckdb"]


def test_a_copy_on_another_disk_is_removed_after_a_delete(
    server: StartServer, monkeypatch: pytest.MonkeyPatch, shared_database: str
) -> None:
    one, two = server(), server()
    kept, gone = upload(one), upload(one)
    for made in (kept, gone):
        two.ask(made["id"], "SELECT 1 AS n")
    one.send("DELETE", f"/datasets/{gone['id']}")
    assert (two.folder / gone["id"]).exists()

    monkeypatch.setenv("QUERYPROOF_DATA_DIR", str(two.folder))
    records = connect(shared_database)
    datasets.forget_copies(records.known_datasets, older_than=60)
    assert (two.folder / gone["id"]).exists()  # It could be an upload that's still loading.
    datasets.forget_copies(records.known_datasets, older_than=-60)
    assert not (two.folder / gone["id"]).exists()
    assert (two.folder / kept["id"]).exists() and (two.folder / "sample").exists()
    records.close()


def connect(address: str) -> Records:
    return Records(
        database_url(address, Path()), starting_definitions=list, sample_id=datasets.SAMPLE_ID
    )


def test_files_added_at_the_same_moment_are_all_kept(shared_database: str, data_dir: Path) -> None:
    libraries = [Library(connect(shared_database), keep_files=True) for _ in range(3)]
    made = libraries[0].create("me", [("shop.csv", SHOP)]).dataset

    def add(number: int) -> None:
        libraries[number].add_files("me", made.id, [(f"extra{number}.csv", PARTS)])

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(add, range(3)))

    opened = libraries[0].open("me", made.id)
    names = {table.name for table in datasets.describe(opened)}
    assert names == {"shop", "extra0", "extra1", "extra2"}
    # Files replaced a while ago go when the next one is.
    for file in (data_dir / made.id).iterdir():
        os.utime(file, (0, 0))
    add(0)
    assert len(list((data_dir / made.id).glob("data*.duckdb"))) == 2
    for one in libraries:
        one._records.close()


def test_a_full_database_refuses_uploads_until_something_expires(
    server: StartServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STORED_FILES_MAX_MB", "0")
    one = server()
    response = one.send("POST", "/datasets", files=[("files", ("shop.csv", SHOP))])

    assert (response.status_code, response.json()["code"]) == (503, "storage_full")
    assert [entry["id"] for entry in one.send("GET", "/datasets").json()] == ["sample"]
    assert [path.name for path in one.folder.glob("*-*")] == []


def test_expired_files_make_room(shared_database: str) -> None:
    now = datetime.now(UTC)
    records = connect(shared_database)
    room = Library(records, keep_files=True)
    room.create("me", [("shop.csv", SHOP)])
    small = Library(records, keep_files=True, most_stored=records.stored_bytes() + 10)
    records._now = lambda: now + timedelta(hours=25)

    small.create("me", [("shop.csv", SHOP)])
    assert len(records.datasets("me")) == 1
    records.close()


def test_without_a_database_address_files_stay_on_the_disk(
    client: TestClient, data_dir: Path
) -> None:
    client.post("/api/datasets", files=[("files", ("shop.csv", SHOP))])

    records = Records(database_url(None, data_dir), starting_definitions=list, sample_id="sample")
    assert records.stored_bytes() == 0
    records.close()


# --- On Vercel ------------------------------------------------------------------------


@pytest.fixture
def vercel(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_GIT_COMMIT_SHA", "abc123")
    monkeypatch.setenv("CRON_SECRET", "s3cret")
    with TestClient(create_app()) as client:
        yield client


def test_what_vercel_changes(vercel: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    response = vercel.get("/api/status")
    assert response.json() == {
        "ai_available": False,
        "build_commit": "abc123",
        "max_upload_bytes": 4 * 1024 * 1024,
    }
    assert "Secure" in response.headers["set-cookie"]

    big = vercel.post("/api/datasets", files=[("files", ("big.csv", b"x" * 5_000_000))])
    assert big.status_code == 413
    assert "4 MB" in big.json()["message"]

    monkeypatch.delenv("QUERYPROOF_DATA_DIR")
    assert hosting.data_dir().name == "queryproof"
    assert "backend" not in hosting.data_dir().parts


@pytest.mark.parametrize("header", ["x-vercel-forwarded-for", "x-real-ip"])
@pytest.mark.parametrize("on_vercel", [True, False])
def test_the_visitors_address_is_believed_only_from_vercel(
    monkeypatch: pytest.MonkeyPatch, header: str, on_vercel: bool
) -> None:
    from queryproof.limits import RateLimiter

    seen = []
    monkeypatch.setattr(RateLimiter, "use", lambda _, action, session, ip: seen.append(ip))
    if on_vercel:
        monkeypatch.setenv("VERCEL", "1")
    with TestClient(create_app()) as client:
        client.get("/api/datasets", headers={header: "203.0.113.9"})

    assert seen == ["203.0.113.9" if on_vercel else "testclient"]


@pytest.mark.parametrize("name", ["DATABASE_URL", "POSTGRES_URL"])
def test_either_name_for_the_database(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(name, "postgres://x")

    assert hosting.database_setting() == "postgres://x"


# --- Deleting on time -----------------------------------------------------------------


def test_the_daily_sweep_needs_its_secret(vercel: TestClient) -> None:
    for headers in ({}, {"authorization": "Bearer wrong"}, {"authorization": "Bearer "}):
        refused = vercel.get("/api/cron/sweep", headers=headers)
        assert (refused.status_code, refused.json()["code"]) == (404, "not_found")

    done = vercel.get("/api/cron/sweep", headers={"authorization": "Bearer s3cret"})
    assert (done.status_code, done.json()) == (200, {"deleted": 0})


def test_without_a_secret_nobody_can_sweep(client: TestClient) -> None:
    for sent in ("Bearer ", "Bearer", "Bearer None"):
        response = client.get("/api/cron/sweep", headers={"authorization": sent})
        assert response.status_code == 404


def test_requests_sweep_now_and_then(data_dir: Path) -> None:
    records = Records(
        database_url(None, data_dir), starting_definitions=list, sample_id=datasets.SAMPLE_ID
    )
    ours = Library(records)
    ours.create("me", [("shop.csv", SHOP)])
    now = datetime.now(UTC)
    records._now = lambda: now + timedelta(hours=25)

    ours.sweep_if_due()
    assert len(records.expired_datasets()) == 1  # Just started.
    ours._next_sweep = 0
    ours.sweep_if_due()
    assert records.expired_datasets() == []
    records.close()


# --- Files the browser compressed -----------------------------------------------------


def test_gzipped_uploads(client: TestClient) -> None:
    packed = gzip.compress(SHOP)
    sent = [("files", (name, packed)) for name in ("shop.csv.gz", "parts.CSV.GZ", "plain.csv")]
    made = client.post("/api/datasets", files=sent).json()

    assert [table["name"] for table in made["tables"]] == ["shop", "parts", "plain"]
    assert [table["row_count"] for table in made["tables"]] == [2, 2, 2]


@pytest.mark.parametrize(
    ("name", "data", "says"),
    [
        ("bomb.csv.gz", b"a\n" + b"1\n" * 40_000_000, "over 20 MB"),
        ("cut.csv.gz", SHOP * 50, "couldn't be unpacked"),
        ("book.xlsx.gz", SHOP, "spreadsheet"),
        ("files.tar.gz", SHOP, "isn't a CSV"),
        ("empty.csv.gz", b"", "is empty"),
    ],
    ids=["bomb", "cut", "book", "tar", "empty"],
)
def test_bad_gzipped_uploads(client: TestClient, name: str, data: bytes, says: str) -> None:
    data = gzip.compress(data, 1)[: -20 if name.startswith("cut") else None]
    response = client.post("/api/datasets", files=[("files", (name, data))])

    assert (response.status_code, response.json()["code"]) == (422, "bad_file")
    assert says in response.json()["message"]
