#!/usr/bin/env python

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
"""The ``test`` job's parts together collect every test exactly once.

``python-app.yml`` runs the suite as parallel matrix parts, so a round ends
with the slowest part rather than the sum (#5943). Splitting it that way adds
two failure modes a green run cannot show, and both are silent:

- a test directory no part selects never runs, and every part is green;
- a directory two parts select runs twice, paying for a part's worth of runner
  time twice over.

The workflow closes both by construction: each named part lists the paths it
claims, and one catch-all part selects ``test`` while ignoring exactly those
paths. This module checks that construction holds — the ignores match the
claims, no claim nests inside another, and the catch-all still selects the
whole tree, which is what makes a directory added tomorrow run without a
workflow edit (TB-11-002).

It asserts nothing about how many tests are collected. A pinned count is right
on the pull request that sets it and wrong on every other one in flight
([notes/testing-pitfalls.md](../../notes/testing-pitfalls.md) § "A Two-Sided
Count Pin Races Every Concurrent PR", #3984); the partition is a property of
the selections, so read it off them.
"""

from __future__ import annotations

import re
import shlex
import subprocess
from dataclasses import dataclass
from typing import Any

import pytest

from test.ci._workflows import (
    REPO_ROOT,
    WORKFLOWS_DIR,
    job_needs,
    load_workflow,
    workflow_files,
)

WORKFLOW = WORKFLOWS_DIR / "python-app.yml"

#: The merge gate that reads the parts' check names (PAD-18, ADR-0126).
GATE_SCRIPT = REPO_ROOT / ".agents" / "skills" / "shared" / "verify-ci-gate.sh"

#: Its default check-name prefix, as the script writes it.
_GATE_PREFIX_RE = re.compile(
    r"VERIFY_CI_INTEGRATION_CHECK:-(?P<prefix>[^}\"]+)\}"
)

#: The pattern the gate counts the declared parts with, as the script writes
#: it: ``declared="$(grep -cE '<pattern>' "${test_workflow}" …)"``.
_GATE_PARTS_RE = re.compile(r"declared=\"\$\(grep -cE '(?P<pattern>[^']+)'")

#: The job whose matrix fans the suite out. ``build`` and ``notify`` reach
#: every part through ``needs:`` on this one job id.
TEST_JOB = "test"

#: The jobs that must wait for every part (TB-11-003).
DOWNSTREAM_JOBS = ("build", "notify")

IGNORE_PREFIX = "--ignore="

#: What the catch-all part selects: the whole test tree, minus its ignores.
WHOLE_TREE = "test"


@dataclass(frozen=True)
class Part:
    """One matrix leg: its name and the two halves of its pytest selection."""

    name: str
    claims: tuple[str, ...]
    ignores: tuple[str, ...]

    @property
    def has_ignores(self) -> bool:
        """Whether the part subtracts paths — only the catch-all does."""
        return bool(self.ignores)


def _job(job_id: str) -> dict[str, Any]:
    jobs = load_workflow(WORKFLOW).get("jobs", {})
    assert isinstance(jobs, dict), f"{WORKFLOW.name} has no `jobs:` mapping"
    job = jobs.get(job_id)
    assert isinstance(job, dict), f"{WORKFLOW.name} has no `{job_id}` job"
    return job


def _pytest_jobs() -> list[str]:
    """Every job id in the workflow with a step that runs pytest."""
    jobs = load_workflow(WORKFLOW).get("jobs", {})
    return sorted(
        job_id
        for job_id, job in jobs.items()
        if isinstance(job, dict)
        and any(
            "pytest" in str(step.get("run", ""))
            for step in job.get("steps", [])
            if isinstance(step, dict)
        )
    )


def gate_check_prefix() -> str:
    """The check-name prefix `verify-ci-gate.sh` matches the parts on."""
    found = _GATE_PREFIX_RE.search(GATE_SCRIPT.read_text(encoding="utf-8"))
    assert found, (
        f"{GATE_SCRIPT.name} no longer sets a default for "
        "VERIFY_CI_INTEGRATION_CHECK; this test cannot read the prefix the "
        "merge gate matches the parts on"
    )
    return found.group("prefix")


