"""Request pacing for the broker client (BRK-04).

A token bucket keeps the average request rate and the burst inside the configured limit
(``[broker]`` in the configuration). When the broker answers 429, :meth:`TokenBucket.pause_until`
holds every request, not only the refused one, until the retry time. :class:`Backoff` gives
the exponential waits for a retry without a stated retry time.

The clock and the sleep function are injected, so tests run on a fake clock and never sleep.
Decided 2026-11-22: the defaults of :class:`Backoff` and of the bucket (configuration).

:class:`ChangePacer` does the same for subscription changes on the stream (WP-0.4). The
subscription manager owns it (``s3t.subs.local``), not the session (decided 2026-11-23). Its
numbers are the broker's (GEN-09): the rate, the minute's cap from the configuration, and the
refill after a return (2026-12-08).
"""

import asyncio
import random
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

type Clock = Callable[[], float]
"""Seconds on a monotonic clock."""
type Sleep = Callable[[float], Awaitable[None]]


class TokenBucket:
    """At most ``burst`` requests at once, refilled at ``rate`` per second. Waiters go in
    order of arrival."""

    def __init__(
        self,
        rate: float,
        burst: int,
        *,
        clock: Clock = time.monotonic,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        if rate <= 0 or burst < 1:
            raise ValueError("rate must be positive and burst at least 1")
        self.rate, self.burst = rate, burst
        self._clock, self._sleep = clock, sleep
        self._tokens = float(burst)
        self._stamp = clock()
        self._paused_until = 0.0
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            while True:
                now = self._clock()
                if now < self._paused_until:
                    await self._sleep(self._paused_until - now)
                    continue
                self._tokens = min(self.burst, self._tokens + (now - self._stamp) * self.rate)
                self._stamp = now
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
                await self._sleep((1.0 - self._tokens) / self.rate)

    def pause_until(self, instant: float) -> None:
        """Hold every request until this instant of the clock. One request may go at the
        instant; the ones after it follow at the average rate, not in a burst."""
        if instant > self._paused_until:
            self._paused_until = instant
            self._tokens = 1.0
            self._stamp = max(self._stamp, instant)

    @property
    def paused_until(self) -> float:
        return self._paused_until


@dataclass(frozen=True)
class Backoff:
    """Exponential waits: ``first`` seconds, multiplied by ``factor`` per retry, at most
    ``cap``; with full jitter (a uniform draw below the bound). ``attempts`` counts every try,
    the first included."""

    first: float = 1.0
    factor: float = 2.0
    cap: float = 30.0
    attempts: int = 5
    jitter: bool = True
    max_retry_after: float = 60.0
    """A stated retry time longer than this is not waited for: the call fails with it."""

    def bound(self, retry: int) -> float:
        """The longest wait before retry number ``retry`` (0 is the first retry)."""
        return min(self.cap, self.first * self.factor**retry)

    def delay(self, retry: int, rng: random.Random) -> float:
        bound = self.bound(retry)
        return rng.uniform(0.0, bound) if self.jitter else bound


def parse_retry_after(value: str | None, now: datetime | None = None) -> float | None:
    """Seconds to wait from a ``Retry-After`` header: a number of seconds or an HTTP date."""
    if value is None:
        return None
    value = value.strip()
    try:
        seconds = float(value)
    except ValueError:
        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        seconds = (when - (now or datetime.now(UTC))).total_seconds()
    return max(0.0, seconds) if seconds == seconds else None  # NaN is no answer


_TOKEN_TOLERANCE = 1e-6

type Share = tuple[str, float]
"""A consumer's share of the change budget: its name, and the fraction of ``window_cap`` that its
changes take at most in any ``window`` seconds (2026-12-08: the sweeps of the open interest)."""


class ChangePacer:
    """Paces subscription changes on the stream (SUB-02).

    Tastytrade publishes a limit of 10,000 subscription changes a minute. The pacer keeps the
    changes under ``window_cap`` in any ``window`` seconds, and under ``rate`` a second with a
    burst of ``burst``. When the server still says the rate is too high, every change waits
    and the rate is halved. It returns to the configured rate after ``recover_after`` seconds
    without such an error.

    **The refill after a return** (decided 2026-12-08, owner): the fill of a new session goes at
    ``refill_rate`` (1,000 a second) when the session before it lasted at least ``steady_s``
    (60 s), and at ``rate`` after a shorter one; the first session of the process is no return.
    The fill ends with :meth:`filled`. The cap of the minute holds for both, and over every
    session: the pacer outlives them. A rate error ends the fast rate, halves the ordinary one
    as any rate error does, and keeps the fast rate off until ``recover_after`` has passed
    without one. The feed tells the pacer of the sessions (:meth:`opened`, :meth:`closed`).

    **A share** (:data:`Share`; the same day): the changes of a consumer that is given one count
    in the minute as all do, and also in a minute of their own, which holds at most its fraction
    of ``window_cap``. A reserve for the others, whether they wait or not.

    Source: `tt` tt_capture.py 1.6.0, ``DXLinkFeed._pace`` and ``_on_rate_error``. Changed in
    the port (2026-11-23, WP-0.4): the clock and the sleep are injected, and the rate
    recovers, because this session lives for weeks and `tt`'s for minutes. Changed on
    2026-12-08 (read against the same source that day, which has none of the three): the
    refill rate after a steady session, its end at a rate error, and the shares; and a
    tolerance of a millionth of a token, without which a chunk that had waited the exact time
    for its tokens waited 0.01 s more (seen at 1,000 a second: about 909).
    """

    def __init__(
        self,
        *,
        rate: float = 150.0,
        burst: int = 100,
        window_cap: int = 8000,
        window: float = 60.0,
        pause: float = 5.0,
        min_rate: float = 20.0,
        recover_after: float = 600.0,
        refill_rate: float = 1000.0,
        steady_s: float = 60.0,
        clock: Clock = time.monotonic,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        if rate <= 0 or burst < 1 or window_cap < burst:
            raise ValueError("rate must be positive, burst at least 1, and the cap at least burst")
        self.base_rate = self.rate = float(rate)
        self.refill_rate = max(float(refill_rate), self.base_rate)  # never slower than the rest
        self.steady_s = steady_s
        self.burst, self.window_cap, self.window = burst, window_cap, window
        self._pause, self._min_rate, self._recover_after = pause, min_rate, recover_after
        self._clock, self._sleep = clock, sleep
        self._tokens, self._stamp = float(burst), clock()
        self._sent: deque[tuple[float, int]] = deque()
        self._shares: dict[str, deque[tuple[float, int]]] = {}
        """The changes of each share in the last ``window`` seconds."""
        self._paused_until = 0.0
        self._last_error = float("-inf")
        self._consecutive = 0
        self.rate_errors = 0
        self._opened: float | None = None
        """When the session that is open now opened."""
        self._lasted: float | None = None
        """How long the session before it lasted; None before the first one ended."""
        self._fast = False
        self._fast_after = float("-inf")
        """No fast refill before this instant: a rate error came."""

    # ------------------------------------------------------------------ the sessions

    @property
    def fast(self) -> bool:
        """Whether changes go at the refill rate now."""
        return self._fast

    def opened(self) -> bool:
        """A session of the stream opened. Its fill goes at the refill rate when the session
        before lasted ``steady_s`` at least and no rate error came in ``recover_after``. Returns
        whether it does."""
        now = self._clock()
        self._opened = now
        lasted = self._lasted
        self._fast = lasted is not None and lasted >= self.steady_s and now >= self._fast_after
        return self._fast

    def closed(self) -> None:
        """The session is gone (lost, stalled or closed). Cheap to call again."""
        if self._opened is not None:
            self._lasted = self._clock() - self._opened
            self._opened = None
        self._fast = False

    def filled(self) -> None:
        """The fill of the session is sent: the ordinary rate from now on."""
        self._fast = False

    # ------------------------------------------------------------------ the changes

    def used(self, share: str | None = None) -> int:
        """Changes sent in the last ``window`` seconds; of one share, when it is named."""
        sent = self._sent if share is None else self._shares.get(share)
        if not sent:
            return 0
        now = self._clock()
        while sent and now - sent[0][0] >= self.window:
            sent.popleft()
        return sum(n for _, n in sent)

    def room(self, share: Share) -> int:
        """Changes that a share may still send in this minute, by its own count."""
        return self._cap(share) - self.used(share[0])

    def _cap(self, share: Share) -> int:
        return int(share[1] * self.window_cap)

    async def acquire(self, n: int, *, share: Share | None = None) -> None:
        """Wait until ``n`` changes may be sent, and count them, in ``share`` too when one is
        given."""
        if not 1 <= n <= self.burst:
            raise ValueError(f"a chunk holds 1 to {self.burst} changes")
        if share is not None and self._cap(share) < n:
            raise ValueError(f"the share {share[0]} holds less than a chunk of {n}")
        while True:
            now = self._clock()
            if now < self._paused_until:
                await self._sleep(self._paused_until - now)
                continue
            if self.rate < self.base_rate and now - self._last_error >= self._recover_after:
                self.rate, self._consecutive = self.base_rate, 0
            rate = self.refill_rate if self._fast else self.rate
            self._tokens = min(self.burst, self._tokens + (now - self._stamp) * rate)
            self._stamp = now
            used = self.used()
            shared = 0 if share is None else self.used(share[0])
            free = share is None or shared + n <= self._cap(share)
            # A wait of exactly the tokens' time can land a hair short of them: without the
            # tolerance every chunk waited 0.01 s more, a tenth of the time at the refill rate.
            if self._tokens >= n - _TOKEN_TOLERANCE and used + n <= self.window_cap and free:
                self._tokens = max(self._tokens - n, 0.0)
                self._sent.append((now, n))
                if share is not None:
                    self._shares.setdefault(share[0], deque()).append((now, n))
                return
            wait = 0.0
            if self._tokens < n - _TOKEN_TOLERANCE:
                wait = (n - self._tokens) / rate
            if used + n > self.window_cap and self._sent:
                wait = max(wait, self.window - (now - self._sent[0][0]))
            if not free and share is not None:
                first = self._shares[share[0]][0][0]
                wait = max(wait, self.window - (now - first))
            await self._sleep(max(wait, 0.01))

    def on_rate_error(self) -> float:
        """The server said the rate is too high. Returns the pause that starts now, or 0.0
        when the error belongs to a burst that is already answered. The fast rate ends, and
        stays off for ``recover_after`` (2026-12-08)."""
        now = self._clock()
        self.rate_errors += 1
        self._fast = False
        self._fast_after = now + self._recover_after
        first_of_burst = now - self._last_error > 1.0
        if now - self._last_error > 30.0:
            self._consecutive = 0
        self._last_error = now
        if not first_of_burst:
            return 0.0
        self._consecutive += 1
        pause = min(self._pause * self._consecutive, 60.0)
        self._paused_until = max(self._paused_until, now + pause)
        self.rate = max(self.rate / 2.0, self._min_rate)
        self._tokens = 0.0
        return pause

    @property
    def paused_until(self) -> float:
        return self._paused_until
