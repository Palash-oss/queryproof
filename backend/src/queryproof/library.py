"""Library: each session's datasets, keeping the files and the records in step.

With a records database of its own (DATABASE_URL), the files are kept there too. The local copy
is then only a copy: a server that doesn't have it, or has an older one, fetches it.
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from uuid import uuid4

from sqlalchemy.exc import SQLAlchemyError

from queryproof import datasets, file_check, hosting, repairs
from queryproof.datasets import DatasetUnavailable, LoadedFiles
from queryproof.errors import Refused, dataset_not_found
from queryproof.models import Dataset, FileFinding, Link, Table
from queryproof.records import KEEP_DATASETS_FOR, DatasetChanged, Records, StoredDataset
from queryproof.repairs import NothingToRepair

log = logging.getLogger(__name__)

DATASETS_PER_SESSION = 10
SWEEP_SECONDS = 5 * 60
# How often to start again when someone else changed the dataset meanwhile.
TRIES = 4
MEGABYTE = 1024 * 1024
DEFAULT_STORED_MB = 400
type Files = list[tuple[str, bytes]]


class Library:
    def __init__(
        self,
        records: Records,
        *,
        keep_files: bool = False,
        most_stored: int = DEFAULT_STORED_MB * MEGABYTE,
    ) -> None:
        """`keep_files` keeps every dataset's file in the records, up to `most_stored` bytes."""
        self._records = records
        self._keep_files = keep_files
        self._most_stored = most_stored
        self._findings: dict[str, tuple[tuple[str, int], list[FileFinding]]] = {}
        self._sweeping = threading.Lock()
        # Not at once, so that a server's first answer doesn't wait for it.
        self._next_sweep = time.monotonic() + 60

    def open(self, session_id: str, dataset_id: str) -> Dataset:
        """The sample shop, or one of this session's datasets, with its file on this disk."""
        if dataset_id == datasets.SAMPLE_ID:
            return datasets.sample()
        return self.stored(session_id, dataset_id).dataset

    def stored(self, session_id: str, dataset_id: str) -> StoredDataset:
        for attempt in range(1, TRIES + 1):
            recorded = self._records.dataset(session_id, dataset_id)
            if recorded is None:
                # It may have just expired. Don't leave the files until the next sweep.
                for expired in self._records.expired_datasets():
                    if expired.id == dataset_id:
                        self._delete(expired)
                raise dataset_not_found()
            found = _here(recorded)
            if found.dataset.path.exists() or self._fetch(found.dataset):
                return found
            if not self._keep_files or attempt == TRIES:
                # Free hosts clear the disk when they restart, while the records live elsewhere.
                self._delete(found.dataset)
                break
            # The file changed between the two questions, so ask again.
        raise dataset_not_found()

    def _fetch(self, dataset: Dataset) -> bool:
        """Copy the file from the records to this disk. False when it isn't there."""
        packed = self._records.dataset_file(dataset) if self._keep_files else None
        if packed is None:
            return False
        started = time.monotonic()
        datasets.unpack(dataset, packed)
        log.info("fetched dataset=%s ms=%d", dataset.id, round((time.monotonic() - started) * 1000))
        return True

    def all(self, session_id: str) -> list[StoredDataset]:
        found = [_here(stored) for stored in self._records.datasets(session_id)]
        return [stored for stored in found if self._keep_files or stored.dataset.path.exists()]

    def create(self, session_id: str, files: Files) -> StoredDataset:
        if len(self._records.datasets(session_id)) >= DATASETS_PER_SESSION:
            raise Refused(
                429,
                "too_many_datasets",
                f"You already have {DATASETS_PER_SESSION} datasets.",
                "Delete one you don't need, then add this file again.",
            )
        loaded = datasets.create(str(uuid4()), files)
        try:
            return self._records.add_dataset(
                session_id, *_details(loaded), packed=self._packed(loaded.dataset)
            )
        except BaseException:
            datasets.delete(loaded.dataset)
            raise

    def add_files(self, session_id: str, dataset_id: str, files: Files) -> StoredDataset:
        return self._change(
            session_id,
            dataset_id,
            lambda before: datasets.add_files(before, files, keep_old=True),
        )

    def repair(
        self, session_id: str, dataset_id: str, kind: str, table: str, column: str | None
    ) -> StoredDataset:
        """Repair every row behind one finding of the file check."""

        def work(before: Dataset) -> LoadedFiles:
            finding = next(
                (
                    f
                    for f in self.findings(before)
                    if (f.kind, f.table, f.column) == (kind, table, column) and f.repair
                ),
                None,
            )
            try:
                if finding is None:
                    raise NothingToRepair
                return datasets.change(before, lambda db: repairs.repair(db, finding))
            except NothingToRepair as error:
                raise Refused(
                    409,
                    "nothing_to_repair",
                    "There's nothing left to fix here.",
                    "Reload the page to see the file check again.",
                ) from error

        return self._change(session_id, dataset_id, work)

    def _change(
        self, session_id: str, dataset_id: str, work: Callable[[Dataset], LoadedFiles]
    ) -> StoredDataset:
        for _ in range(TRIES):
            before = self.stored(session_id, dataset_id)
            loaded = work(before.dataset)
            loaded.notes[:0] = before.notes
            try:
                after = self._records.update_dataset(
                    session_id,
                    *_details(loaded),
                    replaces=before.dataset.path,
                    packed=self._packed(loaded.dataset),
                )
            except DatasetChanged:
                datasets.discard_file(loaded.dataset)
                continue
            except BaseException:
                datasets.discard_file(loaded.dataset)
                raise
            if after is None:  # Deleted in another tab while the file was loading.
                datasets.delete(loaded.dataset)
                raise dataset_not_found()
            datasets.replaced(before.dataset)
            return after
        raise DatasetUnavailable

    def _packed(self, dataset: Dataset) -> bytes | None:
        """The file to keep in the records, if there's room. Two uploads at the same moment can
        go slightly over, so the limit should leave the database some space."""
        if not self._keep_files:
            return None
        packed = datasets.pack(dataset)
        if self._records.stored_bytes() + len(packed) > self._most_stored:
            self.sweep()
            if self._records.stored_bytes() + len(packed) > self._most_stored:
                raise Refused(
                    503,
                    "storage_full",
                    "This site has no room for more files right now.",
                    "Try again in a few hours: every file is deleted after 24 hours. "
                    "The sample shop still works.",
                )
        return packed

    def delete(self, session_id: str, dataset_id: str) -> None:
        found = self._records.dataset(session_id, dataset_id)
        if found is None or not self._keep_files:
            found = self.stored(session_id, dataset_id)  # Says it isn't there.
        self._delete(found.dataset)

    def findings(self, dataset: Dataset) -> list[FileFinding]:
        """The file check, worked out once for each version of the files."""
        version = (dataset.path.name, dataset.path.stat().st_mtime_ns)
        known = self._findings.get(dataset.id)
        if known and known[0] == version:
            return known[1]
        found = file_check.check_files(dataset)
        if len(self._findings) >= 100:
            self._findings.clear()
        self._findings[dataset.id] = (version, found)
        return found

    def sweep_if_due(self) -> None:
        """Sweep when it's a while ago. Requests call this, because some hosts stop everything
        between requests. A failure is only logged: the visitor asked for something else."""
        if time.monotonic() < self._next_sweep or not self._sweeping.acquire(blocking=False):
            return
        try:
            self._next_sweep = time.monotonic() + SWEEP_SECONDS
            self.sweep()
        except Exception as error:
            # The database may be back by the next time.
            log.warning("sweep failed=%s", type(error).__name__)
        finally:
            self._sweeping.release()

    def sweep(self) -> int:
        """Delete everything past its time. One failure doesn't stop the rest."""
        expired = self._records.expired_datasets()
        deleted = 0
        for dataset in expired:
            try:
                self._delete(dataset)
                deleted += 1
            except (DatasetUnavailable, SQLAlchemyError, OSError) as error:
                log.warning("sweep dataset=%s failed=%s", dataset.id, type(error).__name__)
        self._records.forget_old_sessions()
        # On Vercel the disk holds only copies, so one without a record was deleted elsewhere.
        # On your own machine it may belong to another database, so wait until it has expired.
        old = 10 * 60 if hosting.on_vercel() else KEEP_DATASETS_FOR.total_seconds() + 3600
        datasets.forget_copies(self._records.known_datasets, old)
        if expired:
            log.info("sweep deleted=%d of=%d", deleted, len(expired))
        return deleted

    def _delete(self, dataset: Dataset) -> None:
        # Files first: if that fails, the record stays and the next sweep tries again.
        datasets.delete(dataset)
        self._records.forget_dataset(dataset.id)
        self._findings.pop(dataset.id, None)


def _here(found: StoredDataset) -> StoredDataset:
    """The same dataset with its file in this server's folder, whichever one recorded it."""
    dataset = found.dataset
    here = datasets.locate(dataset.id, dataset.name, dataset.currency, dataset.path.name)
    return replace(found, dataset=here)


def _details(loaded: LoadedFiles) -> tuple[Dataset, list[Table], list[Link], list[str]]:
    dataset = loaded.dataset
    return dataset, datasets.describe(dataset), datasets.links(dataset), loaded.notes