def gate_declared_parts() -> int:
    """How many parts `verify-ci-gate.sh` derives from the workflow.

    Runs the script's own pattern, with the same ``grep``, rather than a
    re-implementation: the point is whether *that* derivation sees every leg.
    """
    found = _GATE_PARTS_RE.search(GATE_SCRIPT.read_text(encoding="utf-8"))
    assert found, (
        f"{GATE_SCRIPT.name} no longer derives its part count with "
        "`grep -cE`; this test cannot read the pattern the merge gate counts "
        "the parts with"
    )
    counted = subprocess.run(
        ["grep", "-cE", found.group("pattern"), str(WORKFLOW)],
        capture_output=True,
        text=True,
        check=False,
    )
    return int(counted.stdout.strip() or 0)


def _matrix_include() -> list[dict[str, Any]]:
    # `.get()` with no default on purpose: a `{}` default satisfies the
    # isinstance check below, so the message about running as one job could
    # never be the one a reader sees.
    strategy = _job(TEST_JOB).get("strategy")
    assert isinstance(strategy, dict), (
        f"the `{TEST_JOB}` job has no `strategy:`, so it runs as one job"
    )
    matrix = strategy.get("matrix")
    assert isinstance(matrix, dict), f"the `{TEST_JOB}` job has no `matrix:`"
    include = matrix.get("include")
    # An empty matrix expands to no jobs at all, and a workflow that ran no
    # tests reports green (DEMOCI-06 § vacuous success).
    failure = (
        f"the `{TEST_JOB}` matrix has no non-empty `include:`, so it would "
        "expand to no jobs and the workflow would report green having run "
        "no tests"
    )
    assert isinstance(include, list), failure
    assert include, failure
    return [entry for entry in include if isinstance(entry, dict)]


def _part(entry: dict[str, Any]) -> Part:
    name, select = entry.get("part"), entry.get("select")
    assert isinstance(name, str), f"a matrix entry has no `part`: {entry}"
    assert name, f"a matrix entry has no `part`: {entry}"
    failure = (
        f"matrix part {name!r} has no `select` string of pytest arguments"
    )
    assert isinstance(select, str), failure
    assert select.strip(), failure
    # A trailing slash would defeat every comparison below: `test/core/`
    # neither equals `test/core` nor prefixes `test/core/models` as
    # `test/core//`, so an overlap would read as clean.
    tokens = [t.rstrip("/") for t in select.split()]
    return Part(
        name=name,
        claims=tuple(t for t in tokens if not t.startswith(IGNORE_PREFIX)),
        ignores=tuple(
            t.removeprefix(IGNORE_PREFIX).rstrip("/")
            for t in tokens
            if t.startswith(IGNORE_PREFIX)
        ),
    )


def _parts() -> tuple[Part, ...]:
    return tuple(_part(entry) for entry in _matrix_include())


def _catch_all() -> Part:
    found = [part for part in _parts() if part.has_ignores]
    assert found, (
        "no part subtracts paths, so none selects the whole tree minus the "
        f"others' claims; one part's `select` needs `{IGNORE_PREFIX}` arguments"
    )
    assert len(found) == 1, (
        "only the catch-all part subtracts paths, but these do: "
        f"{[p.name for p in found]}"
    )
    return found[0]


def _named_claims() -> dict[str, tuple[str, ...]]:
    """The paths each non-catch-all part claims, keyed by part name.

    The guard belongs here rather than in each caller: four tests read this
    one subject set, and every one of them passes vacuously over an empty
    mapping (a zero-target gate, #5535). An empty one is a defect of the
    matrix, not of the test that noticed.
    """
    claims = {p.name: p.claims for p in _parts() if not p.has_ignores}
    assert claims, (
        "no part claims a path, so the catch-all subtracts nothing and every "
        "check below has nothing to compare; the matrix needs named parts "
        "beside the catch-all"
    )
    return claims


