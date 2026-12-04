"""Instants as numbers: microseconds since 1970 in UTC (GEN-10).

One form for the recordings, the stores and the wire. An instant without a time zone is refused,
because what it means would depend on the machine. The arithmetic is exact: a float is made only
at the edge of the wire (``s3t.api.rows``).

A day in a column of numbers is counted in days since 1970-01-01 (the day of a summary).
"""

import math
from datetime import UTC, date, datetime, timedelta

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_FIRST_DAY = date(1970, 1, 1).toordinal()
_LAST_DAY = date.max.toordinal() - _FIRST_DAY
_MICROSECOND = timedelta(microseconds=1)


def to_micros(instant: datetime) -> int:
    if instant.tzinfo is None:
        raise ValueError("an instant is aware (GEN-10)")
    return (instant - _EPOCH) // _MICROSECOND


def from_micros(micros: int) -> datetime:
    """The instant, in UTC."""
    return _EPOCH + timedelta(microseconds=micros)


def day_number(day: date) -> float:
    """A date as the number a column holds: days since 1970-01-01."""
    return float(day.toordinal() - _FIRST_DAY)


def day_of(number: float) -> date | None:
    """The date of such a number. None for NaN, for a fraction, and for a number that is no
    day since 1970: a feed writes 0 where it states no day."""
    if not math.isfinite(number) or number != int(number) or not 0 < number <= _LAST_DAY:
        return None
    return date.fromordinal(int(number) + _FIRST_DAY)
