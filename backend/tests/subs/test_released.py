"""The released pairs that the connection still holds (SUB-04; WP-1.4D, part 1): the hold, the
bound, the room that the grant leaves, and the order in which they go."""

from hypothesis import given
from hypothesis import strategies as st

from s3t.broker.interface import EventType, Sub
from s3t.subs.released import Released, ReleasedUse

from .test_budget import SUBS, candles, quotes


def test_a_pair_is_held_for_the_hold_and_then_goes() -> None:
    held = Released(hold_s=15.0, most=1000)
    a = quotes("A", 3)
    held.add(a, 100.0)
    assert len(held) == 3 and held.due() == 115.0 and a[0] in held
    assert held.trim(114.9, room=1000, candle_room=10) == []
    assert set(held.trim(115.0, room=1000, candle_room=10)) == set(a)
    assert len(held) == 0 and held.due() is None
    assert held.use() == ReleasedUse(
        pairs=0,
        bound=1000,
        hold_s=15.0,
        taken_again=0,
        aged=3,
        over_bound=0,
        for_budget=0,
        dropped=0,
    )


def test_a_pair_asked_for_again_leaves_and_counts() -> None:
    held = Released(hold_s=15.0, most=1000)
    a = quotes("A", 3)
    held.add(a, 0.0)
    assert held.take([a[1], Sub("other", EventType.QUOTE)]) == 1
    assert list(held) == [a[2], a[0]] and held.taken_again == 1
    # Released again, it is as new as that release.
    held.add([a[1]], 10.0)
    assert held.trim(15.0, room=1000, candle_room=10) == [a[2], a[0]]
    assert list(held) == [a[1]] and held.due() == 25.0


def test_over_the_bound_the_oldest_release_goes_first_and_then_the_end_of_an_order() -> None:
    held = Released(hold_s=15.0, most=5)
    a, b, c = quotes("A", 3), quotes("B", 3), quotes("C", 3)
    held.add(a, 0.0)
    held.add(b, 2.0)
    # One over: of the oldest release, the pair that its consumer named last.
    assert held.trim(2.0, room=1000, candle_room=10) == [a[2]]
    held.add(c, 4.0)
    assert held.trim(4.0, room=1000, candle_room=10) == [a[1], a[0], b[2]]
    assert list(held) == [b[1], b[0], c[2], c[1], c[0]]
    assert (held.over_bound, held.aged, held.for_budget) == (4, 0, 0)


def test_the_grant_takes_the_room_first_of_all() -> None:
    held = Released(hold_s=15.0, most=1000)
    a, bars = quotes("A", 4), candles("K", 3)
    held.add([*a, *bars], 0.0)
    # Room for five of the seven: the two oldest go, which are the last candles named.
    assert held.trim(1.0, room=5, candle_room=10) == [bars[2], bars[1]]
    # The candle budget has no room: the last candle goes, the quotes stay.
    assert held.trim(1.0, room=5, candle_room=0) == [bars[0]]
    assert list(held) == [a[3], a[2], a[1], a[0]] and held.for_budget == 3
    assert held.trim(1.0, room=-2, candle_room=0) == [a[3], a[2], a[1], a[0]]


def test_a_lost_session_takes_all_and_what_is_in_doubt_is_dropped() -> None:
    held = Released(hold_s=15.0, most=1000)
    a = quotes("A", 4)
    held.add(a, 0.0)
    assert held.drop(a[:1]) == 1 and len(held) == 3
    held.clear()
    assert len(held) == 0 and held.dropped == 4 and held.due() is None


def test_without_a_hold_or_a_bound_nothing_is_held() -> None:
    for held in (Released(hold_s=0.0, most=1000), Released(hold_s=15.0, most=0)):
        held.add(quotes("A", 3), 0.0)
        assert not held.on and len(held) == 0 and held.due() is None


OPS = st.lists(
    st.one_of(
        st.tuples(st.just("add"), st.lists(SUBS, max_size=8, unique=True)),
        st.tuples(st.just("take"), st.lists(SUBS, max_size=8)),
        st.tuples(st.just("drop"), st.lists(SUBS, max_size=4)),
        st.tuples(st.just("trim"), st.tuples(st.integers(-2, 30), st.integers(-1, 6))),
        st.tuples(st.just("wait"), st.floats(0.0, 20.0)),
    ),
    max_size=30,
)


@given(OPS, st.floats(0.5, 30.0), st.integers(1, 20))
def test_properties_of_the_released_pairs(
    ops: list[tuple[str, object]], hold_s: float, most: int
) -> None:
    held = Released(hold_s=hold_s, most=most)
    now = 0.0
    since: dict[Sub, float] = {}
    left = 0
    for kind, what in ops:
        if kind == "add":
            assert isinstance(what, list)
            held.add(what, now)
            since.update(dict.fromkeys(what, now))
        elif kind in ("take", "drop"):
            assert isinstance(what, list)
            there = {sub for sub in what if sub in held}
            got = held.take(what) if kind == "take" else held.drop(what)
            assert got == len(there) and not any(sub in held for sub in what)
        elif kind == "trim":
            assert isinstance(what, tuple)
            room, candle_room = what
            before = list(held)
            gone = held.trim(now, room, candle_room)
            left += len(gone)
            # Never above the bound, the room or the candle room, and nothing older than the hold.
            assert len(held) <= min(most, max(room, 0))
            assert sum(s.event is EventType.CANDLE for s in held) <= max(candle_room, 0)
            assert all(since[sub] + hold_s > now for sub in held)
            # What goes was held, goes once, and what stays keeps its order.
            assert len(set(gone)) == len(gone) and set(gone) <= set(before)
            assert list(held) == [sub for sub in before if sub not in set(gone)]
            # Only a candle may go from behind an older pair that stays, for the candle room.
            kept = set(held)
            for n, sub in enumerate(before):
                if sub in kept:
                    later = [s for s in before[n + 1 :] if s not in kept]
                    assert all(s.event is EventType.CANDLE for s in later)
                    break
        else:
            assert isinstance(what, float)
            now += what
        # The oldest first, and the time at which the first of them is due.
        times = [since[sub] for sub in held]
        assert times == sorted(times)
        assert held.due() == (times[0] + hold_s if times else None)
    use = held.use()
    assert use.pairs == len(held)
    assert use.aged + use.over_bound + use.for_budget == left
