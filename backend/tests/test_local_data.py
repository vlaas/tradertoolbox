"""The tests on local data say when they did not run (implementation plan, 3.2): a skip for data
that this machine lacks starts with the words ``local data``, and the run counts such skips in
its last lines, so that a green run is never taken for a full one."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

import conftest


def report(reason: str) -> pytest.TestReport:
    return cast(pytest.TestReport, SimpleNamespace(longrepr=("test_x.py", 3, f"Skipped: {reason}")))


class Reporter:
    def __init__(self, reasons: list[str]) -> None:
        self.stats = {"skipped": [report(r) for r in reasons]}
        self.lines: list[str] = []

    def write_line(self, line: str, **_: Any) -> None:
        self.lines.append(line)


def test_skips_for_local_data_are_counted() -> None:
    reports = [
        report(conftest.LOCAL_DATA + "the tt directory is not there"),
        report("not a git work tree: the repository guards need git"),
        report(conftest.LOCAL_DATA + "tt has no analysis/evaluation.csv"),
    ]
    assert conftest.skipped_for_local_data(reports) == 2
    assert conftest.skipped_for_local_data([]) == 0


def test_the_run_says_how_many_were_skipped() -> None:
    missing = Reporter([conftest.LOCAL_DATA + "nothing there", "another reason"])
    conftest.pytest_terminal_summary(cast(pytest.TerminalReporter, missing))
    assert missing.lines == ["1 test skipped for missing local data: this was not a full run"]
    full = Reporter(["another reason"])
    conftest.pytest_terminal_summary(cast(pytest.TerminalReporter, full))
    assert full.lines == ["no test was skipped for missing local data"]


def test_tt_is_found_beside_the_repository_or_not_at_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without a configuration that names it, ``tt`` is looked for beside the repository."""

    def no_config() -> Any:
        raise FileNotFoundError

    monkeypatch.setattr(conftest, "load_config", no_config)
    repository = tmp_path / "here" / "tradertoolbox"
    repository.mkdir(parents=True)
    monkeypatch.setattr(conftest, "REPOSITORY", repository)
    assert conftest.find_tt() is None
    beside = tmp_path / "here" / "tt"
    beside.mkdir()
    assert conftest.find_tt() is None  # a directory without the replica is not it
    (beside / conftest.REPLICA_SOURCE).write_text("__version__ = '0.0'\n")
    assert conftest.find_tt() == beside
    # A configuration that names a directory is taken first.
    named = tmp_path / "elsewhere"
    named.mkdir()
    (named / conftest.REPLICA_SOURCE).write_text("")
    configured = SimpleNamespace(paths=SimpleNamespace(tt_dir=named))
    monkeypatch.setattr(conftest, "load_config", lambda: configured)
    assert conftest.find_tt() == named
