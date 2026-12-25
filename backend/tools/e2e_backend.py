"""The backend of the browser suite (`make e2e`): the real process on the fake broker, with a
control for the tests.

    uv run python tools/e2e_backend.py --port 4178 --control-port 4179 --frontend ../frontend/dist

Everything it writes is in a temporary directory that goes with it: the configuration, the state
file and the copies. The password is the one the suite knows; it protects nothing but that. The
synthetic market starts in a regular session, so it moves at any hour, and no call leaves the
machine: neither the broker nor FRED is asked (``s3t.system.backend``).

The suite runs one of these per browser engine (``frontend/playwright.config.ts``), so that a
restart in one engine breaks no test of another.

**The control** is a small HTTP server of this tool on the loopback address and on its own port. It
is not part of the application: the application has no such route, and SEC-02's enumeration of the
routes does not see it. It answers with no body:

- ``POST /restart?down=S``: the backend stops as it does on SIGTERM (a browser gets the close
  1012), stays away S seconds, and starts again on the same port and the same state file, so a
  login survives. 202 at once.
- ``POST /drop-stream``: the fake broker closes its stream sessions, and the backend's session
  reconnects (BRK-06). 204. ``POST /drop-stream?down=5``: and the fake accepts no session for
  5 s, so the stream stays away for a time a page can be seen in (the session's next attempt
  after that; its waits grow).
- ``POST /quote?symbol=SPY&bid=111.11&ask=111.13``: the fake broker's next tick sends that bid and
  ask (``FakeDxLink.fixed_quotes``). ``DELETE /quote?symbol=SPY``: the market's quote again. 204.
- ``POST /interest?symbol=.SPXW261231C6000&value=1234``: the summary of that contract, by the
  stream's name of it, states this open interest (``FakeDxLink.fixed_interest``).
  ``POST /volume?symbol=...&value=77``: its trade states this volume of the day
  (``fixed_volume``). ``POST /no-summary?symbol=...``: its summary is not answered
  (``no_summary``). ``POST /no-quote?symbol=...``: its quote is not sent any more, also not
  after a reconnect (``no_quote``): the backend keeps the last one, which the new session never
  confirms (UI-05). ``DELETE`` of each: the market's again. 204.
- ``POST /summary-day?day=2026-11-23``: every option's summary states this day, and its open
  interest stays the fake's own (``Ticks.fixed_summary_day``): a summary whose day has turned
  and whose figure has not, as the live feed's are for hours in the night (note B, the addendum
  of 2026-12-08). ``DELETE /summary-day``: the fake's day again. 204.
- ``POST /rest-fail?n=5&status=503``: the fake broker answers its next ``n`` REST requests with
  that status, whatever they ask (``FakeTastytrade.fail``; 503 unless given).
  ``POST /rest-fail?n=1&status=404&path=/option-chains/T/nested``: its next ``n`` requests of that
  path, and no other request (:class:`Aimed`). The path is the request's, decoded and without its
  query. For a test that means one document: after a start the backend reads for a while, and a
  failure without a path meets whatever it asks next.
  ``POST /rest-throttle?n=1&retry_after=600``: its next ``n`` requests are answered 429 with that
  ``Retry-After`` in seconds, none unless given (``throttle``). The client tries a read five
  times and waits between its tries, and it does not wait for a stated time above a minute: so
  ``n=5`` of the first, or one of the second with a long time, makes one read fail, and a larger
  ``n`` every read for a while. ``DELETE /rest-fail``: no request fails any more, with a path or
  without (``mend``). 204. For the page's tests of a search, of the copy of a broker's list and of
  a chosen symbol while the broker cannot be asked (WP-1.8, parts 3 to 5): what an instrument, a
  chain or the metrics said earlier that day is held by the backend and is not asked again.
- ``POST /age?hours=47``: the wall clock of the backend is that much later from now on, and stays
  so over a restart. It is the clock of the login, so a session ages by it (SEC-01: 48 hours
  after its last use). The fake broker keeps the true clock: the market does not jump, and its
  time of data stays what the tests of the times expect. 204.

While the backend is away, everything but a restart and the ageing is 503.
"""

