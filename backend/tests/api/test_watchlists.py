"""The watchlists, the copy of a broker's list and the search of symbols over the API (WB-09;
WP-1.8, part 2), on the fake broker. Every name and symbol here is the fake's or made up."""

import logging
from typing import Any

import pytest

from s3t.analysis.watchlists import MOST_ENTRIES, MOST_LISTS
from s3t.broker.interface import BrokerWatchlist, WatchlistEntry
from s3t.wire.v1 import channel_pb2 as pb

from .conftest import ApiRig
from .test_ticket import call

pytestmark = pytest.mark.anyio

SOME = [
    {"symbol": "SPY", "kind": "equity"},
    {"symbol": "/ESH7", "kind": "future"},
    {"symbol": "BRK/B", "kind": "equity", "collect_open_interest": True},
]


def symbols(record: dict[str, Any]) -> list[str]:
    return [e["symbol"] for e in record["entries"]]


async def made(rig: ApiRig, name: str, entries: list[dict[str, Any]] | None = None) -> dict:
    answer = await rig.http.post("/api/watchlists", json={"name": name, "entries": entries or []})
    assert answer.status_code == 201, answer.text
    return answer.json()


async def away(rig: ApiRig) -> None:
    """The broker answers nothing that is asked from now on, for as often as the client tries."""
    rig.fake.rest.fail(50)


# ---------------------------------------------------------------------- the lists


async def test_a_list_over_rest(rig: ApiRig) -> None:
    await rig.log_in()
    assert (await rig.http.get("/api/watchlists")).json() == {"lists": []}
    one = await made(rig, " Mine ", SOME)
    assert (one["name"], one["revision"], len(one["id"])) == ("Mine", 1, 12)
    assert one["entries"] == [
        {"symbol": "SPY", "kind": "equity", "collect_open_interest": False},
        {"symbol": "/ESH7", "kind": "future", "collect_open_interest": False},
        {"symbol": "BRK/B", "kind": "equity", "collect_open_interest": True},
    ]
    path = f"/api/watchlists/{one['id']}"
    assert (await rig.http.get(path)).json() == one

    # A rename, another order, one out and one new, in one edit. A mark that is not stated stays.
    entries = [{"symbol": "BRK/B", "kind": "equity"}, *SOME[:1], {"symbol": "T", "kind": "equity"}]
    edit = {"revision": 1, "name": "Other", "entries": entries}
    changed = await rig.http.put(path, json=edit)
    assert changed.status_code == 200, changed.text
    two = changed.json()
    assert (two["name"], two["revision"], symbols(two)) == ("Other", 2, ["BRK/B", "SPY", "T"])
    assert [e["collect_open_interest"] for e in two["entries"]] == [True, False, False]
    assert two["created_at"] == one["created_at"]

    # The second window edits the revision it knows, and is refused.
    late = await rig.http.put(path, json={**edit, "name": "Late"})
    assert (late.status_code, late.json()["code"]) == (409, "conflict")
    assert "revision 2" in late.json()["message"]
    assert (await rig.http.get(path)).json() == two

    other = await made(rig, "Mine")
    taken = await rig.http.post("/api/watchlists", json={"name": "Other"})
    assert (taken.status_code, taken.json()["code"]) == (409, "name")
    renamed = {"revision": 1, "name": "Other", "entries": []}
    taken = await rig.http.put(f"/api/watchlists/{other['id']}", json=renamed)
    assert (taken.status_code, taken.json()["code"]) == (409, "name")

    listed = (await rig.http.get("/api/watchlists")).json()["lists"]
    assert [(s["id"], s["name"], s["revision"], s["count"]) for s in listed] == [
        (one["id"], "Other", 2, 3),
        (other["id"], "Mine", 1, 0),
    ]
    order = {"order": [other["id"], one["id"]]}
    ordered = await rig.http.put("/api/watchlists", json=order)
    assert [s["id"] for s in ordered.json()["lists"]] == order["order"]
    assert [s["id"] for s in (await rig.http.get("/api/watchlists")).json()["lists"]] == order[
        "order"
    ]

    assert (await rig.http.delete(path)).status_code == 204
    for answer in (
        await rig.http.get(path),
        await rig.http.delete(path),
        await rig.http.put(path, json=edit),
    ):
        assert (answer.status_code, answer.json()["code"]) == (404, "watchlist")
    assert [s["id"] for s in (await rig.http.get("/api/watchlists")).json()["lists"]] == [
        other["id"]
    ]


