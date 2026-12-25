"""Open interest, collected once a day (SUB-06; WP-1.5, part 2; decided 2026-12-04): the sweep of
an opened expiration, what is kept, and when it is collected again. On the fake broker, with the
whole backend on a virtual clock."""

import asyncio
import math
import random
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import cast

import pytest

from s3t.analysis.chain import Asked, ChainView, Part, Window
from s3t.analysis.interest import CONSUMER, TURN_S, OpenInterest
from s3t.broker.interface import EventType, Sub
from s3t.config import InterestConfig
from s3t.refdata.calendar import load_calendar
from s3t.store.interest import list_interest
from s3t.subs.feed import NOTHING, Feed, Priority

from .conftest import NY, restating
from .test_chain_service import CHAIN, ChainRig, chains
from .test_surface_own import others

pytestmark = pytest.mark.anyio

FRIDAY, MONDAY = date(2026, 11, 20), date(2026, 11, 23)
SUNDAY_EVENING = datetime(2026, 11, 22, 20, 4, tzinfo=NY).astimezone(UTC)
"""A minute before an index's options state Monday's day (the live feed: 20:05)."""
MONDAY_BEFORE_TURN = datetime(2026, 11, 23, 7, 44, tzinfo=NY).astimezone(UTC)
"""A minute before the rule's turn of the figure (07:45; the live feed's: 06:30)."""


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


async def test_between_the_days_turn_and_the_figures_a_value_is_the_figure_of_the_day_before(
    tmp_path: Path,
) -> None:
    """The live feed on 2026-12-06 and 07 (note B, the addendum of 2026-12-08): an index's options
    state Monday's day from 20:05 on Sunday, an ETF's from 03:00 on Monday, and both carry
    Friday's figure until 06:30. Until 2026-12-08 the rule took the summary's day: SPX's figure
    of Friday said "of Monday", and its later day ended every value of SPY, whose summaries
    still stated Friday."""
    async with chains(tmp_path, start=SUNDAY_EVENING) as rig:
        spy, e, spy_streams = await expiration(rig, "SPY")
        first = await rig.open("SPY", Window(spy, e.strikes[100], e.strikes[104]), extras=True)
        await swept(rig)
        assert interest(rig).day("SPY", spy) == FRIDAY
        await rig.surface.api.pass_time(60)  # past 20:05: the index's day has turned
        at = rig.surface.api.backend.market.now().astimezone(NY)
        assert at.date() == date(2026, 11, 22) and at.time() > time(20, 5)

        spx, x, spx_streams = await expiration(rig, "SPX")
        second = await rig.open("SPX", Window(spx, x.strikes[100], x.strikes[104]), extras=True)
        await swept(rig, 2)
        summary = rig.surface.api.fake.dxlink.ticks.events("Summary", spx_streams[:1], at)[0]
        assert summary["dayId"] == (MONDAY - date(1970, 1, 1)).days  # the feed's day: Monday
        assert interest(rig).day("SPX", spx) == FRIDAY  # its figure's
        assert interest(rig).values(spx_streams) == figures(rig, spx_streams, FRIDAY)
        # SPY's values stand, and nothing is swept again.
        await rig.surface.api.pass_time(12)
        assert interest(rig).day("SPY", spy) == FRIDAY
        assert interest(rig).values(spy_streams) == figures(rig, spy_streams, FRIDAY)
        assert interest(rig).status().sweeps == 2
        assert interest(rig).status().day == FRIDAY
        first.close()
        second.close()