import argparse
import asyncio
import contextlib
import sys
import tempfile
from collections import deque
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import httpx

from s3t.__main__ import install_logging
from s3t.api.app import create_app
from s3t.api.server import SIGNALS, listen, serve
from s3t.broker.fake.broker import FakeBroker
from s3t.broker.fake.rest import FakeTastytrade
from s3t.config import Config, load_config
from s3t.store.state import StateStore
from s3t.system.backend import Backend, Time, make_broker, open_backend
from s3t.system.login import set_password

PASSWORD = "e2e-password-of-the-browser-suite"
CONFIG = """
[server]
listen_address = "127.0.0.1"
port = {port}
hidden_s = 2.0
[paths]
env_file = "none.env"
data_dir = "data"
state_file = "data/state.sqlite"
frontend_dir = "{frontend}"
[broker]
source = "fake"
fake_start = 2026-11-20T15:00:00Z
account_nickname = "main"
[store]
daily_copy = false
"""
LOOPBACK = "127.0.0.1"


class Refused(Exception):
    def __init__(self, status: str) -> None:
        super().__init__(status)
        self.status = status


class Aimed:
    """The failures of ``rest-fail`` with a path. It stands before the answers of one fake broker,
    so a start anew, which makes a new fake, drops what was not used."""

    def __init__(self, rest: FakeTastytrade) -> None:
        self.rest = rest
        self.waiting: dict[str, deque[int]] = {}
        """The statuses still to be given, by path."""
        self._plain = rest.handle  # what the transport called until now
        rest.transport.handler = self._answer

    def _answer(self, request: httpx.Request) -> httpx.Response:
        statuses = self.waiting.get(request.url.path)
        if statuses:
            error = {"code": "unavailable", "message": "Service unavailable"}
            return httpx.Response(statuses.popleft(), json={"error": error})
        return self._plain(request)


class Control:
    """What the tests may do to the running backend."""

    def __init__(self) -> None:
        self.backend: Backend | None = None
        self.stop = asyncio.Event()
        self.down_s: float | None = None
        """Set by a restart: how long the backend stays away."""
        self.aged = timedelta(0)
        """How much later than the true time the backend's wall clock is."""
        self._aimed: Aimed | None = None

    def now(self) -> datetime:
        return datetime.now(UTC) + self.aged

    def _fake(self) -> FakeBroker:
        if self.backend is None:
            raise Refused("503 Service Unavailable")
        broker = self.backend.broker
        assert isinstance(broker, FakeBroker)
        return broker

    def _aim(self) -> Aimed:
        """The failures with a path of the fake broker that answers now."""
        rest = self._fake().rest
        if self._aimed is None or self._aimed.rest is not rest:
            self._aimed = Aimed(rest)
        return self._aimed

    def act(self, method: str, path: str, query: dict[str, str]) -> str:
        if (method, path) == ("POST", "/restart"):
            if self.down_s is None:
                self.down_s = float(query.get("down", "0"))
                self.stop.set()
            return "202 Accepted"
        if (method, path) == ("POST", "/age"):
            self.aged += timedelta(hours=float(query["hours"]))
        elif (method, path) == ("POST", "/drop-stream"):
            self._fake().dxlink.drop(float(query.get("down", "0")))
        elif (method, path) == ("POST", "/quote"):
            bid, ask = float(query["bid"]), float(query["ask"])
            self._fake().dxlink.fixed_quotes[query["symbol"]] = (bid, ask)
        elif (method, path) == ("DELETE", "/quote"):
            self._fake().dxlink.fixed_quotes.pop(query["symbol"], None)
        elif (method, path) == ("POST", "/interest"):
            self._fake().dxlink.fixed_interest[query["symbol"]] = float(query["value"])
        elif (method, path) == ("DELETE", "/interest"):
            self._fake().dxlink.fixed_interest.pop(query["symbol"], None)
        elif (method, path) == ("POST", "/volume"):
            self._fake().dxlink.fixed_volume[query["symbol"]] = float(query["value"])
        elif (method, path) == ("DELETE", "/volume"):
            self._fake().dxlink.fixed_volume.pop(query["symbol"], None)
        elif (method, path) == ("POST", "/no-quote"):
            self._fake().dxlink.no_quote.add(query["symbol"])
        elif (method, path) == ("DELETE", "/no-quote"):
            self._fake().dxlink.no_quote.discard(query["symbol"])
        elif (method, path) == ("POST", "/no-summary"):
            self._fake().dxlink.no_summary.add(query["symbol"])
        elif (method, path) == ("DELETE", "/no-summary"):
            self._fake().dxlink.no_summary.discard(query["symbol"])
        elif (method, path) == ("POST", "/summary-day"):
            self._fake().dxlink.ticks.fixed_summary_day = date.fromisoformat(query["day"])
        elif (method, path) == ("DELETE", "/summary-day"):
            self._fake().dxlink.ticks.fixed_summary_day = None
        elif (method, path) == ("POST", "/rest-fail"):
            n, status = int(query.get("n", "1")), int(query.get("status", "503"))
            if "path" in query:
                self._aim().waiting.setdefault(query["path"], deque()).extend([status] * n)
            else:
                self._fake().rest.fail(n, status)
        elif (method, path) == ("POST", "/rest-throttle"):
            after = query.get("retry_after")
            self._fake().rest.throttle(
                int(query.get("n", "1")), None if after is None else float(after)
            )
        elif (method, path) == ("DELETE", "/rest-fail"):
            self._fake().rest.mend()
            if self._aimed is not None:
                self._aimed.waiting.clear()
        else:
            raise Refused("404 Not Found")
        return "204 No Content"

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            method, target, _ = (await reader.readline()).decode("ascii").split(" ", 2)
            while (await reader.readline()).strip():
                pass  # the headers say nothing here
            url = urlsplit(target)
            status = self.act(method, url.path, dict(parse_qsl(url.query)))
        except Refused as e:
            status = e.status
        except (ValueError, KeyError, UnicodeDecodeError):
            status = "400 Bad Request"
        head = f"HTTP/1.1 {status}\r\ncontent-length: 0\r\nconnection: close\r\n\r\n"
        writer.write(head.encode())
        with contextlib.suppress(ConnectionError):
            await writer.drain()
        writer.close()


