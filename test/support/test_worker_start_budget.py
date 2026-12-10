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

"""The worker-start ceiling, the budget report's one failing check (TB-14-015).

Each test process's peak resident set when its first test's setup begins is
what collecting the run cost it.  ``test/support/budgets.py`` names each
process's figure and fails a run in which one exceeds
``WORKER_START_BUDGET_MIB``.
"""

import json
import re
import shlex

import pytest

from test.support.budget_runs import (
    SELECT_PLACEHOLDER,
    ci_test_job,
    ci_test_step,
    run_budget_session,
)
from test.support.budgets import (
    WORKER_START_BUDGET_MIB,
    starts_over_budget,
    worker_start_lines,
)

pytest_plugins = ["pytester"]

#: Four light tests, so that each of two xdist workers runs at least one.
_TESTS = "".join(f"def test_{n}() -> None:\n    pass\n\n\n" for n in range(4))

#: Lowers the ceiling in the child session below any interpreter's start.
_LOWERED_CEILING = """
import test.support.budgets as budgets

budgets.WORKER_START_BUDGET_MIB = 1.0
"""


def _run(
    pytester: pytest.Pytester,
    monkeypatch: pytest.MonkeyPatch,
    workers: str,
    *,
    lowered: bool,
    tests: str = _TESTS,
    extra: tuple[str, ...] = (),
) -> pytest.RunResult:
    pytester.makepyfile(test_light=tests)
    if lowered:
        pytester.makeconftest(_LOWERED_CEILING)
    return run_budget_session(
        pytester,
        monkeypatch,
        "--budget-report",
        "-p",
        "no:cacheprovider",
        "-n",
        workers,
        *extra,
    )


def _starts_reported(result: pytest.RunResult) -> dict[str, float]:
    """Each process's starting peak as the report's list prints it."""
    return {
        match["process"]: float(match["peak"])
        for match in re.finditer(
            r"^ +(?P<peak>\d+) MiB  (?P<process>\S+ \(pid \d+\))$",
            result.stdout.str(),
            re.MULTILINE,
        )
    }


def test_the_report_names_each_process_highest_first() -> None:
    lines = worker_start_lines({"gw0 (pid 1)": 300.0, "gw1 (pid 2)": 310.0})
    assert lines == [
        f"test process starting peaks (ceiling {WORKER_START_BUDGET_MIB:g} MiB):",
        "      310 MiB  gw1 (pid 2)",
        "      300 MiB  gw0 (pid 1)",
    ]


def test_a_run_that_measured_no_process_reports_no_start() -> None:
    assert worker_start_lines({}) == []


def test_a_start_at_the_ceiling_is_within_it() -> None:
    at = {"main (pid 1)": WORKER_START_BUDGET_MIB}
    assert starts_over_budget(at) == {}
    over = {"main (pid 1)": WORKER_START_BUDGET_MIB + 1}
    assert starts_over_budget(over) == over


def test_every_process_over_the_ceiling_is_named_before_the_list() -> None:
    peak = WORKER_START_BUDGET_MIB + 50
    lines = worker_start_lines(
        {"gw0 (pid 1)": peak, "gw1 (pid 2)": peak + 10, "gw2 (pid 3)": 1.0}
    )
    ceiling = f"{WORKER_START_BUDGET_MIB:g} MiB worker-start ceiling"
    assert lines[:3] == [
        f"OVER START  gw1 (pid 2): started at {peak + 10:.0f} MiB > {ceiling}",
        f"OVER START  gw0 (pid 1): started at {peak:.0f} MiB > {ceiling}",
        f"2 test process(es) started over the {WORKER_START_BUDGET_MIB:g} "
        "MiB ceiling, so this run fails "
        "(WORKER_START_BUDGET_MIB, test/support/budgets.py, TB-14-015)",
    ]
    assert lines[3].startswith("test process starting peaks")
    assert len(lines) == 7


@pytest.mark.spec("TB-14-015")
@pytest.mark.parametrize(
    ("workers", "processes"),
    [("0", ["main"]), ("2", ["gw0", "gw1"])],
    ids=["one process", "xdist"],
)
def test_the_report_names_each_test_process_starting_peak(
    pytester: pytest.Pytester,
    monkeypatch: pytest.MonkeyPatch,
    workers: str,
    processes: list[str],
) -> None:
    """AC-1: under xdist the figures reach the controller from each worker.

    Each process is looked for on its own: the report lists them highest
    peak first, which no run can predict.
    """
    result = _run(pytester, monkeypatch, workers, lowered=False)
    assert result.ret == pytest.ExitCode.OK
    result.stdout.fnmatch_lines(
        [
            f"test process starting peaks (ceiling {WORKER_START_BUDGET_MIB:g} MiB):"
        ]
    )
    for name in processes:
        result.stdout.fnmatch_lines([f"* MiB  {name} (pid *)"])
    assert "OVER START" not in result.stdout.str()


