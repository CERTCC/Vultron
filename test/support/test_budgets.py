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

"""The budget report and the CI-only tier (#6855, ``test/support/budgets.py``)."""

import json
import shlex
import tomllib
from pathlib import Path
from typing import Any, cast

import pytest

from test.ci._workflows import REPO_ROOT, WORKFLOWS_DIR, load_workflow
from test.conftest import INTEGRATION_TIMEOUT_SECONDS
from test.support.budgets import (
    CI_ONLY_MARKER,
    INTEGRATION_TIME_BUDGET_SECONDS,
    MEMORY_BUDGET_MIB,
    UNIT_TIME_BUDGET_SECONDS,
    WORKER_BUDGET_MIB,
    BudgetCollector,
    MeasuredCost,
    report_lines,
    write_records,
)
from test.support.child_env import child_env
from vultron.metadata.planning.targeted_tests import GATE_MARKERS

pytest_plugins = ["pytester"]

#: One test in each tier: plain, integration, CI-only.
_TIERS_MODULE = """
import pytest

def test_plain() -> None:
    pass

@pytest.mark.integration
def test_integration() -> None:
    pass

@pytest.mark.ci_only("too slow for a local gate")
def test_ci_only() -> None:
    pass
"""


def _cost(
    seconds: float = 0.0, rss: float = 0.0, *, integration: bool = False
) -> MeasuredCost:
    return MeasuredCost("t.py::test_x", seconds, rss, 1000.0, integration)


def _pyproject() -> dict[str, object]:
    return tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())


def _ini() -> dict[str, object]:
    tool = _pyproject()["tool"]
    assert isinstance(tool, dict)
    ini: dict[str, object] = tool["pytest"]["ini_options"]
    return ini


@pytest.mark.spec("TB-14-012")
def test_each_time_budget_is_half_its_tiers_timeout() -> None:
    """A test within budget survives a twofold stretch under load."""
    assert float(str(_ini()["timeout"])) / 2 == UNIT_TIME_BUDGET_SECONDS
    assert INTEGRATION_TIME_BUDGET_SECONDS == INTEGRATION_TIMEOUT_SECONDS / 2


def test_a_test_within_its_budgets_is_not_over() -> None:
    assert _cost(UNIT_TIME_BUDGET_SECONDS, MEMORY_BUDGET_MIB).over_budget == []


@pytest.mark.spec("TB-14-012")
@pytest.mark.parametrize(
    ("cost", "named"),
    [
        (
            _cost(UNIT_TIME_BUDGET_SECONDS + 1),
            f" > {UNIT_TIME_BUDGET_SECONDS:g} s",
        ),
        (
            _cost(INTEGRATION_TIME_BUDGET_SECONDS + 1, integration=True),
            f" > {INTEGRATION_TIME_BUDGET_SECONDS:g} s",
        ),
        (_cost(rss=MEMORY_BUDGET_MIB + 1), " MiB > "),
    ],
    ids=["unit time", "integration time", "memory"],
)
def test_each_budget_is_judged_on_its_own(
    cost: MeasuredCost, named: str
) -> None:
    over = cost.over_budget
    assert len(over) == 1
    assert named in over[0]


def test_an_integration_test_has_the_longer_time_budget() -> None:
    seconds = UNIT_TIME_BUDGET_SECONDS + 1
    assert _cost(seconds).over_budget
    assert not _cost(seconds, integration=True).over_budget


@pytest.mark.spec("TB-14-012")
def test_the_report_names_each_test_over_budget_first() -> None:
    slow = MeasuredCost("t.py::test_slow", UNIT_TIME_BUDGET_SECONDS * 2, 0, 9)
    quick = MeasuredCost("t.py::test_quick", 0.01, 0, 700)
    lines = report_lines([quick, slow])
    assert lines[1].startswith("2 tests measured, 1 over budget")
    assert lines[2].startswith("OVER  t.py::test_slow: ")
    assert lines[3] == (
        "highest process peak: 700 MiB, at the end of t.py::test_quick"
    )
    assert not any(
        line.startswith("OVER") and "quick" in line for line in lines
    )
    assert any("test_quick" in line for line in lines[4:])


def test_a_peak_over_the_worker_budget_is_named() -> None:
    hungry = MeasuredCost("t.py::test_x", 0.0, 0.0, WORKER_BUDGET_MIB + 1)
    (line,) = [
        line for line in report_lines([hungry]) if line.startswith("highest")
    ]
    assert line.endswith(
        f"over the {WORKER_BUDGET_MIB:.0f} MiB a worker is budgeted"
    )


