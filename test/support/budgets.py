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

**What fails.**  The report is advisory, but for one figure: each test
process's *starting peak*, its peak resident set when its first test's
setup begins.  That is what collecting the run cost the process, the
Vultron models built at import included, and unlike a test's time it does
not vary with load.  A run whose process started above
:data:`WORKER_START_BUDGET_MIB` exits non-zero (TB-14-015), so a regression
that brings back per-class copies of the nested models turns CI red
(ADR-0233).

A test over budget is a defect to fix: share its setup, render once, call
in process instead of spawning.  Only a test that still cannot fit is marked
:data:`CI_ONLY_MARKER`, with its reason, so that local gates skip it and CI
runs it (``notes/testing-pitfalls.md`` § "Each Test Fits a Time and Memory
Budget").
"""

import json
import os
from collections.abc import Generator, Mapping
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
#: names it on its own line.  Holding each parsed corpus tree for one test
#: module, not the session, brought it to 1,445-1,459 MiB in three runs
#: (#6944).
MEMORY_BUDGET_MIB: Final = 512.0

#: The memory each xdist worker is budgeted, in MiB.
WORKER_BUDGET_MIB: Final = WORKER_MEMORY_BYTES / (1024 * 1024)

#: The most a test process's peak resident set may be when its first
#: test's setup begins, in MiB (TB-14-015): what collecting the run cost
#: it, the models built at import included (ADR-0233).  The one figure
#: the report fails a run on, since it does not vary with load.
#:
#: Measured 2026-12-10, after #6972 (PR #7311).  CI's run on PR #7319,
#: four xdist workers a part: ``core`` workers started at 568-608 MiB,
#: ``arch`` 576-578, ``rest`` 522-523, ``meta`` 464-465; one ``core``
#: worker read 40 MiB above its siblings, so the figure varies a little
#: by worker.  Each part's selection collected in one process
#: (``-n 0 -m ""``, one test run) in a 16-CPU devcontainer read close
#: to CI's: 571, 568, 510, 443.  The same local runs before #7311,
#: each nested model compiled again in every class that holds it, started
#: at 796 (``core``), 1,174 (``arch``) and 1,051 (``meta``).  The ceiling
#: leaves the highest CI worker about 140 MiB, room for a few added types
#: and the spread between workers, and stays under every pre-#7311
#: figure, so that regression fails every part measured before it.
#: It is a part's ceiling: a run over the whole suite collects every
#: part in one process, started at 889 MiB locally, and fails by design.
#:
#: Raise it on purpose, with a new measurement here, when the vocabulary
#: or a part's tests grow; a rise nobody meant is the regression it is
#: for.
WORKER_START_BUDGET_MIB: Final = 750.0

#: Marks a test that cannot fit its budget: the default run and the local
#: gate deselect it, and CI's test parts, which run with ``-m ""``, run it.
#: It takes the reason, as its one argument or as ``reason=``; a test whose
#: mark has none fails when it runs, which every CI run makes it do.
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
_START_PEAK_KEY = "budget_process_start_peak_mib"
_PROCESS_KEY = "budget_process"
_FIRST_IN_PROCESS = pytest.StashKey[bool]()
_DESELECTED = pytest.StashKey[int]()
_DESELECTED_OUTPUT = "budget_ci_only_deselected"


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
    #: Its process died before the test ended, so its figures are partial.
    crashed: bool = False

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
        help="write one JSON record per test to PATH (implies --budget-report)",
    )


def pytest_configure(config: pytest.Config) -> None:
    """Register the CI-only marker, and the collector when reporting.

    Raises:
        pytest.UsageError: when ``--budget-json`` names a file in a
            directory that does not exist, which would otherwise fail only
            after the whole run.
    """
    config.addinivalue_line(
        "markers",
        f"{CI_ONLY_MARKER}(reason): the test cannot fit its time or memory "
        "budget; local gates deselect it and CI runs it "
        "(test/support/budgets.py)",
    )
    config.stash[_DESELECTED] = 0
    path = config.getoption(_JSON_OPTION)
    if path and not Path(path).parent.is_dir():
        raise pytest.UsageError(
            f"--budget-json={path}: no directory {Path(path).parent}"
        )
    if config.getoption(_OPTION) or path:
        config.pluginmanager.register(BudgetCollector(config), "budget-report")


def ci_only_reason(item: pytest.Item) -> str | None:
    """The reason on *item*'s :data:`CI_ONLY_MARKER` mark, ``None`` without.

    Raises:
        ValueError: when the mark names no reason, or a blank one.
    """
    mark = item.get_closest_marker(CI_ONLY_MARKER)
    if mark is None:
        return None
    reason = mark.kwargs.get("reason", mark.args[0] if mark.args else None)
    extra = len(mark.args) + len(mark.kwargs) != 1
    if extra or not isinstance(reason, str) or not reason.strip():
        raise ValueError(
            f"@pytest.mark.{CI_ONLY_MARKER} takes one argument, the reason "
            "the test cannot fit its budget (test/support/budgets.py), as "
            f"ci_only('why') or ci_only(reason='why'); {item.nodeid} has "
            f"{mark.args!r} {mark.kwargs!r}"
        )
    return reason


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item: pytest.Item) -> None:
    """Fail a test whose CI-only mark gives no reason (:func:`ci_only_reason`).

    Checked when the test runs rather than at collection: a usage error
    raised while an xdist worker collects ends the run with an internal
    error that hides the message. Every CI run runs every ``ci_only`` test,
    so none goes unchecked.
    """
    try:
        ci_only_reason(item)
    except ValueError as exc:
        pytest.fail(str(exc), pytrace=False)


def pytest_deselected(items: list[pytest.Item]) -> None:
    """Count the CI-only tests ``-m`` left out of this process's run."""
    for item in items:
        if item.get_closest_marker(CI_ONLY_MARKER) is not None:
            item.config.stash[_DESELECTED] += 1


def pytest_collection_finish(session: pytest.Session) -> None:
    """Hand an xdist worker's deselected CI-only count to the controller."""
    output = getattr(session.config, "workeroutput", None)
    if output is not None:
        output[_DESELECTED_OUTPUT] = session.config.stash[_DESELECTED]


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node: object, error: object) -> None:
    """Take a finished xdist worker's deselected CI-only count as the run's.

    Every worker collects the whole selection, so each reports the same
    count: the largest is the run's, and a sum would count it once a worker.
    """
    output = getattr(node, "workeroutput", {})
    config: pytest.Config = node.config  # type: ignore[attr-defined]
    config.stash[_DESELECTED] = max(
        config.stash[_DESELECTED], int(output.get(_DESELECTED_OUTPUT, 0))
    )


