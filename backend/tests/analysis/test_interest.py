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
