"""The profile of the property tests (``tests/conftest.py``; WP-1.3R, part 1)."""

import os

import pytest
from hypothesis import settings


def test_the_suite_draws_the_same_examples_on_every_run() -> None:
    """Until 2026-11-28 every run drew new examples and read the example database, so one
    machine could fail on an example that no other machine had seen."""
    if os.environ.get("HYPOTHESIS_PROFILE", "check") != "check":
        pytest.skip("another profile was asked for")
    current = settings()
    assert current.derandomize and current.deadline is None and current.database is None
    # A test's own settings keep its number of examples and take the rest from the profile.
    own = settings(max_examples=7)
    assert own.max_examples == 7 and own.derandomize and own.deadline is None
