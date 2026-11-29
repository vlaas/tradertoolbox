"""The REST state for the status bar (BRK-09)."""

from datetime import timedelta

import httpx
import pytest

from s3t.broker.fake.clock import FakeClock
from s3t.broker.fake.rest import FakeTastytrade
from s3t.broker.interface import RateLimited
from s3t.broker.tastytrade.rest import TastytradeRest

from .conftest import MakeClient

pytestmark = pytest.mark.anyio


async def test_before_any_call(client: TastytradeRest) -> None:
    status = client.rest_status()
    assert status.auth == "none"
    assert (status.token_expires_at, status.renews_from, status.last_renewal_at) == (None,) * 3
    assert (status.rate, status.burst) == (2.0, 4)
    assert (status.requests_last_minute, status.renewals, status.rate_limited) == (0, 0, 0)
    assert status.held_until is None and status.refusal is None


async def test_token_life_cycle(client: TastytradeRest, clock: FakeClock) -> None:
    await client.equity("SPY")
    renewed = clock.wall()
    status = client.rest_status()
    assert status.auth == "valid"
    assert status.last_renewal_at == renewed
    assert status.token_expires_at == renewed + timedelta(seconds=900)
    assert status.renews_from == renewed + timedelta(seconds=840)
    assert (status.renewals, status.requests_last_minute) == (1, 2)

    clock.advance(845)  # inside the renewal margin: the next call renews first
    assert client.rest_status().auth == "due"
    assert client.rest_status().requests_last_minute == 0  # older than a minute
    clock.advance(60)  # expired while nothing was called
    assert client.rest_status().auth == "lapsed"
    await client.equity("SPY")
    assert (client.rest_status().auth, client.rest_status().renewals) == ("valid", 2)


async def test_renewing(make_client: MakeClient, fake: FakeTastytrade) -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            seen.append(client.rest_status().auth)
        return fake.handle(request)

    client = make_client(transport=httpx.MockTransport(handler))
    await client.equity("SPY")
    assert seen == ["renewing"]
    assert client.rest_status().auth == "valid"


async def test_a_hold_after_429(
    client: TastytradeRest, fake: FakeTastytrade, clock: FakeClock
) -> None:
    await client.equity("SPY")
    fake.throttle(1, retry_after=600)  # longer than the client waits: fails, holds
    with pytest.raises(RateLimited):
        await client.equity("SPY")
    status = client.rest_status()
    assert status.rate_limited == 1
    assert status.held_until == clock.wall() + timedelta(seconds=600)
    clock.advance(601)
    assert client.rest_status().held_until is None


async def test_configured_rate(make_client: MakeClient) -> None:
    status = make_client(rate=1.5, burst=3).rest_status()
    assert (status.rate, status.burst) == (1.5, 3)


# ---------------------------------------------------------------------- the neutral state
#
# GEN-09 as amended on 2026-11-28 (WP-1.3R, part 2): the interface states the connection as every
# broker has it. What is Tastytrade's own of its session is the detail, as named text.


async def test_the_neutral_state_of_the_connection(
    client: TastytradeRest, fake: FakeTastytrade, clock: FakeClock
) -> None:
    status = client.status()
    assert (status.state, status.since, status.last_error) == ("ready", None, None)  # never asked
    assert [(d.name, d.text) for d in status.detail] == [
        ("Access token", "none yet"),
        ("Renewals", "0"),
    ]
    await client.equity("SPY")
    answered = clock.wall()
    status = client.status()
    assert (status.state, status.since) == ("ready", answered)
    assert (status.rate, status.burst, status.requests_last_minute) == (2.0, 4, 2)
    detail = {d.name: d for d in status.detail}
    assert list(detail) == [
        "Access token",
        "Token expires",
        "Token renews from",
        "Last renewal",
        "Renewals",
    ]
    assert (detail["Access token"].text, detail["Renewals"].text) == ("valid", "1")
    # An instant is no text: the app shows it in the zone its user chose.
    assert detail["Token renews from"].at == answered + timedelta(seconds=840)
    assert detail["Token renews from"].text == "" and detail["Access token"].at is None

    # A token call that fails for another reason than the grant is tried again, and says so.
    clock.advance(900)
    fake.fail(5, status=408)
    with pytest.raises(Exception, match="HTTP 408"):
        await client.equity("SPY")
    failed = clock.wall()
    status = client.status()
    assert status.state == "retrying" and status.since is not None and status.since <= failed
    assert status.last_error is not None and "HTTP 408" in status.last_error
    assert status.last_error_at == failed
    since = status.since
    clock.advance(31)
    await client.equity("SPY")
    status = client.status()
    assert (status.state, status.last_error, status.last_error_at) == ("ready", None, None)
    assert status.since is not None and status.since == clock.wall() and status.since > since


async def test_a_refused_grant_is_the_refused_state(
    client: TastytradeRest, fake: FakeTastytrade, clock: FakeClock
) -> None:
    fake.refuse_renewal()
    with pytest.raises(Exception, match="refused"):
        await client.equity("SPY")
    status = client.status()
    assert (status.state, status.since, status.last_error_at) == ("refused",) + (clock.wall(),) * 2
    assert status.last_error is not None and status.last_error == client.rest_status().refusal
    assert {d.name: d.text for d in status.detail}["Access token"] == "refused"


async def test_a_hold_is_the_use_of_the_limit_and_no_state(
    client: TastytradeRest, fake: FakeTastytrade, clock: FakeClock
) -> None:
    await client.equity("SPY")
    fake.throttle(1, retry_after=600)  # longer than the client waits: fails, holds
    with pytest.raises(RateLimited):
        await client.equity("SPY")
    status = client.status()
    assert status.state == "ready" and status.rate_limited == 1
    assert status.held_until == clock.wall() + timedelta(seconds=600)
