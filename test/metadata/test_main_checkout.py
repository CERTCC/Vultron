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
"""The launch checkout follows ``origin/main``, and only when nothing is lost (#6866).

Each test builds an ``origin`` with a ``seed`` clone that pushes to it and a
``work`` clone that plays the launch checkout (``_origin_repos.py``).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from test.metadata._git_repo import commit_all, git, head_sha
from test.metadata._origin_repos import Repos
from vultron.metadata import main_checkout
from vultron.metadata.main_checkout import main, sync

SCRIPT = Path(main_checkout.__file__)
SETTINGS = Path(__file__).resolve().parents[2] / ".claude" / "settings.json"


def _sync(root: Path, **kwargs: bool) -> main_checkout.SyncResult:
    return sync(root, interval=0, **kwargs)


def test_a_clean_checkout_behind_main_is_fast_forwarded(
    origin_repos: Repos,
) -> None:
    new = origin_repos.push_new_commit()
    result = _sync(origin_repos.work)
    assert result.moved
    assert head_sha(origin_repos.work) == new
    assert (origin_repos.work / "new.txt").exists()
    assert result.message is not None
    assert "fast-forwarded 1 commits" in result.message


def test_a_current_checkout_says_nothing(origin_repos: Repos) -> None:
    assert _sync(origin_repos.work) == main_checkout.SyncResult(False, None)


def test_untracked_files_stay_and_do_not_block_the_move(
    origin_repos: Repos,
) -> None:
    (origin_repos.work / "scratch.txt").write_text("mine")
    new = origin_repos.push_new_commit()
    assert _sync(origin_repos.work).moved
    assert head_sha(origin_repos.work) == new
    assert (origin_repos.work / "scratch.txt").read_text() == "mine"


def _refused(origin_repos: Repos, reason: str) -> None:
    before = head_sha(origin_repos.work)
    result = _sync(origin_repos.work)
    assert not result.moved
    assert head_sha(origin_repos.work) == before
    assert result.message is not None
    assert "was not moved" in result.message
    assert reason in result.message


def test_an_unstaged_change_refuses_the_move(origin_repos: Repos) -> None:
    (origin_repos.work / "tracked.txt").write_text("edited\n")
    origin_repos.push_new_commit()
    _refused(origin_repos, "staged or unstaged changes")
    assert (origin_repos.work / "tracked.txt").read_text() == "edited\n"


def test_a_staged_change_refuses_the_move(origin_repos: Repos) -> None:
    (origin_repos.work / "staged.txt").write_text("staged")
    git(origin_repos.work, "add", "staged.txt")
    origin_repos.push_new_commit()
    _refused(origin_repos, "staged or unstaged changes")


def test_a_checkout_on_another_branch_is_not_moved(
    origin_repos: Repos,
) -> None:
    git(origin_repos.work, "switch", "-q", "-c", "task/x")
    origin_repos.push_new_commit()
    _refused(origin_repos, "on branch task/x, not main")


def test_a_detached_checkout_is_not_moved(origin_repos: Repos) -> None:
    git(origin_repos.work, "switch", "-q", "--detach")
    origin_repos.push_new_commit()
    _refused(origin_repos, "detached")


def test_a_main_with_local_commits_is_not_a_fast_forward(
    origin_repos: Repos,
) -> None:
    (origin_repos.work / "local.txt").write_text("local")
    commit_all(origin_repos.work, "local work")
    origin_repos.push_new_commit()
    _refused(origin_repos, "not a fast-forward")
    assert (origin_repos.work / "local.txt").exists()


@pytest.mark.parametrize(
    "marker", ["MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD"]
)
def test_an_operation_in_progress_refuses_the_move(
    origin_repos: Repos, marker: str
) -> None:
    origin_repos.push_new_commit()
    (origin_repos.work / ".git" / marker).write_text(
        head_sha(origin_repos.work) + "\n"
    )
    _refused(origin_repos, f"in progress ({marker})")


def test_an_ignored_file_main_starts_tracking_is_not_overwritten(
    origin_repos: Repos,
) -> None:
    (origin_repos.work / ".git" / "info" / "exclude").write_text("local.env\n")
    (origin_repos.work / "local.env").write_text("mine")
    origin_repos.push_new_commit("local.env")
    before = head_sha(origin_repos.work)
    result = _sync(origin_repos.work)
    assert not result.moved
    assert head_sha(origin_repos.work) == before
    assert (origin_repos.work / "local.env").read_text() == "mine"
    assert result.message is not None
    assert "was not synced" in result.message


def test_an_untracked_file_main_starts_tracking_is_not_overwritten(
    origin_repos: Repos,
) -> None:
    (origin_repos.work / "scratch.txt").write_text("mine")
    origin_repos.push_new_commit("scratch.txt")
    before = head_sha(origin_repos.work)
    result = _sync(origin_repos.work)
    assert not result.moved
    assert head_sha(origin_repos.work) == before
    assert (origin_repos.work / "scratch.txt").read_text() == "mine"


def test_a_slow_sync_does_not_start_the_merge(
    origin_repos: Repos, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Too late to finish inside the hook's timeout: a kill mid-merge would
    # leave index.lock behind.
    monkeypatch.setattr(main_checkout, "MERGE_START_BUDGET_SECONDS", -1.0)
    origin_repos.push_new_commit()
    _refused(origin_repos, "too slow")


def test_git_runs_with_no_gc_no_optional_locks_and_no_stdin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}

    def fake_run(
        argv: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        seen.update(kwargs, argv=argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(main_checkout.subprocess, "run", fake_run)
    main_checkout.run_git(tmp_path, "status")
    assert seen["argv"] == [
        "git",
        "-c",
        "gc.auto=0",
        "-c",
        "maintenance.auto=false",
        "status",
    ]
    env = seen["env"]
    assert isinstance(env, dict)
    assert env["GIT_OPTIONAL_LOCKS"] == "0"
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    assert seen["stdin"] is subprocess.DEVNULL


def test_a_fetch_that_times_out_warns_and_never_raises(
    origin_repos: Repos, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_run = subprocess.run

    def slow_fetch(argv: list[str], **kwargs: object) -> object:
        if "fetch" in argv:
            raise subprocess.TimeoutExpired(
                argv, main_checkout.FETCH_TIMEOUT_SECONDS
            )
        return real_run(argv, **kwargs)  # type: ignore[call-overload]

    monkeypatch.setattr(main_checkout.subprocess, "run", slow_fetch)
    result = _sync(origin_repos.work)
    assert not result.moved
    assert result.message is not None
    assert "could not fetch origin/main" in result.message


def test_main_checked_out_in_another_worktree_is_not_moved(
    origin_repos: Repos, tmp_path: Path
) -> None:
    # A shared .git: the host's checkout of main must not see its branch move.
    git(origin_repos.work, "switch", "-q", "--detach")
    git(
        origin_repos.work,
        "worktree",
        "add",
        "-q",
        "-f",
        str(tmp_path / "host"),
        "main",
    )
    git(origin_repos.work, "switch", "-q", "--ignore-other-worktrees", "main")
    origin_repos.push_new_commit()
    _refused(origin_repos, "main is also checked out in another worktree")


def test_a_failed_fetch_warns_and_never_raises(
    origin_repos: Repos, tmp_path: Path
) -> None:
    git(
        origin_repos.work,
        "remote",
        "set-url",
        "origin",
        str(tmp_path / "gone.git"),
    )
    result = _sync(origin_repos.work)
    assert not result.moved
    assert result.message is not None
    assert "could not fetch origin/main" in result.message


def test_a_failed_fetch_still_moves_to_the_known_origin_main(
    origin_repos: Repos, tmp_path: Path
) -> None:
    # Another worktree's fetch updated origin/main; this fetch fails.
    new = origin_repos.push_new_commit()
    git(origin_repos.work, "fetch", "-q", "origin")
    git(
        origin_repos.work,
        "remote",
        "set-url",
        "origin",
        str(tmp_path / "gone.git"),
    )
    result = _sync(origin_repos.work)
    assert result.moved
    assert head_sha(origin_repos.work) == new


def test_a_recent_fetch_is_not_repeated(origin_repos: Repos) -> None:
    git(origin_repos.work, "fetch", "-q", "origin")
    origin_repos.push_new_commit()
    assert not sync(origin_repos.work, interval=3600).moved
    assert sync(origin_repos.work, interval=0).moved


def test_quiet_reports_a_move_but_not_a_refusal(origin_repos: Repos) -> None:
    (origin_repos.work / "tracked.txt").write_text("edited\n")
    origin_repos.push_new_commit()
    assert _sync(origin_repos.work, quiet=True) == main_checkout.SyncResult(
        False, None
    )
    git(origin_repos.work, "checkout", "-q", "--", "tracked.txt")
    result = _sync(origin_repos.work, quiet=True)
    assert result.moved
    assert result.message is not None


def test_not_a_repository_exits_zero_with_one_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(tmp_path)]) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert len(out) == 1
    assert out[0].startswith("main-checkout:")


def test_the_script_runs_isolated_with_no_project_on_the_path(
    origin_repos: Repos,
) -> None:
    # The hooks run it with `python3 -I` by path, before any venv sync, so it
    # may import nothing but the standard library.
    new = origin_repos.push_new_commit()
    proc = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), str(origin_repos.work)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "fast-forwarded" in proc.stdout
    assert head_sha(origin_repos.work) == new


def _commands(event: str) -> list[str]:
    hooks = json.loads(SETTINGS.read_text())["hooks"][event]
    return [h["command"] for entry in hooks for h in entry["hooks"]]


@pytest.mark.parametrize(
    "event", ["SessionStart", "UserPromptSubmit", "Stop", "PreToolUse"]
)
def test_every_hook_syncs_the_launch_checkout_first(event: str) -> None:
    (command,) = _commands(event)
    assert command.startswith(
        'python3 -I "$CLAUDE_PROJECT_DIR/vultron/metadata/main_checkout.py"'
    )
    # A hook whose sync fails must still run, and never fail the session.
    first = command.split(";")[0]
    assert first.rstrip().endswith("|| true")


@pytest.mark.parametrize("event", ["Stop", "PreToolUse"])
def test_the_ask_check_hooks_keep_the_sync_off_their_json_stdout(
    event: str,
) -> None:
    (command,) = _commands(event)
    first, rest = command.split(";", 1)
    assert "--quiet >&2" in first
    assert "ask_check hook" in rest


def _project_with_script(origin_repos: Repos) -> Path:
    # The hooks run the script from the project they sync; give the work
    # clone an untracked copy, which never blocks a fast-forward.
    target = origin_repos.work / "vultron" / "metadata" / SCRIPT.name
    target.parent.mkdir(parents=True)
    target.write_text(SCRIPT.read_text())
    return origin_repos.work


def _run_first_command(
    event: str, project: Path, cwd: Path, path: str
) -> subprocess.CompletedProcess[str]:
    (command,) = _commands(event)
    return subprocess.run(
        ["/bin/sh", "-c", command.split(";")[0]],
        cwd=cwd,
        env={
            "CLAUDE_PROJECT_DIR": str(project),
            "PATH": path,
            "HOME": str(cwd),
        },
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    "event", ["SessionStart", "UserPromptSubmit", "Stop", "PreToolUse"]
)
def test_each_hook_command_syncs_from_any_working_directory(
    event: str, origin_repos: Repos, tmp_path: Path
) -> None:
    project = _project_with_script(origin_repos)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    new = origin_repos.push_new_commit()
    path = f"{Path(sys.executable).parent}:/usr/bin:/bin"
    proc = _run_first_command(event, project, elsewhere, path)
    assert proc.returncode == 0, proc.stderr
    assert head_sha(origin_repos.work) == new
    if event in ("Stop", "PreToolUse"):
        # The ask_check hook after it owns stdout, which must stay JSON.
        assert proc.stdout == ""
        assert "fast-forwarded" in proc.stderr


@pytest.mark.parametrize(
    "event", ["SessionStart", "UserPromptSubmit", "Stop", "PreToolUse"]
)
def test_a_hook_with_no_python_still_exits_zero(
    event: str, origin_repos: Repos, tmp_path: Path
) -> None:
    # A venv mid-update can leave no `python3` on the PATH.
    empty = tmp_path / "no-python"
    empty.mkdir()
    proc = _run_first_command(
        event, _project_with_script(origin_repos), tmp_path, str(empty)
    )
    assert proc.returncode == 0, proc.stderr
