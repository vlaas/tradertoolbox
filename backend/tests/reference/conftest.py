"""The reference market of the service tests (WP-1.4T): made-up numbers given to the fake broker,
and expected values that were computed outside the application.

``market.json`` is the frozen output of ``tools/reference_market.py``, which imports nothing of
``s3t``. Nothing here computes an expected value: this module puts the market's inputs into the
fake broker and reads the frozen numbers.

**How the market reaches the services,** with nothing changed in the application:

- the two underlyings are set into the fake's ``UNDERLYINGS``, and its listing of expirations and
  strikes is patched for them;
- every quote is one of the fake stream's ``fixed_quotes``: the fake's own prices never show;
- the rate curve is handed over in the application's own shape, in place of the flat rate that
  the fake broker runs on;
- the data starts on a Saturday, so an index's last trade is exactly its given price.

**How a value is compared** (the reasons are with each constant below, and in
``docs/measurements.md``, "WP-1.4T"):

- A value that depends on the instant is frozen at three instants. Where the instant of the
  application's value can be read, the reference is read at that instant (:func:`exact`).
  Where it cannot, the value must lie between the reference at both ends of the time it can be
  of (:func:`span`).
- A value that mixes two instants (a contract's IV, the expiration's clock; a fit, its reading)
  is frozen at four corners and read between them (:func:`between`).
- A value of the fitted smile may differ by what an error of the fit of ``FIT`` does to it,
  which the generator states for an error of ``BUMP``.
- A difference between the application and the reference is not mended here: it is written
  down with both numbers and decided by the owner. The four of 2026-12-06 are decided, and the
  tests that hold them say so.
"""

import json
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from analysis.conftest import QUIET, InPlace, SurfaceRig, surfaces
from analysis.test_chain_service import ChainRig
from analysis.test_ticket_service import TicketRig
from s3t.analysis.chain import HEAD_S, RECOMPUTE_S, ChainView, Part, Row, Window
from s3t.analysis.ticket import Body, Leg
from s3t.broker.fake import market as synthetic
from s3t.broker.fake.clock import VirtualClock
from s3t.pricing.rates import RateCurve
from s3t.refdata.rates import Rates

REFERENCE: dict[str, Any] = json.loads(
    (Path(__file__).parent / "market.json").read_text(encoding="utf-8")
)
MARKET: dict[str, Any] = REFERENCE["market"]
CHAIN: dict[str, Any] = REFERENCE["chain"]
TICKETS: dict[str, Any] = REFERENCE["tickets"]
AT = datetime.fromisoformat(MARKET["at"])
INSTANTS: list[float] = MARKET["instants_s"]

SETTINGS = (
    "[replica]\npaths = 2000\n"
    + QUIET
    + "[dividends]\nfrequency = { RFS = 5 }\n"
    + "[surface]\nwing_strikes = 8\nrefresh_s = 5.0\n"
)
"""The payment frequency of the stock is the market's. The rest is what the service tests set
where a test is not about it: few paths for the replica, a short timer of the surface."""

ROW_AGE_S = RECOMPUTE_S + HEAD_S + 1.0
"""A contract's values are at most so old: it is computed again when they are ``RECOMPUTE_S``
old, on a timer of ``HEAD_S``; one second for the step of the test's clock."""
FLUSH_AGE_S = HEAD_S + 1.0
"""The time, the discount factor and the forward of an expiration are of the last flush."""

ARITHMETIC = 1e-12
"""Relative. Sums and products of doubles: the reference is 40 digits rounded to a double, the
application a handful of operations in doubles."""
READING = 1e-10
"""Relative. What reading a frozen value at the application's own instant takes: the parabola
through the three frozen instants. On a fourth instant, which the generator gives for it, the
parabola is off by 2.7e-11 of the value at most (``test_reference_rules``)."""


def listed(symbol: str) -> list[dict[str, Any]]:
    return MARKET["underlyings"][symbol]["expirations"]