@pytest.mark.parametrize(
    ("body", "why"),
    [
        ({"name": "  "}, "a name"),
        ({"name": "x" * 65}, "a name"),
        ({"name": "A", "entries": [SOME[0], SOME[0]]}, "once"),
        ({"name": "A", "entries": [{"symbol": " SPY", "kind": "equity"}]}, "not a symbol"),
        ({"name": "A", "entries": [{"symbol": "", "kind": "equity"}]}, "not a symbol"),
        ({"name": "A", "entries": [{"symbol": "S" * 33, "kind": "equity"}]}, "not a symbol"),
        ({"name": "A", "entries": [{"symbol": "SPY", "kind": "stock"}]}, "kind"),
        ({"name": "A", "entries": [{"symbol": "SPY"}]}, "kind"),
        ({"name": "A", "entries": [{"symbol": "SPY", "kind": "equity", "price": 1}]}, "price"),
        ({"entries": []}, "name"),
        (
            {"name": "A", "entries": [{"symbol": f"S{n}", "kind": "equity"} for n in range(101)]},
            "at most 100",
        ),
        # The review of 2026-12-23: an entry's symbol is asked what a name is asked. Such a text
        # was stored, and with the kind `equity` it went into the query of the metrics, where a
        # comma parts two symbols.
        ({"name": "A", "entries": [{"symbol": "SPY\nAAPL", "kind": "equity"}]}, "not a symbol"),
        ({"name": "A", "entries": [{"symbol": "SPY\x00", "kind": "equity"}]}, "not a symbol"),
        ({"name": "A", "entries": [{"symbol": "SPY,AAPL", "kind": "equity"}]}, "not a symbol"),
    ],
)
async def test_what_is_no_list_is_refused(rig: ApiRig, body: dict[str, Any], why: str) -> None:
    await rig.log_in()
    held = await made(rig, "Held", SOME)
    refused = await rig.http.post("/api/watchlists", json=body)
    assert (refused.status_code, refused.json()["code"]) == (422, "invalid"), refused.text
    assert why in refused.json()["message"]
    path = f"/api/watchlists/{held['id']}"
    refused = await rig.http.put(path, json={"revision": 1, "entries": [], **body})
    assert (refused.status_code, refused.json()["code"]) == (422, "invalid"), refused.text
    assert (await rig.http.get(path)).json() == held
    assert len((await rig.http.get("/api/watchlists")).json()["lists"]) == 1


async def test_the_most_lists_and_an_order_that_is_none(rig: ApiRig) -> None:
    await rig.log_in()
    ids = [(await made(rig, f"List {n}"))["id"] for n in range(MOST_LISTS)]
    full = await rig.http.post("/api/watchlists", json={"name": "One more"})
    assert (full.status_code, full.json()["code"]) == (422, "invalid")
    assert f"at most {MOST_LISTS} lists" in full.json()["message"]
    for wrong in (ids[:-1], [*ids, ids[0]], [*ids[:-1], "0" * 12], []):
        refused = await rig.http.put("/api/watchlists", json={"order": wrong})
        assert (refused.status_code, refused.json()["code"]) == (422, "invalid")
    assert [s["id"] for s in (await rig.http.get("/api/watchlists")).json()["lists"]] == ids
    full_list = [{"symbol": f"S{n}", "kind": "equity"} for n in range(MOST_ENTRIES)]
    edit = {"revision": 1, "name": "List 0", "entries": full_list}
    assert (await rig.http.put(f"/api/watchlists/{ids[0]}", json=edit)).status_code == 200


