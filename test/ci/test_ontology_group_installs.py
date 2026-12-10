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

from test.ci._workflows import REPO_ROOT, load_workflow, workflow_files
from vultron.metadata.ontology import ONTOLOGY_GROUP
from vultron.metadata.planning.pyright_changed import PYRIGHT_ARGV
from vultron.metadata.planning.targeted_tests.selection import PYTEST_BASE

_SETUP_ACTION = "./.github/actions/setup-python-uv"
_DOCKERFILE = REPO_ROOT / "docker" / "Dockerfile"
_GROUP_ARGS = ["--group", ONTOLOGY_GROUP]
_RUNS_PYTHON_CHECKS = re.compile(r"\buv run (?:[^\n]*\s)?(?:pytest|pyright)\b")


def _names_the_group(argv: list[str] | tuple[str, ...]) -> bool:
    return any(
        list(argv[i : i + 2]) == _GROUP_ARGS for i in range(len(argv) - 1)
    )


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


def _stage_syncs() -> dict[str, list[list[str]]]:
    """Each Dockerfile stage's ``uv sync`` commands, as argument lists."""
    stages: dict[str, list[list[str]]] = {}
    current = ""
    text = _DOCKERFILE.read_text().replace("\\\n", " ")
    for line in text.splitlines():
        if match := re.match(r"FROM\s+\S+\s+AS\s+(\S+)", line.strip(), re.I):
            current = match.group(1)
            stages[current] = []
        elif line.strip().startswith("RUN") and "uv sync" in line:
            command = line.split("uv sync", 1)[1].split("&&", 1)[0]
            stages[current].append(shlex.split(command))
    return stages


@pytest.mark.parametrize("stage", ["test", "dev"])
def test_the_test_and_dev_images_install_the_group(stage: str) -> None:
    syncs = _stage_syncs()
    assert stage in syncs, sorted(syncs)
    assert syncs[stage]
    assert all(_names_the_group(s) for s in syncs[stage])


@pytest.mark.spec("IMPLTS-06-003")
def test_the_deployed_image_runs_a_plain_sync() -> None:
    """Every deployed stage builds on ``dependencies``, whose sync must not
    name the group, so rdflib reaches no deployed container."""
    syncs = _stage_syncs()["dependencies"]
    assert syncs == [["--frozen"]]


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
