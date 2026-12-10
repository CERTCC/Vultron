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
"""The ``ontology`` group is installed where tests run, never where images
deploy (IMPLTS-06-003, ADR-0238 § Tooling).

``rdflib`` lives in the non-default ``ontology`` dependency group, so a plain
``uv sync`` leaves it out.  Every environment that runs the ontology tests or
type-checks the generators names the group: CI's shared setup action, the
Docker ``test`` and ``dev`` stages, the local test gate and ``pyright-changed``.
The deployed ``dependencies`` stage keeps its plain ``uv sync``.
"""

from __future__ import annotations

import re
import shlex
from typing import Any

import pytest
import yaml

from test.ci._dockerfile import DOCKERFILE, lineage, stages
from test.ci._workflows import REPO_ROOT, load_workflow, workflow_files
from vultron.metadata.ontology import ONTOLOGY_GROUP
from vultron.metadata.planning.pyright_changed import PYRIGHT_ARGV
from vultron.metadata.planning.targeted_tests.selection import PYTEST_BASE

_SETUP_ACTION = "./.github/actions/setup-python-uv"
#: The flags that take a group name, as a separate word or after ``=``.
_GROUP_FLAGS = ("--group", "--only-group")
_RUNS_PYTHON_CHECKS = re.compile(r"\buv run (?:[^\n]*\s)?(?:pytest|pyright)\b")


def _names_the_group(argv: list[str] | tuple[str, ...]) -> bool:
    """Whether *argv* installs the group: by name, in either flag form, or
    with ``--all-groups``."""
    for i, arg in enumerate(argv):
        if arg == "--all-groups":
            return True
        flag, sep, value = arg.partition("=")
        if flag in _GROUP_FLAGS:
            named = (
                value if sep else (argv[i + 1] if i + 1 < len(argv) else "")
            )
            if named == ONTOLOGY_GROUP:
                return True
    return False


@pytest.mark.parametrize(
    ("argv", "names"),
    [
        (["--frozen", "--group", ONTOLOGY_GROUP], True),
        ([f"--group={ONTOLOGY_GROUP}"], True),
        (["--only-group", ONTOLOGY_GROUP], True),
        (["--all-groups"], True),
        (["--frozen"], False),
        (["--group", "dev"], False),
        (["--group"], False),
    ],
)
def test_the_group_check_reads_every_form(
    argv: list[str], names: bool
) -> None:
    """A form the check misses would let a deployed stage install rdflib."""
    assert _names_the_group(argv) is names


def _setup_default_args() -> list[str]:
    action = yaml.safe_load(
        (
            REPO_ROOT / _SETUP_ACTION.removeprefix("./") / "action.yml"
        ).read_text()
    )
    return shlex.split(action["inputs"]["uv-sync-args"]["default"])


def test_the_setup_action_installs_the_group_by_default() -> None:
    assert _names_the_group(_setup_default_args())


def _jobs_running_tests_or_pyright() -> list[tuple[str, dict[str, Any]]]:
    jobs: list[tuple[str, dict[str, Any]]] = []
    for path in workflow_files():
        for name, job in (load_workflow(path).get("jobs") or {}).items():
            steps = job.get("steps") or []
            if any(
                _RUNS_PYTHON_CHECKS.search(str(s.get("run", "")))
                for s in steps
            ):
                jobs.append((f"{path.name}:{name}", job))
    return jobs


def test_the_job_scan_finds_the_test_jobs() -> None:
    """A scan that finds no job would pass vacuously (DF-09-009)."""
    names = [name for name, _ in _jobs_running_tests_or_pyright()]
    assert any(name.startswith("python-app.yml:") for name in names), names


