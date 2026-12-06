"""What a view of the chain says of its statements and of the receipt of its values (WP-1.5R,
part 2; the review of 2026-12-05, "The workbench screen").

- **The rule for a change** (channel.proto, ``Change``): a part names the statement it is made
  with, every change that is taken up is answered, and the rows that wait to be sent are the same
  rows after a change. The review found rows left empty on the page; reading the view for it
  found that the rows that wait were kept by their position, which a change makes anew.
- **The live rule** (UI-05): a side, and the price of the underlying, state when the backend
  received them, so that the page can judge them as it judges a row of the quote list.

On the fake broker, with the whole backend on a virtual clock."""

import math
from datetime import date
from pathlib import Path

import pytest

from s3t.analysis.chain import BROKER, OWN, Asked, Part, Window
from s3t.broker.interface import EventType

from .test_chain_service import CHAIN, QUIET_AT, ROWS, ChainRig, chains, info, strikes_of

pytestmark = pytest.mark.anyio

NO_GREEKS = CHAIN + 'broker_greeks = "none"\n'


async def quiet_view(rig: ChainRig, low: int, high: int):
    """A view of some rows of SPY whose first parts have gone out. On a market that does not
    move no quote sends a row by itself, so a part holds what a change brought and no more."""
    key = await rig.key("SPY", 20)
    strikes = await strikes_of(rig, "SPY", key)
    view = await rig.open("SPY", Window(key, strikes[low], strikes[high]))
    await rig.surface.api.pass_time(5)
    view.snapshot()
    return view, key, strikes


async def at_once(view) -> Part:
    """The part that a view has ready: it must not wait for one."""
    assert view._pending(), "the view has nothing to send"
    return await view.next()


async def test_two_changes_before_a_part_bring_every_row_that_came_in(tmp_path: Path) -> None:
    """Two scrolls while the sending waits in the socket. Three rows came in with the first and
    stay with the second. They were marked by their place among the rows of the first, and the
    second made the places anew: the rows at those places were sent, and the three were not."""
    async with chains(tmp_path, NO_GREEKS, start=QUIET_AT) as rig:
        view, key, strikes = await quiet_view(rig, 100, 109)
        view.change(Asked(windows=(Window(key, strikes[105], strikes[114]),)), 1)
        view.change(Asked(windows=(Window(key, strikes[112], strikes[121]),)), 2)
        part = await at_once(view)
        assert not part.snapshot and part.statement == 2
        assert {r.strike for r in part.rows} == set(strikes[112:122])
        view.close()


async def test_a_row_that_waits_is_the_same_row_after_a_change(tmp_path: Path) -> None:
    """A quote marks a row, and a scroll comes before the row is sent."""
    async with chains(tmp_path, NO_GREEKS, start=QUIET_AT) as rig:
        view, key, strikes = await quiet_view(rig, 100, 109)
        chain = await rig.call(rig.surface.api.backend.instruments.chain("SPY"))
        root, day = key.split(":")
        e = chain.find(root, date.fromisoformat(day))
        assert e is not None and e.call_streams[109] is not None
        view._mark([e.call_streams[109]])
        view.change(Asked(windows=(Window(key, strikes[105], strikes[114]),)), 1)
        part = await at_once(view)
        # The marked row, and the five that came in. Not the row that now lies at its old place.
        assert {r.strike for r in part.rows} == {strikes[109], *strikes[110:115]}
        # A row that was marked and then went is not sent.
        view._mark([e.call_streams[105]])
        view.change(Asked(windows=(Window(key, strikes[110], strikes[114]),)), 2)
        part = await at_once(view)
        assert part.rows == () and part.statement == 2
        view.close()


async def test_every_change_that_is_taken_up_is_answered(tmp_path: Path) -> None:
    """Also one that asks what the view asks already: the page waits for its number. And a
    snapshot names the statement it is made with."""
    async with chains(tmp_path, NO_GREEKS, start=QUIET_AT) as rig:
        view, key, strikes = await quiet_view(rig, 100, 109)
        assert view.snapshot().statement == 0
        same = Asked(windows=(Window(key, strikes[100], strikes[109]),))
        view.change(same, 7)
        part = await at_once(view)
        assert (part.snapshot, part.statement, part.rows) == (False, 7, ())
        assert view.snapshot().statement == 7
        # A change that is refused leaves the statement as it was.
        with pytest.raises(Exception, match="holds 120 at most"):
            view.change(Asked(windows=(Window(key, strikes[0], strikes[150]),)), 8)
        assert view.snapshot().statement == 7
        view.close()


