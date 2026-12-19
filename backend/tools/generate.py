"""Generate the code derived from schemas, or check that the committed copy is current (QA-05).

    uv run python tools/generate.py            # write (make gen)
    uv run python tools/generate.py --check    # compare only (part of make check)

Everything is first generated into a temporary directory:

- Python messages and type stubs from ``proto/`` by the protoc of ``grpcio-tools``;
- TypeScript messages from ``proto/`` by ``protoc-gen-es`` (from ``frontend/node_modules``);
- the OpenAPI schema of :func:`s3t.api.app.create_api`, and TypeScript types from it by
  ``openapi-typescript``;
- ``proto/fixtures/``: the bytes and canonical JSON of fixed messages, written by the fresh
  Python code and decoded by the frontend's unit tests, so the two languages are checked
  against each other.

The schema and the fixtures are made in a process of their own, in which ``s3t.wire`` is the fresh
tree. The application imports the wire code, so it could not be imported before a new message is
there; and one process holds one version of a .proto file.

Each output tree in :data:`OWNED` belongs to this script alone. Writing replaces the tree;
checking compares it file by file and names stale, missing and orphaned files.

Needs ``make setup`` first: the backend environment and ``frontend/node_modules``.
"""

import argparse
import json
import math
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from pathlib import Path
from types import ModuleType
from typing import Any

import grpc_tools

REPO = Path(__file__).resolve().parents[2]
PROTO = REPO / "proto"
NODE_BIN = REPO / "frontend" / "node_modules" / ".bin"

# Output trees, relative to the repository root. Nothing else may be written into them.
PY_TREE = Path("backend/src/s3t/wire")
TS_TREE = Path("frontend/src/gen")
FIXTURE_TREE = Path("proto/fixtures")
OWNED = (PY_TREE, TS_TREE, FIXTURE_TREE)
OPENAPI = "openapi.json"

IGNORED_NAMES = {"__pycache__", ".DS_Store"}

# The fixture message. The frontend test states the same values by hand.
FIXTURE_VALUES: dict[str, Any] = {
    "time_us": -9007199254740993,  # -(2**53) - 1: not exactly representable as a double
    "value": math.nan,
    "column": [0.0, 1.5, math.nan, math.inf, -math.inf, 5e-324],
    "text": "Δ öäü €",
    "kind": "CHECK_KIND_SECOND",
    # "maybe" is left unset: presence must survive both encodings.
}


# Two rows of market.proto: a value of zero, missing values, and an instant to the microsecond.
# The frontend test states the same values by hand.
QUOTE_ROWS_VALUES: dict[str, Any] = {
    "symbol": ["SPY", "SPX"],
    "bid": [0.0, math.nan],
    "ask": [0.05, math.nan],
    "bid_size": [12.0, math.nan],
    "ask_size": [0.0, math.nan],
    "last": [math.nan, 6000.25],
    "last_size": [math.nan, math.nan],
    "day_volume": [0.0, math.nan],
    "prev_close": [599.5, 5990.0],
    "quote_received_us": [1795186800000001.0, math.nan],
    "trade_received_us": [math.nan, 1795186800500000.0],
}


# One message of each direction, and one of each topic (channel.proto, status.proto). The frontend
# test states the same values by hand.
SUBSCRIBE_VALUES: dict[str, Any] = {"subscribe": {"id": 7, "quotes": {"symbol": ["SPY", "SPX"]}}}
QUOTES_VALUES: dict[str, Any] = {
    "id": 7,
    "snapshot": True,
    "quotes": {
        "rows": QUOTE_ROWS_VALUES,
        "notes": {
            "note": [
                {"symbol": "NOSUCH", "kind": "NOTE_KIND_UNKNOWN", "text": "not known"},
            ]
        },
    },
}
STATUS_VALUES: dict[str, Any] = {
    "id": 1,
    "status": {
        "source": {"kind": "SOURCE_KIND_FAKE", "mark": "SYNTHETIC DATA"},
        "data_time_us": 1795186800000001.0,
        "account": "main",
        "stream": {
            "phase": "STREAM_PHASE_CONNECTED",
            "since_us": 1795186800000000.0,
            "reconnects": 2,
            "resubscribing": True,
            "last_gap": {"since_us": 1.0, "until_us": 2.0, "reason": "lost"},
            "aggregation_period": 0.5,
            "loop_errors": 1,
            # last_data_at_us is unset: an instant that is missing.
        },
        "subscriptions": {
            "granted": 3,
            "budget": 10000,
            "refused_messages": 2,
            "classes": [
                {"demand_class": "DEMAND_CLASS_VIEWS", "wanted": 4, "granted": 3, "counted": 3}
            ],
            "released": {
                "pairs": 322,
                "bound": 1000,
                "hold_s": 15.0,
                "taken_again": 644,
                "aged": 211,
                "over_bound": 12,
                "for_budget": 3,
                "dropped": 40,
            },
            "resting": 56,
            "rest_s": 1.0,
            "consumers": [
                {
                    "name": "chain",
                    "demand_class": "DEMAND_CLASS_VIEWS",
                    "wanted": 4,
                    "granted": 3,
                    "hold": True,
                }
            ],
            "pages": {"open": 2, "hidden": 1, "ended": 5, "hidden_s": 10.0},
        },
        "broker": {
            "state": "BROKER_PHASE_RETRYING",
            "since_us": 1795186700000000.0,
            "last_error": "the token call failed (HTTP 503)",
            "last_error_at_us": 1795186790000000.0,
            "rate": 2.0,
            "burst": 4,
            "requests_last_minute": 3,
            "held_until_us": 0.0,
            "rate_limited": 1,
            # The broker's own detail: the app shows it and knows no name of it.
            "detail": [
                {"name": "Access token", "text": "valid"},
                {"name": "Token renews from", "at_us": 1795187640000000.0},
            ],
        },
        # live_since_us is unset: nothing is live.
        "model_failures": 2,
    },
}