@pytest.mark.spec("TB-14-012")
def test_the_memory_budget_is_a_third_of_a_workers() -> None:
    assert MEMORY_BUDGET_MIB == WORKER_BUDGET_MIB / 3


def test_a_ci_only_test_is_listed_apart_from_the_tests_over_budget() -> None:
    marked = MeasuredCost(
        "t.py::test_heavy", UNIT_TIME_BUDGET_SECONDS * 9, 0, 0, ci_only=True
    )
    lines = report_lines([marked])
    assert lines[1].startswith("1 tests measured, 0 over budget")
    assert (
        lines[2]
        == f"ci_only  t.py::test_heavy: {marked.seconds:.1f} s, +0 MiB"
    )
    assert not any(line.startswith("OVER") for line in lines)
    assert not any(
        line.startswith("  ") and "test_heavy" in line for line in lines
    )


def test_an_empty_run_reports_no_peak() -> None:
    lines = report_lines([])
    assert lines[1].startswith("0 tests measured, 0 over budget, 0 crashed")
    assert not any(line.startswith("highest") for line in lines)


def test_the_records_round_trip_as_json_lines(tmp_path: Path) -> None:
    path = tmp_path / "budgets.json"
    write_records([_cost(1.5, 2.0, integration=True)], path)
    (record,) = [json.loads(line) for line in path.read_text().splitlines()]
    assert record == {
        "nodeid": "t.py::test_x",
        "seconds": 1.5,
        "rss_growth_mib": 2.0,
        "rss_peak_mib": 1000.0,
        "integration": True,
        "ci_only": False,
        "crashed": False,
    }


@pytest.mark.spec("TB-14-012")
@pytest.mark.parametrize("workers", ["0", "2"], ids=["one process", "xdist"])
def test_the_report_measures_each_test_of_a_run(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, workers: str
) -> None:
    """Each test's peak rise and tier are its own, read in a fresh process,
    and reach the report from an xdist worker too.

    The child holds 64 MiB, well under the budget, so this test does not
    itself cost what it checks for; that a figure over the budget is named
    is :func:`test_the_report_names_each_test_over_budget_first`'s.  A
    skipped test still records.  The measuring hook runs before the skip, so
    its rise is the few KiB the skip itself allocates, not exactly 0.
    """
    pytester.makepyfile(
        test_heavy="""
        import pytest

        def test_light() -> None:
            pass

        @pytest.mark.integration
        def test_tiered() -> None:
            pass

        @pytest.mark.ci_only(reason="measured apart")
        def test_marked() -> None:
            pass

        @pytest.mark.skip(reason="never set up")
        def test_skipped() -> None:
            pass

        def test_heavy() -> None:
            block = bytearray(64 * 1024 * 1024)
            block[::4096] = b"x" * len(block[::4096])
        """
    )
    monkeypatch.setenv("PYTHONPATH", child_env()["PYTHONPATH"])
    json_path = pytester.path / "b.json"
    result = pytester.runpytest_subprocess(
        "-p",
        "test.support.budgets",
        "--budget-report",
        f"--budget-json={json_path}",
        "-p",
        "no:cacheprovider",
        "-n",
        workers,
    )
    result.assert_outcomes(passed=4, skipped=1)
    result.stdout.fnmatch_lines(
        [
            "*test budgets*",
            "5 tests measured, 0 over budget, 0 crashed*",
            "ci_only  *test_marked*",
        ]
    )
    records = {
        r["nodeid"].rpartition("::")[2]: r
        for r in map(json.loads, json_path.read_text().splitlines())
    }
    assert records["test_heavy"]["rss_growth_mib"] >= 60
    assert records["test_light"]["rss_growth_mib"] < 60
    assert records["test_heavy"]["rss_peak_mib"] >= 60
    assert records["test_light"]["seconds"] < UNIT_TIME_BUDGET_SECONDS
    assert records["test_heavy"]["integration"] is False
    assert records["test_tiered"]["integration"] is True
    assert records["test_marked"]["ci_only"] is True
    assert records["test_skipped"]["rss_growth_mib"] < 1
    assert records["test_light"]["ci_only"] is False