def _underlyings() -> dict[str, synthetic.Underlying]:
    index, stock = MARKET["underlyings"]["RFX"], MARKET["underlyings"]["RFS"]
    last_ex = date.fromisoformat(stock["dividend"]["last_ex"])
    today = AT.astimezone(synthetic.NY).date()
    return {
        "RFX": synthetic.Underlying(
            "RFX",
            "index",
            index["description"],
            index["spot"],
            (
                synthetic.Root("RFXW", "PM", dailies=False, weeklies=True),
                synthetic.Root("RFX", "AM", dailies=False, weeklies=False, monthlies_only=True),
            ),
            near_step=25.0,
            far_step=50.0,
            atm_vol=0.17,
            pm_after_close=timedelta(0),
        ),
        "RFS": synthetic.Underlying(
            "RFS",
            "stock",
            stock["description"],
            stock["price"],
            (synthetic.Root("RFS", "PM", dailies=False, weeklies=True),),
            near_step=2.5,
            far_step=5.0,
            atm_vol=0.31,
            # The fake states a year's dividend in four parts: the part is the market's cash.
            dividend=4 * stock["dividend"]["cash"],
            dividend_days_ago=(today - last_ex).days,
        ),
    }


@pytest.fixture
def market(monkeypatch: pytest.MonkeyPatch) -> None:
    """The reference market in the fake broker and its curve in the services. Before the backend
    opens: the fake keeps the documents it has made."""
    for symbol, underlying in _underlyings().items():
        monkeypatch.setitem(synthetic.UNDERLYINGS, symbol, underlying)
    kinds = {"RFXW": "Weekly", "RFX": "Regular", "RFS": "Regular"}
    dates = {
        root: [
            (date.fromisoformat(e["date"]), kinds[root])
            for symbol in MARKET["underlyings"]
            for e in listed(symbol)
            if e["root"] == root
        ]
        for root in kinds
    }
    strikes = {
        (symbol, date.fromisoformat(e["date"])): [float(k) for k in e["strikes"]]
        for symbol in MARKET["underlyings"]
        for e in listed(symbol)
    }
    expirations_before = synthetic.SyntheticMarket.expirations
    strikes_before = synthetic.SyntheticMarket.strikes

    def expirations(self: synthetic.SyntheticMarket, root: synthetic.Root):
        return dates[root.symbol] if root.symbol in dates else expirations_before(self, root)

    def strikes_of(self: synthetic.SyntheticMarket, u: synthetic.Underlying, expiration: date):
        if u.symbol in MARKET["underlyings"]:
            return strikes[u.symbol, expiration]
        return strikes_before(self, u, expiration)

    monkeypatch.setattr(synthetic.SyntheticMarket, "expirations", expirations)
    monkeypatch.setattr(synthetic.SyntheticMarket, "strikes", strikes_of)

    curve = RateCurve(tuple(MARKET["curve"]["days"]), tuple(MARKET["curve"]["rates"]), "curve")
    monkeypatch.setattr(Rates, "curve", lambda self, at: curve)


def stream_symbol(key: str, strike: float, right: str) -> str:
    root, day = key.split(":")
    return synthetic.streamer_symbol(root, date.fromisoformat(day), right[0].upper(), strike)


def quotes() -> dict[str, tuple[float, float]]:
    """Every quote of the market, by the symbol of the stream."""
    stock = MARKET["underlyings"]["RFS"]
    found = {"RFS": (stock["bid"], stock["ask"])}
    for key, expiration in CHAIN.items():
        for row in expiration["rows"]:
            for right in ("call", "put"):
                side = row[right]
                found[stream_symbol(key, row["strike"], right)] = (side["bid"], side["ask"])
    return found


@dataclass
class Reference:
    """The backend on the reference market."""

    surface: SurfaceRig

    @property
    def chain(self) -> ChainRig:
        return ChainRig(self.surface)

    @property
    def tickets(self) -> TicketRig:
        return TicketRig(self.surface)

    @property
    def clock(self) -> VirtualClock:
        return self.surface.api.clock

    def seconds(self) -> float:
        """Seconds of the data's time since the time of the reference."""
        return (self.clock.wall() - AT).total_seconds()

    async def rows(self, symbol: str, *, smiles: bool = False) -> tuple[ChainView, Part]:
        """A view of every expiration of an underlying, once each has the forward of a fit and
        every contract was computed on it: a contract is computed again within ``ROW_AGE_S``.
        With ``smiles`` the expirations are in use, as a ticket's are: each has its smile."""
        keys = [e["key"] for e in listed(symbol)]
        more = {"smiles": tuple(keys)} if smiles else {}
        view = await self.chain.open(symbol, *(Window(key) for key in keys), **more)
        for key in keys:
            await self.chain.fitted(view, key)
        if smiles:
            await self.chain.holds(
                view, lambda p: all(info_of(p, key).smile_model for key in keys), 120
            )
        await self.surface.api.pass_time(ROW_AGE_S)
        return view, view.snapshot()

    def computed(self, symbol: str, contract: str) -> tuple[float, float]:
        """When a contract of the chain was last computed, in seconds of the reference, and the
        forward it was computed on. The chain states neither: they are read from its book."""
        book = self.chain.service._books[symbol]  # pyright: ignore[reportPrivateUsage]
        cell = next(c for c in book.cells.values() if c.symbol == contract)
        assert cell.at is not None, "the contract was not computed yet"
        return (cell.at - AT).total_seconds(), cell.forward

    async def ticket(self, name: str) -> str:
        """A ticket of the reference, made in the service."""
        stated = TICKETS[name]
        legs = [Leg(leg["quantity"], leg["expiration"], leg["strike"], leg["right"])
                for leg in stated["legs"]]  # fmt: skip
        if "shares" in stated:
            legs.insert(0, Leg(stated["shares"], None, None, None))
        body = Body(tuple(legs), limit=stated["limit"])
        made = await self.tickets.call(self.tickets.service.create(stated["underlying"], body))
        return made.id


