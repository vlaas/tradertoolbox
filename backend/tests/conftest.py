"""The settings of the property tests (implementation plan, 3.1; WP-1.3R, part 1).

Two hypothesis profiles, chosen by the variable ``HYPOTHESIS_PROFILE``:

- ``check``, the default and the one of ``make check``: no deadline, and the examples are
  derived from each test itself, so a run draws the same ones on every machine and every time.
  The example database is not read: an example found by chance on one machine would otherwise
  make the suite fail there alone.
- ``explore``, the one of ``make properties``: no deadline, new examples on every run. Its
  database is kept, so a failure repeats until it is fixed. A falsifying example found there is
  pinned with ``@example`` beside the fix.

A test's own ``@settings`` keeps its number of examples and takes the rest from the profile,
because this file is read before any test module.

Since WP-1.4 it also holds what the tests on local data share: where the ``tt`` directory is,
and the line at the end of a run that counts the tests skipped for missing local data.
"""

import os
from pathlib import Path

import pytest
from hypothesis import settings

from s3t.config import load_config

PROFILE_VARIABLE = "HYPOTHESIS_PROFILE"

settings.register_profile("check", deadline=None, derandomize=True, database=None)
settings.register_profile("explore", deadline=None, print_blob=True)
settings.load_profile(os.environ.get(PROFILE_VARIABLE, "check"))

# ---------------------------------------------------------------------- local data
# Tests that need data of this machine (implementation plan, 3.2): they are marked, take the
# place from the configuration, and are skipped where it is absent with a reason that starts
# with the words below. The run then says how many were, so that a green run is never taken
# for a full one.

LOCAL_DATA = "local data: "
REPOSITORY = Path(__file__).resolve().parents[2]
REPLICA_SOURCE = "tt_replica.py"


def find_tt() -> Path | None:
    """The owner's ``tt`` directory, with the replica of the platform's numbers and its
    captures: ``[paths] tt_dir`` of the configuration when one is found and names it, else the
    directory ``tt`` beside the repository. None when the replica is not there."""
    try:
        configured = load_config().paths.tt_dir
    except Exception:  # no configuration on this machine, or one that does not load
        configured = None
    found = configured or REPOSITORY.parent / "tt"
    return found if (found / REPLICA_SOURCE).is_file() else None


@pytest.fixture(scope="session")
def tt_dir() -> Path:
    found = find_tt()
    if found is None:
        pytest.skip(
            LOCAL_DATA + "the tt directory with tt_replica.py is not there ([paths] tt_dir, "
            "or `tt` beside the repository)"
        )
    return found


def skipped_for_local_data(reports: list[pytest.TestReport]) -> int:
    count = 0
    for report in reports:
        reason = report.longrepr[2] if isinstance(report.longrepr, tuple) else str(report.longrepr)
        count += LOCAL_DATA in reason
    return count


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    count = skipped_for_local_data(terminalreporter.stats.get("skipped", []))
    if count:
        terminalreporter.write_line(
            f"{count} test{'s' if count != 1 else ''} skipped for missing local data: "
            "this was not a full run",
            yellow=True,
        )
    else:
        terminalreporter.write_line("no test was skipped for missing local data")