# The chain topic (WP-1.2): a subscription with a window, and a snapshot of one expiration and one
# row. The call is computed by the backend; the put is not listed. The frontend test states the
# same values by hand.
CHAIN_SUBSCRIBE_VALUES: dict[str, Any] = {
    "subscribe": {
        "id": 9,
        "statement": 4,
        "chain": {
            "underlying": "SPX",
            "window": [
                {"expiration": "SPXW:2026-12-18", "low": 5900.0, "high": 6100.0},
                {"expiration": "SPX:2026-12-18"},
            ],
        },
    }
}
# A change of that subscription while it runs, and the page's word that it is hidden (WP-1.4D):
# the rows in view after a scroll, two rows of the list, the columns of open interest and volume.
CHAIN_CHANGE_VALUES: dict[str, Any] = {
    "change": {
        "id": 9,
        "statement": 5,
        "chain": {
            "underlying": "SPX",
            "window": [{"expiration": "SPXW:2026-12-18", "low": 5950.0, "high": 6150.0}],
            "listed": ["SPXW:2026-12-18", "SPX:2026-12-18"],
            "extras": True,
        },
    }
}
PAGE_VALUES: dict[str, Any] = {"page": {"hidden": True}}
CHAIN_VALUES: dict[str, Any] = {
    "id": 9,
    "snapshot": True,
    "chain": {
        "head": {
            "underlying": "SPX",
            "kind": "index",
            "spot": 6004.19,
            "spot_source": "trade",
            "data_time_us": 1795186800000001.0,
            "stale_after_s": 120.0,
            # earnings and earnings_time are empty, earnings_estimated is unset: an index.
        },
        "expiration": [
            {
                "index": 0,
                "key": "SPXW:2026-12-18",
                "root": "SPXW",
                "date": "2026-12-18",
                "settlement": "pm",
                "settles_at_us": 1797627600000000.0,
                "kind": "regular",
                "multiplier": 100.0,
                "standard": True,
                "strikes": 337,
                "forward": 6024.5,
                "forward_source": "parity",
                "atm_iv": 0.1394,
                # expected_move is unset: the quotes at the money are not there yet.
                "expected_move_method": "straddle 0.6/0.3/0.1",
                "broker_iv": 0.1392,
                "ex_dividend": [],
                "earnings_before": False,
            }
        ],
        "rows": {
            "expiration": [0],
            "strike": [6000.0],
            "iv": [0.1412],
            "call": {
                "symbol": ["SPXW  261218C06000000"],
                "bid": [89.9],
                "ask": [91.8],
                "bid_size": [math.nan],
                "ask_size": [12.0],
                "quote_us": [1795186800000001.0],
                "stale": [False],
                "iv": [0.1411],
                "delta": [0.5422],
                "gamma": [0.00194],
                "theta": [-2.2556],
                "vega": [5.7472],
                "source": ["GREEKS_SOURCE_OWN"],
                "volume": [790.0],
                "open_interest": [0.0],
            },
            "put": {
                "symbol": [""],
                "bid": [math.nan],
                "ask": [math.nan],
                "bid_size": [math.nan],
                "ask_size": [math.nan],
                "quote_us": [math.nan],
                "stale": [False],
                "iv": [math.nan],
                "delta": [math.nan],
                "gamma": [math.nan],
                "theta": [math.nan],
                "vega": [math.nan],
                "source": ["GREEKS_SOURCE_NONE"],
                "volume": [math.nan],
                "open_interest": [math.nan],
            },
        },
        "notes": {
            "note": [
                {"symbol": "SPX:2026-12-18", "kind": "NOTE_KIND_LEFT_OUT", "text": "unreadable"}
            ]
        },
    },
}


