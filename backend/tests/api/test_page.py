"""A hidden page gives up what it shows (decision 7 of 2026-12-02; WP-1.4D, part 2): the whole
way from the client's word to the broker's subscriptions, on the fake broker. The rules of the
connection are tested in ``test_channel.py``."""

import pytest

from s3t.wire.v1.channel_pb2 import REFUSAL_KIND_HIDDEN, ClientMessage, Page

from .conftest import ApiRig, Socket
from .test_chain import KEY, held
from .test_ticket import condor, create, last, valued

pytestmark = pytest.mark.anyio


def page(socket: Socket, *, hidden: bool) -> None:
    socket.send(ClientMessage(page=Page(hidden=hidden)))


async def test_a_hidden_page_lets_its_subscriptions_go(rig: ApiRig) -> None:
    await rig.log_in()
    _, legs = await condor(rig)
    ticket = await create(rig, "SPY", legs)
    socket = await rig.socket()
    status = socket.subscribe(status={})
    selection = socket.subscribe(selection={})
    quotes = socket.subscribe(quotes={"symbol": ["SPX", "AAPL"]})
    chain = socket.subscribe(chain={"underlying": "SPY", "window": [{"expiration": KEY}]})
    shown = socket.subscribe(ticket={"id": ticket["id"]})
    await last(rig, socket, shown, valued)
    await rig.pass_time(6)  # the rows of the window rest for a second; the smile fills
    consumers = {c.name for c in rig.backend.feed.status().consumers}
    assert {"chain", "surface"} < consumers and len(consumers) == 3
    held_at_broker = rig.fake.dxlink.subscriptions()
    assert len(held_at_broker) > 80

    page(socket, hidden=True)
    await rig.pass_time(9)
    assert "refused" not in socket.bodies()
    await rig.pass_time(2)
    for number in (quotes, chain, shown):
        refused = socket.of(number)[-1].refused
        assert refused.kind == REFUSAL_KIND_HIDDEN and refused.reason == "the page is hidden"
    feed = rig.backend.feed.status()
    assert feed.consumers == () and feed.granted == 0
    # The feed holds them for its own time: shown again within it, nothing is asked of the broker.
    assert feed.released.pairs == len(held_at_broker) == feed.sent
    assert socket.subscribe(quotes={"symbol": ["SPX"]}) == 6
    await rig.pass_time(1)
    assert socket.of(6)[-1].refused.kind == REFUSAL_KIND_HIDDEN
    # The status goes on, and says so (WP-1.5, part 2: what judging the hidden time needs).
    pages = socket.of(status)[-1].status.subscriptions.pages
    assert (pages.open, pages.hidden, pages.ended, pages.hidden_s) == (1, 1, 3, 10.0)
    told = socket.of(status)[-1].status.subscriptions
    assert told.rest_s == 1.0 and not told.consumers and told.released.pairs == feed.released.pairs
    seen = len(socket.of(status))
    sent = len(rig.fake.dxlink.received)

    page(socket, hidden=False)
    again = socket.subscribe(chain={"underlying": "SPY", "window": [{"expiration": KEY}]})
    back = socket.subscribe(ticket={"id": ticket["id"]})
    await rig.pass_time(2)
    assert sum(1 for bid, _, _ in held(socket, again).values() if bid > 0) > 30
    assert valued(socket.of(back)[-1].ticket)
    pages = socket.of(status)[-1].status.subscriptions.pages
    assert (pages.open, pages.hidden, pages.ended) == (1, 0, 3)
    assert {c.name for c in socket.of(status)[-1].status.subscriptions.consumers} >= {"chain"}
    changes = [m for m in rig.fake.dxlink.received[sent:] if m["type"] == "FEED_SUBSCRIPTION"]
    added = {(e["type"], e["symbol"]) for m in changes for e in m.get("add", ())}
    assert not added & held_at_broker and rig.backend.feed.status().released.taken_again > 80
    # The topics that ask the broker for nothing went on all the time.
    assert len(socket.of(status)) > seen and len(socket.of(selection)) == 1
    assert not any(
        m.WhichOneof("body") == "refused" for n in (status, selection) for m in socket.of(n)
    )

    # Hidden for longer than both times: the broker holds nothing for the page.
    page(socket, hidden=True)
    await rig.pass_time(10 + 15 + 2)
    assert rig.fake.dxlink.subscriptions() == set()
    await socket.close()


async def test_another_window_keeps_what_it_shows(rig: ApiRig) -> None:
    """The word is the connection's: a page that is hidden ends nothing of another one."""
    await rig.log_in()
    one, other = await rig.socket(), await rig.socket()
    asked = {"underlying": "SPY", "window": [{"expiration": KEY}]}
    first, second = one.subscribe(chain=asked), other.subscribe(chain=asked)
    await rig.pass_time(3)
    page(one, hidden=True)
    await rig.pass_time(12)
    assert one.of(first)[-1].refused.kind == REFUSAL_KIND_HIDDEN
    assert "refused" not in other.bodies() and len(held(other, second)) == 40
    feed = rig.backend.feed.status()
    assert {c.name for c in feed.consumers} == {"chain", "surface"} and feed.released.pairs == 0
    await one.close()
    await other.close()