def test_a_test_with_no_start_figure_records_no_memory(
    pytester: pytest.Pytester,
) -> None:
    """A test whose setup the measuring hook never saw gets no memory figures.

    That happens when another plugin's setup hook ends the test before the
    collector's runs; its teardown report then carries no figures, and the
    record reads 0 rather than a rise from an unknown start.
    """
    collector = BudgetCollector(pytester.parseconfig())
    item = pytester.getitem("def test_func() -> None:\n    pass\n")
    report = pytest.TestReport(
        item.nodeid, item.location, {}, "passed", None, "teardown"
    )
    call = cast(Any, type("Call", (), {"when": "teardown"})())
    hook = collector.pytest_runtest_makereport(item, call)
    next(hook)
    with pytest.raises(StopIteration) as done:
        hook.send(report)
    assert done.value.value is report
    assert report.user_properties == []
    collector.pytest_runtest_logreport(report)
    (cost,) = collector.costs
    assert (cost.rss_growth_mib, cost.rss_peak_mib) == (0.0, 0.0)


def test_without_the_option_nothing_is_reported(
    pytester: pytest.Pytester,
) -> None:
    pytester.makepyfile(test_one="def test_one() -> None:\n    pass\n")
    result = pytester.runpytest("-p", "test.support.budgets")
    result.assert_outcomes(passed=1)
    assert "test budgets" not in result.stdout.str()


@pytest.mark.spec("TB-14-012")
@pytest.mark.parametrize(
    ("mark", "workers"),
    [
        ("@pytest.mark.ci_only", "0"),
        ('@pytest.mark.ci_only("")', "0"),
        ("@pytest.mark.ci_only(3)", "0"),
        ('@pytest.mark.ci_only("why", reason="twice")', "0"),
        ("@pytest.mark.ci_only", "2"),
    ],
    ids=["bare", "empty", "not a string", "two reasons", "bare under xdist"],
)
def test_a_ci_only_test_without_one_reason_fails_naming_it(
    pytester: pytest.Pytester,
    monkeypatch: pytest.MonkeyPatch,
    mark: str,
    workers: str,
) -> None:
    """An error when it runs, under xdist too: a usage error raised while a
    worker collects ends the run as an internal error, message unseen."""
    pytester.makepyfile(
        test_bare=f"import pytest\n\n{mark}\ndef test_x() -> None:\n    pass\n"
    )
    monkeypatch.setenv("PYTHONPATH", child_env()["PYTHONPATH"])
    result = pytester.runpytest_subprocess(
        "-p", "test.support.budgets", "-m", "", "-n", workers
    )
    result.assert_outcomes(errors=1)
    result.stdout.fnmatch_lines(["*ci_only takes one argument*test_x*"])


def test_a_reason_given_by_keyword_is_accepted(
    pytester: pytest.Pytester,
) -> None:
    pytester.makepyfile(
        test_kw=(
            "import pytest\n\n"
            '@pytest.mark.ci_only(reason="too slow")\n'
            "def test_x() -> None:\n    pass\n"
        )
    )
    result = pytester.runpytest("-p", "test.support.budgets", "-m", "")
    result.assert_outcomes(passed=1)


@pytest.mark.spec("TB-14-013")
@pytest.mark.parametrize("workers", ["0", "2"], ids=["one process", "xdist"])
def test_a_run_whose_every_selected_test_is_ci_only_passes(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, workers: str
) -> None:
    """A gate selecting only ``ci_only`` tests exits 0, not 5, and says why,
    as an empty selection does (PAD-18-003)."""
    pytester.makepyfile(
        test_heavy=(
            "import pytest\n\n"
            '@pytest.mark.ci_only("heavy")\n'
            "def test_x() -> None:\n    pass\n"
        )
    )
    monkeypatch.setenv("PYTHONPATH", child_env()["PYTHONPATH"])
    result = pytester.runpytest_subprocess(
        "-p", "test.support.budgets", "-m", GATE_MARKERS, "-n", workers
    )
    assert result.ret == pytest.ExitCode.OK
    result.stdout.fnmatch_lines(
        ["every selected test is ci_only (1 deselected)*"]
    )


def test_a_run_that_selects_nothing_else_still_exits_5(
    pytester: pytest.Pytester,
) -> None:
    """Only a CI-only deselection is excused: an empty run stays exit 5."""
    pytester.makepyfile(
        test_tiered=(
            "import pytest\n\n"
            "@pytest.mark.integration\n"
            "def test_x() -> None:\n    pass\n"
        )
    )
    result = pytester.runpytest(
        "-p", "test.support.budgets", "-m", "not integration"
    )
    assert result.ret == pytest.ExitCode.NO_TESTS_COLLECTED