# The ticket topic (WP-1.3): a subscription, and a ticket of 100 held shares and a call sold on
# them at an entered limit. Its payoff has no unlimited side; the fixture says the loss is, so that
# an unset maximum and its flag are on the wire. The selection has a symbol and no ticket. The
# frontend test states the same values by hand.
TICKET_SUBSCRIBE_VALUES: dict[str, Any] = {
    "subscribe": {"id": 11, "ticket": {"id": "a1b2c3d4e5f6"}}
}
TICKET_VALUES: dict[str, Any] = {
    "id": 11,
    "snapshot": True,
    "ticket": {
        "id": "a1b2c3d4e5f6",
        "underlying": "AAPL",
        "revision": 3,
        # name is unset: the generated name holds.
        "generated_name": "Covered call AAPL 18 Dec",
        "strategy": "Covered call",
        "limit": 2.5,
        "basis": "TICKET_BASIS_COST",
        "created_us": 1795186800000001.0,
        "updated_us": 1795186860000000.0,
        "data_time_us": 1795186861500000.0,
        "spot": 230.15,
        "spot_source": "quote",
        "leg": [
            {
                "quantity": 100,
                "stock": True,
                # strike is unset, right is unspecified: stock.
                "held": True,
                "cost": 221.4,
                "symbol": "AAPL",
                "multiplier": 1.0,
                "bid": 230.14,
                "ask": 230.16,
                "mid": 230.15,
                "iv_source": "IV_SOURCE_NONE",
                "delta": 1.0,
                "gamma": 0.0,
                "theta": 0.0,
                "vega": 0.0,
                "greeks_source": "GREEKS_SOURCE_OWN",
                "entry": 221.4,
                "extrinsic": 0.0,
            },
            {
                "quantity": -1,
                "expiration": "AAPL:2026-12-18",
                "strike": 240.0,
                "right": "TICKET_RIGHT_CALL",
                "symbol": "AAPL  261218C00240000",
                "multiplier": 100.0,
                "date": "2026-12-18",
                "settles_at_us": 1797627600000000.0,
                "bid": 2.4,
                # ask and mid are unset: the quote has no ask.
                "iv": 0.2412,
                "iv_source": "IV_SOURCE_SURFACE",
                "greeks_source": "GREEKS_SOURCE_NONE",
                "stale": True,
                "note": "no ask",
            },
        ],
        "totals": {
            "units": 1,
            "per": 100.0,
            "limit": 2.5,
            "limit_entered": True,
            "extrinsic": 0.0,
        },
        "payoff": {
            "horizon": "AAPL:2026-12-18",
            "horizon_us": 1797627600000000.0,
            "exact": True,
            "max_profit": 2110.0,
            # max_loss is unset: unlimited is no number.
            "loss_unlimited": True,
            "breakeven": [218.9, 262.5],
            "at_zero": -21890.0,
        },
        "margin": {
            "requirement": 11507.5,
            "method": "Reg-T estimate, tastytrade rules",
            "note": "no price for the new legs",
        },
        "european_formula": True,
        "note": ["AAPL: 2 of 4 quotes are cut by the subscription budget"],
    },
}
SELECTION_VALUES: dict[str, Any] = {"id": 12, "snapshot": True, "selection": {"symbol": "SPX"}}

# The watchlists (watchlist.proto; WP-1.8, part 2): the lists as the topic `watchlists` tells
# them, a subscription of `quotes` that names a list, and its snapshot with the list and the
# figures of the market metrics beside the rows. The names and symbols are made up. No test of
# the page reads them yet: parts 4 and 5 of WP-1.8 state the same values by hand.
WATCHLISTS_VALUES: dict[str, Any] = {
    "id": 14,
    "snapshot": True,
    "watchlists": {
        "list": [
            {"id": "0a1b2c3d4e5f", "name": "Made up", "revision": 3, "count": 4},
            {"id": "f5e4d3c2b1a0", "name": "Empty", "revision": 1},
        ]
    },
}
LIST_SUBSCRIBE_VALUES: dict[str, Any] = {
    "subscribe": {"id": 15, "quotes": {"list": "0a1b2c3d4e5f"}}
}
LIST_QUOTES_VALUES: dict[str, Any] = {
    "id": 15,
    "snapshot": True,
    "quotes": {
        "rows": QUOTE_ROWS_VALUES,
        "notes": {"note": []},
        "list": {
            "id": "0a1b2c3d4e5f",
            "name": "Made up",
            "revision": 3,
            "entry": [
                {"symbol": "SPY", "kind": "equity"},
                {"symbol": "/ESH7", "kind": "future"},
                {"symbol": "SPX", "kind": "index"},
                {"symbol": "BRK/B", "kind": "unknown"},
            ],
        },
        "metrics": {
            "symbol": ["SPY", "SPX"],
            "broker_iv_rank": [104.6, math.nan],
            "broker_iv_rank_at_us": [1795186680000000.0, math.nan],
            "earnings": ["2026-12-03", ""],
            "earnings_time": ["after_close", ""],
            "problem": "the broker could not be asked for the market metrics; it is tried again",
        },
    },
}


