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
"""Keep a session's launch checkout on current ``origin/main`` (#6866).

Every Claude Code session starts in the launch checkout
(``$CLAUDE_PROJECT_DIR``, ``/app`` in a dev slot) and does its work in
worktrees made from ``origin/main``. Nothing else moves the launch checkout,
so whatever reads its working tree (the question checker, ``spec-dump``, an
orchestrator's grep) reads old code as if it were ``main``.
``.claude/settings.json`` runs :func:`sync` at ``SessionStart``, at
``UserPromptSubmit`` and before each ``ask_check`` hook.

:func:`sync` only ever fast-forwards, and only when nothing can be lost: the
checkout is on ``main``, has no staged or unstaged change and no merge,
rebase, cherry-pick or revert in progress, no other worktree has ``main``
checked out (the ``.git`` directory may be shared with the host, whose
checkout must not see its branch move under it), and ``HEAD`` is an ancestor
of ``origin/main``. It never resets, stashes, rebases or switches. Untracked
and ignored files stay: ``git merge --ff-only --no-overwrite-ignore``
refuses to overwrite either. It never fails its caller: every problem
becomes one line of output and exit status 0. It runs ``git`` with no
automatic ``gc`` (which would prune the host's worktrees) and no optional
``index.lock``.

The module uses only the standard library, so a hook can run it by path with
``python3 -I`` before ``uv`` has synced any environment.
"""

from __future__ import annotations

import os
import subprocess  # nosec B404 - runs fixed git commands only
import sys
import time
from dataclasses import dataclass
from pathlib import Path

#: Seconds after a fetch during which another fetch is skipped.
FETCH_INTERVAL_SECONDS = 60.0

#: Seconds one ``git fetch`` may take before it is abandoned. A prompt waits
#: on it, so a hung network costs at most this, once per ``FETCH_INTERVAL``.
FETCH_TIMEOUT_SECONDS = 10.0

#: Seconds any other ``git`` call may take.
GIT_TIMEOUT_SECONDS = 10.0

#: Seconds the sync may have spent and still start the ``git merge``. With
#: the merge's own timeout it ends inside the hooks' 60 s, so a hook is never
#: killed part-way through a merge, which would leave ``index.lock`` behind.
MERGE_START_BUDGET_SECONDS = 30.0

#: Set on every ``git`` call. No automatic ``gc``, because ``gc --auto`` runs
#: ``git worktree prune`` on a ``.git`` that may be shared with the host.
_GIT_CONFIG = ("-c", "gc.auto=0", "-c", "maintenance.auto=false")

#: Set in every ``git`` call's environment. No credential prompt, and no
#: optional ``index.lock``, so ``git status`` never fails a user's own command.
_GIT_ENV = {"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"}

#: The branch the launch checkout follows, and the ref it follows.
MAIN = "main"
UPSTREAM = "origin/main"

#: Written on every fetch attempt, so an offline host is not retried each prompt.
FETCH_STAMP = "vultron-fetch-stamp"

_IN_PROGRESS = (
    "MERGE_HEAD",
    "CHERRY_PICK_HEAD",
    "REVERT_HEAD",
    "rebase-merge",
    "rebase-apply",
)


class GitFailed(RuntimeError):
    """A ``git`` call could not run or exited non-zero."""


@dataclass(frozen=True)
class SyncResult:
    """What :func:`sync` did: ``moved``, or why not, and one line saying so."""

    moved: bool
    message: str | None