async def away(seconds: float) -> bool:
    """Waits while the backend is away. False when a signal ended the wait: then it stays away."""
    loop = asyncio.get_running_loop()
    ended = asyncio.Event()
    for number in SIGNALS:
        loop.add_signal_handler(number, ended.set)
    try:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(ended.wait(), seconds)
    finally:
        for number in SIGNALS:
            loop.remove_signal_handler(number)
    return not ended.is_set()


async def run(config: Config, control_port: int) -> None:
    control = Control()
    async with await asyncio.start_server(control.handle, LOOPBACK, control_port):
        while True:
            sock = listen(config.server)
            with contextlib.closing(sock):
                # The login's clock is the control's; the broker and its market keep the true one.
                broker, _ = await make_broker(config, Time())
                clocks = Time(now=control.now)
                async with open_backend(config, clocks=clocks, broker=broker) as backend:
                    control.backend = backend
                    await serve(create_app(backend), sock, stop=control.stop)
                    control.backend = None
            if control.down_s is None or not await away(control.down_s):
                return
            control.down_s, control.stop = None, asyncio.Event()


async def prepare(config: Path) -> None:
    store = await StateStore.open(load_config(config).paths.state_file)
    await set_password(store, PASSWORD)
    await store.aclose()


def main() -> int:
    parser = argparse.ArgumentParser(description="The backend of the browser suite.")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--control-port", type=int, required=True)
    parser.add_argument("--frontend", type=Path, required=True, help="the built frontend")
    args = parser.parse_args()
    install_logging()
    with tempfile.TemporaryDirectory(prefix="s3t-e2e-") as directory:
        path = Path(directory) / "s3t.toml"
        path.write_text(CONFIG.format(port=args.port, frontend=args.frontend.resolve()))
        asyncio.run(prepare(path))
        with contextlib.suppress(KeyboardInterrupt):
            asyncio.run(run(load_config(path), args.control_port))
    return 0


if __name__ == "__main__":
    sys.exit(main())