@asynccontextmanager
async def reference(
    tmp_path: Path,
    more: str = "",
    *,
    pool: InPlace | None = None,
    change: Callable[[dict[str, tuple[float, float]]], None] | None = None,
    no_bid: Sequence[str] = (),
) -> AsyncIterator[Reference]:
    """The backend on the reference market, at the time of the reference. It needs the fixture
    :func:`market`. ``change`` alters the quotes before any is sent; ``no_bid`` names stream
    symbols whose bid the broker does not state."""
    async with surfaces(tmp_path, SETTINGS + more, start=AT, pool=pool) as surface:
        stream = surface.api.fake.dxlink
        given = quotes()
        if change is not None:
            change(given)
        stream.fixed_quotes.update(given)
        stream.no_bid.update(no_bid)
        yield Reference(surface)


# --- comparing ------------------------------------------------------------------------------------


def _pairs(series: Sequence[Any]) -> list[tuple[float, float]]:
    """A frozen series as pairs: an entry is a number, or the value on the lowest and on the
    highest forward of its instant."""
    return [(v, v) if isinstance(v, float | int) else (v[0], v[1]) for v in series]


def _line(values: Sequence[float], seconds: float) -> float:
    """A value at an instant, on the straight lines between the frozen instants."""
    assert INSTANTS[0] <= seconds <= INSTANTS[-1], f"{seconds} s is outside the frozen instants"
    for i in range(len(INSTANTS) - 1):
        t0, t1 = INSTANTS[i], INSTANTS[i + 1]
        if seconds <= t1:
            return values[i] + (values[i + 1] - values[i]) * (seconds - t0) / (t1 - t0)
    raise AssertionError


def _curve(values: Sequence[float], seconds: float) -> float:
    """A value at an instant, on the parabola through the three frozen instants (Lagrange)."""
    assert INSTANTS[0] <= seconds <= INSTANTS[-1], f"{seconds} s is outside the frozen instants"
    t0, t1, t2 = INSTANTS
    return (
        values[0] * (seconds - t1) * (seconds - t2) / ((t0 - t1) * (t0 - t2))
        + values[1] * (seconds - t0) * (seconds - t2) / ((t1 - t0) * (t1 - t2))
        + values[2] * (seconds - t0) * (seconds - t1) / ((t2 - t0) * (t2 - t1))
    )


def bend(series: Sequence[Any]) -> float:
    """What a straight line between the first and the last frozen instant misses in the middle:
    more than the lines between neighbouring instants miss anywhere."""
    pairs = _pairs(series)
    return max(abs(pairs[1][i] - (pairs[0][i] + pairs[2][i]) / 2) for i in (0, 1))


def span(series: Sequence[Any], now_s: float, age_s: float) -> tuple[float, float]:
    """The range a value of the application may lie in when it was computed at an instant between
    ``now_s - age_s`` and ``now_s``, on any forward that the strike pairs imply: the reference at
    both ends of that time, widened by the bend of the line."""
    pairs = _pairs(series)
    ends = [
        _line([pair[side] for pair in pairs], seconds)
        for seconds in (max(now_s - age_s, INSTANTS[0]), now_s)
        for side in (0, 1)
    ]
    slack = bend(series)
    return min(ends) - slack, max(ends) + slack


def inside(
    value: float, series: Sequence[Any], now_s: float, age_s: float, *, slack: float = 0.0
) -> bool:
    """Whether a value lies in the span, widened by ``slack`` and by the arithmetic."""
    low, high = span(series, now_s, age_s)
    room = slack + ARITHMETIC * max(abs(low), abs(high))
    return low - room <= value <= high + room


