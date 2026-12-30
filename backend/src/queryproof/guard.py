"""Guard: stands in front of every request. Session cookie, size limit, refusing requests from
other sites, security headers, and a log that never holds a question or a cell value."""

import hashlib
import logging
import re
import secrets
import sys
import time
import traceback
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from queryproof.ai import AiUnavailable
from queryproof.errors import Refused, explain

log = logging.getLogger(__name__)

HERE = Path(__file__).parent
COOKIE = "queryproof_session"
COOKIE_SECONDS = 30 * 24 * 60 * 60

SECURITY_HEADERS = {
    # React sets style attributes and the SQL editor adds a style element.
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class BodyTooLarge(HTTPException):
    """An HTTPException, so FastAPI passes it on instead of calling it a bad body."""

    def __init__(self) -> None:
        super().__init__(413)


class Guard:
    def __init__(
        self, app: ASGIApp, *, secure_cookies: bool, upload_bytes: int, other_bytes: int
    ) -> None:
        self._app = app
        self._secure_cookies = secure_cookies
        self._upload_bytes = upload_bytes
        self._other_bytes = other_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        started = time.monotonic()
        headers = Headers(scope=scope)
        is_api = scope["path"].startswith("/api/")
        status = 0

        token = _token(headers) if is_api else None
        is_new = is_api and token is None
        if is_new:
            token = secrets.token_urlsafe(32)
        if token:
            # Only this hash is stored or passed on. The cookie itself never is.
            session_id = hashlib.sha256(token.encode()).hexdigest()
            scope.setdefault("state", {})["session_id"] = session_id

        async def send_with_headers(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                sent = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    sent[name] = value
                if is_api and "cache-control" not in sent:
                    sent["Cache-Control"] = "no-store"
                if is_new and token:
                    sent.append("Set-Cookie", self._cookie(token, scope, headers))
            await send(message)

        try:
            if is_api and _is_from_another_site(scope["method"], headers):
                raise Refused(
                    403,
                    "cross_site_request",
                    "That request came from another website.",
                    "Open QueryProof itself and try again.",
                )
            limit = self._upload_bytes if _is_upload(headers) else self._other_bytes
            await self._app(scope, _limited(receive, headers, limit), send_with_headers)
        except ClientDisconnect:
            pass
        except Exception as error:
            problem = explain(error)
            log_unexpected(error, problem)
            if status:  # Too late to say anything else, so cut the reply off.
                raise ConnectionAbortedError from None
            response = JSONResponse(problem.body.model_dump(), status_code=problem.status)
            await response(scope, receive, send_with_headers)
        finally:
            if is_api:
                log.info(
                    "%s %s status=%d ms=%d",
                    scope["method"],
                    # The address as written in the code, such as /api/datasets/{dataset_id}.
                    getattr(scope.get("route"), "path", "unmatched"),
                    status,
                    round((time.monotonic() - started) * 1000),
                )

    def _cookie(self, token: str, scope: Scope, headers: Headers) -> str:
        proto = headers.get("x-forwarded-proto", scope.get("scheme", "http"))
        is_https = proto.split(",")[0].strip() == "https"
        secure = "; Secure" if self._secure_cookies or is_https else ""
        return f"{COOKIE}={token}; Path=/; Max-Age={COOKIE_SECONDS}; HttpOnly; SameSite=Lax{secure}"


def _token(headers: Headers) -> str | None:
    try:
        cookie = SimpleCookie(headers.get("cookie", "")).get(COOKIE)
    except CookieError:
        return None
    if cookie and re.fullmatch(r"[A-Za-z0-9_-]{43}", cookie.value):
        return cookie.value
    return None


def _is_from_another_site(method: str, headers: Headers) -> bool:
    """Browsers say where a request came from, and a web page can't change what they say."""
    if method in {"GET", "HEAD", "OPTIONS"}:
        return False
    if fetch_site := headers.get("sec-fetch-site"):
        return fetch_site not in {"same-origin", "none"}
    if origin := headers.get("origin"):
        return urlsplit(origin).netloc != headers.get("host")
    return False  # Not a browser, so there's no one else's cookie to misuse.


def _is_upload(headers: Headers) -> bool:
    return headers.get("content-type", "").startswith("multipart/form-data")


def _limited(receive: Receive, headers: Headers, limit: int) -> Receive:
    """Count the body as it arrives, because the length someone claims can be false."""
    length = headers.get("content-length", "")
    claims_too_much = length.isdigit() and int(length) > limit
    received = 0

    async def limited() -> Message:
        nonlocal received
        if claims_too_much and not received:
            raise BodyTooLarge
        message = await receive()
        received += len(message.get("body", b""))
        if received > limit:
            raise BodyTooLarge
        return message

    return limited


def _place(error: BaseException) -> str:
    frames = traceback.extract_tb(error.__traceback__)
    ours = [frame for frame in frames if Path(frame.filename).is_relative_to(HERE)] or frames
    if not ours:
        return "unknown"
    return f"{Path(ours[-1].filename).name}:{ours[-1].lineno}"


def log_unexpected(error: Exception, problem: Refused) -> None:
    """The error's own words could hold a cell value, so log only its type and place."""
    if problem.status >= 500 and error is not problem and not isinstance(error, AiUnavailable):
        log.error("code=%s error=%s at=%s", problem.body.code, type(error).__name__, _place(error))


def set_up_logging() -> None:
    """Uvicorn's own access log writes the whole address, and one of ours holds a question."""
    logging.getLogger("uvicorn.access").disabled = True
    logger = logging.getLogger("queryproof")
    logger.setLevel(logging.INFO)
    if not logger.hasHandlers():
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        logger.addHandler(handler)