def unpartitioned(
    claims: set[str], ignores: set[str]
) -> tuple[set[str], set[str]]:
    """The paths run twice, and the paths never run, for one part set.

    A path a named part claims that the catch-all does not ignore is collected
    by both, so it runs twice. A path the catch-all ignores that no named part
    claims is collected by neither, so it never runs.
    """
    return claims - ignores, ignores - claims


def shared_claims(claims: dict[str, tuple[str, ...]]) -> dict[str, list[str]]:
    """Each path more than one part claims, with the parts that claim it.

    The plainest form of "runs twice", and the one the ignore comparison
    cannot see: two parts claiming one path collapse to a single element of
    the claimed set, which the catch-all's single ignore then matches.
    """
    owners: dict[str, list[str]] = {}
    for name, paths in claims.items():
        for path in paths:
            owners.setdefault(path, []).append(name)
    return {
        path: sorted(names) for path, names in owners.items() if len(names) > 1
    }


def nested_claims(claims: dict[str, tuple[str, ...]]) -> set[str]:
    """Each claim that lies inside another part's claim, so it runs twice."""
    owned = sorted(
        (path, name) for name, paths in claims.items() for path in paths
    )
    return {
        f"{inner} ({inner_part}) inside {outer} ({outer_part})"
        for outer, outer_part in owned
        for inner, inner_part in owned
        if inner != outer and inner.startswith(f"{outer}/")
    }


def _step_run(job_id: str, needle: str) -> str:
    runs = [
        str(step.get("run", ""))
        for step in _job(job_id).get("steps", [])
        if isinstance(step, dict) and needle in str(step.get("run", ""))
    ]
    assert len(runs) == 1, (
        f"the `{job_id}` job runs {len(runs)} steps containing {needle!r}; "
        "one step runs the part"
    )
    return runs[0]


@pytest.mark.spec("TB-11-002")
def test_the_suite_fans_out_into_more_than_one_part() -> None:
    """A single-leg matrix is the old one-runner job under a new name."""
    names = [part.name for part in _parts()]
    assert len(names) > 1, f"the `{TEST_JOB}` job runs as one part: {names}"
    assert len(set(names)) == len(names), f"two parts share a name: {names}"


@pytest.mark.spec("TB-11-002")
def test_the_catch_all_part_selects_the_whole_test_tree() -> None:
    """Whatever no named part claims — a new directory included — runs here."""
    catch_all = _catch_all()
    assert catch_all.claims == (WHOLE_TREE,), (
        f"part {catch_all.name!r} selects {catch_all.claims}, not "
        f"({WHOLE_TREE!r},); a catch-all that names directories stops "
        "catching the next one added"
    )


@pytest.mark.spec("TB-11-002")
def test_the_catch_all_ignores_exactly_what_the_other_parts_claim() -> None:
    """The partition: nothing is run twice, and nothing is left unrun."""
    claimed = {path for claims in _named_claims().values() for path in claims}
    twice, never = unpartitioned(claimed, set(_catch_all().ignores))
    failure = (
        "the catch-all part's ignores and the named parts' claims disagree. "
        f"Claimed but not ignored (would run twice): {sorted(twice)}. "
        f"Ignored but not claimed (would never run): {sorted(never)}."
    )
    assert not twice, failure
    assert not never, failure


def test_a_claim_without_its_ignore_reads_as_running_twice() -> None:
    """The comparison bites in the direction that costs runner time."""
    twice, never = unpartitioned({"test/core", "test/wire"}, {"test/core"})
    assert (twice, never) == ({"test/wire"}, set())


def test_an_ignore_without_its_claim_reads_as_never_running() -> None:
    """And in the direction that silently drops tests from CI."""
    twice, never = unpartitioned({"test/core"}, {"test/core", "test/wire"})
    assert (twice, never) == (set(), {"test/wire"})


@pytest.mark.spec("TB-11-002")
def test_no_two_parts_claim_the_same_path() -> None:
    """Two parts naming one path run it twice, and the ignores look clean."""
    shared = shared_claims(_named_claims())
    assert not shared, f"these paths have more than one part: {shared}"


