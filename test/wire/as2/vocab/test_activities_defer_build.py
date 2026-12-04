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

"""Wire activity classes build their pydantic schemas on first use (#6958).

Each class in ``vultron/wire/as2/vocab/activities/`` compiles a schema that
copies much of the nested vocabulary.  Built at import, they cost every
process about 400 MiB before it parsed a message.  ``DeferredBuild`` sets
``defer_build``, so a class is built the first time it is used.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from test.support.child_env import REPO_ROOT, child_env
from test.wire.as2.vocab._activity_build_driver import (
    FIRST_USE_CLASS,
    activity_classes,
)

_DRIVER = Path(__file__).with_name("_activity_build_driver.py")


@pytest.fixture(scope="module")
def fresh_process_report() -> dict[str, list[str]]:
    """What the driver saw in an interpreter that loaded no ``vultron``."""
    proc = subprocess.run(
        [sys.executable, str(_DRIVER)],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        env=child_env(),
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    report: dict[str, list[str]] = json.loads(
        proc.stdout.strip().splitlines()[-1]
    )
    return report


def test_every_activity_class_defers_its_build() -> None:
    classes = activity_classes()
    assert classes, "found no pydantic model in the activities package"
    eager = sorted(
        name
        for name, cls in classes.items()
        if cls.model_config.get("defer_build") is not True
    )
    assert eager == [], (
        f"list DeferredBuild first among the bases of each class: {eager}"
    )


def test_importing_the_app_builds_no_activity_class(
    fresh_process_report: dict[str, list[str]],
) -> None:
    assert fresh_process_report["classes"], "the driver found no class"
    assert fresh_process_report["built_at_import"] == []


def test_an_activity_class_is_built_on_first_use(
    fresh_process_report: dict[str, list[str]],
) -> None:
    assert FIRST_USE_CLASS in fresh_process_report["classes"]
    assert FIRST_USE_CLASS not in fresh_process_report["built_at_import"]
    assert FIRST_USE_CLASS in fresh_process_report["built_after_first_use"]