def _only_ci_only_left_out(config: pytest.Config, exitstatus: int) -> bool:
    """Nothing ran because every test the run selected was CI-only."""
    return (
        exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED
        and config.stash[_DESELECTED] > 0
    )


def pytest_terminal_summary(
    terminalreporter: pytest.TerminalReporter,
    exitstatus: int,
    config: pytest.Config,
) -> None:
    """Say why a run of only CI-only tests ran nothing."""
    if _only_ci_only_left_out(config, exitstatus):
        terminalreporter.write_line(
            f"every selected test is {CI_ONLY_MARKER} "
            f"({config.stash[_DESELECTED]} deselected): CI runs them, and "
            '-m "" runs them here'
        )


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """A run whose every selected test is CI-only passes, as one with none.

    Without this a gate whose selected files hold only ``ci_only`` tests
    would exit 5 and read red, where an empty selection exits 0
    (PAD-18-003).
    """
    if _only_ci_only_left_out(session.config, exitstatus):
        session.exitstatus = pytest.ExitCode.OK


class BudgetCollector:
    """Measures each test in its process and reports the run's costs."""

    def __init__(self, config: pytest.Config) -> None:
        self._config = config
        self._seconds: dict[str, float] = {}
        self._costs: list[MeasuredCost] = []
        self._starts: dict[str, float] = {}
        self._measured_first = False

    @property
    def costs(self) -> list[MeasuredCost]:
        """The costs recorded so far, in report order."""
        return list(self._costs)

    @property
    def starts(self) -> dict[str, float]:
        """Each test process's starting peak in MiB, by :func:`process_name`."""
        return dict(self._starts)

    @pytest.hookimpl(tryfirst=True)
    def pytest_runtest_setup(self, item: pytest.Item) -> None:
        """Note the process's peak before the test's setup runs.

        The first test's figure is the process's starting peak: nothing the
        run's tests did is in it yet.
        """
        item.stash[_START] = peak_rss_since_exec_mib()
        if not self._measured_first:
            self._measured_first = True
            item.stash[_FIRST_IN_PROCESS] = True

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_makereport(
        self, item: pytest.Item, call: pytest.CallInfo[None]
    ) -> Generator[None, pytest.TestReport, pytest.TestReport]:
        """Attach the test's memory figures and tier to its teardown report.

        The teardown report is the last one made, so its figures cover
        setup, call and teardown; ``user_properties`` carry them from an
        xdist worker to the controller.  The process's first test also
        carries the process's starting peak, on its setup report, which
        reaches the controller even when the test then kills its worker.
        """
        report: pytest.TestReport = yield
        start = item.stash.get(_START, None)
        if (
            call.when == "setup"
            and start is not None
            and item.stash.get(_FIRST_IN_PROCESS, False)
        ):
            report.user_properties.extend(
                [
                    (_START_PEAK_KEY, start),
                    (_PROCESS_KEY, process_name(item.config)),
                ]
            )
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
        """Sum each test's phase durations and record it at teardown.

        A test whose xdist worker died has no teardown report: xdist sends
        one report of its own for it (``when`` is ``"???"``), and the test
        is recorded there as crashed, since it is the test a memory budget
        most needs to name.
        """
        seconds = self._seconds.pop(report.nodeid, 0.0) + report.duration
        props = dict(report.user_properties)
        process = props.get(_PROCESS_KEY)
        if isinstance(process, str):
            self._starts[process] = _number(props.get(_START_PEAK_KEY))
        if report.when in ("setup", "call"):
            self._seconds[report.nodeid] = seconds
            return
        self._costs.append(
            MeasuredCost(
                nodeid=report.nodeid,
                seconds=seconds,
                rss_growth_mib=_number(props.get(_RSS_KEY)),
                rss_peak_mib=_number(props.get(_PEAK_KEY)),
                integration=props.get(_TIER_KEY) is True,
                ci_only=props.get(_CI_ONLY_KEY) is True,
                crashed=report.when != "teardown",
            )
        )

    def pytest_terminal_summary(
        self, terminalreporter: pytest.TerminalReporter
    ) -> None:
        """Print the costs and starting peaks, and write the costs when a
        path was given."""
        for line in report_lines(self._costs):
            terminalreporter.write_line(line)
        for line in worker_start_lines(self._starts):
            terminalreporter.write_line(
                line, red=line.startswith(_START_OVER_PREFIX)
            )
        path = self._config.getoption(_JSON_OPTION)
        if path:
            write_records(self._costs, Path(path))
            terminalreporter.write_line(f"budget report written to {path}")

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        """Fail a passing run whose test process started over the ceiling.

        A run that is not passing keeps its own status.  An xdist worker
        judges only its own start, and the controller reads no status but
        an interrupt from it, so the controller's verdict is the run's.
        """
        if (
            starts_over_budget(self._starts)
            and session.exitstatus == pytest.ExitCode.OK
        ):
            session.exitstatus = pytest.ExitCode.TESTS_FAILED