async def test_the_values_are_collected_again_at_the_figures_turn(tmp_path: Path) -> None:
    """The figure of Monday is there from 06:30 (measured); the rule takes it from 07:45 (the
    setting `[interest] turn`): a value collected before that is Friday's, a view that stays
    open over the turn sweeps its expiration again. Not at the opening of the session, as until
    2026-12-08."""
    async with chains(tmp_path, start=MONDAY_BEFORE_TURN) as rig:
        key, e, streams = await expiration(rig)
        view = await rig.open("SPY", Window(key, e.strikes[100], e.strikes[104]), extras=True)
        await swept(rig)
        # Collected in the rule's margin: the fake's figure is Monday's already, and the rule
        # calls it Friday's until 07:45.
        assert interest(rig).day("SPY", key) == FRIDAY
        assert interest(rig).values(streams) == figures(rig, streams, MONDAY)

        await rig.surface.api.pass_time(70)  # past 07:45
        assert rig.surface.api.backend.market.now().astimezone(NY).time() > time(7, 45)
        await swept(rig, 2)
        status = interest(rig).status()
        assert (status.sweeps, status.asked, status.day) == (2, 2 * len(streams), MONDAY)
        assert interest(rig).day("SPY", key) == MONDAY
        assert interest(rig).values(streams) == figures(rig, streams, MONDAY)
        await rig.surface.api.pass_time(60)  # and not again: past 09:30 is no turn now
        assert interest(rig).status().sweeps == 2
        view.close()


async def test_a_sweep_across_the_turn_is_swept_again_without_a_pause(tmp_path: Path) -> None:
    """A sweep whose first batch was answered before 07:45 and the rest after it: the values of
    before are not the day's, and the next look asks them again. Not after `retry_s`: that pause
    is for a feed that states an earlier day, which this one does not."""
    more = CHAIN + "[interest]\nbatch = 20\nwait_s = 4.0\nretry_s = 600.0\n"
    start = MONDAY_BEFORE_TURN.replace(minute=44, second=57)
    async with chains(tmp_path, more, start=start) as rig:
        key, e, streams = await expiration(rig)
        rig.surface.api.fake.dxlink.no_summary.add(streams[0])  # the first batch waits 4 s
        view = await rig.open("SPY", Window(key, e.strikes[100], e.strikes[104]), extras=True)
        assert rig.surface.api.backend.market.now().astimezone(NY).time() < time(7, 45)
        await swept(rig)
        assert rig.surface.api.backend.market.now().astimezone(NY).time() > time(7, 45)
        await swept(rig, 2)  # at the next look, not 10 minutes later
        assert interest(rig).day("SPY", key) == MONDAY
        values = interest(rig).values(streams)
        assert math.isnan(values[0])
        assert values[1:] == figures(rig, streams[1:], MONDAY)
        view.close()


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


async def test_a_sweep_that_no_contract_answered_is_not_collected(tmp_path: Path) -> None:
    """Until 2026-12-08 such an expiration counted as collected without a day, and its row read
    as one that no view had asked for. It says what an unsent sweep says now, "not collected,
    asked again", and is asked again after `retry_s`, not after the 30 s of an unsent one: an
    index whose summaries never come would be swept every 30 s."""
    more = CHAIN + "[interest]\nwait_s = 3.0\nretry_s = 60.0\n"
    async with chains(tmp_path, more) as rig:
        key, e, streams = await expiration(rig)
        rig.surface.api.fake.dxlink.no_summary.update(streams)
        view = await rig.open("SPY", Window(key, e.strikes[100], e.strikes[104]), extras=True)
        await swept(rig)
        status = interest(rig).status()
        assert (status.asked, status.unanswered, status.expirations) == (len(streams),) * 2 + (0,)
        assert interest(rig).day("SPY", key) is None
        row = await rig.holds(view, lambda p: info(p, key).open_interest_unsent, 5)
        assert info(row, key).open_interest_sweeping and info(row, key).open_interest_day is None

        await rig.surface.api.pass_time(40)  # 30 s would do for an unsent sweep
        assert interest(rig).status().sweeps == 1
        rig.surface.api.fake.dxlink.no_summary.clear()
        await rig.surface.api.pass_time(25)
        await swept(rig, 2)
        assert interest(rig).day("SPY", key) == FRIDAY
        assert interest(rig).values(streams) == figures(rig, streams, FRIDAY)
        part = await rig.holds(view, lambda p: info(p, key).open_interest_day == FRIDAY, 5)
        assert not info(part, key).open_interest_unsent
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
        demand = rig.surface.api.backend.feed._consumers[CONSUMER]  # type: ignore[attr-defined]
        assert not demand.since  # nothing of a sweep follows a scroll
        assert demand.share == (CONSUMER, 0.5)  # half of the change budget at most (2026-12-08)
        await swept(rig)
        view.close()