def miss(
    value: float, series: Sequence[Any], now_s: float, age_s: float, *, slack: float = 0.0
) -> float:
    """How far a value lies outside the span and its slack; zero inside."""
    low, high = span(series, now_s, age_s)
    room = slack + ARITHMETIC * max(abs(low), abs(high))
    return max(low - room - value, value - high - room, 0.0)


def exact(series: Sequence[Any], seconds: float, forward_share: float = 0.0) -> float:
    """The reference at a known instant and on a known forward: the parabola through the frozen
    instants, and between the values on the lowest and the highest forward in proportion to
    where the forward lies between the two (:func:`forward_share`)."""
    pairs = _pairs(series)
    low = _curve([pair[0] for pair in pairs], seconds)
    high = _curve([pair[1] for pair in pairs], seconds)
    return low + (high - low) * forward_share


def forward_share(key: str, forward: float, seconds: float) -> float:
    """Where a forward lies between the lowest and the highest that the strike pairs of an
    expiration imply at an instant: 0 to 1 inside. At the time of the reference the two are
    one, and the share is 0."""
    pairs = _pairs(CHAIN[key]["forward"])
    low = _curve([pair[0] for pair in pairs], seconds)
    high = _curve([pair[1] for pair in pairs], seconds)
    return 0.0 if high - low < 1e-11 * high else (forward - low) / (high - low)


def between(corners: Sequence[Sequence[Any]], first: float, second: float, ends: Sequence[float]):
    """A value that hangs on two instants, read between its four frozen corners: straight in
    each. ``corners[i][j]`` is of the first instant at 0 or 600 s and of the second at
    ``ends[j]``. Tables are read entry by entry."""
    a = first / INSTANTS[-1]
    b = (second - ends[0]) / (ends[1] - ends[0])
    assert -1e-9 <= a <= 1 + 1e-9 and -1e-9 <= b <= 1 + 1e-9, (first, second, ends)

    def read(c00: Any, c01: Any, c10: Any, c11: Any) -> Any:
        if isinstance(c00, list):
            return [read(*parts) for parts in zip(c00, c01, c10, c11, strict=True)]
        if isinstance(c00, dict):
            return {key: read(c00[key], c01[key], c10[key], c11[key]) for key in c00}
        return (c00 * (1 - b) + c01 * b) * (1 - a) + (c10 * (1 - b) + c11 * b) * a

    return read(corners[0][0], corners[0][1], corners[1][0], corners[1][1])


GRID_READING = 1e-4
"""Dollars. What reading a value of a grid between its four frozen corners takes: with both
instants in the middle, where the generator gives the grids once more, the reading is off by
2.6e-5 dollars at most (``test_reference_rules``)."""
PERCENT_READING = 1e-6
"""Percentage points. The same for a probability of the fitted smile: 3.7e-7 at most."""
DOLLAR_READING = 1e-4
"""Dollars. The same for an expected P/L and a CVaR: 1.7e-5 at most."""
FIT = 1e-8
"""In IV. How near the fitted smile comes to the given one at the quoted strikes: the quotes lie
on a smile of the fit's own family, so its minimisation ends at nothing but its stopping rule.
Measured 2026-12-06: 9.3e-10 at most (the fit states an RMS of 0.9e-10 to 3.1e-10).
``test_reference_chain`` holds it; every number that is read from the smile rests on it."""

DATED_DRIFT = 1e-6
"""Percentage points a second since the time of the reference, for a probability at a date
that is no expiration. The quotes stand while the discount factor moves, so the forward that the
quotes imply and the model forward to a date part by F r t, 1.3e-7 dollars a second on the
stock. A probability moves by the density times that: at most 0.4 / (F sigma sqrt(tau)) a
dollar, which is 9.2e-7 points a second at the nearest date of these tests (r 5.2 %, sigma
sqrt(tau) 0.072). A wrong forward of a date shows as 1e-2 points: the reference's own was,
until 2026-12-06."""

LAGS: list[float] = MARKET["lags_s"]
OLD_LAGS: list[float] = MARKET["old_lags_s"]
BUMP: float = MARKET["bump"]


def row_of(part: Part, key: str, strike: float) -> Row:
    index = next(i for i, e in part.expirations if e.key == key)
    return next(r for r in part.rows if r.expiration == index and r.strike == strike)


def info_of(part: Part, key: str) -> Any:
    return next(e for _, e in part.expirations if e.key == key)


def at_utc(micros: float) -> datetime:
    return datetime.fromtimestamp(micros / 1e6, tz=UTC)
