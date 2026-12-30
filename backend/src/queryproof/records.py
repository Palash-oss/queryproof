"""Records: what the app remembers about sessions, datasets, definitions and answers.

Every read takes a session id. Something that doesn't exist and something that belongs to
another session both give None, so nobody can tell them apart.
"""

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import sqlalchemy as sa

from queryproof.answers import Answer, AnswerSummary
from queryproof.models import Dataset, Definition, Link, Rule, Table

KEEP_DATASETS_FOR = timedelta(hours=24)
KEEP_SESSIONS_FOR = timedelta(days=30)
HISTORY_LENGTH = 100

_tables = sa.MetaData()


def _when(name: str) -> sa.Column[datetime]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


sessions = sa.Table(
    "sessions",
    _tables,
    # A hash of the cookie, so a leaked database can't be used to open someone's session.
    sa.Column("id", sa.String(64), primary_key=True),
    _when("created_at"),
)

datasets = sa.Table(
    "datasets",
    _tables,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("session_id", sa.String(64), nullable=False, index=True),
    sa.Column("name", sa.Text, nullable=False),
    sa.Column("path", sa.Text, nullable=False),
    sa.Column("currency", sa.Text),
    sa.Column("columns", sa.JSON, nullable=False),
    sa.Column("links", sa.JSON, nullable=False),
    sa.Column("notes", sa.JSON, nullable=False),
    sa.Column("row_count", sa.BigInteger, nullable=False),
    _when("created_at"),
    sa.Column("delete_at", sa.DateTime(timezone=True), nullable=False, index=True),
)

definitions = sa.Table(
    "definitions",
    _tables,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("session_id", sa.String(64), nullable=False),
    # Not a foreign key: the sample shop has no row in datasets.
    sa.Column("dataset_id", sa.String(36), nullable=False),
    sa.Column("position", sa.Integer, nullable=False),
    # The id the browser uses for this definition.
    sa.Column("key", sa.Text, nullable=False),
    sa.Column("is_on", sa.Boolean, nullable=False),
    sa.Column("word", sa.Text, nullable=False),
    sa.Column("table_name", sa.Text, nullable=False),
    sa.Column("column_name", sa.Text, nullable=False),
    sa.Column("rule", sa.JSON, nullable=False),
    sa.Index("definitions_by_dataset", "session_id", "dataset_id"),
)

answers = sa.Table(
    "answers",
    _tables,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("session_id", sa.String(64), nullable=False),
    sa.Column("dataset_id", sa.String(36), nullable=False, index=True),
    sa.Column("dataset_name", sa.Text, nullable=False),
    sa.Column("question", sa.Text),
    sa.Column("first_sql", sa.Text),
    sa.Column("correction_sql", sa.Text),
    sa.Column("second_sql", sa.Text),
    sa.Column("label", sa.String(20)),
    sa.Column("model", sa.Text),
    sa.Column("ms", sa.Integer, nullable=False),
    _when("created_at"),
    # The whole answer as JSON, including the queries behind the evidence.
    sa.Column("answer", sa.Text, nullable=False),
    sa.Index("answers_by_session", "session_id", "created_at"),
)

ai_usage = sa.Table(
    "ai_usage",
    _tables,
    sa.Column("day", sa.Date, primary_key=True),
    sa.Column("calls", sa.Integer, nullable=False),
)


@dataclass(frozen=True)
class StoredDataset:
    dataset: Dataset
    tables: list[Table]
    links: list[Link]
    notes: list[str]
    delete_at: datetime


class DatasetGone(Exception):
    """The dataset was deleted while something about it was being saved."""