async def test_every_window_hears_of_a_change_of_a_list(rig: ApiRig) -> None:
    """The topic `watchlists` (API-05): the lists in their order, at once and at every change.
    It asks the broker for nothing and goes on in a hidden window, as the selection does."""
    await rig.log_in()
    first = await made(rig, "First", SOME)
    one, two = await rig.socket(), await rig.socket()
    a, b = one.subscribe(watchlists={}), two.subscribe(watchlists={})
    two.send(pb.ClientMessage(page=pb.Page(hidden=True)))
    await rig.pass_time(1)

    def heard(socket: Any, number: int) -> list[tuple[str, int, int]]:
        last = socket.of(number)[-1]
        assert last.snapshot
        return [(s.name, s.revision, s.count) for s in last.watchlists.list]

    assert heard(one, a) == heard(two, b) == [("First", 1, 3)]
    second = await made(rig, "Second")
    edit = {"revision": 1, "name": "First", "entries": SOME[:1]}
    await rig.http.put(f"/api/watchlists/{first['id']}", json=edit)
    await rig.http.put("/api/watchlists", json={"order": [second["id"], first["id"]]})
    await rig.pass_time(20)  # longer than a hidden page keeps what it shows
    assert heard(one, a) == heard(two, b) == [("Second", 1, 0), ("First", 2, 1)]
    assert [s.id for s in one.of(a)[-1].watchlists.list] == [second["id"], first["id"]]
    await rig.http.delete(f"/api/watchlists/{second['id']}")
    await rig.pass_time(1)
    assert heard(one, a) == heard(two, b) == [("First", 2, 1)]
    assert len(one.of(a)) == 5  # the snapshot and one message a change


# ---------------------------------------------------------------------- the broker's lists


async def test_the_lists_of_the_broker_and_their_copy(rig: ApiRig) -> None:
    await rig.log_in()
    before = len(rig.fake.rest.requests)
    answer = await call(rig, rig.http.get("/api/broker-watchlists"))
    assert answer.status_code == 200, answer.text
    found = answer.json()
    assert found["most"] == MOST_ENTRIES
    assert [(b["name"], b["count"], b["quoted"]) for b in found["lists"]] == [
        ("Odd lots", 4, 2),  # the broker's order, by its own index
        ("Core", 5, 3),
        ("Empty", 0, 0),
        ("Long list", 120, 120),
    ]
    read = [r for r in rig.fake.rest.requests[before:] if "watchlists" in r.path]
    assert len(read) == 1 and read[0].method == "GET"

    copy = await call(rig, rig.http.post("/api/watchlists/copy", json={"name": "Core"}))
    assert copy.status_code == 201, copy.text
    core = copy.json()
    assert (core["listed"], core["copied"]) == (5, 5)
    assert (core["watchlist"]["name"], core["watchlist"]["revision"]) == ("Core", 1)
    kinds = [e["kind"] for e in core["watchlist"]["entries"]]
    assert kinds == ["equity", "index", "equity", "future", "option"]
    assert symbols(core["watchlist"])[:3] == ["SPY", "SPX", "AAPL"]
    assert symbols(core["watchlist"])[3].startswith("/ES")
    assert len(symbols(core["watchlist"])[4]) == 21 and " " in symbols(core["watchlist"])[4]

    odd = await call(rig, rig.http.post("/api/watchlists/copy", json={"name": "Odd lots"}))
    assert [(e["symbol"], e["kind"]) for e in odd.json()["watchlist"]["entries"]] == [
        ("T", "equity"),
        ("BRK/B", "equity"),
        ("BTC/USD", "crypto"),
        ("ZVZZT", "unknown"),
    ]
    empty = await call(rig, rig.http.post("/api/watchlists/copy", json={"name": "Empty"}))
    assert (empty.json()["listed"], empty.json()["watchlist"]["entries"]) == (0, [])
    # A longer list than a list here: the first hundred, and the answer says so.
    long = await call(rig, rig.http.post("/api/watchlists/copy", json={"name": "Long list"}))
    assert (long.json()["listed"], long.json()["copied"]) == (120, MOST_ENTRIES)
    assert symbols(long.json()["watchlist"])[:4] == ["SPY", "SPX", "AAPL", "T"]
    assert len(long.json()["watchlist"]["entries"]) == MOST_ENTRIES

    # A second copy: the page asks, as Save does. Replaced, or under another name.
    marked = [{**e, "collect_open_interest": e["symbol"] == "SPX"} for e in SOME[:1]]
    marked += [{"symbol": "SPX", "kind": "index", "collect_open_interest": True}]
    edit = {"revision": 1, "name": "Core", "entries": marked}
    path = f"/api/watchlists/{core['watchlist']['id']}"
    assert (await rig.http.put(path, json=edit)).status_code == 200
    again = await call(rig, rig.http.post("/api/watchlists/copy", json={"name": "Core"}))
    assert (again.status_code, again.json()["code"]) == (409, "name")
    assert symbols((await rig.http.get(path)).json()) == ["SPY", "SPX"]
    replaced = await call(
        rig, rig.http.post("/api/watchlists/copy", json={"name": "Core", "replace": True})
    )
    assert replaced.status_code == 201, replaced.text
    now = replaced.json()["watchlist"]
    assert (now["id"], now["revision"]) == (core["watchlist"]["id"], 3)
    assert symbols(now) == symbols(core["watchlist"])
    assert [e["collect_open_interest"] for e in now["entries"]] == [
        False,
        True,
        False,
        False,
        False,
    ]
    other = await call(
        rig, rig.http.post("/api/watchlists/copy", json={"name": "Core", "into": "Core, again"})
    )
    assert other.status_code == 201 and other.json()["watchlist"]["id"] != now["id"]
    names = [s["name"] for s in (await rig.http.get("/api/watchlists")).json()["lists"]]
    assert names == ["Core", "Odd lots", "Empty", "Long list", "Core, again"]

    none = await call(rig, rig.http.post("/api/watchlists/copy", json={"name": "No such list"}))
    assert (none.status_code, none.json()["code"]) == (404, "watchlist")
    assert "No such list" not in none.text
    # Nothing was written to the broker.
    assert {r.method for r in rig.fake.rest.requests[before:] if "watchlists" in r.path} == {"GET"}


