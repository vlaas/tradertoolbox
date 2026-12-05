"""Open interest, collected once a day (SUB-06; WP-1.5, part 2; decided 2026-12-04): the sweep of
an opened expiration, what is kept, and when it is collected again. On the fake broker, with the
whole backend on a virtual clock."""

import math
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import cast

import pytest

from s3t.analysis.chain import Asked, Part, Window
from s3t.analysis.interest import CONSUMER, OpenInterest
from s3t.broker.interface import EventType, Sub
from s3t.config import InterestConfig
from s3t.refdata.calendar import load_calendar
from s3t.store.interest import list_interest
from s3t.subs.feed import Feed

from .conftest import NY
from .test_chain_service import CHAIN, ChainRig, chains

pytestmark = pytest.mark.anyio

FRIDAY = date(2026, 11, 20)
BEFORE_OPEN = datetime(2026, 11, 20, 14, 29, tzinfo=UTC)
"""09:29 in New York: a minute before the regular session opens."""


async def expiration(rig: ChainRig, symbol: str = "SPY", days: int = 20):
    key = await rig.key(symbol, days)
    chain = await rig.call(rig.surface.api.backend.instruments.chain(symbol))
    root, day = key.split(":")
    e = chain.find(root, date.fromisoformat(day))
    assert e is not None
    streams = [s for s in (*e.call_streams, *e.put_streams) if s is not None]
    return key, e, streams


def figures(rig: ChainRig, streams: list[str], day: date) -> list[float]:
    """What the synthetic market states as the open interest of these contracts on a day."""
    ticks = rig.surface.api.fake.dxlink.ticks
    return [float(ticks.open_interest(stream, day)) for stream in streams]


def interest(rig: ChainRig) -> OpenInterest:
    return rig.surface.api.backend.interest


def summaries_at_the_broker(rig: ChainRig) -> int:
    held = rig.surface.api.fake.dxlink.subscriptions()
    return sum(1 for event, symbol in held if event == "Summary" and symbol.startswith("."))


def info(part: Part, key: str):
    return next(e for _, e in part.expirations if e.key == key)


async def swept(rig: ChainRig, sweeps: int = 1) -> None:
    await rig.surface.until(
        lambda: interest(rig).status().sweeps >= sweeps and interest(rig).status().sweeping is None,
        60,
    )


async def test_an_opened_expiration_is_swept_once_and_then_kept(tmp_path: Path) -> None:
    """The summary of every contract of the expiration, both sides, in batches; nothing of it
    stays subscribed; the rows have their open interest from what was collected."""
    async with chains(tmp_path, CHAIN + "[interest]\nbatch = 50\n") as rig:
        key, e, streams = await expiration(rig)
        shown = Window(key, e.strikes[100], e.strikes[109])
        view = await rig.open("SPY", shown, extras=True)
        assert info(view.snapshot(), key).open_interest_sweeping
        most = 0
        for _ in range(240):
            most = max(most, len(rig.subs(CONSUMER)))
            status = interest(rig).status()
            if status.sweeps and status.sweeping is None:
                break
            await rig.surface.api.pass_time(0.05)
        status = interest(rig).status()
        assert 0 < most <= 50  # a batch at most at a time
        assert (status.sweeps, status.asked, status.unanswered) == (1, len(streams), 0)
        assert status.contracts == len(streams) > 200 and status.expirations == 1
        assert interest(rig).values(streams) == figures(rig, streams, FRIDAY)

        # Nothing of the sweep stays: no consumer, no pair at the broker, none held.
        await rig.surface.api.pass_time(2)
        assert CONSUMER not in rig.consumers()
        assert summaries_at_the_broker(rig) == 0
        held = rig.surface.api.backend.feed._released  # type: ignore[attr-defined]
        assert not any(sub.event is EventType.SUMMARY for sub in held)

        # The view asks the trade of its rows alone, 2 pairs a row, and its rows have both.
        asked = [sub for sub in rig.subs("chain") if sub.symbol.startswith(".")]
        assert {sub.event for sub in asked} == {EventType.QUOTE, EventType.TRADE}
        part = view.snapshot()
        assert info(part, key).open_interest_day == FRIDAY
        assert not info(part, key).open_interest_sweeping
        for row in part.rows:
            assert row.call is not None and row.put is not None
            k = e.strikes.index(row.strike)
            call, put = cast(str, e.call_streams[k]), cast(str, e.put_streams[k])
            assert [row.call.open_interest, row.put.open_interest] == figures(
                rig, [call, put], FRIDAY
            )

        # A scroll shows the open interest at once: it is there with the row.
        view.change(Asked(windows=(Window(key, e.strikes[150], e.strikes[159]),), extras=True))
        part = await rig.next(view, 1)
        assert part is not None and len(part.rows) == 10
        assert all(r.call is not None and math.isfinite(r.call.open_interest) for r in part.rows)

        # Another opening that day sweeps nothing, and a view without the columns has the
        # values too: a collected value serves every view.
        view.close()
        again = await rig.open("SPY", shown, extras=True)
        plain = await rig.open("SPY", shown)
        await rig.surface.api.pass_time(6)
        assert interest(rig).status().sweeps == 1
        assert all(
            r.call is not None and math.isfinite(r.call.open_interest)
            for r in plain.snapshot().rows
        )
        again.close()
        plain.close()