class Records:
    def __init__(
        self,
        url: str,
        *,
        starting_definitions: Callable[[], list[Definition]],
        sample_id: str,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """Nothing connects until the first use, so the site starts even if the database is down."""
        self._now = now
        self._sample_id = sample_id
        self._starting_definitions = starting_definitions
        self._db = _engine(url)
        self._ready = False
        self._getting_ready = threading.Lock()

    def create_tables(self) -> None:
        with self._getting_ready:
            if self._ready:
                return
            if self._db.dialect.name == "sqlite" and self._db.url.database:
                Path(self._db.url.database).parent.mkdir(parents=True, exist_ok=True)
            _tables.create_all(self._db)
            self._ready = True

    @contextmanager
    def _begin(self) -> Iterator[sa.Connection]:
        if not self._ready:
            self.create_tables()
        with self._db.begin() as db:
            yield db

    def close(self) -> None:
        self._db.dispose()

    # Datasets

    def add_dataset(
        self,
        session_id: str,
        dataset: Dataset,
        tables: list[Table],
        links: list[Link],
        notes: list[str],
    ) -> StoredDataset:
        now = self._now()
        stored = StoredDataset(dataset, tables, links, notes, now + KEEP_DATASETS_FOR)
        with self._begin() as db:
            self._keep_session(db, session_id)
            db.execute(
                datasets.insert().values(
                    id=dataset.id,
                    session_id=session_id,
                    created_at=now,
                    delete_at=stored.delete_at,
                    **_dataset_values(stored),
                )
            )
        return stored

    def update_dataset(
        self,
        session_id: str,
        dataset: Dataset,
        tables: list[Table],
        links: list[Link],
        notes: list[str],
    ) -> StoredDataset | None:
        """Save what changed after adding files. It is still deleted at the same time."""
        found = self.dataset(session_id, dataset.id)
        if found is None:
            return None
        stored = StoredDataset(dataset, tables, links, notes, found.delete_at)
        with self._begin() as db:
            changed = db.execute(
                datasets.update()
                .where(datasets.c.id == dataset.id, datasets.c.session_id == session_id)
                .values(**_dataset_values(stored))
            )
            updated = changed.rowcount > 0
        return stored if updated else None

    def dataset(self, session_id: str, dataset_id: str) -> StoredDataset | None:
        """None for an unknown id, someone else's, and one past its delete time."""
        with self._begin() as db:
            row = db.execute(
                datasets.select().where(
                    datasets.c.id == dataset_id,
                    datasets.c.session_id == session_id,
                    datasets.c.delete_at > self._now(),
                )
            ).one_or_none()
        return _stored(row) if row else None

    def datasets(self, session_id: str) -> list[StoredDataset]:
        with self._begin() as db:
            rows = db.execute(
                datasets.select()
                .where(datasets.c.session_id == session_id, datasets.c.delete_at > self._now())
                .order_by(datasets.c.created_at.desc())
            ).all()
        return [_stored(row) for row in rows]

    def forget_dataset(self, dataset_id: str) -> None:
        """Delete the dataset's record with its definitions and answers. The caller has already
        checked who owns it and deleted its files."""
        with self._begin() as db:
            db.execute(datasets.delete().where(datasets.c.id == dataset_id))
            db.execute(definitions.delete().where(definitions.c.dataset_id == dataset_id))
            db.execute(answers.delete().where(answers.c.dataset_id == dataset_id))

    def expired_datasets(self) -> list[Dataset]:
        with self._begin() as db:
            rows = db.execute(datasets.select().where(datasets.c.delete_at <= self._now())).all()
        return [_stored(row).dataset for row in rows]

    def forget_old_sessions(self) -> None:
        """Answers and definitions about the sample shop go with the cookie that made them."""
        old = sa.select(sessions.c.id).where(
            sessions.c.created_at <= self._now() - KEEP_SESSIONS_FOR
        )
        with self._begin() as db:
            for table in (answers, definitions):
                db.execute(
                    table.delete().where(
                        table.c.session_id.in_(old), table.c.dataset_id == self._sample_id
                    )
                )
            has_datasets = sa.exists().where(datasets.c.session_id == sessions.c.id)
            db.execute(sessions.delete().where(sessions.c.id.in_(old), ~has_datasets))

    # Definitions

    def definitions(self, session_id: str, dataset_id: str) -> list[Definition]:
        with self._begin() as db:
            rows = db.execute(
                definitions.select()
                .where(
                    definitions.c.session_id == session_id, definitions.c.dataset_id == dataset_id
                )
                .order_by(definitions.c.position)
            ).all()
            # The first write copies the starting definitions, so before that, use the originals.
            if not rows and dataset_id == self._sample_id and not _has_session(db, session_id):
                return self._starting_definitions()
        return [
            Definition(
                id=row.key,
                on=row.is_on,
                word=row.word,
                table=row.table_name,
                column=row.column_name,
                rule=Rule.model_validate(row.rule),
            )
            for row in rows
        ]

    def save_definitions(
        self, session_id: str, dataset_id: str, wanted: list[Definition]
    ) -> list[Definition]:
        """Replace the whole list."""
        with self._begin() as db:
            self._keep_session(db, session_id)
            self._require_dataset(db, session_id, dataset_id)
            db.execute(
                definitions.delete().where(
                    definitions.c.session_id == session_id, definitions.c.dataset_id == dataset_id
                )
            )
            _insert_definitions(db, session_id, dataset_id, wanted)
        return wanted

    # Answers

    def save_answer(self, session_id: str, answer: Answer) -> None:
        """Raises DatasetGone rather than keep an answer after its dataset was deleted."""
        first, second = answer.first, answer.second
        correction = first.correction if first else None
        with self._begin() as db:
            self._keep_session(db, session_id)
            self._require_dataset(db, session_id, answer.dataset_id)
            db.execute(
                answers.insert().values(
                    id=answer.id,
                    session_id=session_id,
                    dataset_id=answer.dataset_id,
                    dataset_name=answer.dataset_name,
                    question=answer.question,
                    first_sql=first.sql if first else None,
                    correction_sql=correction.inspection.sql if correction else None,
                    second_sql=second.sql if second else None,
                    label=answer.label,
                    model=answer.model,
                    ms=answer.ms,
                    created_at=answer.created_at,
                    answer=answer.model_dump_json(),
                )
            )

    def answer(self, session_id: str, answer_id: str) -> Answer | None:
        with self._begin() as db:
            text = db.execute(
                sa.select(answers.c.answer).where(
                    answers.c.id == answer_id,
                    answers.c.session_id == session_id,
                    self._dataset_is_open(),
                )
            ).scalar_one_or_none()
        return Answer.model_validate_json(text) if text else None

    def history(self, session_id: str) -> list[AnswerSummary]:
        with self._begin() as db:
            rows = db.execute(
                sa.select(
                    answers.c.id,
                    answers.c.dataset_id,
                    answers.c.dataset_name,
                    answers.c.question,
                    answers.c.first_sql,
                    answers.c.label,
                    answers.c.created_at,
                )
                .where(answers.c.session_id == session_id, self._dataset_is_open())
                .order_by(answers.c.created_at.desc(), answers.c.id)
                .limit(HISTORY_LENGTH)
            ).all()
        return [
            AnswerSummary(
                id=row.id,
                dataset_id=row.dataset_id,
                dataset_name=row.dataset_name,
                question=row.question,
                sql=row.first_sql,
                label=row.label,
                created_at=_utc(row.created_at),
            )
            for row in rows
        ]

    def _dataset_is_open(self) -> sa.ColumnElement[bool]:
        """An answer goes at the same moment as its dataset, even before the sweep runs."""
        return sa.or_(
            answers.c.dataset_id == self._sample_id,
            sa.exists().where(
                datasets.c.id == answers.c.dataset_id, datasets.c.delete_at > self._now()
            ),
        )

    # The daily cap on AI calls

    def ai_calls_today(self) -> int:
        with self._begin() as db:
            calls = db.execute(
                sa.select(ai_usage.c.calls).where(ai_usage.c.day == self._today())
            ).scalar_one_or_none()
        return calls or 0

    def use_ai_call(self, daily_limit: int) -> bool:
        """Count one call, unless today's are used up. One statement, so two visitors can't
        both take the last."""
        if daily_limit <= 0:
            return False
        today = self._today()
        add_one = (
            ai_usage.update()
            .where(ai_usage.c.day == today, ai_usage.c.calls < daily_limit)
            .values(calls=ai_usage.c.calls + 1)
        )
        with self._begin() as db:
            if db.execute(add_one).rowcount:
                return True
        try:
            with self._begin() as db:
                db.execute(ai_usage.insert().values(day=today, calls=1))
            return True
        except sa.exc.IntegrityError:
            # Today has a row: it's full, or someone else just made it.
            with self._begin() as db:
                return bool(db.execute(add_one).rowcount)

    def _today(self) -> date:
        return self._now().date()

    def _keep_session(self, db: sa.Connection, session_id: str) -> None:
        """Save the session the first time it writes something, with its sample definitions."""
        if _has_session(db, session_id):
            return
        try:
            with db.begin_nested():
                db.execute(sessions.insert().values(id=session_id, created_at=self._now()))
        except sa.exc.IntegrityError:
            return  # Another request from the same browser got there first.
        _insert_definitions(db, session_id, self._sample_id, self._starting_definitions())

    def _require_dataset(self, db: sa.Connection, session_id: str, dataset_id: str) -> None:
        if dataset_id == self._sample_id:
            return
        # The lock makes a delete wait, so it also removes what is about to be saved.
        found = db.execute(
            sa.select(datasets.c.id)
            .where(
                datasets.c.id == dataset_id,
                datasets.c.session_id == session_id,
                datasets.c.delete_at > self._now(),
            )
            .with_for_update()
        ).one_or_none()
        if found is None:
            raise DatasetGone


def database_url(value: str | None, data_dir: Path) -> str:
    """Hosts give postgres:// or postgresql://. SQLAlchemy needs to be told which driver."""
    if not value:
        file = sa.URL.create("sqlite", database=str(data_dir / "queryproof.sqlite"))
        return file.render_as_string(hide_password=False)
    for prefix in ("postgres://", "postgresql://"):
        if value.startswith(prefix):
            return "postgresql+psycopg://" + value.removeprefix(prefix)
    return value


def _engine(url: str) -> sa.Engine:
    # hide_parameters keeps questions and cell values out of error messages.
    if not url.startswith("sqlite"):
        return sa.create_engine(url, hide_parameters=True, pool_pre_ping=True, pool_size=5)

    engine = sa.create_engine(url, hide_parameters=True, connect_args={"timeout": 30})

    # Python's sqlite3 normally starts a transaction late, which lets two requests both read
    # before either writes. Taking the write lock first makes them queue instead.
    @sa.event.listens_for(engine, "connect")
    def no_automatic_begin(connection: Any, _: Any) -> None:
        connection.isolation_level = None

    @sa.event.listens_for(engine, "begin")
    def begin_with_a_lock(connection: sa.Connection) -> None:
        connection.exec_driver_sql("BEGIN IMMEDIATE")

    return engine


def _has_session(db: sa.Connection, session_id: str) -> bool:
    found = db.execute(sa.select(sessions.c.id).where(sessions.c.id == session_id))
    return found.one_or_none() is not None


def _insert_definitions(
    db: sa.Connection, session_id: str, dataset_id: str, wanted: list[Definition]
) -> None:
    if wanted:
        db.execute(
            definitions.insert(),
            [
                {
                    "id": str(uuid4()),
                    "session_id": session_id,
                    "dataset_id": dataset_id,
                    "position": position,
                    "key": definition.id,
                    "is_on": definition.on,
                    "word": definition.word,
                    "table_name": definition.table,
                    "column_name": definition.column,
                    "rule": definition.rule.model_dump(),
                }
                for position, definition in enumerate(wanted)
            ],
        )


def _dataset_values(stored: StoredDataset) -> dict[str, Any]:
    return {
        "name": stored.dataset.name,
        "path": str(stored.dataset.path),
        "currency": stored.dataset.currency,
        "columns": [table.model_dump() for table in stored.tables],
        "links": [link.model_dump() for link in stored.links],
        "notes": stored.notes,
        "row_count": sum(table.row_count for table in stored.tables),
    }


def _stored(row: sa.Row[Any]) -> StoredDataset:
    return StoredDataset(
        dataset=Dataset(id=row.id, name=row.name, path=Path(row.path), currency=row.currency),
        tables=[Table.model_validate(table) for table in row.columns],
        links=[Link.model_validate(link) for link in row.links],
        notes=list(row.notes),
        delete_at=_utc(row.delete_at),
    )


def _utc(value: datetime) -> datetime:
    """SQLite gives back times without a zone. They were saved in UTC."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
