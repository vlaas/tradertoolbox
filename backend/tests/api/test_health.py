"""The health route (SEC-08): broker connection, stream, use, stores and reference data."""

import asyncio
import os
from dataclasses import asdict, fields, replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.routing import APIRoute, iter_route_contexts

from s3t.analysis.surface import WatchedStatus
from s3t.api.app import create_api
from s3t.api.chain_rows import ARROW_TYPE
from s3t.broker.fake.clock import VirtualClock
from s3t.broker.interface import BrokerDetail
from s3t.pricing.surface import OK
from s3t.subs.feed import ClassUse, ConsumerUse, FeedStatus, Priority
from s3t.subs.released import ReleasedUse
from s3t.system import health as service
from s3t.system.health import (
    CLASS_NAMES,
    ClassReport,
    ConsumerReport,
    Health,
    ReleasedReport,
    SubscriptionsReport,
    subscriptions_report,
)

from .conftest import ASOF, ApiRig, make_config, running
from .test_status import FEED

pytestmark = pytest.mark.anyio


async def health(rig: ApiRig) -> dict[str, Any]:
    answer = await rig.http.get("/api/health")
    assert answer.status_code == 200
    return answer.json()


async def test_what_it_reports(rig: ApiRig) -> None:
    await rig.log_in()
    socket = await rig.socket()
    socket.subscribe(quotes={"symbol": ["SPY"]})
    await rig.pass_time(2)
    doc = await health(rig)
    assert set(doc) == set(Health.model_fields)
    assert doc["source"] == {"kind": "fake", "mark": "SYNTHETIC DATA", "recorded_on": None}
    assert doc["account"] == "main"  # the nickname (GEN-03)
    # The broker connection and the stream (BRK-06, BRK-09).
    broker = doc["broker"]
    assert (broker["state"], broker["rate"], broker["last_error"]) == ("ready", 2.0, None)
    assert broker["since"] is not None and "rest" not in doc
    # Tastytrade's own of its session is named text, which nothing here interprets (GEN-09).
    assert {d["name"]: d["text"] for d in broker["detail"]}["Access token"] == "valid"
    assert doc["stream"]["phase"] == "connected" and doc["stream"]["subscribed"] == 3
    # The use (SUB-07).
    use = doc["subscriptions"]
    assert (use["granted"], use["budget"], use["sent"]) == (3, 10_000, 3)
    assert {c["demand_class"]: c["granted"] for c in use["classes"]}["views"] == 3
    assert use["consumers"] == [
        {"name": "quotes:1:1", "demand_class": "views", "wanted": 3, "granted": 3, "hold": True}
    ]
    # Nothing was let go yet (SUB-04).
    assert (use["released"]["pairs"], use["released"]["bound"]) == (0, 1000)
    # What should be zero.
    assert (use["failures"], use["cap_refusals"], use["lost"]) == (0, 0, 0)
    faults = {k: doc["stream"][k] for k in ("parse_errors", "sink_errors", "ignored_events")}
    assert faults == {"parse_errors": 0, "sink_errors": 0, "ignored_events": 0}
    market = doc["market"]
    assert market["values"]["quote"] == 1 and market["period"] == 0.5 and market["lost"] == 0
    # The stores.
    assert doc["store"]["version"] == 5 and doc["store"]["size"] > 0
    assert doc["copies"] == {"on": False, "last_at": None, "failures": 0, "last_error": None}
    # The reference data in use (REF-01, REF-04).
    assert doc["calendar"]["source"].startswith("exchange-calendars")
    assert doc["calendar"]["last"] == "2033-12-31"
    assert doc["rates"]["source"] == "flat" and doc["rates"]["flat_rate"] == 0.04
    assert doc["rates"]["reason"] and doc["rates"]["downloads"] is False
    # The memory against its bound (PRF-09).
    process = doc["process"]
    assert process["bound_mb"] == 1024 and process["over_bound_since"] is None
    assert 10 < process["peak_rss_mb"] < 10_000 and process["checked_at"] is not None
    # The pool and the surfaces (PRF-05): a view of quotes starts neither.
    assert doc["pool"]["workers"] == 2 and doc["pool"]["started_at"] is None
    assert doc["surface"] == {"refresh_s": 30.0, "watched": [], "kept": []}
    # The tickets (WP-1.3): none is shown, so nothing is evaluated.
    tickets = doc["tickets"]
    assert (tickets["source"], tickets["shown"], tickets["evaluations"]) == ("fake", 0, 0)
    assert tickets["errors"] == 0 and tickets["grid_ms_max"] is None