# A chain and a ticket with a value of its own in every field (2026-11-29, WP-1.3R: the review
# found that the fixtures above prove the encoding and not the columns: the put side all NaN, no
# Greek of an option leg, most totals unset). They are what the backend's own builders make of the
# records in backend/tests/api/test_columns.py, which compares the two; the frontend test decodes
# them and compares every field with the JSON here. `fixtures` refuses a field of them that is
# left at its default, so a field that is added to a message gets its value here.
CHAIN_FULL_VALUES: dict[str, Any] = {
    "id": 13,
    "snapshot": True,
    "statement": 5,
    "chain": {
        "head": {
            "underlying": "SPY",
            "kind": "etf",
            "spot": 600.25,
            "spot_source": "quote",
            "data_time_us": 1795186800000000.0,
            "stale_after_s": 120.0,
            "earnings": "2026-12-03",
            "earnings_time": "after_close",
            "earnings_estimated": True,
            "margin_views": 1.0,
            "spot_received_us": 1795186799500000.0,
            "most_windows": 8,
            "most_strikes": 120,
            "most_listed": 40,
            "broker_iv_rank": 104.6,
            "broker_iv_rank_at_us": 1795186680000000.0,
        },
        "expiration": [
            {
                "index": 7,
                "key": "SPY:2026-12-18",
                "root": "SPY",
                "date": "2026-12-18",
                "settlement": "pm",
                "settles_at_us": 1797627600000000.0,
                "kind": "regular",
                "multiplier": 100.0,
                "standard": True,
                "strikes": 2,
                "forward": 601.5,
                "forward_source": "parity",
                "atm_iv": 0.145,
                "expected_move": 17.25,
                "expected_move_method": "straddle 0.85",
                "broker_iv": 0.151,
                "ex_dividend": ["2026-12-04", "2026-12-11"],
                "ex_dividend_projected": [False, True],
                "earnings_before": True,
                "note": "the calendar gives no settlement instant",
                "smile_model": "svi",
                "smile_rmse": 0.0123,
                "smile_loose": True,
                "smile_at_limit": True,
                "smile_note": "the smile misses its quotes by 1.2 volatility points",
                "stops_trading_at_us": 1797627600000000.0,
                "open_interest_day": "2026-11-20",
                "open_interest_sweeping": True,
                "open_interest_unsent": True,
                "smile_at_us": 1795186790000000.0,
                "smile_not_live": 3,
            }
        ],
        "rows": {
            "expiration": [7, 7],
            "strike": [595.0, 600.0],
            "iv": [0.157, 0.148],
            "iv_source": ["GREEKS_SOURCE_OWN", "GREEKS_SOURCE_BROKER"],
            "call": {
                "symbol": ["SPY 261218C595", "SPY 261218C600"],
                "bid": [11.1, 8.2],
                "ask": [11.3, 8.4],
                "bid_size": [21.0, 22.0],
                "ask_size": [31.0, 32.0],
                "quote_us": [1795186801000000.0, 1795186802000000.0],
                "received_us": [1795186801100000.0, 1795186802100000.0],
                "stale": [False, True],
                "iv": [0.151, 0.148],
                "delta": [0.61, 0.52],
                "gamma": [0.011, 0.012],
                "theta": [-0.21, -0.22],
                "vega": [0.61, 0.62],
                "source": ["GREEKS_SOURCE_OWN", "GREEKS_SOURCE_BROKER"],
                "volume": [1100.0, 1200.0],
                "open_interest": [5100.0, 5200.0],
            },
            "put": {
                "symbol": ["SPY 261218P595", "SPY 261218P600"],
                "bid": [5.1, 7.2],
                "ask": [5.3, 7.4],
                "bid_size": [41.0, 42.0],
                "ask_size": [51.0, 52.0],
                "quote_us": [1795186803000000.0, 1795186804000000.0],
                "received_us": [1795186803100000.0, 1795186804100000.0],
                "stale": [True, False],
                "iv": [0.157, 0.149],
                "delta": [-0.39, -0.48],
                "gamma": [0.013, 0.014],
                "theta": [-0.17, -0.18],
                "vega": [0.63, 0.64],
                "source": ["GREEKS_SOURCE_BROKER", "GREEKS_SOURCE_OWN"],
                "volume": [2100.0, 2200.0],
                "open_interest": [6100.0, 6200.0],
            },
        },
        "notes": {
            "note": [
                {
                    "symbol": "SPY:2026-12-18",
                    "kind": "NOTE_KIND_WINDOW",
                    "text": "the window is cut to 400 strikes",
                }
            ]
        },
    },
}
TICKET_FULL_VALUES: dict[str, Any] = {
    "id": 14,
    "snapshot": True,
    "ticket": {
        "id": "a1b2c3d4e5f6",
        "underlying": "SPY",
        "revision": 4,
        "name": "Mine",
        "generated_name": "Custom, 3 legs SPY 18 Dec",
        "strategy": "Custom, 3 legs",
        "limit": -3.95,
        "basis": "TICKET_BASIS_NOW",
        "created_us": 1795179600000000.0,
        "updated_us": 1795183200000000.0,
        "data_time_us": 1795186800000000.0,
        "spot": 600.25,
        "spot_source": "quote",
        "leg": [
            {
                "quantity": 100,
                "stock": True,
                "expiration": "",
                "right": "TICKET_RIGHT_UNSPECIFIED",
                "held": True,
                "cost": 588.4,
                "symbol": "SPY",
                "multiplier": 1.0,
                "date": "",
                "bid": 600.2,
                "ask": 600.3,
                "mid": 600.25,
                "iv_source": "IV_SOURCE_NONE",
                "delta": 1.0,
                "gamma": 0.0,
                "theta": 0.0,
                "vega": 0.0,
                "greeks_source": "GREEKS_SOURCE_OWN",
                "stale": False,
                "entry": 588.4,
                "extrinsic": 0.0,
                "note": "",
                "estimated": False,
                "out": False,
            },
            {
                "quantity": -2,
                "stock": False,
                "expiration": "SPY:2026-12-18",
                "strike": 610.0,
                "right": "TICKET_RIGHT_CALL",
                "held": False,
                "symbol": "SPY 261218C610",
                "multiplier": 100.0,
                "date": "2026-12-18",
                "settles_at_us": 1797606000000000.0,
                "bid": 4.1,
                "ask": 4.3,
                "mid": 4.2,
                "iv": 0.141,
                "iv_source": "IV_SOURCE_OWN",
                "delta": 0.31,
                "gamma": 0.015,
                "theta": -0.19,
                "vega": 0.55,
                "greeks_source": "GREEKS_SOURCE_BROKER",
                "stale": True,
                "entry": 4.2,
                "extrinsic": 4.15,
                "note": "the broker's Greeks",
                "estimated": False,
                "out": False,
            },
            {
                "quantity": 3,
                "stock": False,
                "expiration": "SPY:2026-12-18",
                "strike": 560.0,
                "right": "TICKET_RIGHT_PUT",
                "held": True,
                "cost": 0.9,
                "symbol": "SPY 261218P560",
                "multiplier": 100.0,
                "date": "2026-12-18",
                "settles_at_us": 1797606000000000.0,
                "bid": 0.0,
                "ask": 0.35,
                "mid": 0.21,
                "iv": 0.212,
                "iv_source": "IV_SOURCE_SURFACE_LOOSE",
                "delta": -0.04,
                "gamma": 0.002,
                "theta": -0.03,
                "vega": 0.12,
                "greeks_source": "GREEKS_SOURCE_SURFACE",
                "stale": False,
                "entry": 0.9,
                "extrinsic": 0.21,
                "note": "no bid: the model's value at the smile's IV",
                "estimated": True,
                "received_us": 1795186790000000.0,
                # Left out of the evaluation, with its quantity and side (WP-1.6Z).
                "out": True,
            },
        ],
        "totals": {
            "units": 2,
            "per": 200.0,
            "mid": 4.2,
            "natural": 4.1,
            "limit": -3.95,
            "limit_entered": True,
            "pnl": -112.5,
            "extrinsic": 767.0,
            "delta": 26.0,
            "gamma": -2.4,
            "theta": 29.0,
            "vega": -74.0,
        },
        "payoff": {
            "horizon": "SPY:2026-12-18",
            "horizon_us": 1797606000000000.0,
            "exact": True,
            "max_profit": 3010.5,
            "max_loss": -58750.5,
            "profit_unlimited": False,
            "loss_unlimited": False,
            "breakeven": [587.5, 640.25],
            "at_zero": -58750.5,
        },
        "margin": {
            "requirement": 12000.5,
            "effect": 4400.25,
            "method": "Reg-T estimate, tastytrade rules",
            "note": "no price for the new legs",
        },
        "european_formula": True,
        "note": ["payoff: 1 settled legs are left out", "estimated: 1 leg has no usable mid"],
        "estimated": True,
        # One number with a value in every field; a real one has a value or a reason.
        "probability": [
            {
                "model": "tastytrade_replica",
                "version": "0.1",
                "kind": "PROBABILITY_KIND_CVAR",
                "value": -2150.5,
                "reason": "not computed yet",
                "data_time_us": 1795186795000000.0,
                "iv_time_us": 1795185900000000.0,
                "estimated": True,
                "unreliable": True,
                "note": ["a leg of the ticket is valued by the pricing model"],
                "assumption": ["a replica of Tastytrade's platform, version 0.1"],
                "paths": 100000,
                "seed": 7,
                "level": 462.5,
                "level_of": "PROBABILITY_LEVEL_BREAKEVEN",
                "horizon_us": 1797541200000000.0,
                "fit_at_us": 1795186790000000.0,
                "not_live": 3,
            }
        ],
        # One flag with a value in every field; a real one has a state or a reason.
        "assignment": [
            {
                "symbol": "SPY   261218C00470000",
                "expiration": "SPY:2026-12-18",
                "strike": 470.0,
                "right": "TICKET_RIGHT_CALL",
                "contracts": 2,
                "state": "ASSIGNMENT_STATE_WATCH",
                "reason": "the contract has no price",
                "dollars": 364.0,
                "extrinsic": 410.0,
                "ex_date": "2026-12-11",
                "estimated": True,
                "note": ["the dividend is projected from the last payment"],
            }
        ],
        "dividend": [{"ex_date": "2026-12-11", "cash": 1.82, "projected": True}],
        "spot_received_us": 1795186799500000.0,
        "grid_bounds": {"prices": 400, "dates": 100, "values": 120000},
    },
}
FULL_BUT: dict[str, set[str]] = {
    # One expiration, so one index in the rows' column.
    "chain_full": {"rows.expiration: the same value in every row"},
    # What is unlimited is a flag and no number (PRC-08): with both figures as numbers the two
    # flags are false. The fixture `ticket` has an unlimited side.
    "ticket_full": {
        "payoff.profit_unlimited: at its default",
        "payoff.loss_unlimited: at its default",
    },
}
"""What a full fixture may leave at a default, and why."""