# ---------------------------------------------------------------------- the rule of the day


def collection(at: datetime) -> OpenInterest:
    calendar = load_calendar(at.astimezone(NY).date())
    return OpenInterest(InterestConfig(), feed=cast(Feed, None), calendar=calendar, now=lambda: at)


@pytest.mark.parametrize(
    ("now", "since"),
    [
        ("2026-11-20 10:00", "2026-11-20 07:45"),  # in the session
        ("2026-11-20 07:45", "2026-11-20 07:45"),
        ("2026-11-20 07:44", "2026-11-19 07:45"),  # before the turn: yesterday's still serves
        ("2026-11-21 12:00", "2026-11-20 07:45"),  # a Saturday
        ("2026-11-22 21:00", "2026-11-20 07:45"),  # Sunday evening: an index's day has turned
        ("2026-11-23 02:00", "2026-11-20 07:45"),  # Monday, in the night
        ("2026-11-26 12:00", "2026-11-25 07:45"),  # Thanksgiving: nothing turns (assumed)
        ("2026-11-27 12:00", "2026-11-27 07:45"),  # the early close after it (assumed)
        ("2027-03-15 08:00", "2027-03-15 07:45"),  # summer time: New York's 07:45 (assumed)
    ],
)
def test_the_figures_day_turns_at_the_rules_time_on_a_trading_day(now: str, since: str) -> None:
    at = datetime.fromisoformat(now).replace(tzinfo=NY)
    expected = datetime.fromisoformat(since).replace(tzinfo=NY)
    assert collection(at)._turn(at) == (expected, expected.date())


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
    """A feed that has not turned by the rule's turn: its summaries state Thursday on Friday.
    Their values are not the day's, and the expiration was swept again at every look of its
    view, 5 s apart: 58 sweeps and 7,994 of 8,000 changes a minute on the fake (WP-1.5R). It is
    left alone for `retry_s`. Until 2026-12-08 the earlier day was set by hand here (`_latest`);
    the fake states it now."""
    more = CHAIN + "[interest]\nretry_s = 120.0\n"
    async with chains(tmp_path, more) as rig:
        rig.surface.api.fake.dxlink.ticks.fixed_summary_day = date(2026, 11, 19)
        key, e, streams = await expiration(rig)
        view = await rig.open("SPY", Window(key, e.strikes[100], e.strikes[104]), extras=True)
        await swept(rig)
        assert interest(rig).day("SPY", key) is None
        assert all(math.isnan(v) for v in interest(rig).values(streams))
        await rig.surface.api.pass_time(60)
        assert interest(rig).status().sweeps == 1  # not at every look
        rig.surface.api.fake.dxlink.ticks.fixed_summary_day = None  # the feed turns
        await rig.surface.api.pass_time(70)
        await swept(rig, 2)
        assert interest(rig).day("SPY", key) == FRIDAY
        view.close()


# --- after the review of 2026-12-14 (WP-1.7R, part 1b) --------------------------------------------


async def spx_expirations(rig: ChainRig, count: int) -> tuple[list[Window], dict[str, list[str]]]:
    """The first ``count`` expirations of SPX from five days ahead: a window of five strikes on
    each, and the contracts of each by its key."""
    chain = await rig.call(rig.surface.api.backend.instruments.chain("SPX"))
    today = rig.today()
    chosen = [e for e in chain.expirations if (e.expiration_date - today).days >= 5][:count]
    assert len(chosen) == count
    windows: list[Window] = []
    streams: dict[str, list[str]] = {}
    for e in chosen:
        key = f"{e.root}:{e.expiration_date.isoformat()}"
        middle = len(e.strikes) // 2
        windows.append(Window(key, e.strikes[middle], e.strikes[middle + 4]))
        streams[key] = [s for s in (*e.call_streams, *e.put_streams) if s is not None]
    return windows, streams