async def test_a_change_does_not_take_the_place_of_the_snapshot_of_a_new_list(
    tmp_path: Path,
) -> None:
    """The documents were read anew (a new day, a relisting), so the next part is a snapshot: it
    lists the expirations anew, and the rows refer to that list. A change that came before the
    view had made it resolved the view by the new documents, and the view then saw nothing to
    tell: its rows went out by the new list's indexes, without the list (found while planning the
    page half, 2026-12-06)."""
    async with chains(tmp_path, NO_GREEKS, start=QUIET_AT) as rig:
        view, key, strikes = await quiet_view(rig, 100, 109)
        view._book.version += 1  # as the service does when it has read the documents anew
        view.change(Asked(windows=(Window(key, strikes[105], strikes[114]),)), 1)
        part = await at_once(view)
        assert part.snapshot and part.statement == 1
        assert {r.strike for r in part.rows} == set(strikes[105:115])
        # And once only: the part after it is no snapshot.
        view.change(Asked(windows=(Window(key, strikes[106], strikes[115]),)), 2)
        part = await at_once(view)
        assert (part.snapshot, part.statement) == (False, 2)
        assert {r.strike for r in part.rows} == {strikes[115]}
        view.close()


async def parts_for(rig: ChainRig, view, seconds: float) -> list[Part]:
    found: list[Part] = []
    for _ in range(int(seconds)):
        part = await rig.next(view, 1)
        if part is not None:
            found.append(part)
    return found


async def test_a_side_states_when_its_quote_was_received(tmp_path: Path) -> None:
    """UI-05. After a drop of the stream the feed sends every quote again, and a side has the
    new receipt. A contract that the feed does not send again keeps its value and its old
    receipt: the page can tell that the session has not confirmed it."""
    async with chains(tmp_path, NO_GREEKS) as rig:
        market, fake = rig.surface.api.backend.market, rig.surface.api.fake.dxlink
        key = await rig.key("SPY", 20)
        strikes = await strikes_of(rig, "SPY", key)
        view = await rig.open("SPY", Window(key, strikes[100], strikes[104]))
        await rig.surface.api.pass_time(5)
        rows = view.snapshot().rows
        sides = [s for r in rows for s in (r.call, r.put)]
        first = market.live_since
        assert first is not None
        got = [s.received_at for s in sides if s is not None]
        assert len(got) == 10 and all(at is not None and at >= first for at in got)

        chain = await rig.call(rig.surface.api.backend.instruments.chain("SPY"))
        root, day = key.split(":")
        e = chain.find(root, date.fromisoformat(day))
        assert e is not None and e.call_streams[100] is not None
        fake.no_quote.add(e.call_streams[100])
        fake.drop()
        await rig.surface.api.clock.settle()
        assert market.live_since is None
        await rig.surface.until(lambda: market.live_since is not None)
        await rig.surface.api.pass_time(5)
        since = market.live_since
        assert since is not None
        by_strike = {r.strike: r for r in view.snapshot().rows}
        silent = by_strike[strikes[100]].call
        assert silent is not None and silent.received_at is not None
        assert math.isfinite(silent.bid) and silent.received_at < since
        others = [
            s
            for k, r in by_strike.items()
            for s in (r.call, r.put)
            if s is not None and s is not silent
        ]
        assert len(others) == 9
        assert all(s.received_at is not None and s.received_at >= since for s in others)
        view.close()


