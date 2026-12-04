#  Copyright (c) 2026 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  ("Third Party Software"). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University

"""Each test's time and memory against a named budget (#6855).

A test that needs a minute or a gigabyte to say what it checks is a defect,
whoever runs it: it is the test a loaded gate times out or loses to the
memory killer.  This plugin measures every test of a run and names the ones
over budget::

    uv run pytest -n 0 --budget-report test/metadata/docs
    uv run pytest -n auto --budget-report --budget-json=/tmp/b.json test/core

``--budget-report`` prints, after the run, every test over its budget and
the slowest and hungriest tests under it.  ``--budget-json`` also writes one
JSON record per test.  Without ``--budget-report`` the plugin measures
nothing.  CI's test parts pass it, so every CI log ends with the report.

**What is measured.**

- *Time* is the sum of the test's setup, call and teardown durations, so a
  module or session fixture's setup is charged to the first test that uses
  it.  That is where a shared fixture's cost shows, and where it is paid.
  Load stretches it: a busy ``-n auto`` run reads about twice the time of
  the same test alone, so confirm an over-budget time with the file alone
  under ``-n 0``, the figure the budget is judged on.
- *Memory* is how far the test raised its process's peak resident set
  (:func:`test.support.peak_memory.peak_rss_since_exec_mib`).  The rise
  never reads high, but it reads low when an earlier test in the same
  process already set a higher peak; so it is exact for the first heavy
  test in a process, and a lower bound in a shared worker.  The report also
  names the highest peak any process reached, the figure the memory killer
  weighs.  A child process is not measured: ``RUSAGE_CHILDREN`` reports
  the largest child's ``ru_maxrss``, which starts from its parent's
  resident set when it is forked, so it reads the parent, not the child.

A test over budget is a defect to fix: share its setup, render once, call
in process instead of spawning.  Only a test that still cannot fit is marked
:data:`CI_ONLY_MARKER`, with its reason, so that local gates skip it and CI
runs it (``notes/testing-pitfalls.md`` § "Each Test Fits a Time and Memory
Budget").
"""

import json
from collections.abc import Generator
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Final

import pytest

from test.support.peak_memory import peak_rss_since_exec_mib
from test.support.xdist_workers import WORKER_MEMORY_BYTES

#: The most wall time a unit-tier test may take, setup and teardown
#: included: half the tier's 30 s per-test timeout (``timeout`` in
#: ``pyproject.toml``), so a test within budget survives the twofold
#: stretch a loaded host gives it without tripping that hang detector.
#:
#: Measured 2026-12-04 in a 6-CPU, 12 GiB devcontainer, one agent
#: (``VULTRON_AGENTS_PER_CONTAINER=1``).  ``test/architecture`` and
#: ``test/metadata`` under ``-n auto`` (11,464 tests): median 0.005 s,
#: 99th percentile 1.3 s.  Over 15 s were only the outliers of #6855: the
#: whole-page render of ``test_full_page_links.py`` (26-28 s, set up on
#: three workers) and a fresh interpreter importing every ``vultron.measure``
#: module (17 s, 8.0 s alone).  The slowest of the rest took 12.3 s under
#: load and 11.5 s alone (``test_targeted_tests_reexports.py``, made 0.03 s
#: here).
UNIT_TIME_BUDGET_SECONDS: Final = 15.0

#: The most wall time an ``integration``-marked test may take: half the
#: tier's ``INTEGRATION_TIMEOUT_SECONDS`` (120 s, ``test/conftest.py``).
#:
#: Measured in the same container: ``test/demo`` under ``-n auto`` (2,041
#: tests), slowest 39.1 s (``test_manage_embargo_demo.py``), 18 over 20 s
#: and none over 30 s but two.  Over 60 s was only the fresh-interpreter
#: import of every module in an import cycle
#: (``test_every_module_imports_fresh.py``, 144 s under load, 83 s on
#: 2026-12-02), which is :data:`CI_ONLY_MARKER`.
INTEGRATION_TIME_BUDGET_SECONDS: Final = 60.0

#: The most one test may raise its process's peak resident set, in MiB: a
#: third of the memory each xdist worker is budgeted
#: (``WORKER_MEMORY_BYTES``, ``test/support/xdist_workers.py``), so one test
#: cannot by itself take a worker that holds the usual 750 MiB past it.
#:
#: Measured in the same runs: the largest rise in ``test/architecture`` and
#: ``test/metadata`` was 256 MiB (``test_tests_build_timed_objects_through_make``
#: alone, parsing every test file) and 135 MiB under ``-n auto``; in
#: ``test/demo`` 74 MiB.  The highest worker peak was 1,642 MiB, over the
#: worker budget: that is many tests' caches, not one test, so the report
#: names it on its own line.
MEMORY_BUDGET_MIB: Final = 512.0