async def test_a_batch_that_waits_for_the_sweeps_share_is_not_given_up(tmp_path: Path) -> None:
    """Twelve expirations of SPX asked at once: ten batches of 200 use the sweeps' share of the
    minute (4,000 changes, an addition and a removal for each pair) in about 30 s, and the
    eleventh waits 30 to 36 s for it. It was given up as "not sent" at 30 s: three expirations
    read "not collected, asked again" on the way, with 474 or 574 of 674 figures, the stream
    connected and no rate error (the review of 2026-12-14). A batch that waits for its turn at
    the change budget is waited for."""
    async with chains(tmp_path) as rig:
        backend, fake = rig.surface.api.backend, rig.surface.api.fake.dxlink
        clock = rig.surface.api.clock
        windows, streams = await spx_expirations(rig, 12)
        keys = list(streams)
        assert all(len(of) > 600 for of in streams.values())
        # Two pages of six windows each: a view holds eight at most.
        views = [
            await rig.open("SPX", *windows[first : first + 6], extras=True) for first in (0, 6)
        ]
        pacer = backend.feed._pacer  # type: ignore[attr-defined]
        started, most = clock.monotonic(), 0
        for _ in range(1200):
            feed, status = backend.feed.status(), interest(rig).status()
            assert feed.stream.phase == "connected" and feed.rate_errors == 0
            given_up = [key for key in keys if interest(rig).unsent("SPX", key)]
            assert not given_up, (given_up, clock.monotonic() - started, status)
            most = max(most, pacer.used(CONSUMER))
            if status.sweeps >= 12 and status.sweeping is None and not status.waiting:
                break
            await rig.surface.api.pass_time(0.5)
        else:
            raise AssertionError(interest(rig).status())
        status = interest(rig).status()
        assert (status.sweeps, status.unanswered) == (12, 0)
        assert status.asked == sum(len(of) for of in streams.values())
        # The share held all the while: half of the 8,000 changes of a minute, and no more.
        assert 3000 < most <= 4000 and fake.rejected_changes == 0
        for key, of in streams.items():
            assert interest(rig).day("SPX", key) == FRIDAY
            assert interest(rig).values(of) == figures(rig, of, FRIDAY)
        for view in views:
            view.close()


async def test_a_batch_that_the_budget_cuts_is_given_up_and_asked_again(tmp_path: Path) -> None:
    """The other cause of a batch that is not sent, beside the stream that is away: the
    subscription budget is short, and the sweep stands behind the quotes. Its batch is given up
    after 30 s, its expiration says "not collected, asked again", and it is swept when the budget
    has room again."""
    more = CHAIN + "[subscriptions]\nlimit = 800\nreserve = 0\n"
    async with chains(tmp_path, more) as rig:
        backend = rig.surface.api.backend
        key, e, streams = await expiration(rig)
        shown = Window(key, e.strikes[100], e.strikes[104])
        view = await rig.open("SPY", shown)
        await rig.surface.api.pass_time(6)
        # Another page takes all of the budget but 50 pairs: a batch of 200 does not fit.
        room = 800 - backend.feed.status().granted - 50
        filler = backend.feed.consumer("filler", Priority.VIEWS)
        filler.set(others(rig.surface, "SPX", room))
        await rig.surface.api.pass_time(10)
        assert backend.feed.status().granted == 750
        view.change(Asked(windows=(shown,), extras=True))
        started = rig.surface.api.clock.monotonic()
        await rig.surface.until(lambda: interest(rig).unsent("SPY", key), 150)
        # Each of its two batches was waited for 30 s, and no longer.
        assert 30 <= rig.surface.api.clock.monotonic() - started <= 75
        assert backend.feed.status().stream.phase == "connected"
        assert interest(rig).day("SPY", key) is None and interest(rig).status().expirations == 0
        row = info(view.snapshot(), key)
        assert row.open_interest_unsent and row.open_interest_sweeping
        filler.close()
        await rig.surface.until(
            lambda: (
                interest(rig).day("SPY", key) == FRIDAY and not interest(rig).sweeping("SPY", key)
            ),
            120,
        )
        assert interest(rig).values(streams) == figures(rig, streams, FRIDAY)
        assert not info(view.snapshot(), key).open_interest_unsent
        view.close()


