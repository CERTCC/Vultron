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
"""An epic run works from its own worktree on ``main`` and keeps it current.

The orchestrator of ``work-epic-tasks`` once ran from a launch checkout left
on a merged branch, 928 commits behind ``main``; the editor checked worktree
files against that code and two false diagnostics reached the maintainer
(#7060). These tests pin the steps that prevent it, and the
``merged-checkout.sh`` report ``orient-agent`` runs at session start.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from test.metadata._agent_docs import skill_steps

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILLS = REPO_ROOT / ".agents" / "skills"
EPIC_RUN = SKILLS / "work-epic-tasks"
SCRIPT = SKILLS / "shared" / "merged-checkout.sh"
OWN = "/tmp/wt-epic-<EPIC>"  # noqa: S108 — the path the skill names, not a file


def _flat(text: str) -> str:
    return " ".join(text.split())


def _steps() -> dict[str, str]:
    steps = skill_steps((EPIC_RUN / "SKILL.md").read_text(encoding="utf-8"))
    return {n: _flat(body) for n, body in steps.items()}


class TestTheOrchestratorWorksFromItsOwnWorktree:
    def test_step_3_creates_and_enters_it_after_the_claim(self) -> None:
        step = _steps()["3"]
        create = f"git worktree add --detach {OWN} origin/main"
        assert create in step
        assert step.index("claim-epic.sh") < step.index(create)
        assert f"`EnterWorktree` tool (`path: {OWN}`)" in step
        assert "run every later step from it" in step
        assert "never `git worktree prune`" in step

    def test_step_4_brings_it_to_main_after_each_merge(self) -> None:
        step = _steps()["4"]
        sync = f"git -C {OWN} checkout --detach origin/main"
        assert f"git -C {OWN} fetch origin main" in step
        assert sync in step
        assert step.index("gh pr merge") < step.index(sync)

    def test_step_6_leaves_and_removes_it(self) -> None:
        step = _steps()["6"]
        assert "`ExitWorktree` with `keep`" in step
        assert step.index("release-epic.sh") < step.index("ExitWorktree")

    def test_the_reference_names_its_commands(self) -> None:
        ref = _flat((EPIC_RUN / "REFERENCE.md").read_text(encoding="utf-8"))
        assert f"Your own worktree, `{OWN}`" in ref
        assert "`git checkout --detach origin/main`" in ref
        assert "in the session's launch checkout" in ref


class TestAnEditorDiagnosticIsUnverifiedUntilPyrightRuns:
    RULE = "PYTHONPATH= uv run pyright-changed`, run in"

    def test_the_epic_run_states_it(self) -> None:
        step = _steps()["5"]
        assert self.RULE in step
        assert "Report only what pyright confirms" in step

    def test_the_devcontainer_note_states_it(self) -> None:
        note = _flat(
            (REPO_ROOT / "notes" / "devcontainer-tooling.md").read_text(
                encoding="utf-8"
            )
        )
        heading = "## An Editor Diagnostic on Another Worktree's File"
        assert heading in note
        assert self.RULE in note[note.index(heading) :]


def test_orient_agent_runs_the_merged_checkout_report() -> None:
    orient = _flat((SKILLS / "orient-agent" / "SKILL.md").read_text("utf-8"))
    step0 = orient[orient.index("### Step 0") : orient.index("### Step 1")]
    assert "bash .agents/skills/shared/merged-checkout.sh" in step0
    assert "The user switches the branch" in step0


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


class Checkout:
    """A clone whose ``gh`` answers the merged-PR lookup from a fixed reply."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.work = root / "work"
        origin = root / "origin.git"
        _git("init", "-q", "--bare", "-b", "main", str(origin), cwd=root)
        _git("init", "-q", "-b", "main", str(self.work), cwd=root)
        (self.work / "README").write_text("x")
        _git("add", "-A", cwd=self.work)
        _git("commit", "-qm", "base", cwd=self.work)
        _git("remote", "add", "origin", str(origin), cwd=self.work)
        _git("push", "-q", "origin", "main", cwd=self.work)
        _git("fetch", "-q", "origin", cwd=self.work)
        self.bin = root / "bin"
        self.bin.mkdir()
        self.answer("")

    def answer(self, url: str, *, fail: bool = False) -> None:
        """Make ``gh pr list`` print *url* (the merged PR), or fail."""
        body = "exit 1" if fail else f"printf '%s' '{url}'"
        gh = self.bin / "gh"
        gh.write_text(f"#!/bin/sh\n{body}\n")
        gh.chmod(0o755)

    def run(self) -> subprocess.CompletedProcess[str]:
        env = {
            **os.environ,
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
        }
        return subprocess.run(
            ["bash", str(SCRIPT)],
            cwd=self.work,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )


PR = "https://github.com/CERTCC/Vultron/pull/1"


@pytest.fixture
def checkout(tmp_path: Path) -> Checkout:
    box = Checkout(tmp_path)
    _git("switch", "-q", "-c", "plan/1-done", cwd=box.work)
    box.answer(PR)
    return box


class TestMergedCheckoutReport:
    def test_a_clean_checkout_on_a_merged_branch_is_reported(
        self, checkout: Checkout
    ) -> None:
        result = checkout.run()
        assert result.returncode == 0, result.stderr
        assert f"is on plan/1-done, whose PR {PR} has merged" in result.stdout
        assert "switch main" in result.stdout

    def test_it_reports_and_leaves_the_branch_checked_out(
        self, checkout: Checkout
    ) -> None:
        checkout.run()
        head = subprocess.run(
            ["git", "symbolic-ref", "--short", "HEAD"],
            cwd=checkout.work,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        assert head == "plan/1-done"

    def test_local_changes_keep_it_silent(self, checkout: Checkout) -> None:
        (checkout.work / "README").write_text("edited")
        assert checkout.run().stdout == ""

    def test_a_branch_with_no_merged_pr_is_silent(
        self, checkout: Checkout
    ) -> None:
        checkout.answer("")
        assert checkout.run().stdout == ""

    def test_main_is_silent(self, checkout: Checkout) -> None:
        _git("switch", "-q", "main", cwd=checkout.work)
        assert checkout.run().stdout == ""

    def test_a_detached_head_is_silent(self, checkout: Checkout) -> None:
        _git("checkout", "-q", "--detach", "origin/main", cwd=checkout.work)
        assert checkout.run().stdout == ""

    def test_a_failed_lookup_exits_2_with_its_reason(
        self, checkout: Checkout
    ) -> None:
        checkout.answer("", fail=True)
        result = checkout.run()
        assert result.returncode == 2
        assert "could not look up merged PRs for plan/1-done" in result.stderr
        assert result.stdout == ""


def test_outside_a_checkout_it_exits_2(tmp_path: Path) -> None:
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        cwd=tmp_path,
        env={**os.environ, "GIT_CEILING_DIRECTORIES": str(tmp_path.parent)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "not a git checkout" in result.stderr
