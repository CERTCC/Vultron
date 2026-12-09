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
"""Run pyright on the branch's changed Python files and their test importers.

The local linter step type-checks what the change touches (PAD-18-026); CI's
``lint-pyright`` job type-checks the whole project on every push (PAD-18-027,
ADR-0221). A run over a slice takes seconds, where the whole project takes
minutes.

The files are the branch diff against the merge base with ``origin/<base>``,
committed, uncommitted and untracked, less deleted files, plus the test
files ``targeted-tests`` selects for the same diff (:func:`branch_selection`):
each test importing a changed name or module, each changed module's mirror
test, and the importers of a changed test helper, so one import index answers
both. An unchanged test that calls a changed signature wrongly is then a local
finding, not a CI one (#7036). Only a file inside pyright's own scope is
passed: the ``include`` and ``exclude`` lists of ``pyrightconfig.json``, so
the scope is still declared in one place (IMPLTS-07-021). With no such file
the command passes without running pyright.

The slice still misses an unchanged file under ``vultron/`` that uses a
changed name, and a test that reaches it only through another ``vultron``
module. CI's whole-project run reports those, as it reports a change to
``pyrightconfig.json`` or to pyright's version.
"""

from __future__ import annotations

import argparse
import json
import subprocess  # nosec B404 - runs pyright on paths git listed
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from vultron.metadata.planning.heavy_lock import under_heavy_lock
from vultron.metadata.planning.targeted_tests import branch_selection
from vultron.metadata.specs.backstop import (
    SOURCE_PREFIX,
    TEST_PREFIX,
    BackstopError,
    changed_paths,
    git_toplevel,
    merge_base,
    run_git,
)

#: pyright's configuration file, relative to the repository root.
PYRIGHT_CONFIG = "pyrightconfig.json"

#: The suffixes pyright reads as Python source.
PYTHON_SUFFIXES = (".py", ".pyi")

#: The command the selected files are appended to.
PYRIGHT_ARGV = ("uv", "run", "pyright")

#: A slice of more files than this runs pyright in a heavy-check slot
#: (#5947). A change to a widely imported module selects hundreds of test
#: files, and pyright over them takes the time and memory of a heavy check
#: (664 files took about 130 s, #7036); a smaller slice waits for no slot.
HEAVY_SLICE = 100

#: How long a large slice waits for a slot, in seconds, before the wrapper
#: gives up (exit 75). Below the pre-push mirror's default check timeout
#: (1200 s), so there a long wait is reported as no slot, not as a
#: timed-out pyright; a shorter ``--timeout`` can still end the wait first.
HEAVY_SLICE_WAIT = 600


class PyrightScopeError(ValueError):
    """``pyrightconfig.json`` is missing, unreadable or declares no scope."""


@dataclass(frozen=True)
class PyrightScope:
    """The ``include`` and ``exclude`` patterns pyright checks by."""

    include: tuple[str, ...]
    exclude: tuple[str, ...] = ()

    @classmethod
    def load(cls, root: Path) -> PyrightScope:
        """The scope ``pyrightconfig.json`` at *root* declares."""
        path = root / PYRIGHT_CONFIG
        try:
            config = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise PyrightScopeError(f"{path}: {exc}") from exc
        include = config.get("include") if isinstance(config, dict) else None
        if not include or not all(isinstance(p, str) for p in include):
            raise PyrightScopeError(
                f"{path}: no 'include' list of paths, so the changed files "
                "cannot be limited to pyright's scope"
            )
        exclude = config.get("exclude", [])
        if not all(isinstance(p, str) for p in exclude):
            raise PyrightScopeError(
                f"{path}: 'exclude' is not a list of paths"
            )
        return cls(tuple(include), tuple(exclude))

    def covers(self, path: str) -> bool:
        """Whether pyright, run on the whole project, would check *path*."""
        return any(_matches(path, p) for p in self.include) and not any(
            _matches(path, p) for p in self.exclude
        )


def _matches(path: str, pattern: str) -> bool:
    """Whether *path* is *pattern* or lies under it, as pyright reads one.

    A pattern names a file, a directory, or a glob with ``*`` and ``**``.
    """
    pattern = pattern.strip().rstrip("/")
    if pattern in {"", "."}:
        return True
    pure = PurePosixPath(path)
    return pure.full_match(pattern) or pure.full_match(f"{pattern}/**")