async def test_a_batch_that_has_no_turn_for_ninety_seconds_is_given_up(tmp_path: Path) -> None:
    """The bound of the wait for a turn at the change budget (``TURN_S``): a page that scrolls
    without a pause uses every change of the minute, and its changes go before a sweep's. The
    batch is waited for 90 s, not 30, and then given up as one that was not sent; when the page
    rests, the expiration is swept."""
    async with chains(tmp_path) as rig:
        backend, clock = rig.surface.api.backend, rig.surface.api.clock
        key, e, streams = await expiration(rig)
        shown = Window(key, e.strikes[100], e.strikes[104])
        view = await rig.open("SPY", shown)
        await rig.surface.api.pass_time(6)
        scroll = asyncio.create_task(
            restating(backend.feed, clock, others(rig.surface, "SPX", 4000), width=200)
        )
        await rig.surface.api.pass_time(70)  # the minute is used up by now
        assert backend.feed.status().changes_last_minute > 7800
        view.change(Asked(windows=(shown,), extras=True))
        started = clock.monotonic()
        await rig.surface.api.pass_time(60)
        assert not interest(rig).unsent("SPY", key) and interest(rig).sweeping("SPY", key)
        await rig.surface.until(lambda: interest(rig).unsent("SPY", key), 240)
        assert clock.monotonic() - started >= TURN_S
        assert backend.feed.status().stream.phase == "connected"
        scroll.cancel()
        await asyncio.gather(scroll, return_exceptions=True)
        await rig.surface.until(
            lambda: (
                interest(rig).day("SPY", key) == FRIDAY and not interest(rig).sweeping("SPY", key)
            ),
            240,
        )
        assert interest(rig).values(streams) == figures(rig, streams, FRIDAY)
        view.close()


async def test_the_least_share_that_loads_collects_an_expiration(tmp_path: Path) -> None:
    """``[interest] change_share`` at the least value that the configuration takes: a batch and
    its removal in a minute. The second batch waits a minute for its share and is waited for.
    Below 0.0125 the share loaded, and every sweep failed with a trace in the log."""
    async with chains(tmp_path, CHAIN + "[interest]\nchange_share = 0.05\n") as rig:
        key, e, streams = await expiration(rig)
        assert len(streams) > 200
        view = await rig.open("SPY", Window(key, e.strikes[100], e.strikes[104]), extras=True)
        for _ in range(600):
            assert not interest(rig).unsent("SPY", key)
            status = interest(rig).status()
            if status.sweeps and status.sweeping is None:
                break
            await rig.surface.api.pass_time(0.5)
        status = interest(rig).status()
        assert (status.sweeps, status.asked, status.unanswered) == (1, len(streams), 0)
        assert interest(rig).values(streams) == figures(rig, streams, FRIDAY)
        view.close()