def test_budget_json_alone_turns_the_report_on(
    pytester: pytest.Pytester,
) -> None:
    pytester.makepyfile(test_one="def test_one() -> None:\n    pass\n")
    path = pytester.path / "b.json"
    result = pytester.runpytest(
        "-p", "test.support.budgets", f"--budget-json={path}"
    )
    result.assert_outcomes(passed=1)
    result.stdout.fnmatch_lines(["*test budgets*"])
    assert path.read_text().count("\n") == 1


def test_a_budget_json_path_in_no_directory_is_a_usage_error(
    pytester: pytest.Pytester,
) -> None:
    pytester.makepyfile(test_one="def test_one() -> None:\n    pass\n")
    missing = pytester.path / "no-such-dir" / "b.json"
    result = pytester.runpytest(
        "-p", "test.support.budgets", f"--budget-json={missing}"
    )
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(["*--budget-json=*no directory*"])


def test_a_crashed_test_is_recorded_and_named(
    pytester: pytest.Pytester,
) -> None:
    """xdist reports a test whose worker died once, with ``when="???"``; the
    report names it rather than dropping it."""
    collector = BudgetCollector(pytester.parseconfig())
    for when in ("setup", "???"):
        collector.pytest_runtest_logreport(
            pytest.TestReport(
                "t.py::test_dies",
                ("t.py", 0, "test_dies"),
                {},
                "failed",
                None,
                # xdist builds its crash report with "???", which is outside
                # pytest's own type for ``when``.
                cast(Any, when),
                duration=2.0,
            )
        )
    (cost,) = collector.costs
    assert cost.crashed
    assert cost.seconds == 4.0
    lines = report_lines([cost])
    assert lines[1].startswith("1 tests measured, 0 over budget, 1 crashed")
    assert lines[2] == "CRASHED  t.py::test_dies: its process died after 4.0 s"


def _addopts_markers() -> str:
    """The ``-m`` expression a bare ``pytest`` run uses, from ``addopts``."""
    argv = shlex.split(str(_ini()["addopts"]))
    return argv[argv.index("-m") + 1]


def _ci_part_markers() -> str:
    """The ``-m`` expression of CI's test parts (``python-app.yml``)."""
    workflow = load_workflow(WORKFLOWS_DIR / "python-app.yml")
    (run,) = [
        str(step["run"])
        for step in workflow["jobs"]["test"]["steps"]
        if "pytest" in str(step.get("run", ""))
    ]
    argv = shlex.split(run.replace("${{ matrix.select }}", ""))
    return argv[argv.index("-m") + 1]


def _selected(pytester: pytest.Pytester, markers: str) -> set[str]:
    pytester.makepyfile(test_tiers=_TIERS_MODULE)
    result = pytester.runpytest(
        "-p", "test.support.budgets", "-m", markers, "-v"
    )
    return {
        name
        for name in ("test_plain", "test_integration", "test_ci_only")
        if f"::{name} PASSED" in result.stdout.str()
    }


@pytest.mark.spec("PAD-18-011", "TB-14-013", "TB-14-014")
@pytest.mark.parametrize(
    ("tier", "markers", "runs"),
    [
        ("a bare pytest run", _addopts_markers(), {"test_plain"}),
        (
            "the targeted gate",
            GATE_MARKERS,
            {"test_plain", "test_integration"},
        ),
        (
            "CI's test parts",
            _ci_part_markers(),
            {"test_plain", "test_integration", "test_ci_only"},
        ),
    ],
    ids=["addopts", "gate", "ci"],
)
def test_local_runs_deselect_the_ci_only_tier_and_ci_runs_it(
    pytester: pytest.Pytester, tier: str, markers: str, runs: set[str]
) -> None:
    """AC-3 of #6855, read from each run's own ``-m``, not restated here."""
    assert _selected(pytester, markers) == runs, (
        f"{tier} (-m {markers!r}) selects the wrong tiers"
    )


def test_the_marker_name_is_the_one_the_expressions_name() -> None:
    """A renamed marker would leave every ``not ci_only`` deselecting nothing."""
    assert CI_ONLY_MARKER in GATE_MARKERS
    assert CI_ONLY_MARKER in _addopts_markers()
