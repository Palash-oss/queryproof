"""Datasets: creates, describes, links and deletes datasets. Reads go through `engine`."""

import re
import shutil
import tempfile
import threading
import time
import zlib
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal
from uuid import uuid4

import duckdb
from pydantic import BaseModel

from queryproof import engine, hosting
from queryproof.csv_files import (
    CURRENCY_COMMENT,
    BadFile,
    CsvTable,
    read_csv,
    save_table,
)
from queryproof.models import Cell, Column, Dataset, Link, Result, Table
from queryproof.naming import can_link, quote_name, singular
from queryproof.sample_shop import SAMPLE_TABLES, SAMPLE_VERSION, fill_sample_shop

__all__ = [
    *("MAX_COLUMNS", "MAX_FILES", "MAX_FILE_BYTES", "PREVIEW_ROWS", "SAMPLE_ID"),
    *("BadFile", "ColumnProfile", "CommonValue", "DatasetUnavailable", "LoadedFiles"),
    *("UnknownColumn", "add_files", "column_profile", "create", "delete", "describe"),
    *("discard_file", "find_links", "forget_copies", "links", "locate", "pack", "preview"),
    *("read_tables", "replaced", "sample", "unpack"),
]

SAMPLE_ID = "sample"
MAX_FILES = 10
PREVIEW_ROWS = 50
FIRST_FILE = "data.duckdb"

# How long to wait for readers to close a file that has to be replaced or deleted.
PATIENCE_SECONDS = 6.0
# How long a file stays after a newer one took its place.
KEEP_REPLACED_SECONDS = 5 * 60


class DatasetUnavailable(Exception):
    """The dataset can't be made, changed, opened or deleted right now."""


class UnknownColumn(Exception):
    """The dataset has no such table or column."""


@dataclass(frozen=True)
class LoadedFiles:
    dataset: Dataset
    # What had to be decided while reading, such as which way round the dates are.
    notes: list[str]


class CommonValue(BaseModel):
    value: Cell
    count: int


class ColumnProfile(BaseModel):
    name: str
    type: Literal["text", "number", "date", "yes_no"]
    row_count: int
    blanks: int
    distinct: int
    lowest: Cell
    highest: Cell
    common: list[CommonValue]


# --- Making and deleting --------------------------------------------------------------


def sample() -> Dataset:
    """The sample shop. Its file is built the first time it's needed."""
    path = _folder(SAMPLE_ID) / f"sample-v{SAMPLE_VERSION}.duckdb"
    dataset = Dataset(id=SAMPLE_ID, name="Sample shop", path=path, currency="INR")
    with _changes(path):
        if not path.exists():
            with _new_version(path) as unfinished, _writable(unfinished) as db:
                fill_sample_shop(db)
                for place, table in enumerate(SAMPLE_TABLES):
                    _remember_place(db, table, place)
    return dataset


def locate(
    dataset_id: str, name: str, currency: str | None = None, file_name: str = FIRST_FILE
) -> Dataset:
    """A dataset made earlier, from what was recorded about it. Its file may not be here."""
    if not re.fullmatch(r"data(-[0-9a-f]{32})?\.duckdb", file_name):
        raise ValueError("Not a dataset's file")
    path = _path(dataset_id).with_name(file_name)
    return Dataset(id=dataset_id, name=name, path=path, currency=currency)


def create(dataset_id: str, files: list[tuple[str, bytes]]) -> LoadedFiles:
    """Make a dataset from CSV files. One bad file means nothing is made."""
    path = _path(dataset_id)
    if path.exists():
        raise ValueError("A dataset with this id already exists")
    try:
        return _load(dataset_id, path, files, had_tables=[])
    except BaseException:
        shutil.rmtree(path.parent, ignore_errors=True)
        raise


def add_files(
    dataset: Dataset, files: list[tuple[str, bytes]], *, keep_old: bool = False
) -> LoadedFiles:
    """Add CSV files as new tables. When one is bad, the dataset stays as it was.

    With `keep_old`, the result is a new file beside the old one, with a name no other server
    can pick too. The caller then decides which of the two counts.
    """
    path = dataset.path.with_name(f"data-{uuid4().hex}.duckdb") if keep_old else dataset.path
    with _changes(_path(dataset.id)):
        had_tables = [table.name for table in describe(dataset)]
        return _load(dataset.id, path, files, had_tables, dataset.path)