async def test_a_copy_leaves_out_what_is_no_entry_here_and_names_it(rig: ApiRig) -> None:
    """Decided 2026-12-23 (owner; the review of that day): one entry of a broker's list that is
    none here (33 characters, a blank at an end, a line break, a comma) refused the whole copy
    and did not say which. It is left out and named, as a list of more than 100 is copied in
    part and says so. The broker's list is made up: its parser passes any text as a symbol."""
    await rig.log_in()
    texts = ["SPY", "X" * 33, " T", "AAPL ", "A\nB", "B,C", "T", "SPY", "\x00" * 40, "X" * 33]
    rough = BrokerWatchlist("Rough", tuple(WatchlistEntry(text, "equity") for text in texts))

    async def lists() -> list[BrokerWatchlist]:
        return [rough]

    rig.fake.watchlists = lists  # type: ignore[method-assign]
    copy = await call(rig, rig.http.post("/api/watchlists/copy", json={"name": "Rough"}))
    assert copy.status_code == 201, copy.text
    body = copy.json()
    assert symbols(body["watchlist"]) == ["SPY", "T"]
    assert (body["listed"], body["copied"]) == (10, 2)
    # Each once, as the broker wrote it, cut at 32 characters; what cannot be shown is replaced.
    names = ["X" * 32, " T", "AAPL ", "A\ufffdB", "B,C", "\ufffd" * 32]
    assert body["left_out"] == names
    made_again = await rig.backend.watchlists.copy("Rough", into="Again")
    assert made_again.left_out == tuple(names)
    rough = BrokerWatchlist("Rough", rough.entries[:1])  # a list that is whole
    whole = await call(
        rig, rig.http.post("/api/watchlists/copy", json={"name": "Rough", "into": "Whole"})
    )
    assert whole.status_code == 201 and whole.json()["left_out"] == []


async def test_the_limits_of_the_lists_come_with_the_lists(rig: ApiRig) -> None:
    """WP-1.8R, part 2: the page keeps no limit of its own, and could say one only after the
    backend had refused the 51st list or the 101st entry. The topic that every window has
    states both."""
    await rig.log_in()
    socket = await rig.socket()
    number = socket.subscribe(watchlists={})
    await rig.pass_time(1)
    stated = socket.of(number)[-1].watchlists
    assert (stated.most_lists, stated.most_entries) == (MOST_LISTS, MOST_ENTRIES) == (50, 100)
    await made(rig, "One")
    await rig.pass_time(1)
    stated = socket.of(number)[-1].watchlists
    assert len(stated.list) == 1 and (stated.most_lists, stated.most_entries) == (50, 100)