def test_one_path_claimed_by_two_parts_is_reported() -> None:
    """The owner count bites where the set comparison cannot."""
    shared = shared_claims({"a": ("test/core",), "b": ("test/core",)})
    assert shared == {"test/core": ["a", "b"]}


@pytest.mark.spec("TB-11-002")
def test_every_claimed_path_is_a_real_path_under_test() -> None:
    """A claim that no longer exists silently shrinks what the parts run."""
    bad = {
        f"{name}:{path}"
        for name, claims in _named_claims().items()
        for path in claims
        if not (REPO_ROOT / path).exists()
        or not path.startswith(f"{WHOLE_TREE}/")
    }
    assert not bad, (
        f"these claims name no existing path under `{WHOLE_TREE}/`: "
        f"{sorted(bad)}"
    )


@pytest.mark.spec("TB-11-002")
def test_every_claimed_path_holds_at_least_one_test_module() -> None:
    """A claim with no tests exits 5, `no tests ran`, and reds its part."""
    empty = sorted(
        f"{name}:{path}"
        for name, claims in _named_claims().items()
        for path in claims
        if (REPO_ROOT / path).is_dir()
        and not any((REPO_ROOT / path).rglob("test_*.py"))
    )
    assert not empty, (
        "these claims hold no `test_*.py`, so their part collects nothing and "
        f"pytest exits 5: {empty}"
    )


@pytest.mark.spec("TB-11-002")
def test_no_claim_is_nested_inside_another() -> None:
    """``test/core`` beside ``test/core/models`` runs the inner one twice."""
    nested = nested_claims(_named_claims())
    assert not nested, f"overlapping claims run tests twice: {sorted(nested)}"


def test_a_claim_inside_another_part_s_claim_is_reported() -> None:
    """The nesting check bites: an ignore pair cannot show this overlap."""
    nested = nested_claims(
        {"core": ("test/core",), "models": ("test/core/models",)}
    )
    assert nested == {"test/core/models (models) inside test/core (core)"}


@pytest.mark.spec("TB-11-002")
def test_each_part_runs_its_selection_with_every_marker_enabled() -> None:
    """``-m ""``: the parts together are the full suite, integration included."""
    run = _step_run(TEST_JOB, "pytest")
    assert '-m ""' in run, (
        f"the part's pytest command deselects markers, so the parts together "
        f"are less than the full suite: {run!r}"
    )
    assert "${{ matrix.select }}" in run, (
        f"the part's pytest command ignores `matrix.select`, so every part "
        f"runs the same tests: {run!r}"
    )


@pytest.mark.spec("TB-11-003")
@pytest.mark.parametrize("job_id", DOWNSTREAM_JOBS)
def test_the_downstream_jobs_wait_for_every_pytest_job(job_id: str) -> None:
    """One red part fails the run, and notifies on a push to main.

    Asked of every job that runs pytest, not of the matrix job by name: a part
    promoted to its own job id is the hazard TB-11-003's rationale names, and
    a `needs:` list can omit it while still naming `test`.
    """
    needs = job_needs(_job(job_id))
    missing = [job for job in _pytest_jobs() if job not in needs]
    assert not missing, (
        f"the `{job_id}` job does not need {missing}, which run pytest, so a "
        f"red part there neither fails the run nor reaches its "
        f"`needs.*.result` aggregate: needs {sorted(needs)}"
    )


@pytest.mark.spec("TB-11-002")
def test_the_matrix_job_name_starts_with_the_gate_prefix() -> None:
    """The merge gate finds the parts by name prefix, so the two are one fact.

    `verify-ci-gate.sh` reads `--integration` off the checks whose name starts
    with its default prefix. Renaming this job without renaming that default
    leaves the gate finding no test check and failing every pull request.
    """
    name = str(_job(TEST_JOB).get("name", ""))
    prefix = gate_check_prefix()
    assert name.startswith(prefix), (
        f"the `{TEST_JOB}` job is named {name!r}, which does not start with "
        f"{prefix!r}, the default in {GATE_SCRIPT.name}"
    )