async def test_after_a_return_the_fill_is_over_when_the_views_pairs_are_back(
    tmp_path: Path,
) -> None:
    """The stream drops while sweeps wait for their share of the change budget. The status said
    "resubscribing" until the waiting batch had gone, 27 s after every pair of the views was
    back, with every change at 1,000 a second (the review of 2026-12-14). The fill is the views'
    pairs: it is over within a second or two, the batch waits for its turn as before, and every
    expiration is collected."""
    async with chains(tmp_path) as rig:
        backend, fake = rig.surface.api.backend, rig.surface.api.fake.dxlink
        feed = backend.feed
        windows, streams = await spx_expirations(rig, 6)
        keys = list(streams)
        view = await rig.open("SPX", *windows)
        pacer = feed._pacer  # type: ignore[attr-defined]
        # A steady session; then the sweeps begin, and use the share of the minute in about
        # half of one. The drop comes when a batch has just begun to wait for it: the share's
        # first changes are then half a minute from leaving its window.
        await rig.surface.api.pass_time(62)
        view.change(Asked(windows=tuple(windows), extras=True))
        started = rig.surface.api.clock.monotonic()
        consumers = feed._consumers  # type: ignore[attr-defined]

        def waits() -> bool:
            sweep = consumers.get(CONSUMER)
            used_up = pacer.room((CONSUMER, 0.5)) < 100
            return sweep is not None and used_up and bool(sweep.own().unsent)

        # Twice, a second apart: between two sweeps there is a moment without a batch.
        for _ in range(120):
            if waits():
                await rig.surface.api.pass_time(1)
                if waits():
                    break
            await rig.surface.api.pass_time(0.5)
        else:
            raise AssertionError("no batch waited for the share")
        assert rig.surface.api.clock.monotonic() - started < 40
        before = backend.market.live_since
        fake.drop()
        await rig.surface.until(
            lambda: backend.market.live_since is not None and backend.market.live_since != before,
            30,
        )
        await rig.surface.api.pass_time(2)
        status = feed.status()
        assert all(consumers[name].own() is NOTHING for name in ("chain", "surface"))
        assert status.pending > 0 and interest(rig).status().sweeping is not None
        assert not status.resubscribing and not pacer.fast
        for _ in range(1200):
            assert not [key for key in keys if interest(rig).unsent("SPX", key)]
            now = interest(rig).status()
            if now.sweeps >= 6 and now.sweeping is None and not now.waiting:
                break
            await rig.surface.api.pass_time(0.5)
        else:
            raise AssertionError(interest(rig).status())
        assert feed.status().rate_errors == 0 and fake.rejected_changes == 0
        for key, of in streams.items():
            assert interest(rig).day("SPX", key) == FRIDAY
            assert interest(rig).values(of) == figures(rig, of, FRIDAY)
        view.close()


# --- the small backend session of 2026-12-15: a batch at a return ---------------------------------


async def sent_to_a_silent_session(rig: ChainRig, pairs: int) -> float:
    """Until so many summaries of options are at the server, which answers none of them: the
    moment, on the virtual clock. The feed counts a pair as held when it was sent."""
    clock = rig.surface.api.clock
    for _ in range(400):
        if summaries_at_the_broker(rig) >= pairs:
            return clock.monotonic()
        await rig.surface.api.pass_time(0.05)
    raise AssertionError(f"{summaries_at_the_broker(rig)} of {pairs} pairs were sent")


async def lost_while_it_waits(rig: ChainRig, key: str, shown: Window, pairs: int) -> ChainView:
    """A view whose expiration is swept by a session that answers nothing; four seconds after
    so many pairs of its batch were sent, a second before the batch would be let go, the session
    is to be lost: the caller drops the stream. The fake answers again from here on."""
    fake = rig.surface.api.fake.dxlink
    view = await rig.open("SPY", shown)
    await rig.surface.api.pass_time(6)
    fake.silent = True
    view.change(Asked(windows=(shown,), extras=True))
    await sent_to_a_silent_session(rig, pairs)
    await rig.surface.api.pass_time(4)
    assert interest(rig).status().sweeps == 0 and summaries_at_the_broker(rig) == pairs
    assert interest(rig).sweeping("SPY", key) and not interest(rig).unsent("SPY", key)
    fake.silent = False
    return view


WAIT_S = InterestConfig().wait_s
"""How long a batch that the connection holds is waited for (``[interest] wait_s``)."""


async def back(rig: ChainRig) -> float:
    """After a drop of the stream: the moment of its return, on the virtual clock.

    A time of the sweep is counted from here and not from the drop (2026-12-19). Between the
    two lie the time the fake stays away and the wait of the session's reconnect, which is a
    random draw: 3.1 to 10.1 s in 30 runs, and above 16 s in 7 of 1,000 (computed). Neither is
    the sweep's."""
    backend, clock = rig.surface.api.backend, rig.surface.api.clock
    before = backend.market.live_since
    await rig.surface.until(
        lambda: backend.market.live_since is not None and backend.market.live_since != before,
        60,
    )
    return clock.monotonic()