@pytest.mark.parametrize(
    ("name", "job"),
    _jobs_running_tests_or_pyright(),
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_every_job_that_runs_tests_or_pyright_installs_the_group(
    name: str, job: dict[str, Any]
) -> None:
    setups = [
        step
        for step in job.get("steps") or []
        if step.get("uses") == _SETUP_ACTION
    ]
    assert setups, f"{name} runs pytest or pyright without {_SETUP_ACTION}"
    for step in setups:
        given = (step.get("with") or {}).get("uv-sync-args")
        argv = (
            shlex.split(given) if given is not None else _setup_default_args()
        )
        assert _names_the_group(argv), (
            f"{name} installs `uv sync {' '.join(argv)}`, which leaves out the"
            f" '{ONTOLOGY_GROUP}' group the ontology tests need"
        )


#: The stage every deployed image builds on (``docker/Dockerfile``).
_DEPLOYED_BASE = "dependencies"


#: The shell operators that end one command in a ``RUN`` line.
_COMMAND_SEPARATOR = re.compile(r"&&|\|\||;")


def _syncs(lines: list[str]) -> list[list[str]]:
    """The arguments of every ``uv sync`` in a stage's instruction lines,
    each command of a ``RUN`` line read on its own."""
    return [
        shlex.split(command.split("uv sync", 1)[1])
        for line in lines
        if line.startswith("RUN")
        for command in _COMMAND_SEPARATOR.split(line)
        if "uv sync" in command
    ]


def test_the_sync_scan_reads_every_command_of_a_run_line() -> None:
    lines = [
        "RUN uv sync --frozen && uv sync --all-groups",
        "RUN true; uv sync --group=ontology || uv sync --no-dev",
        "COPY uv sync /x",
    ]
    assert _syncs(lines) == [
        ["--frozen"],
        ["--all-groups"],
        ["--group=ontology"],
        ["--no-dev"],
    ]


def _parsed() -> dict[str, tuple[str, list[str]]]:
    return stages(DOCKERFILE.read_text(encoding="utf-8"))


@pytest.mark.parametrize("stage", ["test", "dev"])
def test_the_test_and_dev_images_install_the_group(stage: str) -> None:
    parsed = _parsed()
    assert stage in parsed, sorted(parsed)
    syncs = _syncs(parsed[stage][1])
    assert syncs
    assert all(_names_the_group(sync) for sync in syncs)


@pytest.mark.spec("IMPLTS-06-003")
def test_the_deployed_base_runs_a_plain_sync() -> None:
    """The stage every deployed image builds on syncs the defaults only."""
    assert _syncs(_parsed()[_DEPLOYED_BASE][1]) == [["--frozen"]]


def _deployed_stages() -> list[str]:
    parsed = _parsed()
    return sorted(
        name for name in parsed if _DEPLOYED_BASE in lineage(parsed, name)
    )


def test_the_deployed_stage_scan_finds_the_deployed_images() -> None:
    """A scan that finds no stage would pass vacuously (DF-09-009)."""
    assert {"api-dev", "demo", "docs"} <= set(_deployed_stages())


@pytest.mark.spec("IMPLTS-06-003")
@pytest.mark.parametrize("stage", _deployed_stages())
def test_no_deployed_image_installs_the_group(stage: str) -> None:
    """No stage built on the deployed base names the group, in its own
    instructions or any it inherits, so rdflib reaches no container."""
    parsed = _parsed()
    named = [
        f"{ancestor}: uv sync {' '.join(sync)}"
        for ancestor in lineage(parsed, stage)
        for sync in _syncs(parsed[ancestor][1])
        if _names_the_group(sync)
    ]
    assert not named, named


def test_the_local_gate_and_pyright_install_the_group() -> None:
    assert _names_the_group(PYTEST_BASE)
    assert _names_the_group(PYRIGHT_ARGV)


def test_the_ontology_hook_installs_the_group() -> None:
    config = yaml.safe_load(
        (REPO_ROOT / ".pre-commit-config.yaml").read_text()
    )
    hooks = [
        hook
        for repo in config["repos"]
        for hook in repo["hooks"]
        if hook["id"] == "ontology-sync"
    ]
    assert len(hooks) == 1
    assert _names_the_group(shlex.split(hooks[0]["entry"]))