#: The memory each xdist worker is budgeted, in MiB.
WORKER_BUDGET_MIB: Final = WORKER_MEMORY_BYTES / (1024 * 1024)

#: Marks a test that cannot fit its budget: local gates deselect it, and
#: CI's test parts, which run with ``-m ""``, run it.  It takes one
#: argument, the reason, and a mark without one is a usage error.
CI_ONLY_MARKER: Final = "ci_only"

#: How many tests under budget the report lists, by time and by memory.
REPORT_TOP: Final = 10

_OPTION = "budget_report"
_JSON_OPTION = "budget_json"
_START = pytest.StashKey[float]()
_RSS_KEY = "budget_rss_growth_mib"
_PEAK_KEY = "budget_rss_peak_mib"
_TIER_KEY = "budget_integration"
_CI_ONLY_KEY = "budget_ci_only"


@dataclass(frozen=True)
class MeasuredCost:
    """One test's measured cost in a run."""

    nodeid: str
    seconds: float
    rss_growth_mib: float
    #: The test's process's peak resident set when the test ended.
    rss_peak_mib: float
    integration: bool = False
    #: Marked :data:`CI_ONLY_MARKER`: over budget by its own account, so
    #: reported apart from the tests over budget unannounced.
    ci_only: bool = False

    @property
    def time_budget(self) -> float:
        """The time budget of the test's tier."""
        if self.integration:
            return INTEGRATION_TIME_BUDGET_SECONDS
        return UNIT_TIME_BUDGET_SECONDS

    @property
    def over_budget(self) -> list[str]:
        """Each budget the test exceeds, named with its figure."""
        over = []
        if self.seconds > self.time_budget:
            over.append(f"{self.seconds:.1f} s > {self.time_budget:g} s")
        if self.rss_growth_mib > MEMORY_BUDGET_MIB:
            over.append(
                f"+{self.rss_growth_mib:.0f} MiB > {MEMORY_BUDGET_MIB:g} MiB"
            )
        return over


def pytest_addoption(parser: pytest.Parser) -> None:
    """Add ``--budget-report`` and ``--budget-json=PATH``.

    The path is its own option, not an optional value of
    ``--budget-report``: an optional value takes the next word, so
    ``--budget-report test/x.py`` would take the test path as the output
    file and run the whole suite.
    """
    group = parser.getgroup("budgets", "per-test time and memory budgets")
    group.addoption(
        "--budget-report",
        dest=_OPTION,
        action="store_true",
        help=(
            "report each test's duration and peak memory against the "
            "budgets in test/support/budgets.py"
        ),
    )
    group.addoption(
        "--budget-json",
        dest=_JSON_OPTION,
        default=None,
        metavar="PATH",
        help="with --budget-report, also write one JSON record per test",
    )


def pytest_configure(config: pytest.Config) -> None:
    """Register the CI-only marker, and the collector when reporting."""
    config.addinivalue_line(
        "markers",
        f"{CI_ONLY_MARKER}(reason): the test cannot fit its time or memory "
        "budget; local gates deselect it and CI runs it "
        "(test/support/budgets.py)",
    )
    if config.getoption(_OPTION):
        config.pluginmanager.register(BudgetCollector(config), "budget-report")