async def test_the_brokers_lists_while_the_broker_cannot_be_asked(rig: ApiRig) -> None:
    await rig.log_in()
    await made(rig, "Mine", SOME)
    await away(rig)
    for asked in (
        rig.http.get("/api/broker-watchlists"),
        rig.http.post("/api/watchlists/copy", json={"name": "Core"}),
    ):
        answer = await call(rig, asked)
        assert (answer.status_code, answer.json()["code"]) == (503, "unavailable")
    # The own lists are read and edited all the same.
    lists = (await rig.http.get("/api/watchlists")).json()["lists"]
    assert [s["name"] for s in lists] == ["Mine"]
    edit = {"revision": 1, "name": "Mine", "entries": SOME[:2]}
    assert (await rig.http.put(f"/api/watchlists/{lists[0]['id']}", json=edit)).status_code == 200


async def test_no_name_and_no_symbol_of_a_list_is_logged(
    rig: ApiRig, caplog: pytest.LogCaptureFixture
) -> None:
    """The names and the symbols of a list are the person's. Here they are the fake's, and
    two that only this test has."""
    caplog.set_level(logging.DEBUG)
    await rig.log_in()
    canary = [{"symbol": "QQCANARY", "kind": "equity"}, {"symbol": "QQ/CAN", "kind": "future"}]
    mine = await made(rig, "Canary list", canary)
    await call(rig, rig.http.get("/api/broker-watchlists"))
    for name in ("Odd lots", "Long list"):
        await call(rig, rig.http.post("/api/watchlists/copy", json={"name": name}))
    await rig.http.post("/api/watchlists", json={"name": "Canary list"})  # refused
    await rig.http.put(
        f"/api/watchlists/{mine['id']}",
        json={"revision": 1, "name": "Canary two", "entries": canary[:1]},
    )
    await call(rig, rig.http.get("/api/symbols", params={"text": "QQCAN"}))
    await rig.http.delete(f"/api/watchlists/{mine['id']}")
    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert "copied, 100 of its 120 entries" in logged
    for secret in ("Canary", "QQCANARY", "QQ/CAN", "Odd lots", "Long list", "ZVZZT", "BTC/USD"):
        assert secret not in logged, secret


# ---------------------------------------------------------------------- the search


async def test_a_search_gives_the_own_symbols_first(rig: ApiRig) -> None:
    await rig.log_in()

    async def search(text: str, **more: Any) -> dict[str, Any]:
        answer = await call(rig, rig.http.get("/api/symbols", params={"text": text, **more}))
        assert answer.status_code == 200, answer.text
        return answer.json()

    # Nothing is own yet: the broker's matches alone, the exact symbol first.
    found = await search("SPY")
    assert found["own"] == [] and found["broker_note"] is None
    assert found["broker"][0]["symbol"] == "SPY" and found["broker"][0]["kind"] == "equity"
    assert found["broker"][0]["fund"] is True and found["broker"][0]["lists"] == []
    # The broker gives twenty for these two letters, and neither SPY nor SPX among them.
    found = await search("SP")
    assert len(found["broker"]) == 20
    assert not {"SPY", "SPX"} & {m["symbol"] for m in found["broker"]}

    # A chain that was read is a symbol seen, and a wrong symbol never is. An entry of a list
    # is own too.
    wrong = {"underlying": "NOPE", "expiration": "NOPE:2026-12-18"}
    assert (await call(rig, rig.http.get("/api/chain", params=wrong))).status_code == 404
    assert (await call(rig, rig.http.get("/api/chain", params=CHAIN_OF_SPY))).status_code == 200
    await rig.backend.symbols.settled()
    await made(
        rig, "Mine", [{"symbol": "SPX", "kind": "index"}, {"symbol": "/ESH7", "kind": "future"}]
    )
    await made(
        rig, "More", [{"symbol": "SPX", "kind": "index"}, {"symbol": "SPXL", "kind": "equity"}]
    )
    found = await search("sp")
    assert [(m["symbol"], m["kind"], m["seen"], m["lists"]) for m in found["own"]] == [
        ("SPX", "index", False, ["Mine", "More"]),
        ("SPXL", "equity", False, ["More"]),
        ("SPY", "equity", True, []),
    ]
    assert found["own"][2]["fund"] is True and found["own"][2]["name"]
    assert len(found["broker"]) == 20
    found = await search("SPY")
    assert [m["symbol"] for m in found["own"]] == ["SPY"]
    assert "SPY" not in {m["symbol"] for m in found["broker"]}
    # The exact symbol first, whatever else begins with the text.
    assert [m["symbol"] for m in (await search("SPX"))["own"]] == ["SPX", "SPXL"]
    # A part of a symbol with a slash, and a part of a name of a symbol seen.
    assert [m["symbol"] for m in (await search("esh"))["own"]] == ["/ESH7"]
    name = found["own"][0]["name"].split()[0]
    assert "SPY" in [m["symbol"] for m in (await search(name.lower()))["own"]]

    # The own symbols alone: no request, and no word on the broker's.
    before = len(rig.fake.rest.requests)
    found = await search("SP", broker="false")
    assert len(found["own"]) == 3 and found["broker"] is None and found["broker_note"] is None
    # Without a text: the symbols seen last, and nobody is asked.
    found = await search("")
    assert [m["symbol"] for m in found["own"]] == ["SPY"] and found["broker"] is None
    assert len(rig.fake.rest.requests) == before

    long = await rig.http.get("/api/symbols", params={"text": "x" * 65})
    assert (long.status_code, long.json()["code"]) == (422, "invalid")


