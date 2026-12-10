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

"""Shared helpers for the tests of ``test/support/budgets.py``.

A child pytest session with the budget plugin loaded, and CI's test-part
step as ``python-app.yml`` declares it.
"""

from typing import Any

import pytest

from test.ci._workflows import WORKFLOWS_DIR, load_workflow
from test.support.child_env import child_env

#: The workflow whose ``test`` job runs the suite as matrix parts.
PYTHON_APP_WORKFLOW = WORKFLOWS_DIR / "python-app.yml"

#: The placeholder the parts' pytest step takes each part's paths through.
SELECT_PLACEHOLDER = "${{ matrix.select }}"


def run_budget_session(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, *args: str
) -> pytest.RunResult:
    """Run pytest in a fresh process with the budget plugin and *args*.

    A fresh process, so that its memory figures are its own; its
    ``PYTHONPATH`` reaches the repository, so ``-p test.support.budgets``
    imports.
    """
    monkeypatch.setenv("PYTHONPATH", child_env()["PYTHONPATH"])
    return pytester.runpytest_subprocess("-p", "test.support.budgets", *args)


def ci_test_job() -> dict[str, Any]:
    """The ``test`` job of ``python-app.yml``."""
    job: dict[str, Any] = load_workflow(PYTHON_APP_WORKFLOW)["jobs"]["test"]
    return job


def ci_test_step() -> dict[str, Any]:
    """The one step of the ``test`` job that runs pytest, for every part."""
    (step,) = [
        step
        for step in ci_test_job()["steps"]
        if "pytest" in str(step.get("run", ""))
    ]
    return step
