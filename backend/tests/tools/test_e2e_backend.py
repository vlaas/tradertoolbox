"""The test control of the browser suite's backend (``tools/e2e_backend.py``): the words that
make a read of the fake broker fail (WP-1.8, part 2, for the page's tests of parts 3 to 5)."""

from types import SimpleNamespace
from typing import Any, cast

import pytest

import e2e_backend
from s3t.broker.fake.broker import FakeBroker
from s3t.broker.fake.clock import FakeClock
from s3t.broker.interface import BrokerUnavailable, NotFound, RateLimited

pytestmark = pytest.mark.anyio


def controlled() -> tuple[e2e_backend.Control, FakeBroker]:
    clock = FakeClock()
    fake = FakeBroker(clock=clock.monotonic, sleep=clock.sleep, now=clock.wall, burst=20)
    control = e2e_backend.Control()
    control.backend = cast(Any, SimpleNamespace(broker=fake))
    return control, fake


async def test_the_control_makes_a_read_of_the_broker_fail_and_mends_it() -> None:
    control, fake = controlled()
    assert (await fake.search_symbols("SPY"))[0].symbol == "SPY"
    # As often as the client tries one read.
    assert control.act("POST", "/rest-fail", {"n": "5"}) == "204 No Content"
    with pytest.raises(BrokerUnavailable):
        await fake.search_symbols("SPY")
    assert (await fake.search_symbols("SPY"))[0].symbol == "SPY"  # the five are used up
    # A stated wait that is longer than the client waits.
    control.act("POST", "/rest-throttle", {"n": "1", "retry_after": "600"})
    with pytest.raises(RateLimited):
        await fake.watchlists()
    assert len(await fake.watchlists()) == 4
    # What is still to fail is dropped.
    control.act("POST", "/rest-fail", {"n": "50", "status": "500"})
    control.act("POST", "/rest-throttle", {"n": "50"})
    assert control.act("DELETE", "/rest-fail", {}) == "204 No Content"
    assert len(await fake.watchlists()) == 4
    with pytest.raises(e2e_backend.Refused):
        control.act("POST", "/rest-mend", {})


async def test_a_failure_with_a_path_meets_a_request_of_that_path_and_no_other() -> None:
    control, fake = controlled()
    aimed = {"n": "1", "status": "404", "path": "/option-chains/T/nested"}
    assert control.act("POST", "/rest-fail", aimed) == "204 No Content"
    assert (await fake.search_symbols("SPY"))[0].symbol == "SPY"
    assert (await fake.equity("T")).symbol == "T"
    assert (await fake.option_chain("SPY")).underlying == "SPY"
    with pytest.raises(NotFound):
        await fake.option_chain("T")
    assert (await fake.option_chain("T")).underlying == "T"  # the one is used up
    # What is not used yet is dropped with the rest.
    control.act("POST", "/rest-fail", aimed)
    control.act("DELETE", "/rest-fail", {})
    assert (await fake.option_chain("T")).underlying == "T"