def unvalued(descriptor: Any, values: Any, path: str = "") -> list[str]:
    """The fields of a message that `values` does not hold, or holds at a default: zero, empty,
    unspecified, or the same in every row of a column. Of a list of messages each field needs
    its value in one of them at least: a stock leg has no strike, an option leg no zero Greek."""
    if isinstance(values, list):
        merged: dict[str, Any] = {}
        for field in descriptor.fields:
            for item in values:
                value = item.get(field.name)
                if value not in (None, 0, 0.0, "", False) and not _unspecified(value):
                    merged[field.name] = value
                    break
            else:
                if any(field.name in item for item in values):
                    merged[field.name] = values[0].get(field.name, 0)
        values = merged
    found: list[str] = []
    for field in descriptor.fields:
        name = f"{path}.{field.name}" if path else field.name
        if field.name not in values:
            found.append(f"{name}: no value")
            continue
        value = values[field.name]
        if field.message_type is not None:
            found += unvalued(field.message_type, value, name)
        elif field.is_repeated:
            if not value or (isinstance(value[0], bool) and len(set(value)) < 2):
                found.append(f"{name}: a column without both values")
            elif len(value) > 1 and len(set(map(str, value))) < 2:
                found.append(f"{name}: the same value in every row")
        elif value in (0, 0.0, "", False):
            found.append(f"{name}: at its default")
        elif _unspecified(value):
            found.append(f"{name}: unspecified")
    return found


