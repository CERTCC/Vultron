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

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from test.metadata._agent_docs import skill_steps
from test.metadata._script_sandbox import commit, git, run_script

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
        assert "`EnterWorktree`" in step
        assert f"path: {OWN}" in step
        assert f"cd {OWN} &&" in step  # the fallback when the tool refuses
        assert "never `git worktree prune`" in step
        assert "git rev-parse --show-toplevel # <LAUNCH>" in step

    def test_step_4_brings_it_to_main_after_each_merge(self) -> None:
        step = _steps()["4"]
        sync = f"git -C {OWN} checkout --detach origin/main"
        assert f"git -C {OWN} fetch origin main" in step
        assert sync in step
        assert step.index("gh pr merge") < step.index(sync)

    def test_step_6_leaves_and_removes_it(self) -> None:
        step = _steps()["6"]
        remove = f"`git worktree remove {OWN}`"
        assert "`ExitWorktree` with `keep`" in step
        assert remove in step
        assert "--force" not in step
        assert step.index("release-epic.sh") < step.index("ExitWorktree")
        assert step.index("ExitWorktree") < step.index(remove)

    def test_the_reference_names_its_commands(self) -> None:
        ref = _flat((EPIC_RUN / "REFERENCE.md").read_text(encoding="utf-8"))
        assert f"Your own worktree, `{OWN}`" in ref
        assert "`git checkout --detach origin/main`" in ref
        assert "`<LAUNCH>/.claude/work-epic-<EPIC>.json`" in ref
        assert "`<LAUNCH>/.claude/work-epic-<EPIC>.json`" in _steps()["4"]


class TestAnEditorDiagnosticIsUnverifiedUntilPyrightRuns:
    RULE = "PYTHONPATH= uv run pyright-changed"

    def test_the_epic_run_states_it(self) -> None:
        step = _steps()["5"]
        rule = step[step.index("**Editor diagnostic:**") :]
        assert self.RULE in rule.split("- **")[0]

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
    assert "Exit 2" in step0  # a failed check is a note, not a stop


BRANCH = "plan/1-done"
PR = "https://github.com/CERTCC/Vultron/pull/1"
SCRIPT_NAME = SCRIPT.name

needs_jq = pytest.mark.skipif(
    shutil.which("jq") is None, reason="the stand-in gh applies --jq with jq"
)


class Checkout:
    """A clone of a bare origin, on a branch, with a stand-in ``gh``."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.origin = root / "origin.git"
        self.work = root / "work"
        git(root, "init", "-q", "--bare", "-b", "main", str(self.origin))
        git(root, "init", "-q", "-b", "main", str(self.work))
        commit(self.work, "README", "x", "base")
        git(self.work, "remote", "add", "origin", str(self.origin))
        git(self.work, "push", "-q", "origin", "main")
        git(self.work, "fetch", "-q", "origin")
        git(self.work, "switch", "-q", "-c", BRANCH)
        commit(self.work, "done", "y", "the merged work")
        self.prs: list[dict[str, str]] = [
            {"url": PR, "headRefOid": git(self.work, "rev-parse", "HEAD")}
        ]
        self.gh_fails = False

    def advance_main(self) -> None:
        """Land one commit on origin's ``main`` from another clone."""
        other = self.root / "other"
        git(self.root, "clone", "-q", str(self.origin), str(other))
        commit(other, "later", "z", "later on main")
        git(other, "push", "-q", "origin", "main")

    def run(self) -> subprocess.CompletedProcess[str]:
        rule: dict[str, object] = {
            "match": ["pr list", "--head", BRANCH, "--state merged"],
            "stdout": json.dumps(self.prs),
        }
        if self.gh_fails:
            rule["exit"] = 1
        return run_script(self.root, SCRIPT_NAME, cwd=self.work, rules=[rule])

    def head_branch(self) -> str:
        return git(self.work, "symbolic-ref", "--short", "HEAD")


@pytest.fixture
def checkout(tmp_path: Path) -> Checkout:
    return Checkout(tmp_path)


@needs_jq
class TestMergedCheckoutReport:
    def test_a_clean_checkout_on_a_merged_branch_is_reported(
        self, checkout: Checkout
    ) -> None:
        result = checkout.run()
        assert result.returncode == 0, result.stderr
        assert f"is on {BRANCH}, whose PR {PR} has merged" in result.stdout
        assert "0 commits behind origin/main" in result.stdout
        assert "switch main" in result.stdout

    def test_the_behind_count_is_read_after_a_fetch(
        self, checkout: Checkout
    ) -> None:
        checkout.advance_main()
        assert "1 commits behind origin/main" in checkout.run().stdout

    def test_an_unreadable_count_prints_a_question_mark(
        self, checkout: Checkout
    ) -> None:
        git(checkout.work, "remote", "remove", "origin")
        assert "? commits behind origin/main" in checkout.run().stdout

    def test_it_reports_and_leaves_the_branch_checked_out(
        self, checkout: Checkout
    ) -> None:
        checkout.run()
        assert checkout.head_branch() == BRANCH

    def test_a_merged_pr_on_another_commit_is_not_this_branch(
        self, checkout: Checkout
    ) -> None:
        # A reused branch name, or a fork's PR of the same name, merged a
        # different head commit.
        checkout.prs = [{"url": PR, "headRefOid": "0" * 40}]
        assert checkout.run().stdout == ""

    def test_local_changes_keep_it_silent(self, checkout: Checkout) -> None:
        (checkout.work / "README").write_text("edited")
        assert checkout.run().stdout == ""

    def test_a_branch_with_no_merged_pr_is_silent(
        self, checkout: Checkout
    ) -> None:
        checkout.prs = []
        assert checkout.run().stdout == ""

    def test_main_is_silent(self, checkout: Checkout) -> None:
        git(checkout.work, "switch", "-q", "main")
        assert checkout.run().stdout == ""

    def test_a_detached_head_is_silent(self, checkout: Checkout) -> None:
        git(checkout.work, "checkout", "-q", "--detach", "origin/main")
        assert checkout.run().stdout == ""

    def test_a_failed_lookup_exits_2_with_its_reason(
        self, checkout: Checkout
    ) -> None:
        checkout.gh_fails = True
        result = checkout.run()
        assert result.returncode == 2
        assert f"could not look up merged PRs for {BRANCH}" in result.stderr
        assert result.stdout == ""

    def test_a_failed_git_status_exits_2(self, checkout: Checkout) -> None:
        # A corrupt index makes `git status` fail; it must not read as clean.
        (checkout.work / ".git" / "index").write_bytes(b"not an index")
        result = checkout.run()
        assert result.returncode == 2
        assert "git status failed" in result.stderr
        assert result.stdout == ""


def test_outside_a_checkout_it_exits_2(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    result = run_script(
        tmp_path,
        SCRIPT_NAME,
        cwd=outside,
        rules=[],
        env={"GIT_CEILING_DIRECTORIES": str(tmp_path)},
    )
    assert result.returncode == 2
    assert "not a git checkout" in result.stderr


def test_an_unborn_branch_is_silent(tmp_path: Path) -> None:
    work = tmp_path / "work"
    git(tmp_path, "init", "-q", "-b", BRANCH, str(work))
    result = run_script(tmp_path, SCRIPT_NAME, cwd=work, rules=[])
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