@pytest.mark.spec("TB-11-002")
def test_the_gate_expects_as_many_parts_as_the_matrix_declares() -> None:
    """The gate's part count is the matrix's length, or it fails open.

    `verify-ci-gate.sh` needs every part to have reported before it calls the
    suite passed, and it counts how many to expect by reading this workflow.
    An under-count is the dangerous direction: expecting one part makes one
    green leg out of four read as a whole suite, which is the false green the
    count exists to refuse. The derivation is line-shaped, so a key reorder, a
    flow-style entry or a renamed key could silently break it — this couples
    the two so such an edit reds here instead.
    """
    declared = gate_declared_parts()
    assert declared == len(_parts()), (
        f"{GATE_SCRIPT.name} derives {declared} test parts from "
        f"{WORKFLOW.name}, which declares {len(_parts())}. Under-counting "
        "makes the merge gate read a subset of green parts as the whole "
        "suite; over-counting fails every pull request as `incomplete`."
    )


@pytest.mark.spec("DEMOCI-06-010")
def test_no_job_gates_itself_on_the_matrix_context() -> None:
    """A job-level ``if:`` on ``matrix.*`` yields a run with no jobs.

    The `matrix` context does not exist until after expansion, so the workflow
    fails at startup with no jobs and no logs, which reads as noise rather
    than a regression. Asked of every workflow: this rule's subjects are
    matrix jobs, and the `test` job above is the second one in the repository.
    """
    found = workflow_files()
    assert found, (
        f"no workflow files under {WORKFLOWS_DIR}, so this gate has no "
        "targets and would pass having read nothing"
    )
    gated = [
        f"{path.name}:{job_id}"
        for path in found
        for job_id, job in (load_workflow(path).get("jobs") or {}).items()
        if isinstance(job, dict) and "matrix." in str(job.get("if", ""))
    ]
    assert not gated, (
        "these jobs reference the `matrix` context in a job-level `if:`, "
        f"which is evaluated before matrix expansion: {gated}"
    )


@pytest.mark.spec("TB-11-003")
def test_a_red_part_does_not_cancel_its_siblings() -> None:
    """``fail-fast`` would report one failing part and cancel the rest."""
    strategy = _job(TEST_JOB).get("strategy", {})
    assert strategy.get("fail-fast") is False, (
        "the `test` matrix needs `fail-fast: false`; otherwise the first red "
        "part cancels the others and one round reports one failure at a time"
    )


#: The directories the local gate no longer selects whole (PAD-18-002,
#: #6852): their whole-repo rules run on CI only, so CI must collect each in
#: full.
WHOLE_REPO_RULE_DIRS = ("test/architecture", "test/metadata")


def whole_dir_owners(directory: str, parts: tuple[Part, ...]) -> list[str]:
    """The parts that collect *directory* whole.

    A part collects it whole when one of its claims is the directory or an
    ancestor of it, and none of its ignores is the directory, an ancestor of
    it, or a path inside it. That holds for a named part and for the
    catch-all alike, so a matrix whose catch-all runs the directory is read
    as owning it.
    """

    def covers(path: str) -> bool:
        return directory == path or directory.startswith(f"{path}/")

    def cuts(ignored: str) -> bool:
        return covers(ignored) or ignored.startswith(f"{directory}/")

    return [
        p.name
        for p in parts
        if any(map(covers, p.claims)) and not any(map(cuts, p.ignores))
    ]


def unrecognized_selectors(parts: tuple[Part, ...]) -> list[str]:
    """Each option in a part's selection other than ``--ignore=``.

    `whole_dir_owners` reads paths and ``--ignore=`` only. An option such as
    ``-k``, ``--deselect`` or ``--ignore-glob=`` would drop tests it cannot
    see, so any one of them is reported rather than read past.
    """
    return [
        f"{p.name}:{token}"
        for p in parts
        for token in p.claims
        if token.startswith("-")
    ]


#: The tokens the part's pytest step may carry besides the part's selection.
#: Each one selects nothing, so none can cut a directory.
_RUN_LINE_KNOWN = (
    *("uv", "run", "pytest", "-m", "", "-n", "auto", "--tb=short"),
    "--budget-report",
)