SURFACES = """source = "fake"
[stream]
stall_after = 3600.0
[surface]
wing_strikes = 8
"""


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


async def test_a_watched_surface_is_fitted_in_worker_processes_and_reported(
    tmp_path: Path,
) -> None:
    """A test through the real pool (WP-1.1; PRF-05): the composed backend, a watch, the fits in
    worker processes, and both in the health record. The clock of the data is virtual and the
    workers take real time, so the test lets both pass. Until 2026-12-20 this text called it the
    one test through the real pool, and every API test that opened a chain or showed a ticket
    went through it as well; since then the rig runs the pool's tasks in place, and this test and
    the one of a ticket's simulation (``test_ticket.py``) ask for the pool."""
    rigged = running(make_config(tmp_path, SURFACES), VirtualClock(ASOF), real_pool=True)
    async with rigged as rig:
        await rig.up()
        await rig.log_in()
        backend = rig.backend
        assert backend.pool.status().started_at is None
        watch = backend.surface.watch("AAPL")
        # A watch asks nothing by itself (WP-1.4D): smiles of the first six expirations, the
        # row of every other one.
        listing = asyncio.ensure_future(backend.instruments.chain("AAPL"))
        while not listing.done():
            await rig.pass_time(0.5)
        keys = [f"{e.root}:{e.expiration_date.isoformat()}" for e in listing.result().expirations]
        watch.ask(smiles=keys[:6], rows=keys[6:])

        def filled() -> bool:
            # The wings are chosen after the first fit of the cores: wait for the fit that took
            # every smile whole.
            watched = backend.surface.status().watched[0]
            fit = watch.latest
            return fit is not None and not watched.filling and set(keys[:6]) <= fit.whole

        async with asyncio.timeout(180):  # generous: the machine may be loaded
            while not filled():
                await rig.pass_time(1)
                await asyncio.sleep(0.02)
            # No look follows while the clock stands still: wait for the fit under way.
            while backend.pool.status().under_way:  # noqa: ASYNC110
                await asyncio.sleep(0.02)
        await rig.clock.settle()
        fit = watch.latest
        assert fit is not None and fit.fit_s > 0 and fit.cpu_s > 0 and fit.took_s >= fit.fit_s
        assert [s.status for s in fit.surface.slices[1:5]] == [OK] * 4
        assert all(s.forward > 0 for s in fit.surface.slices)

        doc = await health(rig)
        pool = doc["pool"]
        assert pool["started_at"] is not None and 1 <= pool["processes"] <= 2
        assert (pool["failed"], pool["broken"], pool["under_way"]) == (0, 0, 0)
        pids = backend.pool.pids()
        assert pids and os.getpid() not in pids
        (watched,) = doc["surface"]["watched"]
        assert set(watched) == {f.name for f in fields(WatchedStatus)}
        assert watched["underlying"] == "AAPL" and watched["watchers"] == 1
        assert watched["problem"] is None and watched["filling"] is False
        assert watched["fits"] == pool["done"] == fit.number and watched["failures"] == 0
        assert watched["expirations"] == len(fit.surface.slices) == sum(watched["slices"].values())
        assert watched["values"] == fit.values and watched["not_live"] == 0
        assert watched["pairs"] == fit.values + 2 and watched["last_fit_s"] > 0
        assert 0 < watched["loop_ms_max"] < 1000
        use = {c["name"]: c for c in doc["subscriptions"]["consumers"]}["surface"]
        assert use == {
            "name": "surface",
            "demand_class": "views",
            "wanted": watched["pairs"],
            "granted": watched["pairs"],
            "hold": True,
        }
        watch.release()
        await rig.pass_time(1)
        doc = await health(rig)
        assert doc["surface"]["watched"] == [] and doc["surface"]["kept"] == ["AAPL"]
        # What the surface let go, the feed holds for its hold (SUB-04): the set, and the few
        # strikes that the set gave up when its wings were chosen, seconds before.
        use = doc["subscriptions"]
        released = use["released"]
        assert watched["pairs"] <= released["pairs"] == use["sent"] <= watched["pairs"] + 20
        assert (use["resting"], use["changing"], use["granted"]) == (0, False, 0)
        assert {**released, "pairs": 0} == {
            "pairs": 0,
            "bound": 1000,
            "hold_s": 15.0,
            "taken_again": 0,
            "aged": 0,
            "over_bound": 0,
            "for_budget": 0,
            "dropped": 0,
        }
    # The backend is closed: its workers are gone.
    assert not any(alive(pid) for pid in pids)