async def test_an_expiration_opened_with_the_columns_hidden_is_swept_when_they_are_shown(
    tmp_path: Path,
) -> None:
    async with chains(tmp_path) as rig:
        key, e, _ = await expiration(rig)
        shown = Window(key, e.strikes[100], e.strikes[104])
        view = await rig.open("SPY", shown)
        await rig.surface.api.pass_time(6)
        assert interest(rig).status().sweeps == 0
        part = view.snapshot()
        assert info(part, key).open_interest_day is None
        assert all(r.call is not None and math.isnan(r.call.open_interest) for r in part.rows)

        view.change(Asked(windows=(shown,), extras=True))
        await swept(rig)
        # The rows come again with their open interest, and the expiration with its day.
        part = await rig.holds(view, lambda p: info(p, key).open_interest_day == FRIDAY, 5)
        assert all(r.call is not None and math.isfinite(r.call.open_interest) for r in part.rows)
        view.close()


async def test_a_restart_does_not_sweep_again(tmp_path: Path) -> None:
    """The values are in the state file, with the mark of the broker they came from."""
    async with chains(tmp_path) as rig:
        key, e, streams = await expiration(rig)
        view = await rig.open("SPY", Window(key, e.strikes[100], e.strikes[104]), extras=True)
        await swept(rig)
        view.close()
        backend = rig.surface.api.backend
        rows = await backend.store.read(lambda conn: list_interest(conn, "fake"))
        assert {row.contract for row in rows} == set(streams)
        assert {row.day for row in rows} == {FRIDAY}
        assert await backend.store.read(lambda conn: list_interest(conn, "live")) == []

        # What a backend that starts on this file does.
        fresh = OpenInterest(
            backend.config.interest,
            feed=backend.feed,
            calendar=backend.calendar,
            now=backend.market.now,
            sleep=backend.time.sleep,
            source="fake",
            store=backend.store,
        )
        await fresh.load()
        assert fresh.values(streams) == figures(rig, streams, FRIDAY)
        fresh.want("SPY", key, streams)
        await rig.surface.api.pass_time(3)
        assert fresh.status().sweeps == 0 and fresh.day("SPY", key) == FRIDAY
        await fresh.aclose()


async def test_a_value_collected_before_the_open_is_collected_again_after_it(
    tmp_path: Path,
) -> None:
    """Until it is measured when the feed turns to the new day: what was collected before the
    regular session opens is collected again at the first opening after it (decided
    2026-12-04). A view that stays open over the turn is such an opening."""
    async with chains(tmp_path, start=BEFORE_OPEN) as rig:
        key, e, streams = await expiration(rig)
        view = await rig.open("SPY", Window(key, e.strikes[100], e.strikes[104]), extras=True)
        await swept(rig)
        # The synthetic feed turns with the opening of the session: Thursday's figures still.
        thursday = date(2026, 11, 19)
        assert interest(rig).day("SPY", key) == thursday
        assert interest(rig).values(streams) == figures(rig, streams, thursday)
        at = rig.surface.api.backend.market.now().astimezone(NY)
        assert at.time() < time(9, 30)

        await rig.surface.api.pass_time(70)  # past 09:30
        assert rig.surface.api.backend.market.now().astimezone(NY).time() > time(9, 30)
        await swept(rig, 2)
        status = interest(rig).status()
        assert (status.sweeps, status.asked) == (2, 2 * len(streams))
        assert interest(rig).day("SPY", key) == FRIDAY
        assert interest(rig).values(streams) == figures(rig, streams, FRIDAY)
        view.close()


