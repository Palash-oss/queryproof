import threading

import pytest

from queryproof.limits import (
    HOUR,
    Limit,
    Limits,
    QuerySlots,
    RateLimiter,
    ServerBusy,
    TooMany,
    client_ip,
)

SMALL = Limits(per_session=(Limit("answer", 2, 60),), per_ip=(Limit("answer", 3, 60),))


class Clock:
    time = 1000.0

    def __call__(self) -> float:
        return self.time


def test_one_session_is_limited_and_then_let_back_in() -> None:
    clock = Clock()
    limiter = RateLimiter(SMALL, now=clock)
    limiter.use("answer", "a", "ip")
    clock.time += 10
    limiter.use("answer", "a", "ip")
    with pytest.raises(TooMany) as refused:
        limiter.use("answer", "a", "ip")
    assert refused.value.wait_seconds == 51

    clock.time += 51
    limiter.use("answer", "a", "ip")


def test_new_cookies_do_not_get_round_the_limit_by_address() -> None:
    limiter = RateLimiter(SMALL)
    for session in "abc":
        limiter.use("answer", session, "ip")

    with pytest.raises(TooMany):
        limiter.use("answer", "d", "ip")
    limiter.use("answer", "d", "another ip")


def test_a_refused_action_is_not_counted() -> None:
    clock = Clock()
    limiter = RateLimiter(SMALL, now=clock)
    for session in ("a", "a"):
        limiter.use("answer", session, "ip")
    for _ in range(5):
        with pytest.raises(TooMany):
            limiter.use("answer", "a", "ip")

    limiter.use("answer", "b", "ip")


def test_actions_are_counted_separately_and_old_visitors_are_forgotten() -> None:
    clock = Clock()
    limiter = RateLimiter(SMALL, now=clock)
    limiter.use("answer", "a", "ip")
    limiter.use("something else", "a", "ip")
    clock.time += HOUR
    limiter.use("answer", "b", "ip2")

    assert {visitor for _, _, visitor in limiter._times} == {"b", "ip2"}


@pytest.mark.parametrize(
    ("peer", "header", "proxies", "expected"),
    [
        ("10.0.0.1", "", 0, "10.0.0.1"),
        ("10.0.0.1", "1.1.1.1", 0, "10.0.0.1"),
        ("10.0.0.1", "6.6.6.6, 1.1.1.1", 1, "1.1.1.1"),
        ("10.0.0.1", "6.6.6.6, 1.1.1.1, 2.2.2.2", 2, "1.1.1.1"),
        ("10.0.0.1", "1.1.1.1", 2, "10.0.0.1"),
        ("10.0.0.1", "rubbish", 1, "10.0.0.1"),
        ("10.0.0.1", "2001:db8:1:2:3:4:5:6", 1, "2001:db8:1:2::"),
        ("::ffff:9.9.9.9", "", 0, "9.9.9.9"),
    ],
)
def test_the_visitors_address(peer: str, header: str, proxies: int, expected: str) -> None:
    assert client_ip(peer, header, proxies) == expected


def test_queries_wait_for_a_slot_and_then_give_up() -> None:
    slots = QuerySlots(1, wait_seconds=0.02)
    refused: list[bool] = []

    def another() -> None:
        try:
            with slots.slot():
                refused.append(False)
        except ServerBusy:
            refused.append(True)

    for _ in range(2):
        with slots.slot():
            thread = threading.Thread(target=another)
            thread.start()
            thread.join()
    another()

    assert refused == [True, True, False]
