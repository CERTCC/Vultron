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
"""File-size budgets, and the PR-only guard that a file over one only shrinks.

Two size ratchets share this module: the CS-18 module-size ratchet
(``test/architecture/test_module_size_ratchet.py``, with BTND-07-004's
``nodes/`` check) and the ``AGENTS.md`` size ratchet
(``test/metadata/test_agents_md_size_ratchet.py``). Each holds a file set to
an absolute budget, keeps a baseline of the files already over it, and must
stop a baseline file from growing.

A committed per-file ceiling would do the last part badly either way: held
tight, it is a count pin that races every concurrent PR touching the file
(#3984); held one-sided, it collects silent slack the file can regrow into
(#3959). So the baselines record paths only, and :func:`grown_since_base`
compares each baseline file's size at the merge base with the base branch
and in the working tree, failing a branch for each one it grew. Sizes add
across non-conflicting merges, so two PRs that each shrink or hold a file
cannot together grow it. Skipping and errors are as
:func:`~vultron.metadata.specs.growth_guard.compare_changed_with_base`
documents: under GitHub Actions a missing base raises rather than skips.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from vultron.metadata.specs.growth_guard import compare_changed_with_base

__all__ = [
    "MODULE_LINE_LIMIT",
    "Growth",
    "Measure",
    "byte_size",
    "grown",
    "grown_since_base",
    "line_count",
    "measured",
]

#: CS-18-001, CS-18-005 and BTND-07-004: the line count past which a module
#: that mixes responsibilities is split into a subpackage.
MODULE_LINE_LIMIT = 500

#: How a file's size is read from its text.
Measure = Callable[[str], int]


def line_count(text: str) -> int:
    """The lines in *text*, a final line without a newline included."""
    return len(text.splitlines())


def byte_size(text: str) -> int:
    """The UTF-8 bytes in *text*.

    Callers read *text* with ``Path.read_text``, which turns ``\r\n`` into
    ``\n``, so a file's size here is its size with ``\n`` line endings.
    """
    return len(text.encode("utf-8"))


def measured(
    root: Path, subjects: Iterable[str], measure: Measure
) -> dict[str, int]:
    """*measure* of each repository-relative path in *subjects* under *root*.

    A subject that is no file under *root*, or that is not UTF-8, is left
    out: a deleted or renamed file has no size to compare.  Text is read
    with ``Path.read_text``, so line endings count as ``\n``.
    """
    sizes: dict[str, int] = {}
    for rel in subjects:
        path = root / rel
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError, UnicodeDecodeError:
            continue
        sizes[rel] = measure(text)
    return sizes


def grown(
    base: Mapping[str, int], head: Mapping[str, int]
) -> dict[str, tuple[int, int]]:
    """``{path: (base size, head size)}`` for each path larger at *head*.

    A path absent from either side did not grow: a new file is judged
    against the absolute budget, and a removed one has nothing to judge.
    """
    return {
        rel: (base[rel], size)
        for rel, size in sorted(head.items())
        if rel in base and size > base[rel]
    }


@dataclass(frozen=True)
class Growth:
    """Outcome of one :func:`grown_since_base` evaluation.

    Attributes:
        base: The merge-base commit compared against, or ``None`` if skipped.
        grown: ``{path: (base size, head size)}`` for each file that grew.
        skipped: Why the comparison did not run, or ``None`` if it did.
    """

    base: str | None
    grown: dict[str, tuple[int, int]] = field(default_factory=dict)
    skipped: str | None = None

    def failure_message(self, unit: str, remedy: str) -> str:
        """Name each grown file with its two sizes, followed by *remedy*."""
        base = self.base[:12] if self.base else "?"
        listing = "\n".join(
            f"  {rel}: {before} -> {after} {unit}"
            for rel, (before, after) in self.grown.items()
        )
        return (
            f"{len(self.grown)} file(s) grew since the merge base {base}:\n"
            f"{listing}\n{remedy}\nIf this lists a file the branch did not "
            f"touch, the local base ref may be stale: run `git fetch origin` "
            f"and retry."
        )


def grown_since_base(
    subjects: Iterable[str],
    measure: Measure,
    *,
    repo_root: Path,
    base_ref: str | None = None,
    require_base: bool | None = None,
) -> Growth:
    """The *subjects* the branch grew, by *measure*, since the merge base.

    Only the subjects the branch changed are read, on both sides.

    Raises:
        BaseUnavailableError: The base cannot be resolved and
            *require_base* holds (the default under GitHub Actions).
    """
    paths = tuple(sorted(set(subjects)))
    seen = compare_changed_with_base(
        lambda root: measured(root, paths, measure),
        repo_root=repo_root,
        paths=paths,
        base_ref=base_ref,
        require_base=require_base,
    )
    if seen.base_value is None:
        return Growth(None, skipped=seen.skipped)
    return Growth(seen.base, grown(seen.base_value, seen.head_value))
