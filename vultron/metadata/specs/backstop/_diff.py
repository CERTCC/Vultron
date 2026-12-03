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
"""Diff parsing and git change collection (SR-12-001)."""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

from vultron.metadata.git_runner import GitRunner, git_runner
from vultron.metadata.specs.backstop._model import (
    BackstopError,
    FileChange,
)

_HUNK_RE = re.compile(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@")


def _hunk_lines(line: str) -> set[int]:
    match = _HUNK_RE.match(line)
    if match is None:
        return set()
    start = int(match.group(1))
    count = int(match.group(2) or "1")
    if count == 0:  # pure deletion: mark the line it followed
        return {max(start, 1)}
    return set(range(start, start + count))


def parse_diff_hunks(diff: str) -> tuple[dict[str, set[int]], set[str]]:
    """Parse ``git diff -U0`` output into changed new-side lines per file.

    Returns:
        ``(changed, deleted)``: new-side line numbers per surviving ``.py``
        file, and the paths of deleted ``.py`` files.
    """
    changed: dict[str, set[int]] = {}
    deleted: set[str] = set()
    old_path = current = None
    for line in diff.splitlines():
        if line.startswith("--- "):
            old_path = line[6:] if line.startswith("--- a/") else None
        elif line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else None
            if current is None and old_path and old_path.endswith(".py"):
                deleted.add(old_path)
            if current is not None and not current.endswith(".py"):
                current = None
        elif current is not None and line.startswith("@@"):
            changed.setdefault(current, set()).update(_hunk_lines(line))
    return changed, deleted


def run_git(root: Path) -> GitRunner:
    """A :data:`~vultron.metadata.git_runner.GitRunner` for the repository at *root*.

    A failure raises :class:`BackstopError`, the error every backstop caller
    reports, carrying git's stderr (:func:`~vultron.metadata.git_runner.git_runner`).
    """
    return git_runner(root, BackstopError)


def git_toplevel(cwd: Path) -> Path:
    """Return the git work-tree root containing *cwd*."""
    return Path(run_git(cwd)(["rev-parse", "--show-toplevel"]).strip())


def merge_base(git: GitRunner, base: str) -> str:
    """The merge base of *base* and ``HEAD``: where the branch diff starts."""
    return git(["merge-base", base, "HEAD"]).strip()


#: Lists a path as its bytes, never C-quoted: by default git writes a path
#: with a non-ASCII byte as ``"caf\\303\\251.py"``, which names no file, so
#: a check would drop it without a word.
_UNQUOTED = ("-c", "core.quotePath=false")


def _untracked(git: GitRunner, *pathspec: str) -> list[str]:
    listing = git(
        [
            *_UNQUOTED,
            "ls-files",
            "--others",
            "--exclude-standard",
            "--",
            *pathspec,
        ]
    )
    return listing.splitlines()


def changed_paths(git: GitRunner, start: str) -> list[str]:
    """Every path the branch changes since *start*, of any file type.

    *start* is the :func:`merge_base`. The branch diff runs from it to the
    working tree, so committed, uncommitted, and untracked changes all count,
    and a renamed path is listed under both names (``--no-renames``).
    """
    diff = git(
        [*_UNQUOTED, "diff", "--name-only", "--no-renames", start, "--"]
    )
    return sorted(set(diff.splitlines()) | set(_untracked(git)))


def base_changed_paths(git: GitRunner, start: str, base: str) -> list[str]:
    """Paths *base* changed since *start*, its merge base with ``HEAD``."""
    diff = git(
        [*_UNQUOTED, "diff", "--name-only", "--no-renames", start, base, "--"]
    )
    return sorted(set(diff.splitlines()))


def collect_git_changes(
    git: GitRunner, root: Path, base: str
) -> list[FileChange]:
    """Collect committed, uncommitted, and untracked ``.py`` changes."""
    merge_base_sha = merge_base(git, base)
    # ``--src-prefix``/``--dst-prefix`` pin the ``a/``/``b/`` prefixes that
    # :func:`parse_diff_hunks` matches on. Without them, a user's
    # ``diff.mnemonicPrefix`` or ``diff.noprefix`` config renames them and
    # every file parses as unchanged — a silent exit 0 on the blocking gate.
    diff = git(
        [
            "diff",
            "-U0",
            "--no-color",
            "--no-ext-diff",
            "--no-renames",
            "--src-prefix=a/",
            "--dst-prefix=b/",
            merge_base_sha,
            "--",
            "vultron",
            "test",
        ]
    )
    changed, deleted = parse_diff_hunks(diff)
    changes = [
        FileChange(p, (root / p).read_text(encoding="utf-8"), frozenset(ls))
        for p, ls in changed.items()
    ]
    changes += [
        FileChange(p, git(["show", f"{merge_base_sha}:{p}"])) for p in deleted
    ]
    changes += [
        FileChange(p, (root / p).read_text(encoding="utf-8"))
        for p in _untracked(git, "vultron", "test")
        if p.endswith(".py")
    ]
    return sorted(changes, key=lambda c: c.path)


def changes_from_paths(root: Path, paths: Iterable[str]) -> list[FileChange]:
    """Treat each of *paths* as fully changed (``--paths`` mode).

    A path that does not exist yet is not an error: ``--paths`` is how
    ``deepen-context`` runs the backstop at planning time, naming the files the
    work will touch before any of them exists. Such a file contributes no
    symbols, but its path still matches mirror tests and statements.
    """
    changes = []
    for raw in paths:
        full = (Path.cwd() / raw).resolve()
        try:
            rel = full.relative_to(root).as_posix()
        except ValueError as exc:
            raise BackstopError(f"{raw} is outside {root}: {exc}") from exc
        try:
            source = full.read_text(encoding="utf-8")
        except FileNotFoundError:
            source = ""
        except OSError as exc:
            raise BackstopError(f"cannot read {raw}: {exc}") from exc
        changes.append(FileChange(rel, source))
    return changes
