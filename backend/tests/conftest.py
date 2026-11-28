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
"""

import os

from hypothesis import settings

PROFILE_VARIABLE = "HYPOTHESIS_PROFILE"

settings.register_profile("check", deadline=None, derandomize=True, database=None)
settings.register_profile("explore", deadline=None, print_blob=True)
settings.load_profile(os.environ.get(PROFILE_VARIABLE, "check"))