async def test_a_batch_whose_session_is_lost_waits_for_its_send_again(tmp_path: Path) -> None:
    """The first batch of an expiration goes to a session that answers nothing, and the stream
    drops before the batch's five seconds are over. The new session has the batch three seconds
    later and answers it. The sweep let the batch go five seconds after the first send, with the
    stream away: its 200 contracts counted as silent for ten minutes, and the expiration, whose
    other 138 contracts answered, read as collected for the day with those cells empty."""
    async with chains(tmp_path) as rig:
        fake, clock = rig.surface.api.fake.dxlink, rig.surface.api.clock
        key, e, streams = await expiration(rig)
        assert len(streams) > 200
        view = await lost_while_it_waits(rig, key, Window(key, e.strikes[100], e.strikes[104]), 200)
        fake.drop(down=3)
        returned = await back(rig)
        await swept(rig)
        status = interest(rig).status()
        assert (status.sweeps, status.asked, status.unanswered) == (1, len(streams), 0)
        # Two batches, and each is let go `wait_s` after the send that the connection holds.
        assert clock.monotonic() - returned < 2 * WAIT_S
        assert interest(rig).day("SPY", key) == FRIDAY
        assert interest(rig).values(streams) == figures(rig, streams, FRIDAY)
        row = info(view.snapshot(), key)
        assert not row.open_interest_unsent and row.open_interest_day == FRIDAY
        view.close()


async def test_an_expiration_whose_only_batch_lost_its_session_is_collected_at_the_return(
    tmp_path: Path,
) -> None:
    """The same with the whole expiration in one batch. No contract had answered when the batch
    was let go, so the expiration read "not collected, asked again" for ten minutes (`retry_s`),
    with the stream back after three seconds."""
    async with chains(tmp_path, CHAIN + "[interest]\nbatch = 400\n") as rig:
        fake, clock = rig.surface.api.fake.dxlink, rig.surface.api.clock
        key, e, streams = await expiration(rig)
        assert 200 < len(streams) <= 400
        shown = Window(key, e.strikes[100], e.strikes[104])
        view = await lost_while_it_waits(rig, key, shown, len(streams))
        fake.drop(down=3)
        returned = await back(rig)
        await swept(rig)
        status = interest(rig).status()
        assert (status.sweeps, status.asked, status.unanswered) == (1, len(streams), 0)
        assert clock.monotonic() - returned < WAIT_S  # one batch
        assert not interest(rig).unsent("SPY", key) and interest(rig).day("SPY", key) == FRIDAY
        assert interest(rig).values(streams) == figures(rig, streams, FRIDAY)
        view.close()


async def test_a_batch_whose_session_is_lost_for_long_is_given_up_as_not_sent(
    tmp_path: Path,
) -> None:
    """The stream stays away after the loss. The batch is one that is not sent, and is given up
    as one: 30 s after the loss, and the batch after it 30 s later. The expiration says "not
    collected, asked again", no contract counts as silent, and it is swept when the stream is
    back. With the fault the first batch was let go a second after the drop as one that nobody
    answered, and the sweep at the return left its 200 contracts out for ten minutes."""
    async with chains(tmp_path) as rig:
        fake, clock = rig.surface.api.fake.dxlink, rig.surface.api.clock
        key, e, streams = await expiration(rig)
        assert 200 < len(streams) <= 400
        view = await lost_while_it_waits(rig, key, Window(key, e.strikes[100], e.strikes[104]), 200)
        fake.refuse_connects = 10_000
        fake.drop()
        dropped = clock.monotonic()
        await rig.surface.api.pass_time(25)
        assert interest(rig).status().sweeps == 0 and not interest(rig).unsent("SPY", key)
        await rig.surface.until(lambda: interest(rig).unsent("SPY", key), 150)
        assert 55 <= clock.monotonic() - dropped <= 75  # two batches, 30 s each
        status = interest(rig).status()
        assert (status.sweeps, status.asked, status.unanswered) == (1, len(streams), 0)
        assert interest(rig).day("SPY", key) is None
        row = info(view.snapshot(), key)
        assert row.open_interest_unsent and row.open_interest_sweeping

        fake.refuse_connects = 0  # the stream comes back
        await rig.surface.until(
            lambda: (
                interest(rig).day("SPY", key) == FRIDAY and not interest(rig).sweeping("SPY", key)
            ),
            120,
        )
        assert interest(rig).status().unanswered == 0
        assert interest(rig).values(streams) == figures(rig, streams, FRIDAY)
        view.close()