def select_files(
    changed: Iterable[str], scope: PyrightScope, root: Path
) -> list[str]:
    """The changed paths pyright should check: Python source, present, in scope.

    A deleted file has nothing to check, and a path outside the scope is one
    the whole-project run never checks either.
    """
    return sorted(
        {
            path
            for path in changed
            if path.endswith(PYTHON_SUFFIXES)
            and scope.covers(path)
            and (root / path).is_file()
        }
    )


@dataclass(frozen=True)
class PyrightSlice:
    """The files one ``pyright-changed`` run checks, by why each is in it."""

    changed: tuple[str, ...]
    importing: tuple[str, ...] = ()

    @property
    def files(self) -> list[str]:
        """Every file in the slice, sorted, each once."""
        return sorted({*self.changed, *self.importing})


def select_slice(
    changed: Iterable[str],
    importing: Iterable[str],
    scope: PyrightScope,
    root: Path,
) -> PyrightSlice:
    """The slice for a diff: its *changed* paths and the tests *importing* it.

    Both pass the same filter (:func:`select_files`). A test the diff
    changed is listed as changed, not as importing.
    """
    own = select_files(changed, scope, root)
    others = [p for p in select_files(importing, scope, root) if p not in own]
    return PyrightSlice(tuple(own), tuple(others))


def pyright_argv(files: Sequence[str]) -> list[str]:
    """The pyright command for *files*, in a heavy-check slot when large.

    A command already running in a slot takes no second one: the wrapper
    runs a nested command directly (``VULTRON_HEAVY_LOCK_HELD``).
    """
    command = [*PYRIGHT_ARGV, *files]
    if len(files) > HEAVY_SLICE:
        return list(under_heavy_lock(command, wait=HEAVY_SLICE_WAIT))
    return command


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pyright-changed",
        description=(
            "Run pyright on the Python files the branch changed against "
            "origin/<base> and the test files importing them, inside "
            "pyright's configured scope."
        ),
    )
    parser.add_argument("--base", default="main", help="base branch name")
    parser.add_argument(
        "--list",
        action="store_true",
        help="print the selected files and run nothing",
    )
    return parser


def _selected(base: str) -> tuple[Path, PyrightSlice]:
    root = git_toplevel(Path.cwd()).resolve()
    scope = PyrightScope.load(root)
    git = run_git(root)
    # One merge base for both reads, so a fetch between them cannot split
    # the diff across two starting points.
    start = merge_base(git, f"origin/{base}")
    changed = changed_paths(git, start)
    tests = (
        branch_selection(git, root, start).tests
        if any(map(_may_have_importers, changed))
        else []
    )
    return root, select_slice(changed, tests, scope, root)


def _may_have_importers(path: str) -> bool:
    """Whether a change to *path* can select a test file.

    The import index parses every test file, which takes seconds, so it is
    built only when a change can select one. A deleted module counts: the
    tests importing it break. A ``.pyi`` stub selects none: the index maps
    ``.py`` modules only, and the tree holds no stub.
    """
    return path.endswith(".py") and path.startswith(
        (SOURCE_PREFIX, TEST_PREFIX)
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Select the files and run pyright on them; exit with pyright's status."""
    args = _build_parser().parse_args(argv)
    try:
        root, chosen = _selected(args.base)
    except (
        BackstopError,
        PyrightScopeError,
        OSError,
        UnicodeDecodeError,
    ) as exc:
        print(f"pyright-changed: {exc}", file=sys.stderr)
        return 2
    files = chosen.files
    if args.list:
        print("\n".join(files))
        return 0
    if not files:
        print(
            "pyright-changed: no changed Python file in pyright's scope; "
            "nothing to check"
        )
        return 0
    print(
        f"pyright-changed: checking {len(files)} file(s): "
        f"{len(chosen.changed)} changed, "
        f"{len(chosen.importing)} test(s) targeted-tests selects for it",
        flush=True,
    )
    # A fixed argv plus paths git listed, run from the repository root.
    return subprocess.call(pyright_argv(files), cwd=root)  # nosec B603


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
