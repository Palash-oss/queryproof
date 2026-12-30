"""The HTTP API. Start it with: uvicorn queryproof.api:app"""

import os
from pathlib import PurePosixPath
from typing import Literal

import duckdb
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.exceptions import HTTPException
from starlette.types import Scope

from queryproof.answerer import Answer, QuestionNotAvailable, answer
from queryproof.datasets import SAMPLE_ID, DatasetNotFound, DatasetUnavailable, open_dataset


class AnswerRequest(BaseModel):
    dataset_id: str
    question: str


class Health(BaseModel):
    status: Literal["ok"]


class ApiError(BaseModel):
    code: str
    message: str
    fix: str


def create_app() -> FastAPI:
    app = FastAPI(title="QueryProof")
    _add_error_handlers(app)

    @app.get("/api/health", responses={503: {"model": ApiError}})
    def health() -> Health:
        try:
            with open_dataset(SAMPLE_ID) as db:
                db.execute("SELECT id FROM orders LIMIT 1").fetchone()
        except duckdb.Error as error:
            raise DatasetUnavailable from error
        return Health(status="ok")

    @app.post(
        "/api/answers",
        responses={404: {"model": ApiError}, 422: {"model": ApiError}, 503: {"model": ApiError}},
    )
    def create_answer(request: AnswerRequest) -> Answer:
        return answer(request.dataset_id, request.question)

    # Keep this after the real /api routes: it catches only what they didn't.
    @app.api_route(
        "/api/{path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    def unknown_api_path(path: str) -> None:
        raise HTTPException(404)

    web_dir = os.environ.get("QUERYPROOF_WEB_DIR")
    if web_dir:
        app.mount("/", SinglePageSite(directory=web_dir, html=True))
    return app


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
    """Make every error a code, what happened, and what to do about it."""

    @app.exception_handler(DatasetNotFound)
    def dataset_not_found(request: Request, error: Exception) -> JSONResponse:
        return _error(
            404,
            "dataset_not_found",
            "We couldn't find that dataset.",
            'Use the sample shop: set dataset_id to "sample".',
        )

    @app.exception_handler(DatasetUnavailable)
    def dataset_unavailable(request: Request, error: Exception) -> JSONResponse:
        return _error(
            503,
            "dataset_unavailable",
            "We couldn't open the dataset.",
            "Try again in a minute. If you run this site, check that its data folder is writable.",
        )

    @app.exception_handler(QuestionNotAvailable)
    def question_not_available(request: Request, error: Exception) -> JSONResponse:
        return _error(
            422,
            "question_not_available",
            "We can't answer that question yet.",
            'Ask "What are our total sales?" instead.',
        )

    @app.exception_handler(RequestValidationError)
    def invalid_request(request: Request, error: Exception) -> JSONResponse:
        return _error(
            422,
            "invalid_request",
            "We couldn't read that request.",
            "Send JSON with a dataset_id and a question, both as text.",
        )

    @app.exception_handler(HTTPException)
    def http_error(request: Request, error: HTTPException) -> JSONResponse:
        if error.status_code == 404:
            return _error(404, "not_found", "There's nothing here.", "Check the address.")
        return _error(
            error.status_code,
            "request_refused",
            "That request isn't allowed here.",
            "Check the address and the request method.",
        )

    @app.exception_handler(Exception)
    def internal_error(request: Request, error: Exception) -> JSONResponse:
        return _error(500, "internal_error", "Something went wrong on our side.", "Try again.")


def _error(status: int, code: str, message: str, fix: str) -> JSONResponse:
    body = ApiError(code=code, message=message, fix=fix)
    return JSONResponse(body.model_dump(), status_code=status)


app = create_app()
