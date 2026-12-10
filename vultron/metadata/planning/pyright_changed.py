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
"""Run pyright on the branch's changed Python files only (PAD-18-026).

The local linter step type-checks what the change touches; CI's
``lint-pyright`` job type-checks the whole project on every push (PAD-18-027,
ADR-0221). A run over a few files takes seconds, where the whole project
takes minutes.

The files are the branch diff against the merge base with ``origin/<base>``,
committed, uncommitted and untracked, less deleted files. Only a file inside
pyright's own scope is passed: the ``include`` and ``exclude`` lists of
``pyrightconfig.json``, so the scope is still declared in one place
(IMPLTS-07-021). With no such file the command passes without running
pyright.

The slice misses one failure on purpose: an unchanged file that calls a
changed signature wrongly. CI's whole-project run reports it, as it reports
a change to ``pyrightconfig.json`` or to pyright's version. Adding the
unchanged tests importing a changed module would catch few such failures
and make the slice hundreds of files on many branches, each a run that
waits for a heavy-check slot, so the command neither selects them nor takes
a slot (#7207).
"""

from __future__ import annotations

import argparse
import json
import subprocess  # nosec B404 - runs pyright on paths git listed
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from vultron.metadata.ontology import ONTOLOGY_GROUP
from vultron.metadata.specs.backstop import (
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

#: The command the selected files are appended to.  It installs the
#: ``ontology`` group, which a plain ``uv sync`` leaves out, so the ontology
#: generators and their tests resolve ``rdflib`` (IMPLTS-06-003, ADR-0238).
PYRIGHT_ARGV = ("uv", "run", "--group", ONTOLOGY_GROUP, "pyright")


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


def pyright_argv(files: Sequence[str]) -> list[str]:
    """The pyright command for *files*."""
    return [*PYRIGHT_ARGV, *files]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pyright-changed",
        description=(
            "Run pyright on the Python files the branch changed against "
            "origin/<base>, inside pyright's configured scope."
        ),
    )
    parser.add_argument("--base", default="main", help="base branch name")
    parser.add_argument(
        "--list",
        action="store_true",
        help="print the selected files and run nothing",
    )
    return parser


def _selected(base: str) -> tuple[Path, list[str]]:
    root = git_toplevel(Path.cwd())
    git = run_git(root)
    start = merge_base(git, f"origin/{base}")
    files = select_files(
        changed_paths(git, start), PyrightScope.load(root), root
    )
    return root, files


def main(argv: Sequence[str] | None = None) -> int:
    """Select the files and run pyright on them; exit with pyright's status."""
    args = _build_parser().parse_args(argv)
    try:
        root, files = _selected(args.base)
    except (BackstopError, PyrightScopeError) as exc:
        print(f"pyright-changed: {exc}", file=sys.stderr)
        return 2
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
        f"pyright-changed: checking {len(files)} changed file(s)", flush=True
    )
    # A fixed argv plus paths git listed, run from the repository root.
    return subprocess.call(pyright_argv(files), cwd=root)  # nosec B603


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
