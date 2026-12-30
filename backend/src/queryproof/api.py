"""The HTTP API. Start it with: uvicorn queryproof.api:app

docs/CONTRACT.md lists every address and shape. Each function here only connects one address
to the module that does the work.
"""

import asyncio
import json
import logging
import os
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Annotated, Any, Literal, Self

from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints, model_validator
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException
from starlette.types import Scope

from queryproof import answerer, datasets, engine, menus, samples
from queryproof.ai import Ai, AiSettings, message_to_copy
from queryproof.answerer import Build, Helpers, PastedSql, Question
from queryproof.answers import Answer, AnswerSummary, public
from queryproof.csv_files import MAX_FILE_BYTES
from queryproof.datasets import MAX_FILES, ColumnProfile
from queryproof.errors import AiCapReached, ApiError, Refused, explain
from queryproof.guard import Guard, log_unexpected, set_up_logging
from queryproof.library import Library
from queryproof.limits import Limits, QuerySlots, RateLimiter, client_ip
from queryproof.menus import MenuChoice, MenuOptions
from queryproof.models import CheckId, Dataset, Definition, Link, Result, Table
from queryproof.records import Records, StoredDataset, database_url

log = logging.getLogger(__name__)

SWEEP_SECONDS = 5 * 60
DEFAULT_AI_DAILY_LIMIT = 200
MAX_DEFINITIONS = 20
MEGABYTE = 1024 * 1024
# One upload in total: a file of the largest size, with a little room for a second.
MAX_UPLOAD_BYTES = MAX_FILE_BYTES + 4 * MEGABYTE
BENCHMARK_FILE = Path(__file__).with_name("benchmark_results.json")


def _no_nul(length: int) -> StringConstraints:
    return StringConstraints(
        strip_whitespace=True, min_length=1, max_length=length, pattern=r"^[^\x00]*$"
    )


type QuestionText = Annotated[str, _no_nul(500)]
type ChoiceText = Annotated[str, _no_nul(200)]
type SqlText = Annotated[str, _no_nul(20_000)]


class AnswerRequest(BaseModel):
    """One of a question, SQL or a menu choice."""

    dataset_id: str
    question: QuestionText | None = None
    choice: ChoiceText | None = None
    sql: SqlText | None = None
    build: MenuChoice | None = None

    @model_validator(mode="after")
    def exactly_one(self) -> Self:
        if sum(part is not None for part in (self.question, self.sql, self.build)) != 1:
            raise ValueError("Send one of question, sql or build")
        return self

    def request(self) -> answerer.Request:
        if self.sql is not None:
            return PastedSql(self.sql)
        if self.build is not None:
            return Build(self.build)
        return Question(self.question or "", self.choice)


class DatasetInfo(BaseModel):
    id: str
    name: str
    currency: str | None
    tables: list[Table]
    links: list[Link]
    definitions: list[Definition]
    delete_at: datetime | None
    notes: list[str]


class SuggestedQuestion(BaseModel):
    question: str


class AiMessage(BaseModel):
    message: str


class Status(BaseModel):
    ai_available: bool
    build_commit: str | None


class Health(BaseModel):
    status: Literal["ok"]


@dataclass(frozen=True)
class Visitor:
    session_id: str
    ip: str


@dataclass(frozen=True)
class Services:
    records: Records
    library: Library
    ai: Ai
    limiter: RateLimiter
    slots: QuerySlots
    ai_daily_limit: int
    trusted_proxies: int


