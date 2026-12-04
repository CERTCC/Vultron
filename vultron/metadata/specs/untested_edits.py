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

*Untested* is the set :func:`~vultron.metadata.specs.coverage.marked_ids_in`
decides for the coverage report and the SR-05-005 guard: no marker names the
ID. The reader, :func:`untested_obligations`, maps each untested
implementer-kind ID to a dump of its three obligation fields, so one map per
tree answers both questions. An ID is reported when it is in the map at the
merge base and at the head, with a different dump. So a change to another
field (the rationale, the tags), a marker added, a relabel out of both kinds
and a retirement each pass, and a new requirement is SR-05-005's to judge.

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

from vultron.metadata.specs.coverage import collect_marked_ids, marked_ids_in
from vultron.metadata.specs.growth_guard import compare_with_base
from vultron.metadata.specs.registry import load_registry
from vultron.metadata.specs.schema import IMPLEMENTER_KINDS, Spec

#: The fields whose change makes an edit (SR-05-019). The rationale explains
#: the obligation and does not change it, so a rationale edit is not one.
OBLIGATION_FIELDS: frozenset[str] = frozenset(
    {"statement", "priority", "verification"}
)

#: The trees :func:`untested_obligations` reads.
GUARDED_PATHS: tuple[str, ...] = ("specs", "test")


def obligation_record(spec: Spec) -> str:
    """A dump of *spec*'s :data:`OBLIGATION_FIELDS`; equal dumps, no edit."""
    return spec.model_dump_json(include=set(OBLIGATION_FIELDS))


def untested_obligations(
    repo_root: Path, *, test_sources: Iterable[str] | None = None
) -> dict[str, str]:
    """Each untested implementer-kind ID under *repo_root*, with its record.

    Runs on the working tree and on a materialized base tree alike: it reads
    ``specs/`` and ``test/`` under *repo_root*.

    Args:
        repo_root: Tree holding ``specs/`` (and ``test/`` unless
            *test_sources* is given).
        test_sources: Test file texts already in memory, used instead of
            reading ``test/``: the architecture suite passes its shared
            corpus here.

    Raises:
        SyntaxError: A test file with ``mark.spec`` text does not parse.
    """
    registry = load_registry(repo_root / "specs")
    marked = (
        collect_marked_ids(repo_root / "test")
        if test_sources is None
        else marked_ids_in(test_sources)
    )
    return {
        spec_id: obligation_record(spec)
        for spec_id, spec in registry.all_specs.items()
        if spec.kind in IMPLEMENTER_KINDS and spec_id not in marked
    }


def edited_untested_ids(
    base: Mapping[str, str], head: Mapping[str, str]
) -> frozenset[str]:
    """IDs untested on both sides whose obligation record differs."""
    return frozenset(
        spec_id
        for spec_id, record in base.items()
        if spec_id in head and head[spec_id] != record
    )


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
    head: dict[str, str] | None = None,
    require_base: bool | None = None,
) -> UntestedEdits:
    """The requirements the branch edits and leaves untested (SR-05-019).

    Args:
        repo_root: The working tree (the head side).
        base_ref: Base branch ref; defaults to the growth guard's
            :func:`~vultron.metadata.specs.growth_guard.base_ref_name`.
        head: The working-tree map, when the caller already read it with
            :func:`untested_obligations`.
        require_base: Raise instead of skipping when the base cannot be
            resolved; defaults to whether this runs in CI.

    Raises:
        BaseUnavailableError: The base cannot be resolved and *require_base*
            holds.
        BaseExtractionError: The merge-base tree could not be read.
    """
    seen = compare_with_base(
        untested_obligations,
        repo_root=repo_root,
        paths=GUARDED_PATHS,
        base_ref=base_ref,
        head=head,
        require_base=require_base,
    )
    if seen.base_value is None:
        return UntestedEdits(None, frozenset(), skipped=seen.skipped)
    return UntestedEdits(
        seen.base, edited_untested_ids(seen.base_value, seen.head_value)
    )


def untested_edit_problem(spec_id: str) -> str:
    """The error ``spec-lint --changed-since`` prints for one reported ID."""
    return (
        f"{spec_id}: the branch changes the statement, priority or "
        f"verification of this untested protocol or foundation requirement "
        f"(SR-05-019). {REMEDY}"
    )


__all__ = [
    "GUARDED_PATHS",
    "OBLIGATION_FIELDS",
    "REMEDY",
    "UntestedEdits",
    "edited_untested_ids",
    "obligation_record",
    "untested_edit_problem",
    "untested_edits_since",
    "untested_obligations",
]