async def test_a_later_day_in_a_summary_ends_the_values_of_the_day_before(tmp_path: Path) -> None:
    """Whenever the feed turns: once a summary states a later day, a kept value of an earlier
    day is not the day's any more, and its expiration is swept again."""
    start = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)  # 10:00 in New York
    async with chains(tmp_path, start=start) as rig:
        ticks = rig.surface.api.fake.dxlink.ticks
        ticks.interest_turn = time(10, 1)  # the synthetic feed turns late today
        thursday = date(2026, 11, 19)
        key, e, streams = await expiration(rig)
        view = await rig.open("SPY", Window(key, e.strikes[100], e.strikes[104]), extras=True)
        await swept(rig)
        assert interest(rig).day("SPY", key) == thursday
        assert interest(rig).values(streams) == figures(rig, streams, thursday)

        await rig.surface.api.pass_time(70)  # the feed has turned; nothing here knows it yet
        assert interest(rig).status().sweeps == 1
        other, o, others = await expiration(rig, days=40)
        second = await rig.open("SPY", Window(other, o.strikes[100], o.strikes[104]), extras=True)
        await swept(rig, 3)  # the other expiration, and the first one again
        assert interest(rig).day("SPY", other) == FRIDAY
        assert interest(rig).day("SPY", key) == FRIDAY
        assert interest(rig).values(streams) == figures(rig, streams, FRIDAY)
        assert figures(rig, streams, FRIDAY) != figures(rig, streams, thursday)
        view.close()
        second.close()


async def test_a_contract_that_does_not_answer_is_let_go_and_asked_again_later(
    tmp_path: Path,
) -> None:
    more = CHAIN + "[interest]\nwait_s = 3.0\nretry_s = 30.0\n"
    async with chains(tmp_path, more) as rig:
        key, e, streams = await expiration(rig)
        quiet = streams[:3]
        rig.surface.api.fake.dxlink.no_summary.update(quiet)
        shown = Window(key, e.strikes[100], e.strikes[104])
        view = await rig.open("SPY", shown, extras=True)
        await swept(rig)
        status = interest(rig).status()
        assert (status.asked, status.unanswered) == (len(streams), 3)
        assert status.last_s is not None and 3.0 <= status.last_s < 8.0
        values = interest(rig).values(streams)
        assert all(math.isnan(v) for v in values[:3]) and all(math.isfinite(v) for v in values[3:])
        await rig.surface.api.pass_time(2)
        assert summaries_at_the_broker(rig) == 0
        # The expiration counts as collected: its row says the day.
        assert interest(rig).day("SPY", key) == FRIDAY

        # Opened again soon: nothing is asked. Later: the three alone.
        view.close()
        view = await rig.open("SPY", shown, extras=True)
        await rig.surface.api.pass_time(6)
        assert interest(rig).status().sweeps == 1
        rig.surface.api.fake.dxlink.no_summary.clear()
        await rig.surface.api.pass_time(30)
        await swept(rig, 2)
        status = interest(rig).status()
        assert (status.asked, status.unanswered) == (len(streams) + 3, 3)
        assert all(math.isfinite(v) for v in interest(rig).values(streams))
        view.close()


async def test_the_sweep_stands_behind_the_quotes_in_its_class(tmp_path: Path) -> None:
    """A short budget cuts the sweep before a quote: its consumer is registered behind the
    chain's and the surface's, in the class of the views, and is not held."""
    async with chains(tmp_path, CHAIN + "[interest]\nbatch = 50\n") as rig:
        key, e, _ = await expiration(rig)
        view = await rig.open("SPY", Window(key, e.strikes[100], e.strikes[104]), extras=True)
        await rig.surface.until(lambda: CONSUMER in rig.consumers(), 5)
        names = rig.consumers()
        assert names.index("chain") < names.index("surface") < names.index(CONSUMER)
        use = next(c for c in rig.surface.api.backend.feed.status().consumers if c.name == CONSUMER)
        assert use.priority.name == "VIEWS" and not use.hold
        resting = rig.surface.api.backend.feed._consumers[CONSUMER].since  # type: ignore[attr-defined]
        assert not resting  # nothing of a sweep follows a scroll
        await swept(rig)
        view.close()


# ---------------------------------------------------------------------- the rule of the day


def collection(at: datetime) -> OpenInterest:
    calendar = load_calendar(at.astimezone(NY).date())
    return OpenInterest(InterestConfig(), feed=cast(Feed, None), calendar=calendar, now=lambda: at)


