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
"""``run-if-changed.sh`` memoizes a passing run under its key (ADR-0221).

The key names the base the run was made against (``pyright-changed-<base>``),
and a stacked Pull Request's base is a branch such as ``task/x``.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from test.metadata._git_repo import commit_base

_SCRIPT = (
    Path(__file__).resolve().parents[2]
    / ".agents/skills/shared/run-if-changed.sh"
)


def _run(root: Path, key: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(_SCRIPT), key, "src", "--", "true"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    "key", ["pyright-changed-main", "pyright-changed-task/x"]
)
def test_a_pass_is_recorded_and_the_next_run_skips(
    tmp_path: Path, key: str
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
    commit_base(tmp_path)

    first = _run(tmp_path, key)
    second = _run(tmp_path, key)

    assert first.returncode == 0
    assert first.stderr == ""
    assert second.returncode == 0
    assert "skipping" in second.stdout


def test_keys_that_differ_only_by_the_base_do_not_share_a_record(
    tmp_path: Path,
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
    commit_base(tmp_path)

    assert _run(tmp_path, "pyright-changed-task/x").returncode == 0

    assert "skipping" not in _run(tmp_path, "pyright-changed-main").stdout