def _unspecified(value: Any) -> bool:
    return isinstance(value, str) and value.endswith("_UNSPECIFIED")


def proto_files() -> list[Path]:
    return sorted(p.relative_to(PROTO) for p in PROTO.rglob("*.proto"))


def generate(out: Path) -> None:
    """Write every owned tree below ``out``, laid out as in the repository."""
    py_root = out / "backend" / "src"  # protoc writes s3t/wire/... below it
    ts_root = out / TS_TREE
    for d in (py_root, ts_root, out / FIXTURE_TREE):
        d.mkdir(parents=True, exist_ok=True)

    _protoc(py_root, ts_root)
    _add_init_files(out / PY_TREE)
    subprocess.run([sys.executable, str(Path(__file__)), "--derive", str(out)], check=True)
    subprocess.run(
        [str(_node_tool("openapi-typescript")), str(ts_root / OPENAPI)]
        + ["-o", str(ts_root / "api.ts")],
        check=True,
        cwd=REPO / "frontend",
        stdout=subprocess.DEVNULL,
    )


def _protoc(py_root: Path, ts_root: Path) -> None:
    well_known = Path(grpc_tools.__file__).parent / "_proto"
    cmd = [
        sys.executable,
        "-m",
        "grpc_tools.protoc",
        f"-I{PROTO}",
        f"-I{well_known}",
        f"--python_out={py_root}",
        f"--pyi_out={py_root}",
        f"--plugin=protoc-gen-es={_node_tool('protoc-gen-es')}",
        f"--es_out={ts_root}",
        "--es_opt=target=ts",
        *[str(p) for p in proto_files()],
    ]
    subprocess.run(cmd, check=True, cwd=PROTO)


def _add_init_files(tree: Path) -> None:
    for d in [tree, *(p for p in tree.rglob("*") if p.is_dir())]:
        (d / "__init__.py").write_text('"""Generated by tools/generate.py. Do not edit."""\n')