async def test_a_side_with_the_brokers_greeks_states_the_older_receipt(tmp_path: Path) -> None:
    """What a side shows is as old as the oldest of what it is made of: where its IV and its
    Greeks are the broker's, that is the quote or the Greeks event."""
    async with chains(tmp_path, ROWS) as rig:
        market = rig.surface.api.backend.market
        key = await rig.key("SPY", 20)
        strikes = await strikes_of(rig, "SPY", key)
        view = await rig.open("SPY", Window(key, strikes[0], strikes[60]))
        await rig.surface.api.pass_time(8)
        rows = view.snapshot().rows
        book = rig.service._books["SPY"]
        streams = {c.symbol: s for s, c in book.cells.items()}
        seen = 0
        for row in rows:
            for side in (row.call, row.put):
                if side is None or side.source != BROKER:
                    continue
                stream = streams[side.symbol]
                (quote,) = market.received(EventType.QUOTE, [stream])
                (greeks,) = market.received(EventType.GREEKS, [stream])
                assert greeks is not None
                assert side.received_at == (greeks if quote is None else min(quote, greeks))
                seen += 1
        assert seen > 0, "no side with the broker's Greeks in this window"
        view.close()


async def test_the_price_of_the_underlying_states_its_receipt(tmp_path: Path) -> None:
    """The head has the receipt of the event that its price is of. On a market that does not
    move the price comes again unchanged after a drop: the head is sent for the new receipt,
    or the page would hold the price for not confirmed until the market moves."""
    async with chains(tmp_path, NO_GREEKS, start=QUIET_AT) as rig:
        market, fake = rig.surface.api.backend.market, rig.surface.api.fake.dxlink
        view, _, _ = await quiet_view(rig, 100, 104)
        head = view.snapshot().head
        assert head is not None and head.spot_source == "quote"
        before, first = head.spot_received_at, market.live_since
        assert before is not None and first is not None and before >= first
        fake.drop()
        await rig.surface.api.clock.settle()
        await rig.surface.until(lambda: market.live_since is not None)
        heads = [p.head for p in await parts_for(rig, view, 6) if p.head is not None]
        assert heads, "no head after the price was confirmed"
        after, back = heads[-1].spot_received_at, market.live_since
        assert heads[-1].spot == head.spot
        assert after is not None and back is not None and after >= back > before
        view.close()


async def test_the_head_states_the_bounds_of_a_view(tmp_path: Path) -> None:
    """The page read them as constants (120 strikes, 8 windows, 40 rows of the list): with
    other settings every scroll was refused."""
    more = CHAIN + "most_strikes = 60\nmost_windows = 4\nmost_listed = 12\n"
    async with chains(tmp_path, more) as rig:
        key = await rig.key("SPY", 20)
        view = await rig.open("SPY", Window(key))
        head = view.snapshot().head
        assert head is not None
        assert (head.most_windows, head.most_strikes, head.most_listed) == (4, 60, 12)
        view.close()


async def test_a_row_names_whose_iv_it_shows(tmp_path: Path) -> None:
    """The IV of a row is its out-of-the-money side's, and that side's can be the broker's."""
    async with chains(tmp_path, ROWS) as rig:
        key = await rig.key("SPY", 20)
        strikes = await strikes_of(rig, "SPY", key)
        view = await rig.open("SPY", Window(key, strikes[0], strikes[100]))
        await rig.surface.api.pass_time(8)
        rows = view.snapshot().rows
        book = rig.service._books["SPY"]
        money = book.by_key[key].forward
        assert math.isfinite(money)
        for row in rows:
            side = row.call if row.strike >= money else row.put
            assert side is not None and row.iv_source == side.source
            assert row.iv == side.iv or (math.isnan(row.iv) and math.isnan(side.iv))
        assert {OWN, BROKER} <= {row.iv_source for row in rows}
        view.close()


async def test_an_expiration_states_the_time_of_its_fit(tmp_path: Path) -> None:
    """Its forward, its at-the-money IV and its expected move are of a fit: the row says of
    which, and how many quotes of that fit the session had not confirmed (part 1 kept both)."""
    async with chains(tmp_path) as rig:
        key = await rig.key("SPY", 20)
        view = await rig.open("SPY", Window(key))
        await rig.surface.api.pass_time(8)
        book = rig.service._books["SPY"]
        assert book.fit is not None and key in book.slices
        part = view.snapshot()
        mine = info(part, key)
        assert mine.smile_at == book.fit.at and mine.smile_not_live == 0
        without = [e for _, e in part.expirations if e.key not in book.slices]
        assert without and all(e.smile_at is None and e.smile_not_live == 0 for e in without)
        view.close()
