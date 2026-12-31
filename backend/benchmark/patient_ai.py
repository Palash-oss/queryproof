"""The product's own AI adapter, made patient, with a memory.

It leaves a gap between calls, waits out rate limits, and keeps every reply in a file that git
ignores, so a stopped run carries on where it was.
"""

import hashlib
import json
import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from queryproof import ai
from queryproof.ai import AiSettings, AiUnavailable, FailedQuery, Written
from queryproof.models import Definition, Table

SECONDS_BETWEEN_CALLS = 6.0
# How long to wait when every model is busy or over its limit. After the last one, stop.
WAITS = (30.0, 65.0, 120.0)
# A provider that is busy, over quota or slow. Anything else is a reply the product can't use.
TRY_LATER = {"429", "500", "502", "503", "504", "ReadTimeout", "ConnectTimeout", "ConnectError"}


class QuotaRanOut(Exception):
    """Not an AiUnavailable, so that the answerer doesn't take it for a missing second query."""


class _Failures(logging.Handler):
    """The adapter says why a call failed only in its log."""

    def __init__(self) -> None:
        super().__init__()
        self.kinds: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.kinds.append(record.getMessage().rpartition("failed=")[2])


class PatientAi(ai.Ai):
    def __init__(self, settings: AiSettings, replies: Path) -> None:
        self.requests_sent = 0
        super().__init__(settings, transport=_Counted(self), adapts=False)
        # ("first" or "second", model), one for each reply since the list was last cleared.
        self.models_used: list[tuple[str, str]] = []
        self._file = replies
        self._saved: dict[str, Any] = (
            json.loads(replies.read_text(encoding="utf-8")) if replies.exists() else {}
        )
        self._used: set[str] = set()
        self._last_call = 0.0
        self._who = [settings.gemini_model, settings.gemini_second_model, settings.backup_model]
        self._failures = _Failures()
        ai.log.addHandler(self._failures)

    @property
    def configured(self) -> bool:
        # Saved replies need no key.
        return True

    def write_query(
        self,
        schema: list[Table],
        definitions: list[Definition],
        question: str,
        *,
        choice: str | None = None,
        failed: FailedQuery | None = None,
    ) -> Written:
        broken = [failed.sql, failed.error] if failed else None
        return self._patiently(
            ["first", ai.INSTRUCTIONS, *_plain(schema, definitions), question, choice, broken],
            lambda: super(PatientAi, self).write_query(
                schema, definitions, question, choice=choice, failed=failed
            ),
        )

    def write_second_query(
        self,
        schema: list[Table],
        definitions: list[Definition],
        question: str,
        *,
        choice: str | None = None,
    ) -> Written:
        instructions = ai.INSTRUCTIONS + ai.SECOND_INSTRUCTIONS
        return self._patiently(
            ["second", instructions, *_plain(schema, definitions), question, choice],
            lambda: super(PatientAi, self).write_second_query(
                schema, definitions, question, choice=choice
            ),
        )

    def replies_from(self) -> list[str]:
        """The first and last days on which the replies in this run were written."""
        days = sorted(self._saved[key]["at"][:10] for key in self._used)
        return [days[0], days[-1]] if days else []

    def replies_used(self) -> int:
        return len(self._used)

    def _patiently(self, asked: list[Any], call: Callable[[], Written]) -> Written:
        key = hashlib.sha256(json.dumps([self._who, *asked]).encode()).hexdigest()
        if key not in self._saved:
            self._saved[key] = self._ask_until_answered(call)
            self._file.parent.mkdir(parents=True, exist_ok=True)
            self._file.write_text(
                json.dumps(self._saved, indent=1, ensure_ascii=False), encoding="utf-8"
            )
        self._used.add(key)
        saved = self._saved[key]
        if saved["reply"] is None:
            self.models_used.append((asked[0], "none"))
            raise AiUnavailable
        self.models_used.append((asked[0], saved["model"]))
        return Written(ai._read_reply(json.dumps(saved["reply"])), saved["model"])

    def _ask_until_answered(self, call: Callable[[], Written]) -> dict[str, Any]:
        for wait in (*WAITS, None):
            time.sleep(max(0.0, self._last_call + SECONDS_BETWEEN_CALLS - time.monotonic()))
            self._failures.kinds.clear()
            try:
                written = call()
            except AiUnavailable:
                kinds = set(self._failures.kinds)
                if refused := [kind for kind in kinds - TRY_LATER if kind.isdigit()]:
                    raise SystemExit(f"The AI provider refused the call: {refused}") from None
                if not kinds & TRY_LATER:
                    # It answered, but not with anything the product accepts. That's a result.
                    return {"reply": None, "model": None, "at": _now()}
            else:
                return {
                    "reply": written.reply.model_dump(),
                    "model": written.model,
                    "at": _now(),
                }
            finally:
                self._last_call = time.monotonic()
            if wait is not None:
                time.sleep(wait)
        raise QuotaRanOut("The AI is still busy or over its limit after several waits.")


class _Counted(httpx.HTTPTransport):
    def __init__(self, owner: PatientAi) -> None:
        super().__init__()
        self._owner = owner

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self._owner.requests_sent += 1
        return super().handle_request(request)


def _plain(schema: list[Table], definitions: list[Definition]) -> list[Any]:
    return [[item.model_dump() for item in items] for items in (schema, definitions)]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