@pytest.mark.spec("TB-14-015")
@pytest.mark.parametrize(
    ("workers", "processes"),
    [("0", ["main"]), ("2", ["gw0", "gw1"])],
    ids=["one process", "xdist"],
)
def test_a_start_over_a_lowered_ceiling_fails_the_run_naming_both(
    pytester: pytest.Pytester,
    monkeypatch: pytest.MonkeyPatch,
    workers: str,
    processes: list[str],
) -> None:
    """AC-2: every test passes, and the run still exits non-zero, naming
    every process over the ceiling and the ceiling."""
    result = _run(pytester, monkeypatch, workers, lowered=True)
    result.assert_outcomes(passed=4)
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    for name in processes:
        result.stdout.fnmatch_lines(
            [
                f"OVER START  {name} (pid *): started at * MiB > 1 MiB "
                "worker-start ceiling"
            ]
        )
    result.stdout.fnmatch_lines(
        [
            f"{len(processes)} test process(es) started over the 1 MiB "
            "ceiling, so this run fails*"
        ]
    )


@pytest.mark.spec("TB-14-015")
def test_a_process_start_is_its_first_test_s_not_a_later_one(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A later test starts after an earlier one's peak, so only the first
    test's figure is what collecting the run cost the process."""
    tests = (
        "def test_a_heavy() -> None:\n"
        "    block = bytearray(128 * 1024 * 1024)\n"
        "    block[::4096] = b'x' * len(block[::4096])\n\n\n"
        "def test_b_light() -> None:\n"
        "    pass\n"
    )
    json_path = pytester.path / "b.json"
    result = _run(
        pytester,
        monkeypatch,
        "0",
        lowered=False,
        tests=tests,
        extra=(f"--budget-json={json_path}",),
    )
    result.assert_outcomes(passed=2)
    ((process, start),) = _starts_reported(result).items()
    assert process.startswith("main (pid ")
    records = {
        r["nodeid"].rpartition("::")[2]: r
        for r in map(json.loads, json_path.read_text().splitlines())
    }
    assert start < records["test_a_heavy"]["rss_peak_mib"] - 100


@pytest.mark.spec("TB-14-015")
def test_a_restarted_worker_reports_its_own_start(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A worker killed in its first test still delivers that start, on the
    setup report, and its replacement, a new process, reports its own."""
    tests = (
        "import os\n\n\n"
        "def test_a_kills_its_worker() -> None:\n"
        "    os._exit(1)\n\n\n"
        "def test_b_light() -> None:\n"
        "    pass\n"
    )
    result = _run(
        pytester,
        monkeypatch,
        "1",
        lowered=False,
        tests=tests,
        extra=("--max-worker-restart=1",),
    )
    result.assert_outcomes(passed=1, failed=1)
    starts = _starts_reported(result)
    assert len(starts) == 2, starts
    pids = {process.rpartition("(pid ")[2] for process in starts}
    assert len(pids) == 2, starts


def test_an_interrupted_run_over_the_ceiling_keeps_its_own_status(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ceiling turns a pass into a failure and leaves any other status
    alone: an interrupted run still says it was interrupted."""
    result = _run(
        pytester,
        monkeypatch,
        "0",
        lowered=True,
        tests=(
            "import pytest\n\n"
            "def test_x() -> None:\n"
            '    pytest.exit("stop", returncode=pytest.ExitCode.INTERRUPTED)\n'
        ),
    )
    assert result.ret == pytest.ExitCode.INTERRUPTED
    result.stdout.fnmatch_lines(["OVER START  main (pid *)*"])


def test_a_run_with_no_test_is_not_judged(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No test ran, so no process has a starting peak to judge."""
    result = _run(pytester, monkeypatch, "0", lowered=True, tests="")
    assert result.ret == pytest.ExitCode.NO_TESTS_COLLECTED
    assert "starting peaks" not in result.stdout.str()


@pytest.mark.spec("TB-14-015")
def test_every_ci_test_part_passes_budget_report() -> None:
    """Without ``--budget-report`` the collector is not registered, so the
    ceiling is never judged.  Read each part's command as it runs: the one
    pytest step with the part's ``select`` substituted."""
    step = ci_test_step()
    assert "if" not in step, "a conditional step can skip a part's check"
    parts = ci_test_job()["strategy"]["matrix"]["include"]
    assert parts, "the test job has no parts"
    for part in parts:
        run = str(step["run"]).replace(SELECT_PLACEHOLDER, part["select"])
        assert "--budget-report" in shlex.split(run), (
            f"part {part['part']!r} runs without --budget-report: {run}"
        )