class Page:
    """Which of the rows behind a problem to send."""

    def __init__(
        self,
        offset: Annotated[int, Query(ge=0, le=10_000_000)] = 0,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> None:
        self._offset = offset
        self._limit = limit

    def of(self, dataset: Dataset, sql: str) -> Result:
        with engine.connect(dataset) as db:
            return engine.run(db, sql, max_rows=self._limit, offset=self._offset)


def create_app(*, ai: Ai | None = None, limits: Limits | None = None) -> FastAPI:
    """Tests pass their own AI and limits. Everything else comes from the environment."""
    set_up_logging()
    data_dir = Path(os.environ.get("QUERYPROOF_DATA_DIR") or datasets.DEFAULT_DATA_DIR)
    records = Records(
        database_url(os.environ.get("DATABASE_URL"), data_dir),
        starting_definitions=samples.starting_definitions,
        sample_id=datasets.SAMPLE_ID,
    )
    services = Services(
        records=records,
        library=Library(records),
        ai=ai or Ai(AiSettings.from_env()),
        limiter=RateLimiter(limits),
        slots=QuerySlots(),
        ai_daily_limit=_whole_number("AI_DAILY_LIMIT", DEFAULT_AI_DAILY_LIMIT),
        trusted_proxies=_whole_number("TRUSTED_PROXY_COUNT", 0),
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        set_up_logging()
        sweeping = asyncio.create_task(_keep_sweeping(services.library))
        yield
        sweeping.cancel()
        with suppress(asyncio.CancelledError):
            await sweeping
        services.ai.close()
        records.close()

    # The documentation page loads scripts from another site, which the page rules forbid.
    app = FastAPI(title="QueryProof", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_middleware(
        Guard,
        secure_cookies=os.environ.get("QUERYPROOF_SECURE_COOKIES") == "1",
        upload_bytes=MAX_UPLOAD_BYTES,
        other_bytes=MEGABYTE,
    )
    _add_error_handlers(app)
    _add_dataset_routes(app, services)
    _add_answer_routes(app, services)
    _add_other_routes(app, services)

    web_dir = os.environ.get("QUERYPROOF_WEB_DIR")
    if web_dir:
        app.mount("/", SinglePageSite(directory=web_dir, html=True))
    return app


def _add_dataset_routes(app: FastAPI, services: Services) -> None:
    library, records, slots = services.library, services.records, services.slots
    reader = Depends(_visitor(services, "read"))
    uploader = Depends(_visitor(services, "upload"))

    def info(session_id: str, stored: StoredDataset) -> DatasetInfo:
        return DatasetInfo(
            id=stored.dataset.id,
            name=stored.dataset.name,
            currency=stored.dataset.currency,
            tables=stored.tables,
            links=stored.links,
            definitions=records.definitions(session_id, stored.dataset.id),
            delete_at=stored.delete_at,
            notes=stored.notes,
        )

    def sample_info(session_id: str) -> DatasetInfo:
        with slots.slot():
            sample = datasets.sample()
            tables, links = datasets.describe(sample), datasets.links(sample)
        return DatasetInfo(
            id=sample.id,
            name=sample.name,
            currency=sample.currency,
            tables=tables,
            links=links,
            definitions=records.definitions(session_id, sample.id),
            delete_at=None,
            notes=[],
        )

    def dataset_info(session_id: str, dataset_id: str) -> DatasetInfo:
        if dataset_id == datasets.SAMPLE_ID:
            return sample_info(session_id)
        return info(session_id, library.stored(session_id, dataset_id))

    @app.get("/api/datasets")
    def list_datasets(visitor: Visitor = reader) -> list[DatasetInfo]:
        own = [info(visitor.session_id, stored) for stored in library.all(visitor.session_id)]
        return [sample_info(visitor.session_id), *own]

    @app.post("/api/datasets")
    async def create_dataset(request: Request, visitor: Visitor = uploader) -> DatasetInfo:
        async with _uploaded(request) as files:

            def create() -> DatasetInfo:
                with slots.slot():
                    stored = library.create(visitor.session_id, _read(files))
                return info(visitor.session_id, stored)

            return await run_in_threadpool(create)

    @app.post("/api/datasets/practice")
    def create_practice_dataset(visitor: Visitor = uploader) -> DatasetInfo:
        with slots.slot():
            stored = library.create(visitor.session_id, samples.practice_files())
        return info(visitor.session_id, stored)

    @app.post("/api/datasets/{dataset_id}/files")
    async def add_files(
        dataset_id: str, request: Request, visitor: Visitor = uploader
    ) -> DatasetInfo:
        _refuse_sample(dataset_id)
        async with _uploaded(request) as files:

            def add() -> DatasetInfo:
                with slots.slot():
                    stored = library.add_files(visitor.session_id, dataset_id, _read(files))
                return info(visitor.session_id, stored)

            return await run_in_threadpool(add)

    @app.get("/api/practice/{filename}")
    def practice_file(filename: str) -> Response:
        data = samples.practice_file(filename)
        if data is None:
            raise HTTPException(404)
        # The name is one of ours, because the file was found.
        disposition = f'attachment; filename="{filename}"'
        return Response(data, media_type="text/csv", headers={"Content-Disposition": disposition})

    @app.get("/api/datasets/{dataset_id}")
    def get_dataset(dataset_id: str, visitor: Visitor = reader) -> DatasetInfo:
        return dataset_info(visitor.session_id, dataset_id)

    @app.delete("/api/datasets/{dataset_id}", status_code=204)
    def delete_dataset(dataset_id: str, visitor: Visitor = reader) -> None:
        _refuse_sample(dataset_id)
        library.delete(visitor.session_id, dataset_id)

    @app.get("/api/datasets/{dataset_id}/preview/{table}")
    def preview(dataset_id: str, table: str, visitor: Visitor = reader) -> Result:
        dataset = library.open(visitor.session_id, dataset_id)
        with slots.slot():
            return datasets.preview(dataset, table)

    @app.get("/api/datasets/{dataset_id}/columns/{table}/{column}")
    def column(
        dataset_id: str, table: str, column: str, visitor: Visitor = reader
    ) -> ColumnProfile:
        dataset = library.open(visitor.session_id, dataset_id)
        with slots.slot():
            return datasets.column_profile(dataset, table, column)

    @app.get("/api/datasets/{dataset_id}/file-check")
    def file_check(dataset_id: str, visitor: Visitor = reader) -> Any:
        dataset = library.open(visitor.session_id, dataset_id)
        with slots.slot():
            findings = library.findings(dataset)
        return [finding.model_dump(exclude={"evidence_sql"}) for finding in findings]

    @app.get("/api/datasets/{dataset_id}/file-check/{index}/evidence")
    def file_check_evidence(
        dataset_id: str,
        index: int,
        page: Annotated[Page, Depends()],
        visitor: Visitor = reader,
    ) -> Result:
        dataset = library.open(visitor.session_id, dataset_id)
        with slots.slot():
            findings = library.findings(dataset)
            if not 0 <= index < len(findings):
                raise _no_evidence()
            return page.of(dataset, findings[index].evidence_sql)

    @app.get("/api/datasets/{dataset_id}/questions")
    def questions(dataset_id: str, visitor: Visitor = reader) -> list[SuggestedQuestion]:
        if dataset_id == datasets.SAMPLE_ID:
            return [SuggestedQuestion(question=text) for text in samples.suggested_questions()]
        dataset = library.open(visitor.session_id, dataset_id)
        saved = records.definitions(visitor.session_id, dataset_id)
        with slots.slot():
            return [SuggestedQuestion(question=text) for text in _suggestions(dataset, saved)]

    @app.get("/api/datasets/{dataset_id}/menus")
    def menu_options(dataset_id: str, visitor: Visitor = reader) -> MenuOptions:
        dataset = library.open(visitor.session_id, dataset_id)
        with slots.slot():
            return menus.options(dataset, records.definitions(visitor.session_id, dataset_id))

    @app.put("/api/datasets/{dataset_id}/definitions")
    def save_definitions(
        dataset_id: str, wanted: list[Definition], visitor: Visitor = reader
    ) -> list[Definition]:
        tables = dataset_info(visitor.session_id, dataset_id).tables
        _refuse_bad_definitions(wanted, tables)
        return records.save_definitions(visitor.session_id, dataset_id, wanted)

    @app.get("/api/datasets/{dataset_id}/ai-message")
    def ai_message(
        dataset_id: str,
        question: Annotated[str, Query(max_length=500)] = "",
        visitor: Visitor = reader,
    ) -> AiMessage:
        tables = dataset_info(visitor.session_id, dataset_id).tables
        return AiMessage(message=message_to_copy(tables, question))


def _add_answer_routes(app: FastAPI, services: Services) -> None:
    library, records = services.library, services.records
    reader = Depends(_visitor(services, "read"))
    asker = Depends(_visitor(services, "answer"))

    def count_ai_call() -> None:
        if not records.use_ai_call(services.ai_daily_limit):
            raise AiCapReached

    helpers = Helpers(ai=services.ai, query_slot=services.slots.slot, count_ai_call=count_ai_call)

    @app.post("/api/answers", response_class=StreamingResponse)
    def create_answer(body: AnswerRequest, visitor: Visitor = asker) -> StreamingResponse:
        dataset = library.open(visitor.session_id, body.dataset_id)
        saved = records.definitions(visitor.session_id, body.dataset_id)
        request = body.request()
        if isinstance(request, Question) and dataset.id != datasets.SAMPLE_ID:
            # A suggested question came from the menus, so it's answered from them without the AI.
            with services.slots.slot():
                choice = _suggestions(dataset, saved).get(request.text)
            request = Build(choice) if choice else request
        if services.ai.configured and answerer.needs_ai(dataset, request):
            services.limiter.use("ai_question", visitor.session_id, visitor.ip)
            if records.ai_calls_today() >= services.ai_daily_limit:
                raise AiCapReached
        events = answerer.answer(dataset, saved, request, helpers)
        # Starlette runs a plain generator in a worker thread, one step at a time. When the
        # browser leaves, it stops asking for steps, so no more queries or AI calls are made.
        return StreamingResponse(
            _stream(events, lambda answer: records.save_answer(visitor.session_id, answer)),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    def find(visitor: Visitor, answer_id: str) -> Answer:
        found = records.answer(visitor.session_id, answer_id)
        if found is None:
            raise Refused(
                404,
                "answer_not_found",
                "We couldn't find that answer. Answers are deleted with their dataset.",
                "Open another from your history, or ask again.",
            )
        return found

    @app.get("/api/answers")
    def history(visitor: Visitor = reader) -> list[AnswerSummary]:
        return records.history(visitor.session_id)

    @app.get("/api/answers/{answer_id}")
    def get_answer(answer_id: str, visitor: Visitor = reader) -> Any:
        return public(find(visitor, answer_id))

    @app.get("/api/answers/{answer_id}/evidence/{check}")
    def evidence(
        answer_id: str,
        check: CheckId,
        page: Annotated[Page, Depends()],
        visitor: Visitor = reader,
    ) -> Result:
        answer = find(visitor, answer_id)
        checks = answer.first.checks if answer.first else []
        sql = next((c.evidence_sql for c in checks if c.id == check), None)
        if not sql:
            raise _no_evidence()
        dataset = library.open(visitor.session_id, answer.dataset_id)
        with services.slots.slot():
            return page.of(dataset, sql)


def _add_other_routes(app: FastAPI, services: Services) -> None:
    @app.get("/api/status")
    def status() -> Status:
        commit = os.environ.get("BUILD_COMMIT") or os.environ.get("RENDER_GIT_COMMIT")
        return Status(ai_available=services.ai.configured, build_commit=commit or None)

    @app.get("/api/benchmark")
    def benchmark() -> Any:
        try:
            return json.loads(BENCHMARK_FILE.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise Refused(
                404,
                "no_benchmark",
                "No benchmark has been published yet.",
                "Try the wrong queries on the Test it page instead.",
            ) from None

    @app.get("/api/health", responses={503: {"model": ApiError}})
    def health() -> Health:
        with engine.connect(datasets.sample()) as db:
            engine.run(db, "SELECT id FROM orders LIMIT 1")
        return Health(status="ok")

    # Keep this after the real /api routes: it catches only what they didn't.
    @app.api_route(
        "/api/{path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    def unknown_api_path(path: str) -> None:
        raise HTTPException(404)


def _visitor(services: Services, action: str) -> Callable[[Request], Visitor]:
    """Who is asking, counted against their limit."""

    def visitor(request: Request) -> Visitor:
        found = Visitor(
            session_id=request.state.session_id,
            ip=client_ip(
                request.client.host if request.client else "unknown",
                ",".join(request.headers.getlist("x-forwarded-for")),
                services.trusted_proxies,
            ),
        )
        services.limiter.use(action, found.session_id, found.ip)
        return found

    return visitor


def _stream(events: Iterator[answerer.Event], save: Callable[[Answer], None]) -> Iterator[str]:
    """Write each event for the browser. Always ends with `done` or `error`."""
    started = time.monotonic()
    try:
        for event in events:
            if isinstance(event.data, Answer):
                save(event.data)
                log.info(
                    "answer id=%s dataset=%s kind=%s outcome=%s label=%s ms=%d",
                    event.data.id,
                    event.data.dataset_id,
                    event.data.kind,
                    event.data.outcome,
                    event.data.label,
                    event.data.ms,
                )
            yield _event(event.name, public(event.data))
    except Exception as error:
        problem = explain(error)
        log_unexpected(error, problem)
        log.info(
            "answer error=%s ms=%d", problem.body.code, round((time.monotonic() - started) * 1000)
        )
        yield _event("error", problem.body.model_dump())


def _event(name: str, data: Any) -> str:
    # JSON puts line breaks as \n, so the data is always one line.
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


@asynccontextmanager
async def _uploaded(request: Request) -> AsyncIterator[list[UploadFile]]:
    """The files in a form. Each is on disk until it's read, not in memory."""
    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        raise _no_files()
    async with request.form(max_files=MAX_FILES + 1, max_fields=10) as form:
        files = [part for part in form.getlist("files") if isinstance(part, UploadFile)]
        if not files:
            raise _no_files()
        yield files


def _read(files: list[UploadFile]) -> list[tuple[str, bytes]]:
    return [(file.filename or "file.csv", file.file.read()) for file in files]


def _suggestions(dataset: Dataset, definitions: list[Definition]) -> dict[str, MenuChoice]:
    """A few different questions from the menus, so a new dataset has somewhere to start."""
    options = menus.options(dataset, definitions)
    choices = []
    for how in ("total", "average", "count"):
        measure = next((m for m in options.measures if m.how == how), None)
        if measure is None:
            continue
        plain = MenuChoice(how=measure.how, table=measure.table, column=measure.column)
        choices.append(plain)
        if measure.groups and how != "average":
            group = measure.groups[0]
            grouped = menus.GroupChoice(table=group.table, column=group.column)
            choices.append(plain.model_copy(update={"group": grouped}))
    return {menus.build(dataset, definitions, choice).question: choice for choice in choices}


def _refuse_sample(dataset_id: str) -> None:
    if dataset_id == datasets.SAMPLE_ID:
        raise Refused(
            403,
            "sample_is_fixed",
            "The sample shop can't be changed or deleted.",
            "Add your own file as a new dataset.",
        )


def _refuse_bad_definitions(wanted: list[Definition], tables: list[Table]) -> None:
    def bad(message: str, fix: str) -> Refused:
        return Refused(422, "bad_definition", message, fix)

    if len(wanted) > MAX_DEFINITIONS:
        raise bad(f"A dataset can have {MAX_DEFINITIONS} definitions.", "Delete one first.")
    if len({definition.id for definition in wanted}) < len(wanted):
        raise bad("Two definitions have the same id.", "Reload the page and try again.")
    columns = {table.name: {column.name for column in table.columns} for table in tables}
    for definition in wanted:
        text = [definition.id, definition.word, str(definition.rule.value)]
        if not definition.word.strip() or any(len(t) > 200 or "\x00" in t for t in text):
            raise bad("A definition needs a word of its own.", "Keep each part under 200 letters.")
        if not {definition.column, definition.rule.column} <= columns.get(definition.table, set()):
            raise bad(
                "A definition uses a column this dataset doesn't have.",
                "Choose the table and columns from the lists.",
            )


def _no_files() -> Refused:
    return Refused(422, "no_files", "No file was added.", "Choose at least one CSV file.")


def _no_evidence() -> Refused:
    return Refused(
        404,
        "no_evidence",
        "There are no rows to show for this check.",
        "Only a problem that was found has rows behind it.",
    )


def _whole_number(name: str, default: int) -> int:
    value = os.environ.get(name, "").strip()
    return int(value) if value.isdigit() else default


async def _keep_sweeping(library: Library) -> None:
    while True:
        try:
            await run_in_threadpool(library.sweep)
        except Exception as error:
            # The database may be back by the next time.
            log.warning("sweep failed=%s", type(error).__name__)
        await asyncio.sleep(SWEEP_SECONDS)


class SinglePageSite(StaticFiles):
    """Serves the built web page. Addresses such as /history open the page too."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except HTTPException as error:
            is_missing_file = PurePosixPath(scope["path"]).suffix != ""
            if error.status_code != 404 or is_missing_file:
                raise
            return await super().get_response("index.html", scope)


def _add_error_handlers(app: FastAPI) -> None:
    """Give FastAPI's own errors our shape. `guard` does the same for every other error."""

    @app.exception_handler(RequestValidationError)
    def invalid_request(request: Request, error: Exception) -> JSONResponse:
        return _error(
            Refused(
                422,
                "invalid_request",
                "We couldn't read that request.",
                "Check that nothing is missing or too long. A question can have 500 characters.",
            )
        )

    @app.exception_handler(HTTPException)
    def http_error(request: Request, error: HTTPException) -> JSONResponse:
        if error.status_code == 404:
            return _error(Refused(404, "not_found", "There's nothing here.", "Check the address."))
        if error.status_code == 413:
            size = MAX_FILE_BYTES // MEGABYTE
            return _error(
                Refused(
                    413,
                    "too_large",
                    f"That's too big. A file can be up to {size} MB.",
                    "Remove columns or rows you don't need, or add the files one at a time.",
                )
            )
        return _error(
            Refused(
                error.status_code,
                "request_refused",
                "That request isn't allowed here.",
                "Check the address and the request method.",
            )
        )


def _error(problem: Refused) -> JSONResponse:
    return JSONResponse(problem.body.model_dump(), status_code=problem.status)


app = create_app()