CHAIN_OF_SPY = {"underlying": "SPY", "expiration": "SPY:2026-12-18"}


@pytest.mark.parametrize("how", ["fail", "throttle"])
async def test_a_search_while_the_broker_cannot_be_asked_says_so(rig: ApiRig, how: str) -> None:
    """Decision 3 of part 1: the broker's part is missing and said to be, not empty. The own
    symbols are found all the same."""
    await rig.log_in()
    await made(rig, "Mine", [{"symbol": "SPX", "kind": "index"}])
    if how == "fail":
        await away(rig)
    else:
        rig.fake.rest.throttle(1, retry_after=600)  # longer than the client waits
    answer = await call(rig, rig.http.get("/api/symbols", params={"text": "SP"}))
    assert answer.status_code == 200, answer.text
    found = answer.json()
    assert [m["symbol"] for m in found["own"]] == ["SPX"]
    assert found["broker"] is None and "could not be asked" in found["broker_note"]


@pytest.mark.parametrize("text", ["S&P", "AT&T", "%", "a?b", "a#b", "ÄÖ", "..", "."])
async def test_a_search_that_the_broker_is_not_asked_says_so(rig: ApiRig, text: str) -> None:
    """The review of 2026-12-23: a text that the broker module will not send was answered "no
    match", and the broker was never asked. The broker finds by name, and names hold "&". What
    may be sent is as it was (that waits for a live check): the answer now tells "not asked"
    from "no match", in the note it has."""
    await rig.log_in()
    await made(rig, "Mine", [{"symbol": "AT&T", "kind": "unknown"}])
    before = len(rig.fake.rest.requests)
    answer = await call(rig, rig.http.get("/api/symbols", params={"text": text}))
    assert answer.status_code == 200, answer.text
    found = answer.json()
    assert found["broker"] is None and "not asked" in found["broker_note"]
    assert len(rig.fake.rest.requests) == before
    assert [m["symbol"] for m in found["own"]] == (["AT&T"] if text == "AT&T" else [])
    # A text that is asked and matches nothing: an empty list, and no note.
    none = (await call(rig, rig.http.get("/api/symbols", params={"text": "ZZZZQQ"}))).json()
    assert none["broker"] == [] and none["broker_note"] is None
    assert len(rig.fake.rest.requests) == before + 1


async def test_a_match_that_the_broker_gives_twice_is_one_row(rig: ApiRig) -> None:
    """Not seen live; the answer is made up. The first of them stays, in the broker's order."""
    await rig.log_in()
    real = await call(rig, rig.fake.search_symbols("SP"))
    assert len(real) == 20

    async def twice(text: str) -> list[Any]:
        return [real[0], real[1], real[0], real[2], real[1]]

    rig.fake.search_symbols = twice  # type: ignore[method-assign]
    found = (await call(rig, rig.http.get("/api/symbols", params={"text": "SP"}))).json()
    assert [m["symbol"] for m in found["broker"]] == [m.symbol for m in real[:3]]