def change(dataset: Dataset, work: Callable[[duckdb.DuckDBPyConnection], str]) -> LoadedFiles:
    """Change the rows in a copy beside the old file, as `add_files` does with `keep_old`.

    `work` returns what it did. When it fails, the dataset stays as it was.
    """
    path = dataset.path.with_name(f"data-{uuid4().hex}.duckdb")
    with _changes(_path(dataset.id)), _new_version(path) as unfinished:
        shutil.copyfile(dataset.path, unfinished)
        with _writable(unfinished) as db:
            note = work(db)
            currency = _currency(db)
    return LoadedFiles(replace(dataset, path=path, currency=currency), [note])


def delete(dataset: Dataset) -> None:
    """Delete the dataset's whole folder. Deleting it twice is fine."""
    path = _path(dataset.id)
    with _changes(path):
        if path.parent.exists():
            _with_patience(lambda: shutil.rmtree(path.parent))


def pack(dataset: Dataset) -> bytes:
    """The dataset's file, compressed, to keep in the records database."""
    # The fastest level. The slower ones save little, because DuckDB compresses too.
    return zlib.compress(dataset.path.read_bytes(), level=1)


def unpack(dataset: Dataset, packed: bytes) -> None:
    """Put a packed file back where the dataset expects it, unless another request just did."""
    with _changes(_path(dataset.id)):
        if not dataset.path.exists():
            with _new_version(dataset.path) as unfinished:
                unfinished.write_bytes(zlib.decompress(packed))


def discard_file(dataset: Dataset) -> None:
    """Remove this one file. The dataset's other files stay."""
    with suppress(OSError):
        dataset.path.unlink(missing_ok=True)


def replaced(old: Dataset) -> None:
    """Remove the dataset's files that were replaced a while ago, and note that this one just
    was. It stays for now, because someone may be about to open it."""
    with suppress(OSError):
        for file in old.path.parent.glob("replaced-*"):
            if file.stat().st_mtime < time.time() - KEEP_REPLACED_SECONDS:
                file.with_name(file.name.removeprefix("replaced-")).unlink(missing_ok=True)
                file.unlink()
        old.path.with_name(f"replaced-{old.path.name}").touch()


def forget_copies(still_exists: Callable[[list[str]], set[str]], older_than: float) -> None:
    """Remove folders of datasets that are gone, such as those deleted through another server.
    `older_than` is in seconds, so an upload that isn't recorded yet is left alone."""
    before = time.time() - older_than
    folders = [
        folder
        for folder in hosting.data_dir().glob("*-*-*-*-*")
        if re.fullmatch(r"[0-9a-f-]{36}", folder.name) and folder.stat().st_mtime < before
    ]
    if folders:
        known = still_exists([folder.name for folder in folders])
        for folder in folders:
            if folder.name not in known:
                shutil.rmtree(folder, ignore_errors=True)


def _load(
    dataset_id: str,
    path: Path,
    files: list[tuple[str, bytes]],
    had_tables: list[str],
    before: Path | None = None,
) -> LoadedFiles:
    if not files:
        raise BadFile("No file was added.", "Choose at least one CSV file.")
    if len(had_tables) + len(files) > MAX_FILES:
        raise BadFile(
            f"A dataset can hold {MAX_FILES} files, and this would make "
            f"{len(had_tables) + len(files)}.",
            "Add fewer files, or put rows of the same kind in one file.",
        )
    names = list(had_tables)
    notes: list[str] = []
    with _new_version(path) as unfinished:
        if before:
            shutil.copyfile(before, unfinished)
        with _writable(unfinished) as db:
            for filename, data in files:
                table = read_csv(filename, data, set(names))
                _save(db, table, unfinished.parent, filename)
                _remember_place(db, table.name, len(names))
                names.append(table.name)
                notes += table.notes
            currency = _currency(db)
    dataset = Dataset(id=dataset_id, name=_dataset_name(names), path=path, currency=currency)
    return LoadedFiles(dataset=dataset, notes=notes)


def _save(db: duckdb.DuckDBPyConnection, table: CsvTable, folder: Path, filename: str) -> None:
    try:
        save_table(db, table, folder)
    except (duckdb.InvalidInputException, duckdb.ConversionException) as error:
        raise BadFile(
            f"{filename} couldn't be loaded. A row may be too long.",
            "Shorten the longest values, or remove that column.",
        ) from error


