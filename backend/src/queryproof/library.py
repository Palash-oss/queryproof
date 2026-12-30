"""Library: each session's datasets, keeping the files and the records in step."""

import logging
from uuid import uuid4

from sqlalchemy.exc import SQLAlchemyError

from queryproof import datasets, file_check
from queryproof.datasets import DatasetUnavailable, LoadedFiles
from queryproof.errors import Refused, dataset_not_found
from queryproof.models import Dataset, FileFinding, Link, Table
from queryproof.records import Records, StoredDataset

log = logging.getLogger(__name__)

DATASETS_PER_SESSION = 10
type Files = list[tuple[str, bytes]]


class Library:
    def __init__(self, records: Records) -> None:
        self._records = records
        self._findings: dict[str, tuple[int, list[FileFinding]]] = {}

    def open(self, session_id: str, dataset_id: str) -> Dataset:
        """The sample shop, or one of this session's datasets."""
        if dataset_id == datasets.SAMPLE_ID:
            return datasets.sample()
        return self.stored(session_id, dataset_id).dataset

    def stored(self, session_id: str, dataset_id: str) -> StoredDataset:
        found = self._records.dataset(session_id, dataset_id)
        if found is None:
            # It may have just expired. Don't leave the files until the next sweep.
            for expired in self._records.expired_datasets():
                if expired.id == dataset_id:
                    self._delete(expired)
            raise dataset_not_found()
        if not found.dataset.path.exists():
            # Free hosts clear the disk when they restart, while the records live elsewhere.
            self._delete(found.dataset)
            raise dataset_not_found()
        return found

    def all(self, session_id: str) -> list[StoredDataset]:
        return [
            found for found in self._records.datasets(session_id) if found.dataset.path.exists()
        ]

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
            return self._records.add_dataset(session_id, *_details(loaded))
        except BaseException:
            datasets.delete(loaded.dataset)
            raise

    def add_files(self, session_id: str, dataset_id: str, files: Files) -> StoredDataset:
        before = self.stored(session_id, dataset_id)
        loaded = datasets.add_files(before.dataset, files)
        self._findings.pop(dataset_id, None)
        loaded.notes[:0] = before.notes
        after = self._records.update_dataset(session_id, *_details(loaded))
        if after is None:  # Deleted in another tab while the file was loading.
            datasets.delete(loaded.dataset)
            raise dataset_not_found()
        return after

    def delete(self, session_id: str, dataset_id: str) -> None:
        self._delete(self.stored(session_id, dataset_id).dataset)

    def findings(self, dataset: Dataset) -> list[FileFinding]:
        """The file check, worked out once for each version of the files."""
        version = dataset.path.stat().st_mtime_ns
        known = self._findings.get(dataset.id)
        if known and known[0] == version:
            return known[1]
        found = file_check.check_files(dataset)
        if len(self._findings) >= 100:
            self._findings.clear()
        self._findings[dataset.id] = (version, found)
        return found

    def sweep(self) -> None:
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
        if expired:
            log.info("sweep deleted=%d of=%d", deleted, len(expired))

    def _delete(self, dataset: Dataset) -> None:
        # Files first: if that fails, the record stays and the next sweep tries again.
        datasets.delete(dataset)
        self._records.forget_dataset(dataset.id)
        self._findings.pop(dataset.id, None)


def _details(loaded: LoadedFiles) -> tuple[Dataset, list[Table], list[Link], list[str]]:
    dataset = loaded.dataset
    return dataset, datasets.describe(dataset), datasets.links(dataset), loaded.notes