def require_ci_only_reasons(items: list[pytest.Item]) -> None:
    """Refuse a :data:`CI_ONLY_MARKER` mark that does not say why.

    Raises:
        pytest.UsageError: naming every test whose mark has no reason.
    """
    bare = [
        item.nodeid
        for item in items
        for mark in item.iter_markers(CI_ONLY_MARKER)
        if not (
            len(mark.args) == 1
            and isinstance(mark.args[0], str)
            and mark.args[0].strip()
        )
    ]
    if bare:
        raise pytest.UsageError(
            f"@pytest.mark.{CI_ONLY_MARKER} takes one argument, the reason "
            "the test cannot fit its budget (test/support/budgets.py); "
            "missing on: " + ", ".join(bare)
        )


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Refuse a reasonless CI-only mark (:func:`require_ci_only_reasons`).

    It runs before ``-m`` deselects, so a mark is checked in every run,
    including the local ones that skip the test.
    """
    require_ci_only_reasons(items)


class BudgetCollector:
    """Measures each test in its process and reports the run's costs."""

    def __init__(self, config: pytest.Config) -> None:
        self._config = config
        self._seconds: dict[str, float] = {}
        self._costs: list[MeasuredCost] = []

    @pytest.hookimpl(tryfirst=True)
    def pytest_runtest_setup(self, item: pytest.Item) -> None:
        """Note the process's peak before the test's setup runs."""
        item.stash[_START] = peak_rss_since_exec_mib()

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_makereport(
        self, item: pytest.Item, call: pytest.CallInfo[None]
    ) -> Generator[None, pytest.TestReport, pytest.TestReport]:
        """Attach the test's memory figures and tier to its teardown report.

        The teardown report is the last one made, so its figures cover
        setup, call and teardown; ``user_properties`` carry them from an
        xdist worker to the controller.
        """
        report: pytest.TestReport = yield
        start = item.stash.get(_START, None)
        if call.when == "teardown" and start is not None:
            peak = peak_rss_since_exec_mib()
            report.user_properties.extend(
                [
                    (_RSS_KEY, peak - start),
                    (_PEAK_KEY, peak),
                    (
                        _TIER_KEY,
                        item.get_closest_marker("integration") is not None,
                    ),
                    (
                        _CI_ONLY_KEY,
                        item.get_closest_marker(CI_ONLY_MARKER) is not None,
                    ),
                ]
            )
        return report

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        """Sum each test's phase durations and record it at teardown."""
        seconds = self._seconds.pop(report.nodeid, 0.0) + report.duration
        if report.when != "teardown":
            self._seconds[report.nodeid] = seconds
            return
        props = dict(report.user_properties)
        self._costs.append(
            MeasuredCost(
                nodeid=report.nodeid,
                seconds=seconds,
                rss_growth_mib=_number(props.get(_RSS_KEY)),
                rss_peak_mib=_number(props.get(_PEAK_KEY)),
                integration=props.get(_TIER_KEY) is True,
                ci_only=props.get(_CI_ONLY_KEY) is True,
            )
        )

    def pytest_terminal_summary(
        self, terminalreporter: pytest.TerminalReporter
    ) -> None:
        """Print the costs, and write them when a path was given."""
        for line in report_lines(self._costs):
            terminalreporter.write_line(line)
        path = self._config.getoption(_JSON_OPTION)
        if path:
            write_records(self._costs, Path(path))
            terminalreporter.write_line(f"budget report written to {path}")


def _number(value: object) -> float:
    """A figure from ``user_properties``; a test with none measured 0."""
    return float(value) if isinstance(value, int | float) else 0.0


def report_lines(costs: list[MeasuredCost]) -> list[str]:
    """The report: every test over budget, then the costliest under it.

    A ``ci_only`` test is listed apart, with its figures: it is over budget
    by its own account, which is no defect for the run to report.
    """
    over = sorted(
        (c for c in costs if c.over_budget and not c.ci_only),
        key=lambda c: c.seconds,
        reverse=True,
    )
    marked = sorted(
        (c for c in costs if c.ci_only), key=lambda c: c.seconds, reverse=True
    )
    under = [c for c in costs if not c.over_budget and not c.ci_only]
    peak = max(costs, key=lambda c: c.rss_peak_mib, default=None)
    lines = [
        f"==== test budgets: {UNIT_TIME_BUDGET_SECONDS:g} s unit, "
        f"{INTEGRATION_TIME_BUDGET_SECONDS:g} s integration, "
        f"+{MEMORY_BUDGET_MIB:g} MiB (test/support/budgets.py) ====",
        f"{len(costs)} tests measured, {len(over)} over budget"
        " (times stretch under load: confirm one alone with -n 0)",
    ]
    lines.extend(f"OVER  {c.nodeid}: {'; '.join(c.over_budget)}" for c in over)
    lines.extend(
        f"{CI_ONLY_MARKER}  {c.nodeid}: {c.seconds:.1f} s, "
        f"+{c.rss_growth_mib:.0f} MiB"
        for c in marked
    )
    if peak is not None:
        over_worker = (
            f", over the {WORKER_BUDGET_MIB:.0f} MiB a worker is budgeted"
            if peak.rss_peak_mib > WORKER_BUDGET_MIB
            else ""
        )
        lines.append(
            f"highest process peak: {peak.rss_peak_mib:.0f} MiB, "
            f"at the end of {peak.nodeid}{over_worker}"
        )
    lines.append(f"slowest {REPORT_TOP} under budget:")
    lines.extend(
        f"  {c.seconds:7.2f} s  {c.nodeid}"
        for c in sorted(under, key=lambda c: c.seconds, reverse=True)[
            :REPORT_TOP
        ]
    )
    lines.append(f"largest {REPORT_TOP} peak rises under budget:")
    lines.extend(
        f"  {c.rss_growth_mib:7.0f} MiB  {c.nodeid}"
        for c in sorted(under, key=lambda c: c.rss_growth_mib, reverse=True)[
            :REPORT_TOP
        ]
    )
    return lines


def write_records(costs: list[MeasuredCost], path: Path) -> None:
    """Write one JSON record per test to *path*, one per line."""
    path.write_text(
        "".join(json.dumps(asdict(c)) + "\n" for c in costs),
        encoding="utf-8",
    )