def run_line_selectors(run: str) -> list[str]:
    """Each token of the part's pytest step not in :data:`_RUN_LINE_KNOWN`.

    `whole_dir_owners` reads ``matrix.select`` only. An option written on
    the step's own line (``--deselect``, ``--ignore=``, ``-k``) applies to
    every part and would cut a directory that check cannot see.
    """
    tokens = shlex.split(run.replace("${{ matrix.select }}", ""))
    return [t for t in tokens if t not in _RUN_LINE_KNOWN]


@pytest.mark.spec("PAD-18-002", "PAD-18-008")
def test_the_part_step_adds_no_selection_of_its_own() -> None:
    """Only ``matrix.select`` picks tests, so the owner check sees them all."""
    extra = run_line_selectors(_step_run(TEST_JOB, "pytest"))
    assert not extra, (
        f"the part's pytest step carries {extra}, which may cut "
        f"{WHOLE_REPO_RULE_DIRS} from every part unseen"
    )


def test_an_option_on_the_part_step_is_reported() -> None:
    """The control: a ``--deselect`` on the step's own line is seen."""
    run = (
        'uv run pytest -m "" -n auto --tb=short '
        "--deselect test/metadata/x.py ${{ matrix.select }}"
    )
    assert run_line_selectors(run) == ["--deselect", "test/metadata/x.py"]


@pytest.mark.spec("PAD-18-002", "PAD-18-008")
@pytest.mark.parametrize("directory", WHOLE_REPO_RULE_DIRS)
def test_ci_collects_each_whole_repo_rule_directory_in_full(
    directory: str,
) -> None:
    """The local gate leaves these directories to CI, so CI runs all of them.

    `targeted-tests` selects only a change's own tests (#6852). The
    whole-repo rules in `test/architecture/` and `test/metadata/` then run
    nowhere but here: exactly one part must collect each directory whole,
    and no part's selection may carry an option this check cannot read.
    Markers are covered by
    `test_each_part_runs_its_selection_with_every_marker_enabled`.
    """
    parts = _parts()
    unread = unrecognized_selectors(parts)
    assert not unread, (
        f"these selection options may drop tests from {directory} unseen: "
        f"{unread}"
    )
    owners = whole_dir_owners(directory, parts)
    assert len(owners) == 1, (
        f"{directory} is collected whole by parts {owners}; the local gate "
        "no longer runs it, so exactly one CI part must"
    )


def test_an_ignore_inside_a_whole_repo_rule_directory_leaves_it_unowned() -> (
    None
):
    """The control: a catch-all that drops a subdirectory owns nothing."""
    parts = (
        Part("core", ("test/core",), ()),
        Part("rest", ("test",), ("test/core", "test/metadata/docs")),
    )
    assert whole_dir_owners("test/metadata", parts) == []


def test_a_whole_repo_rule_directory_the_catch_all_ignores_unclaimed_is_unowned() -> (
    None
):
    """And a matrix that ignores it in the catch-all and claims it nowhere."""
    parts = (
        Part("core", ("test/core",), ()),
        Part("rest", ("test",), ("test/core", "test/metadata")),
    )
    assert whole_dir_owners("test/metadata", parts) == []


def test_a_catch_all_that_runs_a_whole_repo_rule_directory_owns_it() -> None:
    """A valid matrix with no named part for the directory is not a red."""
    parts = (
        Part("core", ("test/core",), ()),
        Part("rest", ("test",), ("test/core",)),
    )
    assert whole_dir_owners("test/metadata", parts) == ["rest"]


def test_two_parts_collecting_a_whole_repo_rule_directory_are_both_owners() -> (
    None
):
    """Two owners run it twice, which the test reports as not exactly one."""
    parts = (
        Part("meta", ("test/metadata",), ()),
        Part("rest", ("test",), ("test/core",)),
    )
    assert whole_dir_owners("test/metadata", parts) == ["meta", "rest"]


def test_an_option_other_than_ignore_is_reported() -> None:
    """``-k`` would deselect tests the path reading cannot see."""
    parts = (Part("meta", ("test/metadata", "-k", "not slow"), ()),)
    assert unrecognized_selectors(parts) == ["meta:-k"]
