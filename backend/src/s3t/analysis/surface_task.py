"""The surface fit as a task of the process pool (PRF-05).

A worker process imports this module and the pricing core, and nothing else of the backend.
Everything of a fit runs here: the parity forwards, the IV of the mids, SVI, SSVI and the checks
(``s3t.pricing.surface.fit_slices`` for the service, which fits every expiration by itself since
2026-12-03, WP-1.4D; ``fit_surface`` for a whole surface fitted together, which a tool asks).
The times are taken in the worker, so that the cost of a fit is known apart from the wait for a
worker and the way through the process boundary (QA-08).
"""

import time
from collections.abc import Mapping, Sequence
from typing import NamedTuple

from s3t.pricing.surface import Settings, SliceInput, Surface, Warm, fit_slices, fit_surface


class Fitted(NamedTuple):
    surface: Surface
    wall_s: float
    """Seconds the fit took in the worker."""
    cpu_s: float
    """CPU seconds of the worker process for it."""


def fit(
    inputs: Sequence[SliceInput],
    warm: Warm | None,
    settings: Settings | None,
    families: Mapping[str, Sequence[str]] | None = None,
) -> Fitted:
    """With ``families`` (also an empty one) every expiration is fitted by itself, and the ones
    it names take the shape of their helpers; without, the whole surface is fitted together."""
    started, used = time.perf_counter(), time.process_time()
    if families is None:
        surface = fit_surface(inputs, warm, settings)
    else:
        surface = fit_slices(inputs, warm, settings, families)
    return Fitted(surface, time.perf_counter() - started, time.process_time() - used)
