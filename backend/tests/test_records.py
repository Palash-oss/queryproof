from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from queryproof.answers import Answer
from queryproof.limits import HOUR, Limit
from queryproof.models import Check, Column, Dataset, Definition, Inspection, Link, Rule, Table
from queryproof.records import DatasetChanged, DatasetGone, Records, database_url

TABLES = [Table(name="t", row_count=3, columns=[Column(name="x", type="number")])]
LINKS = [Link(table="t", column="x", to_table="u", to_column="id")]


class Clock:
    time = datetime(2026, 12, 30, 9, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.time


def definition(word: str) -> Definition:
    rule = Rule(column="status", op="<>", value="cancelled")
    return Definition(id=word, word=word, table="t", column="x", rule=rule)


@pytest.fixture
def clock() -> Clock:
    return Clock()


def connect(address: str, clock: Clock) -> Records:
    return Records(
        database_url(address, Path()),
        starting_definitions=lambda: [definition("sales")],
        sample_id="sample",
        now=clock,
    )


@pytest.fixture
def records(shared_database: str, clock: Clock) -> Iterator[Records]:
    made = connect(shared_database, clock)
    made.create_tables()
    yield made
    made.close()


def add_dataset(records: Records, session: str = "me") -> str:
    dataset = Dataset(id=str(uuid4()), name="shop.csv", path=Path("somewhere"), currency="INR")
    records.add_dataset(session, dataset, TABLES, LINKS, ["Read as day first."])
    return dataset.id


def make_answer(dataset_id: str, clock: Clock, question: str = "Total?") -> Answer:
    check = Check(
        id="blanks", name="No blank values", state="problem", finding="1", evidence_sql="SELECT 9"
    )
    return Answer(
        id=str(uuid4()),
        dataset_id=dataset_id,
        dataset_name="shop",
        currency=None,
        kind="question",
        question=question,
        written_by="ai",
        outcome="answered",
        first=Inspection(sql="SELECT 1", checks=[check]),
        label="check_this",
        reason="r",
        ms=5,
        created_at=clock(),
    )


def test_a_dataset_is_kept_for_24_hours(records: Records, clock: Clock) -> None:
    dataset_id = add_dataset(records)
    stored = records.dataset("me", dataset_id)

    assert stored is not None
    assert stored.delete_at == clock.time + timedelta(hours=24)
    assert (stored.tables, stored.links, stored.notes) == (TABLES, LINKS, ["Read as day first."])
    assert [found.dataset.id for found in records.datasets("me")] == [dataset_id]
    assert records.expired_datasets() == []

    clock.time += timedelta(hours=24)
    assert records.dataset("me", dataset_id) is None
    assert records.datasets("me") == []
    assert [expired.id for expired in records.expired_datasets()] == [dataset_id]


def test_adding_files_does_not_extend_the_time(records: Records, clock: Clock) -> None:
    dataset_id = add_dataset(records)
    before = records.dataset("me", dataset_id)
    clock.time += timedelta(hours=5)
    assert before is not None
    after = records.update_dataset("me", before.dataset, TABLES * 2, [], [])

    assert after == records.dataset("me", dataset_id)
    assert after is not None and after.delete_at == before.delete_at
    assert records.update_dataset("someone else", before.dataset, TABLES, [], []) is None


def test_someone_elses_things_look_like_they_do_not_exist(records: Records, clock: Clock) -> None:
    dataset_id = add_dataset(records)
    answer = make_answer(dataset_id, clock)
    records.save_answer("me", answer)
    records.save_definitions("me", dataset_id, [definition("x")])

    assert records.dataset("other", dataset_id) is None
    assert records.datasets("other") == []
    assert records.answer("other", answer.id) is None
    assert records.history("other") == []
    assert records.definitions("other", dataset_id) == []
    with pytest.raises(DatasetGone):
        records.save_answer("other", make_answer(dataset_id, clock))
    with pytest.raises(DatasetGone):
        records.save_definitions("other", dataset_id, [])


def test_an_answer_comes_back_whole_and_history_is_newest_first(
    records: Records, clock: Clock
) -> None:
    first = make_answer("sample", clock, "First?")
    clock.time += timedelta(minutes=1)
    second = make_answer("sample", clock, "Second?")
    for answer in (first, second):
        records.save_answer("me", answer)

    assert records.answer("me", first.id) == first
    history = records.history("me")
    assert [entry.question for entry in history] == ["Second?", "First?"]
    assert history[0].sql == "SELECT 1"
    assert history[0].created_at == second.created_at


def test_answers_go_with_their_dataset(records: Records, clock: Clock) -> None:
    dataset_id = add_dataset(records)
    expiring, kept = make_answer(dataset_id, clock), make_answer("sample", clock)
    for answer in (expiring, kept):
        records.save_answer("me", answer)
    records.save_definitions("me", dataset_id, [definition("x")])

    clock.time += timedelta(hours=24)
    assert records.answer("me", expiring.id) is None  # Even before the sweep.
    records.forget_dataset(dataset_id)
    clock.time -= timedelta(hours=24)

    assert records.answer("me", expiring.id) is None
    assert [entry.id for entry in records.history("me")] == [kept.id]
    assert records.definitions("me", dataset_id) == []
    with pytest.raises(DatasetGone):
        records.save_answer("me", make_answer(dataset_id, clock))


def test_the_sample_starts_with_definitions_each_session_can_change(
    records: Records, clock: Clock
) -> None:
    assert records.definitions("me", "sample") == [definition("sales")]

    records.save_answer("me", make_answer("sample", clock))
    assert records.definitions("me", "sample") == [definition("sales")]

    off = definition("sales").model_copy(update={"on": False})
    records.save_definitions("me", "sample", [definition("new"), off])
    assert records.definitions("me", "sample") == [definition("new"), off]

    records.save_definitions("me", "sample", [])
    assert records.definitions("me", "sample") == []
    assert records.definitions("other", "sample") == [definition("sales")]


def test_the_daily_cap_is_exact_and_starts_again_tomorrow(records: Records, clock: Clock) -> None:
    with ThreadPoolExecutor(8) as pool:
        allowed = list(pool.map(lambda _: records.use_ai_call(5), range(12)))
    assert sum(allowed) == 5
    assert records.ai_calls_today() == 5
    assert not records.use_ai_call(0)

    clock.time += timedelta(days=1)
    assert records.ai_calls_today() == 0
    assert records.use_ai_call(5)


def test_the_cap_survives_a_restart(tmp_path: Path, clock: Clock) -> None:
    def start() -> Records:
        made = Records(
            database_url(None, tmp_path), starting_definitions=list, sample_id="sample", now=clock
        )
        made.create_tables()
        return made

    before = start()
    assert before.use_ai_call(1)
    before.close()
    after = start()
    assert not after.use_ai_call(1)
    after.close()


def test_two_first_writes_from_one_browser(records: Records, clock: Clock) -> None:
    with ThreadPoolExecutor(6) as pool:
        list(
            pool.map(
                lambda _: records.save_answer("me", make_answer("sample", clock)),
                range(6),
            )
        )

    assert len(records.history("me")) == 6
    assert records.definitions("me", "sample") == [definition("sales")]


def test_old_sessions_are_forgotten(records: Records, clock: Clock) -> None:
    records.save_answer("me", make_answer("sample", clock))
    clock.time += timedelta(days=30)
    records.save_answer("new", make_answer("sample", clock))
    records.forget_old_sessions()

    assert records.history("me") == []
    assert len(records.history("new")) == 1


@pytest.mark.parametrize("scheme", ["postgres", "postgresql"])
def test_database_addresses(scheme: str, tmp_path: Path) -> None:
    assert database_url(f"{scheme}://u:p@h/d", tmp_path) == "postgresql+psycopg://u:p@h/d"
    assert database_url("", tmp_path).startswith("sqlite:///")


# --- Several servers with one database ------------------------------------------------


def test_servers_that_start_together_can_all_make_the_tables(
    shared_database: str, clock: Clock
) -> None:
    servers = [connect(shared_database, clock) for _ in range(8)]
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(Records.create_tables, servers))

    add_dataset(servers[0])
    assert len(servers[7].datasets("me")) == 1
    for server in servers:
        server.close()