def derive(out: Path) -> None:
    """Write the schema and the fixtures below ``out``, with the fresh wire code there."""
    # No bytecode is written, so nothing but generated sources lands in the output tree.
    sys.dont_write_bytecode = True
    import s3t

    wire = ModuleType("s3t.wire")
    wire.__path__ = [str(out / PY_TREE)]
    sys.modules["s3t.wire"] = wire
    s3t.wire = wire  # type: ignore[attr-defined]
    _openapi(out / TS_TREE / OPENAPI)
    fixtures(out)


def _openapi(schema: Path) -> None:
    from s3t.api.app import create_api

    doc = create_api().openapi()
    schema.write_text(json.dumps(doc, sort_keys=True, indent=2, ensure_ascii=False) + "\n")


def fixtures(out: Path) -> None:
    from s3t.wire.v1 import channel_pb2, check_pb2, market_pb2

    def write(name: str, proto: str, test: str, message: Any) -> None:
        _fixture(out / FIXTURE_TREE / f"{name}.json", proto, test, message)

    write("wirecheck", "check", "wire.test.ts", check_pb2.WireCheck(**FIXTURE_VALUES))
    write("quoterows", "market", "market.test.ts", market_pb2.QuoteRows(**QUOTE_ROWS_VALUES))
    for name, message in (
        ("subscribe", channel_pb2.ClientMessage(**SUBSCRIBE_VALUES)),
        ("quotes", channel_pb2.ServerMessage(**QUOTES_VALUES)),
        ("status", channel_pb2.ServerMessage(**STATUS_VALUES)),
        ("chain_subscribe", channel_pb2.ClientMessage(**CHAIN_SUBSCRIBE_VALUES)),
        ("chain_change", channel_pb2.ClientMessage(**CHAIN_CHANGE_VALUES)),
        ("page", channel_pb2.ClientMessage(**PAGE_VALUES)),
        ("chain", channel_pb2.ServerMessage(**CHAIN_VALUES)),
        ("ticket_subscribe", channel_pb2.ClientMessage(**TICKET_SUBSCRIBE_VALUES)),
        ("ticket", channel_pb2.ServerMessage(**TICKET_VALUES)),
        ("selection", channel_pb2.ServerMessage(**SELECTION_VALUES)),
        ("watchlists", channel_pb2.ServerMessage(**WATCHLISTS_VALUES)),
        ("list_subscribe", channel_pb2.ClientMessage(**LIST_SUBSCRIBE_VALUES)),
        ("list_quotes", channel_pb2.ServerMessage(**LIST_QUOTES_VALUES)),
        ("chain_full", channel_pb2.ServerMessage(**CHAIN_FULL_VALUES)),
        ("ticket_full", channel_pb2.ServerMessage(**TICKET_FULL_VALUES)),
    ):
        write(name, "channel", "channel.test.ts", message)
    _chain_table(out / FIXTURE_TREE / "chain_table.json")
    for name, values in (("chain_full", CHAIN_FULL_VALUES), ("ticket_full", TICKET_FULL_VALUES)):
        topic = name.removesuffix("_full")
        body = getattr(channel_pb2.ServerMessage(**values), topic)
        left = set(unvalued(body.DESCRIPTOR, values[topic])) - FULL_BUT[name]
        if left:
            sys.exit(f"generate: the fixture {name} leaves fields without a value: {sorted(left)}")


