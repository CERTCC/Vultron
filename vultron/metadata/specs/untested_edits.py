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
"""Edits to an untested ``protocol`` or ``foundation`` requirement (SR-05-019).

The SR-05-005 guard stops a branch from adding to the untested set; this rule
makes the set shrink as the corpus is worked on. A branch that changes the
``statement``, ``priority`` or ``verification`` of a requirement untested at
the merge base gives it a ``@pytest.mark.spec`` marker in the same branch: a
passing test, or a strict ``xfail`` that asserts the real behavior.

*Untested* is the reading the coverage report and the SR-05-005 guard share:
no marker names the ID (:func:`~vultron.metadata.specs.coverage.marked_ids`).
:func:`obligation_record` dumps the three fields with their whitespace
collapsed, so a rewrap or a change of YAML chomping is not an edit, and the
file a requirement sits in is not part of it. A change to another field (the
rationale, the tags, a behavioral requirement's steps), a marker added, a
relabel out of both kinds and a retirement each pass, and a new requirement is
SR-05-005's to judge.

The comparison reads as little as it can. It first compares the records of
``specs/`` alone, which reads no base tree when the branch left ``specs/``
alone. Only when a requirement was edited does it read the head's markers, and
only when an edited requirement is untested at the head does it read the
base's ``test/``, to drop one that was tested there.

Two callers run the same comparison and report the same IDs (SR-05-021):
``test_no_pr_edits_an_untested_implementer_spec`` under ``test/architecture/``
in CI, and ``spec-lint --changed-since``
(:func:`vultron.metadata.specs.branch_checks.check_branch`) before the first
push. No count is committed (SR-05-022).

Requirements: specs/spec-registry.yaml SR-05-019, SR-05-020, SR-05-021,
SR-05-022.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from vultron.metadata.specs.coverage import implementer_specs, marked_ids
from vultron.metadata.specs.growth_guard import (
    BaseUnavailableError,
    compare_with_base,
)
from vultron.metadata.specs.registry import load_registry
from vultron.metadata.specs.schema import Spec


def _collapsed(text: str | None) -> str:
    return " ".join((text or "").split())


def obligation_record(spec: Spec) -> str:
    """*spec*'s statement, priority and verification, whitespace collapsed.

    Two records are equal exactly when the branch did not edit the
    obligation (SR-05-019).
    """
    return "\n".join(
        (
            _collapsed(spec.statement),
            spec.priority.value,
            _collapsed(spec.verification),
        )
    )


def implementer_obligations(repo_root: Path) -> dict[str, str]:
    """Each implementer-kind ID under *repo_root*, with its obligation record.

    Reads ``specs/`` alone, so it runs on the working tree and on a
    materialized base tree alike.
    """
    registry = load_registry(repo_root / "specs")
    return {
        spec_id: obligation_record(spec)
        for spec_id, spec in implementer_specs(registry).items()
    }


def edited_ids(
    base: Mapping[str, str], head: Mapping[str, str]
) -> frozenset[str]:
    """IDs on both sides whose obligation record differs."""
    return frozenset(
        spec_id
        for spec_id, record in base.items()
        if spec_id in head and head[spec_id] != record
    )


def base_marked_ids(repo_root: Path) -> frozenset[str]:
    """The marked IDs of ``test/`` under *repo_root*; the base-side reader."""
    return marked_ids(repo_root)


@dataclass(frozen=True)
class UntestedEdits:
    """Outcome of one :func:`untested_edits_since` comparison.

    Attributes:
        base: The merge-base commit compared against, or ``None`` if skipped.
        ids: The edited requirements still untested at the head.
        skipped: Why the comparison did not run, or ``None`` if it did.
    """

    base: str | None
    ids: frozenset[str]
    skipped: str | None = None

    def failure_message(self) -> str:
        """Name every reported ID, one per line, and say how to clear it."""
        listing = "\n".join(f"  {spec_id}" for spec_id in sorted(self.ids))
        base = self.base[:12] if self.base else "?"
        return (
            f"{len(self.ids)} untested protocol or foundation requirement(s) "
            f"whose statement, priority or verification changed since the "
            f"merge base {base}:\n{listing}\n{REMEDY}\n"
            f"If this lists requirements the branch did not touch, the local "
            f"base ref may be stale: run `git fetch origin` and retry."
        )


#: What an author does about a reported ID; both callers print it.
REMEDY = (
    'Add @pytest.mark.spec("<ID>") to a test that verifies each one, in this '
    "branch: a passing test, or a strict xfail that asserts the real "
    "behavior (notes/spec-authoring-rules.md § Marker Coverage Guard). An "
    "edit to the rationale alone, or a retirement, needs no test (SR-05-019)."
)


def untested_edits_since(
    repo_root: Path,
    *,
    base_ref: str | None = None,
    test_sources: Iterable[str] | None = None,
    require_base: bool | None = None,
) -> UntestedEdits:
    """The requirements the branch edits and leaves untested (SR-05-019).

    Args:
        repo_root: The working tree (the head side).
        base_ref: Base branch ref; defaults to the growth guard's
            :func:`~vultron.metadata.specs.growth_guard.base_ref_name`.
        test_sources: The working tree's test file texts, when the caller
            already holds them; ``None`` reads ``test/`` under *repo_root*.
        require_base: Raise instead of skipping when the base cannot be
            resolved; defaults to whether this runs in CI.

    Raises:
        BaseUnavailableError: The base cannot be resolved and *require_base*
            holds, or, once the base resolved and an edited requirement is
            untested at the head, the base's ``test/`` cannot be read from
            git (whatever *require_base* says: a guard that cannot compare
            does not pass).
        BaseExtractionError: The merge-base tree could not be read.
        SyntaxError: A test file with ``mark.spec`` text does not parse.
    """
    specs = compare_with_base(
        implementer_obligations,
        repo_root=repo_root,
        paths=("specs",),
        base_ref=base_ref,
        require_base=require_base,
    )
    if specs.base_value is None:
        return UntestedEdits(None, frozenset(), skipped=specs.skipped)
    edited = edited_ids(specs.base_value, specs.head_value)
    if not edited:
        return UntestedEdits(specs.base, frozenset())
    head_marked = marked_ids(repo_root, test_sources)
    candidates = edited - head_marked
    if not candidates:
        return UntestedEdits(specs.base, frozenset())
    tests = compare_with_base(
        base_marked_ids,
        repo_root=repo_root,
        paths=("test",),
        base_ref=specs.base,  # the commit the specs/ phase read, not the ref
        head=head_marked,
        require_base=True,
    )
    # Type narrowing only: require_base=True raises before a skip, so this
    # never runs; if it did, it must not read as a pass.
    if tests.base_value is None:
        raise BaseUnavailableError(tests.skipped or "base test/ not read")
    return UntestedEdits(specs.base, candidates - tests.base_value)


def untested_edit_problem(spec_id: str) -> str:
    """The error ``spec-lint --changed-since`` prints for one reported ID."""
    return (
        f"{spec_id}: the branch changes the statement, priority or "
        f"verification of this untested protocol or foundation requirement "
        f"(SR-05-019). {REMEDY}"
    )


__all__ = [
    "REMEDY",
    "UntestedEdits",
    "base_marked_ids",
    "edited_ids",
    "implementer_obligations",
    "obligation_record",
    "untested_edit_problem",
    "untested_edits_since",
]
