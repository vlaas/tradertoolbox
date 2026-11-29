"""What is Tastytrade's own of its session: the streaming token and the life of the OAuth access
token (BRK-01, BRK-09).

They were part of the broker interface and of the wire until 2026-11-28 (WP-1.3R, part 2; GEN-09
as amended): the application asked every broker for a "quote token" and showed the state of an
access token. Now the interface has a neutral state (``s3t.broker.interface.BrokerStatus``), and
what is here reaches the app as named text that it shows without knowing it (:func:`detail`).
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from pydantic import SecretStr

from s3t.broker.interface import BrokerDetail


@dataclass(frozen=True)
class QuoteToken:
    """The token and address for the streaming session."""

    url: str
    token: SecretStr
    level: str
    issued_at: datetime
    """UTC."""
    expires_at: datetime
    """UTC. As the response states it (seen live 2026-11-23); 24 hours after issue where a
    response carries none (note B, section 1)."""


type AuthState = Literal["none", "valid", "due", "lapsed", "renewing", "refused"]


@dataclass(frozen=True)
class RestStatus:
    """The state of the REST connection, for the status bar and the health route (BRK-09).

    ``auth`` is one of:

    - ``none``: no access token yet; the first call fetches one.
    - ``valid``: a token is held with more than the renewal margin (60 s) left.
    - ``due``: the token is inside the margin; the next call renews it first.
    - ``lapsed``: the token has expired while nothing was called; the next call renews it.
      This is normal after a quiet spell, because renewal happens on use.
    - ``renewing``: a renewal is under way.
    - ``refused``: the broker refused the grant, or the grant has more than read scope.
      No call is made until the backend is restarted with a new grant; ``refusal`` says why.

    A token call that failed for another reason is tried again; ``last_error`` says so and
    ``auth`` stays what the token is.
    """

    auth: AuthState
    token_expires_at: datetime | None
    """UTC. None without a token."""
    renews_from: datetime | None
    """UTC. From this instant the next call renews the token first."""
    last_renewal_at: datetime | None
    """UTC."""
    renewals: int
    refusal: str | None
    rate: float
    """The configured limit: requests per second on average."""
    burst: int
    """The configured limit: requests at once after a quiet spell."""
    requests_last_minute: int
    """Requests sent in the last 60 s, the token renewals included."""
    held_until: datetime | None
    """UTC. While a 429 holds every request: the end of the hold."""
    rate_limited: int
    """429 answers so far."""
    last_error: str | None = None
    """Why the last token call failed, while it is tried again. None after a renewal."""
    last_error_at: datetime | None = None
    """UTC."""


AUTH_WORDS: dict[AuthState, str] = {
    "none": "none yet",
    "valid": "valid",
    "due": "due: the next request renews it",
    "lapsed": "lapsed: the next request renews it",
    "renewing": "renewing",
    "refused": "refused",
}


def detail(status: RestStatus) -> tuple[BrokerDetail, ...]:
    """The client's own state as named text for the app. A token that lapses in a quiet spell is
    no fault: it is renewed on use."""
    found = [BrokerDetail("Access token", AUTH_WORDS[status.auth])]
    if status.token_expires_at is not None:
        found.append(BrokerDetail("Token expires", "", status.token_expires_at))
    if status.renews_from is not None:
        found.append(BrokerDetail("Token renews from", "", status.renews_from))
    if status.last_renewal_at is not None:
        found.append(BrokerDetail("Last renewal", "", status.last_renewal_at))
    found.append(BrokerDetail("Renewals", str(status.renewals)))
    return tuple(found)