def process_name(config: pytest.Config) -> str:
    """Names this test process in the report: its xdist worker id, or
    ``main`` without xdist, with its pid, which a restarted worker changes."""
    workerinput = getattr(config, "workerinput", None)
    worker = "main" if workerinput is None else str(workerinput["workerid"])
    return f"{worker} (pid {os.getpid()})"


_START_OVER_PREFIX = "OVER START"


def starts_over_budget(starts: Mapping[str, float]) -> dict[str, float]:
    """Each process whose starting peak exceeds :data:`WORKER_START_BUDGET_MIB`."""
    return {
        process: peak
        for process, peak in starts.items()
        if peak > WORKER_START_BUDGET_MIB
    }


def worker_start_lines(starts: Mapping[str, float]) -> list[str]:
    """Each test process's starting peak, every one over the ceiling first.

    A run with no test process measured (nothing ran) prints nothing.
    """
    if not starts:
        return []
    by_peak = sorted(starts.items(), key=lambda p: p[1], reverse=True)
    over = starts_over_budget(starts)
    lines = [
        f"{_START_OVER_PREFIX}  {process}: started at {peak:.0f} MiB > "
        f"{WORKER_START_BUDGET_MIB:g} MiB worker-start ceiling"
        for process, peak in by_peak
        if process in over
    ]
    if over:
        lines.append(
            f"{len(over)} test process(es) started over the "
            f"{WORKER_START_BUDGET_MIB:g} MiB ceiling, so this run fails "
            "(WORKER_START_BUDGET_MIB, test/support/budgets.py, TB-14-015)"
        )
    lines.append(
        f"test process starting peaks (ceiling {WORKER_START_BUDGET_MIB:g} MiB):"
    )
    lines.extend(f"  {peak:7.0f} MiB  {process}" for process, peak in by_peak)
    return lines


def _number(value: object) -> float:
    """A figure from ``user_properties``; a test with none measured 0."""
    return float(value) if isinstance(value, int | float) else 0.0


def report_lines(costs: list[MeasuredCost]) -> list[str]:
    """The report: every test over budget, then the costliest under it.

    A ``ci_only`` test is listed apart, with its figures: it is over budget
    by its own account, which is no defect for the run to report.
    """
    over = sorted(
        (
            c
            for c in costs
            if c.over_budget and not c.ci_only and not c.crashed
        ),
        key=lambda c: c.seconds,
        reverse=True,
    )
    marked = sorted(
        (c for c in costs if c.ci_only), key=lambda c: c.seconds, reverse=True
    )
    under = [
        c
        for c in costs
        if not c.over_budget and not c.ci_only and not c.crashed
    ]
    peak = max(costs, key=lambda c: c.rss_peak_mib, default=None)
    lines = [
        f"==== test budgets: {UNIT_TIME_BUDGET_SECONDS:g} s unit, "
        f"{INTEGRATION_TIME_BUDGET_SECONDS:g} s integration, "
        f"+{MEMORY_BUDGET_MIB:g} MiB (test/support/budgets.py) ====",
        f"{len(costs)} tests measured, {len(over)} over budget, "
        f"{sum(c.crashed for c in costs)} crashed"
        " (times stretch under load: confirm one alone with -n 0)",
    ]
    lines.extend(
        f"CRASHED  {c.nodeid}: its process died after {c.seconds:.1f} s"
        for c in costs
        if c.crashed
    )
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