def _remember_place(db: duckdb.DuckDBPyConnection, table: str, place: int) -> None:
    """DuckDB lists tables by name, so note the order in which they were added."""
    db.execute(f"COMMENT ON TABLE {quote_name(table)} IS '{place:03}'")


def _currency(db: duckdb.DuckDBPyConnection) -> str | None:
    """The one currency whose sign appears in the files. None when it isn't certain."""
    rows = db.execute(
        "SELECT DISTINCT comment FROM duckdb_columns() WHERE starts_with(comment, ?)",
        [CURRENCY_COMMENT],
    ).fetchall()
    found = {row[0].removeprefix(CURRENCY_COMMENT) for row in rows}
    return next(iter(found)) if len(found) == 1 and "?" not in found else None


def _dataset_name(tables: Sequence[str]) -> str:
    if len(tables) == 1:
        return tables[0]
    if len(tables) == 2:
        return f"{tables[0]} and {tables[1]}"
    return f"{tables[0]} and {len(tables) - 1} more"


def _path(dataset_id: str) -> Path:
    if dataset_id == SAMPLE_ID:
        raise ValueError("The sample shop can't be changed")
    return _folder(dataset_id) / FIRST_FILE


def _folder(dataset_id: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", dataset_id):
        raise ValueError("Not a dataset id")
    return hosting.data_dir() / dataset_id


@contextmanager
def _new_version(path: Path) -> Iterator[Path]:
    """Gives a place to build a file, then swaps it in whole. An error leaves the old one."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent, prefix="building-") as folder:
            unfinished = Path(folder) / path.name
            yield unfinished
            _with_patience(lambda: unfinished.replace(path))
    except OSError as error:
        raise DatasetUnavailable from error


@contextmanager
def _writable(path: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    with duckdb.connect(str(path), config={"threads": 2, "memory_limit": "512MB"}) as db:
        yield db


def _with_patience(change: Callable[[], object]) -> None:
    """Windows won't replace or delete a file while someone reads it. Reads are short."""
    give_up = time.monotonic() + PATIENCE_SECONDS
    while True:
        try:
            change()
            return
        except PermissionError as error:
            if time.monotonic() > give_up:
                raise DatasetUnavailable from error
            time.sleep(0.05)


_locks: dict[Path, threading.Lock] = {}
_locks_lock = threading.Lock()


@contextmanager
def _changes(path: Path) -> Iterator[None]:
    """One change at a time per dataset, so two added files can't lose each other."""
    with _locks_lock:
        lock = _locks.setdefault(path, threading.Lock())
    with lock:
        yield


# --- Looking inside -------------------------------------------------------------------


def describe(dataset: Dataset) -> list[Table]:
    """The tables in the order they were added, with their columns and row counts."""
    with engine.connect(dataset) as db:
        return read_tables(db)


def preview(dataset: Dataset, table: str) -> Result:
    """The first rows of a table."""
    with engine.connect(dataset) as db:
        _find_table(read_tables(db), table)
        return engine.run(
            db, f"SELECT * FROM {quote_name(table)} ORDER BY rowid LIMIT {PREVIEW_ROWS}"
        )


def column_profile(dataset: Dataset, table: str, column: str) -> ColumnProfile:
    with engine.connect(dataset) as db:
        columns = _find_table(read_tables(db), table).columns
        kind = next((c.type for c in columns if c.name == column), None)
        if kind is None:
            raise UnknownColumn
        t, c = quote_name(table), quote_name(column)
        rows, filled, distinct, lowest, highest = db.execute(
            f"SELECT COUNT(*), COUNT({c}), COUNT(DISTINCT {c}), MIN({c}), MAX({c}) FROM {t}"
        ).fetchall()[0]
        common = db.execute(
            f"SELECT {c}, COUNT(*) FROM {t} WHERE {c} IS NOT NULL "
            f"GROUP BY {c} ORDER BY COUNT(*) DESC, {c} LIMIT 6"
        ).fetchall()
    return ColumnProfile(
        name=column,
        type=kind,
        row_count=rows,
        blanks=rows - filled,
        distinct=distinct,
        lowest=engine.json_safe(lowest),
        highest=engine.json_safe(highest),
        common=[CommonValue(value=engine.json_safe(value), count=count) for value, count in common],
    )


def read_tables(db: duckdb.DuckDBPyConnection) -> list[Table]:
    """`describe` for a connection that is already open."""
    rows = db.execute(
        "SELECT c.table_name, c.column_name, c.data_type "
        "FROM duckdb_columns() c JOIN duckdb_tables() t USING (table_oid) "
        "WHERE NOT c.internal ORDER BY t.comment, c.column_index"
    ).fetchall()
    columns: dict[str, list[Column]] = {}
    for table, column, data_type in rows:
        columns.setdefault(table, []).append(
            Column(name=column, type=engine.column_type(data_type))
        )
    tables = []
    for name, found in columns.items():
        count = db.execute(f"SELECT COUNT(*) FROM {quote_name(name)}").fetchall()[0][0]
        tables.append(Table(name=name, columns=found, row_count=count))
    return tables


def _find_table(tables: list[Table], name: str) -> Table:
    for table in tables:
        if table.name == name:
            return table
    raise UnknownColumn


# --- How tables connect ---------------------------------------------------------------


def links(dataset: Dataset) -> list[Link]:
    """The clear links between tables. When two readings are possible, there is no link."""
    with engine.connect(dataset) as db:
        return find_links(db, read_tables(db))


def find_links(db: duckdb.DuckDBPyConnection, tables: list[Table]) -> list[Link]:
    """`links` for a connection that is already open."""
    kinds = {(t.name, c.name): c.type for t in tables for c in t.columns}
    unique_by_column: dict[tuple[str, str], bool] = {}

    def is_unique(table: str, column: str) -> bool:
        """True when no value repeats, so joining to it can't repeat a row."""
        if (table, column) not in unique_by_column:
            t, c = quote_name(table), quote_name(column)
            filled, distinct = db.execute(
                f"SELECT COUNT({c}), COUNT(DISTINCT {c}) FROM {t}"
            ).fetchall()[0]
            unique_by_column[table, column] = filled == distinct > 0
        return unique_by_column[table, column]

    def most_values_match(link: Link) -> bool:
        a, b = quote_name(link.table), quote_name(link.to_table)
        c, d = quote_name(link.column), quote_name(link.to_column)
        filled, matching = db.execute(
            f"SELECT COUNT({c}), COUNT(*) FILTER ({c} IN (SELECT {d} FROM {b})) FROM {a}"
        ).fetchall()[0]
        return bool(matching * 2 >= filled > 0)

    # 1. orders.customer_id points to customers.id, by name.
    found: list[Link] = []
    for (table, column), kind in kinds.items():
        if not column.endswith("_id"):
            continue
        thing = column.removesuffix("_id")
        targets = [
            other.name
            for other in tables
            if other.name != table and kinds.get((other.name, "id")) == kind
        ]
        exact = [name for name in targets if singular(name) == thing]
        close = [name for name in targets if singular(name).endswith(f"_{thing}")]
        chosen = exact or close
        if len(chosen) == 1 and is_unique(chosen[0], "id"):
            found.append(Link(table=table, column=column, to_table=chosen[0], to_column="id"))
    pointing = {(link.table, link.column) for link in found}

    # 2. Both tables have order_id, and one of them has each value once.
    for place, first in enumerate(tables):
        for second in tables[place + 1 :]:
            if any({link.table, link.to_table} == {first.name, second.name} for link in found):
                continue
            named: list[Link] = []
            shared: list[Link] = []
            for name in (c.name for c in first.columns):
                if not can_link(name) or kinds[first.name, name] != kinds.get((second.name, name)):
                    continue
                if (first.name, name) in pointing and (second.name, name) in pointing:
                    continue  # Both point to a third table, and not to each other.
                thing = re.sub(r"_[^_]+$", "", name)
                targets = [t.name for t in (first, second) if is_unique(t.name, name)]
                own = [t for t in targets if singular(t) == thing or t.endswith(f"_{thing}s")]
                if not targets:
                    continue
                target = (own or targets)[0]
                source = second.name if target == first.name else first.name
                link = Link(table=source, column=name, to_table=target, to_column=name)
                if most_values_match(link):
                    (named if own else shared).append(link)
            clear = named or shared
            if len(clear) == 1:
                found += clear

    # Two ways to join the same two tables, such as home_id and away_id, leave a guess.
    ways = Counter(frozenset((link.table, link.to_table)) for link in found)
    return [link for link in found if ways[frozenset((link.table, link.to_table))] == 1]