@pytest.mark.parametrize(
    ("now", "since"),
    [
        ("2026-11-20 10:00", "2026-11-20 09:30"),  # in the session
        ("2026-11-20 09:30", "2026-11-20 09:30"),
        ("2026-11-20 09:29", "2026-11-19 09:30"),  # before the open: yesterday's still serves
        ("2026-11-21 12:00", "2026-11-20 09:30"),  # a Saturday
        ("2026-11-23 02:00", "2026-11-20 09:30"),  # Monday, in the night
        ("2026-11-26 12:00", "2026-11-25 09:30"),  # Thanksgiving
        ("2026-11-27 12:00", "2026-11-27 09:30"),  # the early close after it
    ],
)
def test_a_value_is_the_days_from_the_last_opening_of_the_session(now: str, since: str) -> None:
    at = datetime.fromisoformat(now).replace(tzinfo=NY)
    expected = datetime.fromisoformat(since).replace(tzinfo=NY)
    assert collection(at)._turn(at) == expected


def test_what_is_not_collected_has_no_value() -> None:
    at = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)
    kept = collection(at)
    assert all(math.isnan(v) for v in kept.values([".SPY261218C600", ""]))
    assert kept.day("SPY", "SPY:2026-12-18") is None and not kept.sweeping("SPY", "SPY:2026-12-18")
    status = kept.status()
    assert (status.contracts, status.expirations, status.sweeps) == (0, 0, 0)
    assert Sub(".SPY261218C600", EventType.SUMMARY)  # the pair a sweep would ask


# --- after the review of 2026-12-05 (WP-1.5R) -----------------------------------------------------


async def test_a_batch_that_was_never_sent_is_asked_again(tmp_path: Path) -> None:
    """The stream is away while an expiration is swept: no batch reaches the connection. The
    sweep gave up after 30 s and marked the expiration collected for the day, with no value,
    against the decision that its contracts are asked again."""
    async with chains(tmp_path) as rig:
        fake = rig.surface.api.fake.dxlink
        key, e, streams = await expiration(rig)
        shown = Window(key, e.strikes[100], e.strikes[104])
        view = await rig.open("SPY", shown)
        fake.refuse_connects = 10_000
        fake.drop()
        await rig.surface.api.pass_time(1)
        view.change(Asked(windows=(shown,), extras=True))
        await rig.surface.until(  # each of its batches waits 30 s to be sent
            lambda: interest(rig).status().sweeps >= 1 and interest(rig).status().sweeping is None,
            150,
        )
        status = interest(rig).status()
        assert (status.sweeps, status.asked, status.unanswered) == (1, len(streams), 0)
        assert all(math.isnan(v) for v in interest(rig).values(streams))
        # Not collected: it has no day, and it waits to be asked again.
        assert interest(rig).day("SPY", key) is None
        assert interest(rig).sweeping("SPY", key)
        assert interest(rig).status().expirations == 0
        # And its row says that it was not sent, which is not "being collected" (WP-1.5R,
        # part 2: the page has a word of its own for it).
        row = info(view.snapshot(), key)
        assert row.open_interest_unsent and row.open_interest_sweeping

        fake.refuse_connects = 0  # the stream comes back
        # The day is set a moment before the sweep is over: its values are written by the
        # state file's own thread in between (found 2026-12-06, under load: one run in three
        # read "sweeping" in that moment).
        await rig.surface.until(
            lambda: (
                interest(rig).day("SPY", key) == FRIDAY and not interest(rig).sweeping("SPY", key)
            ),
            120,
        )
        assert interest(rig).values(streams) == figures(rig, streams, FRIDAY)
        row = info(view.snapshot(), key)
        assert not row.open_interest_unsent and row.open_interest_day == FRIDAY
        # And while it was away, the sweeps did not run one after the other.
        assert interest(rig).status().sweeps <= 4
        view.close()


async def test_an_expiration_that_states_an_earlier_day_is_not_swept_without_a_pause(
    tmp_path: Path,
) -> None:
    """One summary with a later day ends the kept values. An expiration whose contracts still
    state the earlier day was then swept again at every look of its view, 5 s apart: 58 sweeps
    and 7,994 of 8,000 changes a minute on the fake. Two days at one moment the fake does not
    make (every contract states the same day), so the later day is set by hand here."""
    more = CHAIN + "[interest]\nretry_s = 120.0\n"
    async with chains(tmp_path, more) as rig:
        key, e, streams = await expiration(rig)
        view = await rig.open("SPY", Window(key, e.strikes[100], e.strikes[104]), extras=True)
        await swept(rig)
        assert interest(rig).day("SPY", key) == FRIDAY
        interest(rig)._latest = date(2026, 11, 23)  # as from a summary of another underlying
        await rig.surface.api.pass_time(60)
        # Once more at once, as decided: its values are not the day's any more. It states
        # Friday again, and is then left alone for the pause.
        assert interest(rig).status().sweeps == 2
        assert interest(rig).day("SPY", key) is None
        await rig.surface.api.pass_time(70)
        await swept(rig, 3)
        assert interest(rig).status().sweeps == 3
        view.close()
