"""Limits that keep one visitor from using everything."""

import hashlib
import ipaddress
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

HOUR = 60 * 60
DAY = 24 * HOUR

# Two people's queries at a time: the free server has 512 MB of memory.
QUERIES_AT_ONCE = 2
SLOT_WAIT_SECONDS = 15.0


@dataclass(frozen=True)
class Limit:
    """At most `count` of `action` from one visitor in `seconds`."""

    action: str
    count: int
    seconds: int


@dataclass(frozen=True)
class Limits:
    per_session: tuple[Limit, ...] = (
        Limit("answer", 30, 60),
        Limit("ai_question", 20, HOUR),
        Limit("upload", 20, HOUR),
        # Cleaning up one messy file can take a dozen.
        Limit("repair", 60, HOUR),
        Limit("read", 240, 60),
    )
    # Higher, because one office or college can share an address.
    per_ip: tuple[Limit, ...] = (
        Limit("answer", 60, 60),
        Limit("ai_question", 40, DAY),
        Limit("upload", 40, HOUR),
        Limit("repair", 120, HOUR),
        Limit("read", 600, 60),
    )

    def on(self, action: str, session_id: str, ip: str) -> list[tuple[tuple[str, str, str], Limit]]:
        """The limits for one action, each with what to count it under."""
        return [
            ((action, kind, visitor), limit)
            for kind, visitor, limits in (
                ("session", session_id, self.per_session),
                ("ip", ip, self.per_ip),
            )
            for limit in limits
            if limit.action == action
        ]


class TooMany(Exception):
    def __init__(self, action: str, wait_seconds: int) -> None:
        super().__init__(action)
        self.action = action
        self.wait_seconds = wait_seconds


class ServerBusy(Exception):
    """Too many queries are running."""


class RateLimiter:
    """Remembers recent actions in memory, so a restart forgets them. That suits one server.
    The daily cap on AI calls is what protects the quota, and `records` keeps that one."""

    def __init__(
        self, limits: Limits | None = None, *, now: Callable[[], float] = time.monotonic
    ) -> None:
        self._limits = limits or Limits()
        self._now = now
        self._lock = threading.Lock()
        self._times: dict[tuple[str, str, str], tuple[int, deque[float]]] = {}
        self._next_tidy = 0.0

    def use(self, action: str, session_id: str, ip: str) -> None:
        """Count one action, or raise TooMany and count nothing."""
        now = self._now()
        with self._lock:
            self._tidy(now)
            recent = []
            for key, limit in self._limits.on(action, session_id, ip):
                times = self._times.setdefault(key, (limit.seconds, deque()))[1]
                while times and times[0] <= now - limit.seconds:
                    times.popleft()
                if len(times) >= limit.count:
                    raise TooMany(action, int(times[0] + limit.seconds - now) + 1)
                recent.append(times)
            for times in recent:
                times.append(now)

    def _tidy(self, now: float) -> None:
        """Forget visitors whose last action no longer counts."""
        if now < self._next_tidy:
            return
        self._next_tidy = now + 60
        self._times = {
            key: (seconds, times)
            for key, (seconds, times) in self._times.items()
            if times and times[-1] > now - seconds
        }


class SharedRateLimiter:
    """Keeps the counts in the records database, so the limits hold when several servers run.

    It counts in fixed windows: the first action starts one, and when it ends the count starts
    again. That needs one small write for each action, instead of a list of every one.
    """

    def __init__(
        self, count: Callable[[list[tuple[str, Limit]]], int | None], limits: Limits | None = None
    ) -> None:
        """`count` is `Records.count_action`."""
        self._count = count
        self._limits = limits or Limits()

    def use(self, action: str, session_id: str, ip: str) -> None:
        """Count one action, or raise TooMany and count nothing."""
        # Only a hash of the address is stored.
        named = [
            (hashlib.sha256("|".join(key).encode()).hexdigest(), limit)
            for key, limit in self._limits.on(action, session_id, ip)
        ]
        wait = self._count(named) if named else None
        if wait is not None:
            raise TooMany(action, wait)


class QuerySlots:
    """Lets a few queries run at once. The rest wait their turn, but not for ever."""

    def __init__(
        self, count: int = QUERIES_AT_ONCE, *, wait_seconds: float = SLOT_WAIT_SECONDS
    ) -> None:
        self._free = threading.BoundedSemaphore(count)
        self._wait_seconds = wait_seconds

    @contextmanager
    def slot(self) -> Iterator[None]:
        if not self._free.acquire(timeout=self._wait_seconds):
            raise ServerBusy
        try:
            yield
        finally:
            self._free.release()


def client_ip(peer: str, forwarded_for: str, trusted_proxies: int) -> str:
    """The visitor's address.

    Anyone can send X-Forwarded-For. Each proxy adds the address it saw to the end, so with two
    trusted proxies only the second from the end can be believed.
    """
    address = peer
    hops = [hop.strip() for hop in forwarded_for.split(",")]
    if trusted_proxies > 0 and len(hops) >= trusted_proxies:
        address = hops[-trusted_proxies]
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return peer
    if isinstance(parsed, ipaddress.IPv6Address):
        if parsed.ipv4_mapped:
            return str(parsed.ipv4_mapped)
        # One home gets a whole /64, so count it as one visitor.
        return str(ipaddress.ip_network((parsed, 64), strict=False).network_address)
    return str(parsed)