def _chain_table(path: Path) -> None:
    """The Arrow table of an expiration, written by the backend's own builder (WP-1.5, part 2;
    carried from part 1): the bytes, and what they hold as JSON, for the app's reader. A side
    that is not listed, a value that is missing, a stale quote and each source are in it."""
    from datetime import UTC, date, datetime

    from s3t.analysis.chain import ExpirationInfo, ExpirationSnapshot, Head, Row, Side
    from s3t.api.chain_rows import arrow_columns, arrow_metadata, arrow_stream

    at = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)
    settles = datetime(2026, 12, 18, 21, 0, tzinfo=UTC)
    nan = math.nan

    def side(symbol: str, bid: float, delta: float, source: Any, *, stale: bool = False) -> Side:
        return Side(
            symbol=symbol,
            bid=bid,
            ask=bid + 0.2 if bid == bid else nan,
            bid_size=21.0,
            ask_size=31.0,
            quote_at=at,
            stale=stale,
            iv=0.151 if source != "none" else nan,
            delta=delta,
            gamma=0.011 if delta == delta else nan,
            theta=-0.21 if delta == delta else nan,
            vega=0.61 if delta == delta else nan,
            source=source,
            volume=1100.0,
            open_interest=5100.0,
        )

    snapshot = ExpirationSnapshot(
        head=Head(
            underlying="SPY",
            kind="etf",
            spot=600.25,
            spot_source="quote",
            at=at,
            stale_after_s=120.0,
            earnings=date(2026, 12, 3),
            earnings_time="after_close",
            earnings_estimated=True,
            margin_views=1.0,
        ),
        expiration=ExpirationInfo(
            key="SPY:2026-12-18",
            root="SPY",
            expiration_date=date(2026, 12, 18),
            settlement="pm",
            settles_at=settles,
            kind="regular",
            multiplier=100.0,
            standard=True,
            strikes=3,
            forward=601.5,
            forward_source="parity",
            atm_iv=0.145,
            expected_move=17.25,
            expected_move_method="straddle 0.6/0.3/0.1",
            broker_iv=0.151,
            ex_dividends=(),
            earnings_before=True,
            note=None,
            smile_model="svi",
            smile_rmse=0.0123,
            smile_note="the smile misses its quotes by 1.2 volatility points",
            stops_trading_at=settles,
            open_interest_day=date(2026, 11, 20),
            open_interest_sweeping=True,
        ),
        rows=(
            Row(0, 595.0, 0.157, side("SPY 261218C595", 11.1, 0.61, "own"), None),
            Row(
                0,
                600.0,
                0.148,
                side("SPY 261218C600", 8.2, 0.52, "broker", stale=True),
                side("SPY 261218P600", 7.2, -0.48, "own"),
            ),
            Row(
                0,
                605.0,
                nan,
                side("SPY 261218C605", nan, nan, "none"),
                side("SPY 261218P605", 9.9, -0.55, "own", stale=True),
            ),
        ),
    )

    def plain(value: Any) -> Any:
        return None if isinstance(value, float) and value != value else value

    doc = {
        "about": "Generated by backend/tools/generate.py with the builder of the chain's Arrow "
        "route (s3t.api.chain_rows.arrow_stream). The bytes of one expiration's table, and what "
        "they hold: the columns by name with their type (a missing number is null here and NaN "
        "in the table) and the schema's metadata. Read by frontend/src/lib/arrow.test.ts.",
        "binary_hex": arrow_stream(snapshot).hex(),
        "columns": {
            name: {"type": kind, "values": [plain(v) for v in values]}
            for name, (kind, values) in arrow_columns(snapshot).items()
        },
        "metadata": arrow_metadata(snapshot),
    }
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


def _fixture(path: Path, proto: str, test: str, message: Any) -> None:
    from google.protobuf import json_format

    doc = {
        "about": f"Generated by backend/tools/generate.py from proto/s3t/wire/v1/{proto}.proto. "
        f"Bytes and canonical proto3 JSON of one {message.DESCRIPTOR.name}, written by the Python "
        f"code and decoded by frontend/src/{test}.",
        "binary_hex": message.SerializeToString(deterministic=True).hex(),
        "json": json_format.MessageToDict(message),
    }
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


def _node_tool(name: str) -> Path:
    tool = NODE_BIN / name
    if not tool.exists():
        sys.exit(f"generate: {tool.relative_to(REPO)} is missing; run `make setup` first")
    return tool


def _files(tree: Path) -> dict[Path, Path]:
    if not tree.exists():
        return {}
    found = {}
    for p in tree.rglob("*"):
        rel = p.relative_to(tree)
        if p.is_file() and not IGNORED_NAMES.intersection(rel.parts):
            found[rel] = p
    return found


def compare_trees(expected: Path, actual: Path) -> list[tuple[str, Path]]:
    """Differences of ``actual`` against ``expected`` as (kind, relative path), sorted.

    Kinds: ``stale`` (content differs), ``missing`` (generated, not present), ``orphan``
    (present, no longer generated).
    """
    want, have = _files(expected), _files(actual)
    problems = []
    for rel in sorted(want.keys() | have.keys()):
        if rel not in have:
            problems.append(("missing", rel))
        elif rel not in want:
            problems.append(("orphan", rel))
        elif want[rel].read_bytes() != have[rel].read_bytes():
            problems.append(("stale", rel))
    return problems


def check(fresh: Path, trees: Iterable[Path] = OWNED) -> list[str]:
    return [
        f"{kind:<8}{tree / rel}"
        for tree in trees
        for kind, rel in compare_trees(fresh / tree, REPO / tree)
    ]


def write(fresh: Path, trees: Iterable[Path] = OWNED) -> None:
    for tree in trees:
        target = REPO / tree
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(fresh / tree, target, ignore=shutil.ignore_patterns(*IGNORED_NAMES))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="compare only; exit 1 if stale")
    parser.add_argument("--derive", type=Path, help=argparse.SUPPRESS)  # for generate() itself
    args = parser.parse_args(argv)
    if args.derive is not None:
        derive(args.derive)
        return 0

    with tempfile.TemporaryDirectory(prefix="s3t-gen-") as tmp:
        fresh = Path(tmp)
        generate(fresh)
        if args.check:
            problems = check(fresh)
            if problems:
                print("generated code is not current; run `make gen`:", file=sys.stderr)
                for line in problems:
                    print(f"  {line}", file=sys.stderr)
                return 1
            print(f"generated code is current ({', '.join(str(t) for t in OWNED)})")
            return 0
        write(fresh)
        print(f"generated {', '.join(str(t) for t in OWNED)}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