def test_a_kept_file_belongs_to_one_version_of_its_dataset(records: Records) -> None:
    first = Dataset(id=str(uuid4()), name="shop", path=Path("data.duckdb"))
    second = Dataset(id=first.id, name="shop", path=Path("data-2.duckdb"))
    third = Dataset(id=first.id, name="shop", path=Path("data-3.duckdb"))
    records.add_dataset("me", first, TABLES, LINKS, [], packed=b"one")
    assert (records.dataset_file(first), records.stored_bytes()) == (b"one", 3)

    records.update_dataset("me", second, TABLES, LINKS, [], replaces=first.path, packed=b"second")
    assert (records.dataset_file(first), records.dataset_file(second)) == (None, b"second")
    assert records.stored_bytes() == 6
    with pytest.raises(DatasetChanged):
        records.update_dataset("me", third, TABLES, LINKS, [], replaces=first.path, packed=b"3")
    assert records.dataset_file(second) == b"second"

    records.forget_dataset(first.id)
    assert (records.dataset_file(second), records.stored_bytes()) == (None, 0)


def test_actions_are_counted_for_all_servers_together(
    records: Records, shared_database: str, clock: Clock
) -> None:
    other = connect(shared_database, clock)
    mine = ("me", Limit("answer", 3, 60))
    office = ("office", Limit("answer", 5, 60))
    assert [server.count_action([mine, office]) for server in (records, other, records)] == [
        None
    ] * 3

    clock.time += timedelta(seconds=20)
    assert other.count_action([office, mine]) == 41
    # That one wasn't counted for the office either, so there are two left.
    results = [records.count_action([("you", mine[1]), office]) for _ in range(3)]
    assert results == [None, None, 41]

    clock.time += timedelta(seconds=40)
    assert other.count_action([mine, office]) is None
    other.close()


def test_a_shared_limit_is_exact_when_everyone_comes_at_once(records: Records) -> None:
    limits = [("a", Limit("answer", 100, HOUR)), ("b", Limit("answer", 5, HOUR))]
    with ThreadPoolExecutor(8) as pool:
        # Half of them name the two the other way round.
        counted = list(
            pool.map(lambda n: records.count_action(limits[:: 1 - 2 * (n % 2)]), range(20))
        )

    assert counted.count(None) == 5