async def test_the_route_is_the_service(rig: ApiRig) -> None:
    """API-01: the answer of a route is what the service returns, and nothing else."""
    await rig.log_in()
    direct = (await service.health(rig.backend)).model_dump(mode="json")
    through = await health(rig)
    assert through == direct
    features = (await rig.backend.features.report()).model_dump(mode="json")
    assert (await rig.http.get("/api/features")).json() == features


async def test_faults_are_shown(rig: ApiRig) -> None:
    await rig.log_in()
    feed = rig.backend.feed
    feed.failures, feed.cap_refusals, feed.refused_messages = 2, 3, 4
    use = (await health(rig))["subscriptions"]
    assert (use["failures"], use["cap_refusals"], use["refused_messages"]) == (2, 3, 4)


def test_every_field_of_the_use_is_reported() -> None:
    """A field that is added to a record is added here too."""
    feed = {f.name for f in fields(FeedStatus)}
    own = {"failures", "cap_refusals", "refused_messages"}
    assert feed - {"stream"} == set(SubscriptionsReport.model_fields) - own
    records = (
        (ClassUse, ClassReport),
        (ConsumerUse, ConsumerReport),
        (ReleasedUse, ReleasedReport),
    )
    for record, report in records:
        own = {"demand_class" if f.name == "priority" else f.name for f in fields(record)}
        assert own == set(report.model_fields)
    report = subscriptions_report(FEED, failures=1, cap_refusals=2, refused_messages=3)
    assert (report.failures, report.cap_refusals, report.refused_messages) == (1, 2, 3)
    for name in feed - {"stream", "classes", "consumers", "released"}:
        assert getattr(report, name) == getattr(FEED, name), name
    assert report.released == ReleasedReport(**asdict(FEED.released))
    assert report.consumers[0].hold
    assert report.classes[0] == ClassReport(demand_class="views", wanted=11, granted=12, counted=13)
    assert report.consumers[0].name == "a view" and report.consumers[0].wanted == 14
    assert set(CLASS_NAMES) == set(Priority) and len(set(CLASS_NAMES.values())) == len(Priority)


async def test_every_text_is_redacted(rig: ApiRig, monkeypatch: pytest.MonkeyPatch) -> None:
    from s3t.secrets import REDACTOR

    secret = "canary-health-text-31c0"
    REDACTOR.register(secret)
    status = rig.backend.broker.status()
    told = replace(
        status,
        last_error=f"with {secret}",
        detail=(*status.detail, BrokerDetail("Session", f"of {secret}")),
    )
    monkeypatch.setattr(rig.backend.broker, "status", lambda: told)
    await rig.log_in()
    answer = await rig.http.get("/api/health")
    assert secret not in answer.text and "with ***" in answer.text and "of ***" in answer.text


BULK = {("/api/chain", "200"), ("/api/chain/{underlying}/{expiration}", "200")}
"""Answers that are Arrow and no record (API-06, WP-1.2). Their columns are those of a wire
message, which has generated types of its own (chain.proto)."""


def test_every_route_answers_with_a_typed_record() -> None:
    """API-02: the TypeScript types come from these. An answer without a model has none."""
    schema = create_api().openapi()
    for context in iter_route_contexts(create_api().routes):
        route = context.original_route
        if not isinstance(route, APIRoute):
            continue
        for method in (m.lower() for m in route.methods or ()):
            answers = schema["paths"][context.path][method]["responses"]
            assert "default" not in answers
            for code, answer in answers.items():
                if (context.path, code) in BULK:
                    assert set(answer["content"]) == {ARROW_TYPE}, (context.path, code)
                    continue
                body = answer.get("content", {}).get("application/json", {}).get("schema")
                assert code == "204" or (body and "$ref" in body), (context.path, code)
                if code != "204" and int(code) >= 400:
                    assert body["$ref"].endswith("/ApiError"), (context.path, code)