def run_git(
    root: Path,
    *args: str,
    timeout: float = GIT_TIMEOUT_SECONDS,
) -> str:
    """Run ``git *args`` in ``root``; raise :class:`GitFailed` on any failure."""
    env = {**os.environ, **_GIT_ENV}
    try:
        proc = subprocess.run(  # nosec B603 B607 - fixed git argv
            ["git", *_GIT_CONFIG, *args],
            cwd=root,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            env=env,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitFailed(f"git {args[0]}: {exc}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip().splitlines()
        raise GitFailed(
            f"git {args[0]}: {detail[-1] if detail else f'exit {proc.returncode}'}"
        )
    return proc.stdout.strip()


def _succeeds(root: Path, *args: str) -> bool:
    try:
        run_git(root, *args)
    except GitFailed:
        return False
    return True


def _git_path(root: Path, name: str) -> Path:
    path = Path(run_git(root, "rev-parse", "--git-path", name))
    return path if path.is_absolute() else root / path


def _last_fetch(root: Path) -> float:
    times = [
        p.stat().st_mtime
        for p in (_git_path(root, FETCH_STAMP), _git_path(root, "FETCH_HEAD"))
        if p.exists()
    ]
    return max(times, default=0.0)


def fetch_main(
    root: Path,
    *,
    interval: float = FETCH_INTERVAL_SECONDS,
    now: float | None = None,
) -> str | None:
    """Fetch ``origin``'s ``main`` unless a fetch ran in the last ``interval`` s.

    Returns a one-line warning when the fetch failed, else ``None``; the
    caller goes on with the ``origin/main`` it already has. A skipped fetch
    is not a failure. The stamp and ``FETCH_HEAD`` are per worktree, so only
    an earlier fetch from this same checkout throttles this one.
    """
    current = time.time() if now is None else now
    if current - _last_fetch(root) < interval:
        return None
    stamp = _git_path(root, FETCH_STAMP)
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.touch()
    try:
        run_git(
            root,
            "fetch",
            "--quiet",
            "--no-tags",
            "origin",
            MAIN,
            timeout=FETCH_TIMEOUT_SECONDS,
        )
    except GitFailed as exc:
        return f"could not fetch origin/main ({exc})"
    return None


def _refusal(root: Path) -> str | None:
    """Why ``root`` must not be moved, or ``None`` when a move is safe."""
    try:
        branch = run_git(root, "symbolic-ref", "--quiet", "--short", "HEAD")
    except GitFailed:
        return "HEAD is detached, not on main"
    if branch != MAIN:
        return f"it is on branch {branch}, not main"
    if run_git(root, "status", "--porcelain", "--untracked-files=no"):
        return "it has staged or unstaged changes"
    for name in _IN_PROGRESS:
        if _git_path(root, name).exists():
            return f"a git operation is in progress ({name})"
    if _main_checked_out_elsewhere(root):
        return "main is also checked out in another worktree"
    if not _succeeds(root, "merge-base", "--is-ancestor", "HEAD", UPSTREAM):
        return (
            "main has commits that origin/main does not (not a fast-forward)"
        )
    return None


def _main_checked_out_elsewhere(root: Path) -> bool:
    here = Path(run_git(root, "rev-parse", "--show-toplevel")).resolve()
    path: Path | None = None
    for line in run_git(root, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            path = Path(line.removeprefix("worktree ")).resolve()
        elif line == f"branch refs/heads/{MAIN}" and path != here:
            return True
    return False


def _behind(root: Path) -> int:
    return int(run_git(root, "rev-list", "--count", f"HEAD..{UPSTREAM}"))


def sync(
    root: Path,
    *,
    quiet: bool = False,
    interval: float = FETCH_INTERVAL_SECONDS,
    now: float | None = None,
) -> SyncResult:
    """Fast-forward the checkout at ``root`` to ``origin/main`` when it is safe.

    Says nothing when the checkout is current. Otherwise the message says
    what moved, or why nothing did; with ``quiet`` (the hook run at every
    prompt) only a move is reported, since the session-start run already
    said why the checkout stays. Never raises.
    """
    result = _sync(root, interval=interval, now=now)
    if quiet and not result.moved:
        return SyncResult(False, None)
    return result


def _sync(root: Path, *, interval: float, now: float | None) -> SyncResult:
    started = time.monotonic()
    try:
        warning = fetch_main(root, interval=interval, now=now)
        prefix = f"{warning}; " if warning else ""
        if not _succeeds(root, "rev-parse", "--verify", "--quiet", UPSTREAM):
            return SyncResult(False, f"{prefix}{root} has no {UPSTREAM}.")
        behind = _behind(root)
        if behind == 0:
            return SyncResult(False, warning)
        refusal = _refusal(root)
        if refusal is not None:
            return SyncResult(
                False,
                f"{prefix}{root} is {behind} commits behind {UPSTREAM} and"
                f" was not moved: {refusal}.",
            )
        if time.monotonic() - started > MERGE_START_BUDGET_SECONDS:
            return SyncResult(
                False,
                f"{prefix}{root} is {behind} commits behind {UPSTREAM} and"
                " was not moved: git was too slow to finish in the hook's time.",
            )
        # An ignored file may be the user's own: never overwrite one.
        run_git(
            root,
            "merge",
            "--ff-only",
            "--no-overwrite-ignore",
            "--quiet",
            UPSTREAM,
        )
        return SyncResult(
            True,
            f"{prefix}{root} fast-forwarded {behind} commits to {UPSTREAM}.",
        )
    # The hook must never stop a session: any failure is one line, exit 0.
    except Exception as exc:  # noqa: BLE001
        return SyncResult(False, f"{root} was not synced: {exc}")


def main(argv: list[str] | None = None) -> int:
    """``python3 -I main_checkout.py [--quiet] [ROOT]``; ROOT defaults to the project.

    Always exits 0, whatever happened (#6866).
    """
    args = list(sys.argv[1:] if argv is None else argv)
    quiet = "--quiet" in args
    rest = [a for a in args if a != "--quiet"]
    target = rest[0] if rest else os.environ.get("CLAUDE_PROJECT_DIR", ".")
    result = sync(Path(target), quiet=quiet)
    if result.message:
        print(f"main-checkout: {result.message}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