# --- the review of 2026-12-23 (WP-1.8R): a stream that drops again and again ------------------


class ShortDraws(random.Random):
    """Fixed draws for a stream session's wait before a reconnect: 1 s, or the bound where that
    is shorter."""

    def uniform(self, a: float, b: float) -> float:
        return min(b, 1.0)


async def test_a_stream_that_drops_again_and_again_does_not_hold_a_batch_past_its_turn(
    tmp_path: Path,
) -> None:
    """Session after session answers nothing and is lost four seconds after it was sent the
    batch. Each loss set the count of ``TURN_S`` anew, so the 90 s counted from the last loss
    and were no bound: the expiration said "being collected" for as long as the stream kept
    dropping (107.6 s in the review, six sessions). The count is from the first loss: the
    batch is given up as one that was not sent, when it is not held 90 s after it, or
    ``wait_s`` later where a session holds it just then. When the stream holds, the expiration
    is swept: the end is as right as before. The expiration is one batch here, so that the end
    of the batch is the end of the sweep, which the service shows.

    Every loss is short: the session's waits before a reconnect are fixed here (2026-12-25).
    Drawn at random, they kept the stream away for 30 s in about 1 run in 30, and the batch was
    then given up by the other rule, ``SEND_S``: rightly, and not what this test is about."""
    async with chains(tmp_path, CHAIN + "[interest]\nbatch = 400\n") as rig:
        fake, clock = rig.surface.api.fake.dxlink, rig.surface.api.clock
        session = rig.surface.api.fake._session  # type: ignore[attr-defined]
        assert session is not None
        session._rng = ShortDraws()
        key, e, streams = await expiration(rig)
        assert 200 < len(streams) <= 400
        shown = Window(key, e.strikes[100], e.strikes[104])
        view = await rig.open("SPY", shown)
        await rig.surface.api.pass_time(6)
        fake.silent = True
        view.change(Asked(windows=(shown,), extras=True))

        async def given_up() -> float:
            """The moment the batch is given up, whatever the test waits for just then."""
            while not interest(rig).unsent("SPY", key):
                await clock.sleep(0.05)
            return clock.monotonic()

        watch = asyncio.create_task(given_up())
        first: float | None = None
        sessions = 0
        while not watch.done() and (first is None or clock.monotonic() - first < 2 * TURN_S):
            for _ in range(400):  # until this session has the batch
                if watch.done() or summaries_at_the_broker(rig) >= len(streams):
                    break
                await rig.surface.api.pass_time(0.05)
            if watch.done():
                break
            await rig.surface.api.pass_time(4)  # a second before the batch would be let go
            fake.drop(down=3)
            sessions += 1
            first = clock.monotonic() if first is None else first
            await back(rig)
        watch.cancel()
        assert first is not None and watch.done() and not watch.cancelled(), sessions
        assert TURN_S <= watch.result() - first <= TURN_S + WAIT_S
        assert interest(rig).status().sweeps == 1 and interest(rig).day("SPY", key) is None

        fake.silent = False  # a session that answers
        await rig.surface.until(
            lambda: (
                interest(rig).day("SPY", key) == FRIDAY and not interest(rig).sweeping("SPY", key)
            ),
            240,
        )
        assert interest(rig).values(streams) == figures(rig, streams, FRIDAY)
        assert not info(view.snapshot(), key).open_interest_unsent
        view.close()
