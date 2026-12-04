#!/usr/bin/env python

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
"""Architecture ratchet: post-construction mutation safety for core models.

Pydantic v2 validates a model at **construction** only.  Without
``validate_assignment`` in a model's config, the same value that is correctly
rejected by the constructor is silently accepted by both attribute assignment
and in-place list mutation::

    case = VulnerabilityCase(case_participants=[wire_obj])  # ValidationError
    object.__setattr__(case, "case_participants", [wire_obj]                     # accepted)
    case.case_participants.append(wire_obj)                 # accepted

A wire-shaped object sitting in a core-shaped field does not raise when read — it
reads as absent, and the reader substitutes an initial state, silently resetting
the participant's ladder.  That is the #2232 / #2264 failure mode.

This module ratchets the three-step remediation planned in issue #2261 (steps:
#2293, #2294, #2295) and
decided in ADR-0064.  Each step owns one **backlog**: an exact set, asserted with
``==`` so it fails in *both* directions.

- The backlog **grows** → a new violation was introduced; triage it.
- An entry is **fixed but not removed** → the enumeration is stale; tick it off.

Neither direction can drift unnoticed, and each backlog has a companion
``xfail(strict=True)`` goal test.  ``strict=True`` is deliberate: when the last
entry is removed the goal test XPASSes, which **fails** the build and forces the
marker to be deleted.  The pre-existing ``strict=False`` markers for #1991/#1992
are what this pattern is correcting — a non-strict xfail keeps passing forever
after the work is done, so nobody is ever told to clean it up.

Spec: `specs/architecture.yaml` ARCH-21-001 through ARCH-21-005 and
ARCH-21-007 through ARCH-21-009;
`specs/case-management.yaml` CM-27-001 through CM-27-003;
`specs/participant-role-management.yaml` PRM-03-003.
Reference: `docs/adr/0064-core-branch-validate-assignment.md`,
`notes/domain-validation.md`.

Related: issue #2261 (this ratchet), issue #2232 (the shape duality it protects
against), ADR-0062 (normalisation at ingress and persistence).
"""

from __future__ import annotations

import ast
import functools
import importlib
import pkgutil
import re
import time
from collections.abc import Callable
from typing import Any

import pytest
from pydantic import BaseModel

import vultron.core.models
from test.architecture import _corpus
from vultron.core.models._helpers.generated_csaf import (
    is_generated_csaf_module,
)

_CORE_ROOT = _corpus.REPO_ROOT / "vultron" / "core"
_MODELS_PACKAGE = "vultron.core.models"

# ---------------------------------------------------------------------------
# Backlog 1 — ``mode="after"`` validators that assign to ``self`` (issue #2293,
# step 1 of #2261).  ``validate_assignment`` re-runs every ``mode="after"`` validator on
# each assignment, so a validator that writes to ``self`` re-enters itself.  A
# guarded one terminates at depth 2; an unguarded one recurses forever.  Turning
# the flag on before these are fixed aborts 400+ tests with ``RecursionError``
# and nothing else — the recursion masks every real type failure.
#
# The remedy (ADR-0064) is to derive in ``mode="before"``, where the derived
# value is still validated normally, rather than to reach for an escape hatch
# that writes the field unvalidated.
#
# Scope is ``vultron/core/`` only.  The wire branch has twelve validators of the
# same shape, and they are deliberately exempt: the wire branch never gets
# ``validate_assignment`` (ARCH-12-002), so they cannot recurse.
#
# This set may only SHRINK.
# ---------------------------------------------------------------------------
_SELF_ASSIGNING_AFTER_VALIDATORS: frozenset[str] = frozenset()

# ---------------------------------------------------------------------------
# Backlog 2 — the classes that must carry ``validate_assignment`` directly
# (issue #2294, step 2 of #2261).  Every other core model inherits it from one of these,
# so the enumeration stays short rather than listing every class.
#
# There is no longer a shared base to exclude: ARCH-25-004 (ADR-0099) gave
# ``as_Base`` its own root, so the core record root ``CoreRecord`` carries the
# flag through ``ValidatedAssignmentMixin`` without touching the wire branch.
#
# This set is a PLAN, verified against the live hierarchy by
# ``test_mixin_targets_cover_every_core_model``: adding a core model outside all
# enumerated subtrees fails that test rather than silently escaping coverage.
# ---------------------------------------------------------------------------
_VALIDATE_ASSIGNMENT_TARGETS: frozenset[str] = frozenset(
    {
        "DDimension",
        "DeadLetterRecord",
        "EmDimension",
        "HashChainLedgerRecord",
        "PecDimension",
        "PxaDimension",
        "RmDimension",
        "UseCaseResult",
        "ValidatedAssignmentMixin",
        "VfDimension",
        "VultronEvent",
        "CoreRecord",
    }
)


# ---------------------------------------------------------------------------
# Backlog 3 — modules that mutate a shape-dual collection in place (issue #2295,
# step 3 of #2261).  ``validate_assignment`` does **not** close this door: ``.append()``
# is not an assignment, so Pydantic never sees it.  The remedy is the pattern
# PRM-03-001/PRM-05-004 already used for ``case_roles``, which drove direct
# ``case_roles`` mutation in ``vultron/`` to zero: a MUST-NOT spec entry,
# canonical mutators, and this scan.
#
# This set may only SHRINK.
# ---------------------------------------------------------------------------
_COLLECTION_MUTATION_BACKLOG: frozenset[str] = frozenset()

# Canonical mutator homes — permanently permitted, exactly as PRM-03-001 permits
# ``vultron/core/models/case_participant/`` to mutate ``case_roles``.  The mutators
# themselves have to write the field; that is their job.
_CANONICAL_MUTATOR_MODULES: frozenset[str] = frozenset(
    {
        "vultron/core/models/case/_statuses.py",
        "vultron/core/models/case/vulnerability_case.py",
        "vultron/core/models/case_participant/participant.py",
    }
)

# Collections whose items exist in incompatible wire and core shapes, so a
# wrong-shaped item is silently misread rather than loudly rejected (ADR-0036,
# SDO-03-002).
_SHAPE_DUAL_COLLECTIONS = (
    "case_participants",
    "case_statuses",
    "participant_statuses",
)

_MUTATION_RE = {
    field: re.compile(
        # Direct attribute access:  obj.field.append(...)  or  obj.field = ...
        rf"(?:\.{field}\s*(?:=(?!=)|\.\s*(?:append|extend|insert|remove|pop|clear))"
        # Aliased local variable named after the field:  field.append(...)
        rf"|\b{field}\s*\.\s*(?:append|extend|insert|remove|pop|clear))"
    )
    for field in _SHAPE_DUAL_COLLECTIONS
}


# ---------------------------------------------------------------------------
# Detectors
# ---------------------------------------------------------------------------
def _is_after_validator(fn: ast.FunctionDef) -> bool:
    for decorator in fn.decorator_list:
        text = ast.unparse(decorator).replace("'", '"')
        if "model_validator" in text and '"after"' in text:
            return True
    return False


def _assigns_to_self(fn: ast.FunctionDef) -> bool:
    for node in ast.walk(fn):
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
            targets = [node.target]
        else:
            continue
        for target in targets:
            if (
                isinstance(target, ast.Attribute)
                and isinstance(target.value, ast.Name)
                and target.value.id == "self"
            ):
                return True
    return False


def _find_self_assigning_after_validators() -> set[str]:
    """Return ``path::Class.method`` for each core after-validator writing to self."""
    found: set[str] = set()
    for path, tree in _corpus.files_mentioning(
        "model_validator", under=_CORE_ROOT
    ):
        for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
            for fn in (n for n in cls.body if isinstance(n, ast.FunctionDef)):
                if _is_after_validator(fn) and _assigns_to_self(fn):
                    found.add(
                        f"{path.relative_to(_corpus.REPO_ROOT).as_posix()}::{cls.name}.{fn.name}"
                    )
    return found


def _find_collection_mutation_modules() -> set[str]:
    """Return modules under ``vultron/core/`` that mutate a shape-dual collection."""
    found: set[str] = set()
    for path, source in _corpus.sources_mentioning(
        *_SHAPE_DUAL_COLLECTIONS, under=_CORE_ROOT
    ):
        rel = path.relative_to(_corpus.REPO_ROOT).as_posix()
        if rel in _CANONICAL_MUTATOR_MODULES:
            continue
        for line in source.splitlines():
            if line.lstrip().startswith("#"):
                continue
            if any(pattern.search(line) for pattern in _MUTATION_RE.values()):
                found.add(rel)
                break
    return found


def _core_model_classes() -> dict[str, type[BaseModel]]:
    """Every ``BaseModel`` subclass defined in ``vultron.core.models``.

    Walks the package so a newly added module is covered without registration.
    """
    classes: dict[str, type[BaseModel]] = {}
    for info in pkgutil.walk_packages(
        vultron.core.models.__path__, prefix=f"{_MODELS_PACKAGE}."
    ):
        if is_generated_csaf_module(info.name):
            continue
        module = importlib.import_module(info.name)
        for obj in vars(module).values():
            if (
                isinstance(obj, type)
                and issubclass(obj, BaseModel)
                and obj is not BaseModel
                and obj.__module__.startswith(_MODELS_PACKAGE)
                and not is_generated_csaf_module(obj.__module__)
            ):
                classes[obj.__qualname__] = obj
    return classes


def _lacks_validate_assignment(cls: type[BaseModel]) -> bool:
    return not cls.model_config.get("validate_assignment", False)


# ---------------------------------------------------------------------------
# Per-process caches — each scan runs on the first test that reads it, not at
# import, so collecting this module reads no corpus text (TB-13-010).  Each
# scan takes under a second (ARCH-21-009).
# ---------------------------------------------------------------------------
@functools.cache
def _actual_self_assigning() -> frozenset[str]:
    return frozenset(_find_self_assigning_after_validators())


@functools.cache
def _actual_collection_mutations() -> frozenset[str]:
    return frozenset(_find_collection_mutation_modules())


# ---------------------------------------------------------------------------
# Guard the guards — a detector that finds nothing makes every assertion vacuous
# ---------------------------------------------------------------------------
def test_detectors_are_not_vacuous() -> None:
    assert sum(1 for _ in _corpus.all_sources(under=_CORE_ROOT)) > 100, (
        "core tree not found"
    )
    assert len(_core_model_classes()) > 50, "core models did not import"


#: The most CPU time one source scan may take (ARCH-21-009).
_SCAN_CPU_SECONDS = 1.0


@pytest.mark.parametrize(
    "scan",
    [_find_self_assigning_after_validators, _find_collection_mutation_modules],
)
def test_each_source_scan_completes_within_one_second(
    scan: Callable[..., Any],
) -> None:
    """Each scan stays cheap enough to run in every test run (ARCH-21-009).

    CPU time, not wall time, so a busy xdist worker does not trip it.  The
    scan's own work is timed, not the corpus parse it shares with the rest
    of the module (TB-13-004): the corpus holds a tree for one test module
    only (#6944), so an untimed first call parses the files and the timed
    second call reads them.
    """
    scan()
    start = time.process_time()
    scan()
    elapsed = time.process_time() - start
    assert elapsed < _SCAN_CPU_SECONDS, (
        f"{scan.__name__} took {elapsed:.2f}s of CPU, over the "
        f"{_SCAN_CPU_SECONDS:.0f}s budget ARCH-21-009 sets"
    )


# ---------------------------------------------------------------------------
# Backlog 1 — after-validator self-assignment
# ---------------------------------------------------------------------------
def test_self_assigning_after_validator_backlog_is_exact() -> None:
    """The enumerated set must match reality, in both directions."""
    found = _actual_self_assigning()
    assert found == set(_SELF_ASSIGNING_AFTER_VALIDATORS), (
        'the set of core `mode="after"` validators that assign to `self` changed.\n'
        f"  newly violating: {sorted(found - _SELF_ASSIGNING_AFTER_VALIDATORS)}\n"
        f"  fixed but still listed: {sorted(_SELF_ASSIGNING_AFTER_VALIDATORS - found)}\n"
        "A validator that writes to `self` re-enters itself once"
        ' `validate_assignment` is on. Derive in `mode="before"` instead'
        " (ADR-0064, issue #2293)."
    )


def test_no_core_after_validator_assigns_to_self() -> None:
    found = _actual_self_assigning()
    assert not found, (
        f'{len(found)} core `mode="after"` validators still assign to `self`:'
        f" {sorted(found)}"
    )


# ---------------------------------------------------------------------------
# Backlog 2 — validate_assignment coverage on the core branch
# ---------------------------------------------------------------------------
def test_mixin_targets_cover_every_core_model() -> None:
    """Every core model must inherit from one of the enumerated targets.

    This is what keeps the plan honest as the hierarchy evolves: a new core
    model added outside every enumerated subtree fails here rather than silently
    escaping ``validate_assignment`` coverage once step 2 lands.
    """
    classes = _core_model_classes()
    uncovered = sorted(
        name
        for name, cls in classes.items()
        if name not in _VALIDATE_ASSIGNMENT_TARGETS
        and not any(
            ancestor.__qualname__ in _VALIDATE_ASSIGNMENT_TARGETS
            for ancestor in cls.__mro__[1:]
        )
    )
    assert not uncovered, (
        f"core models outside every _VALIDATE_ASSIGNMENT_TARGETS subtree: {uncovered}.\n"
        "Either give them a target ancestor or add them to the target set —"
        " otherwise they escape validate_assignment coverage (issue #2261)."
    )


def test_core_roots_are_not_shared_with_the_wire_branch() -> None:
    """ARCH-21-002: validate_assignment on the core root cannot reach the wire.

    The flag lives on ``CoreRecord``; this holds only while no wire class
    inherits it (ARCH-25-004, ADR-0099).
    """
    from vultron.core.models.base import CoreRecord
    from vultron.wire.as2.vocab.base.base import as_Base

    assert CoreRecord.model_config.get("validate_assignment") is True
    assert not issubclass(as_Base, CoreRecord)


def test_wire_branch_does_not_enable_validate_assignment() -> None:
    """ARCH-21-003: the wire branch stays lenient. Must hold now and after step 2."""
    from vultron.wire.as2.vocab.base.registry import VOCABULARY

    offenders = sorted(
        name
        for name, cls in VOCABULARY.items()
        if isinstance(cls, type)
        and issubclass(cls, BaseModel)
        and cls.__module__.startswith("vultron.wire")
        and cls.model_config.get("validate_assignment", False)
    )
    assert not offenders, (
        f"wire classes with validate_assignment enabled: {offenders}."
        " Inbound wire data is legitimately loose (ARCH-12-002); strictness"
        " belongs at the wire→core projection, not on the wire types."
    )


def test_every_core_model_has_validate_assignment() -> None:
    lacking = sorted(
        name
        for name, cls in _core_model_classes().items()
        if _lacks_validate_assignment(cls)
    )
    assert not lacking, (
        f"{len(lacking)} core models accept unvalidated attribute assignment:"
        f" {lacking}"
    )


# ---------------------------------------------------------------------------
# Backlog 3 — in-place mutation of shape-dual collections
# ---------------------------------------------------------------------------
def test_collection_mutation_backlog_is_exact() -> None:
    """The enumerated set must match reality, in both directions."""
    found = _actual_collection_mutations()
    assert found == set(_COLLECTION_MUTATION_BACKLOG), (
        "the set of core modules mutating a shape-dual collection changed.\n"
        f"  newly violating: {sorted(found - _COLLECTION_MUTATION_BACKLOG)}\n"
        f"  fixed but still listed: {sorted(_COLLECTION_MUTATION_BACKLOG - found)}\n"
        f"Collections covered: {', '.join(_SHAPE_DUAL_COLLECTIONS)}. Route writes"
        " through the canonical mutators on VulnerabilityCase / CaseParticipant"
        " (issue #2295, ADR-0064)."
    )


def test_no_direct_shape_dual_collection_mutation_in_core() -> None:
    found = _actual_collection_mutations()
    assert not found, (
        f"{len(found)} core modules mutate a shape-dual collection directly:"
        f" {sorted(found)}"
    )


def test_canonical_mutator_modules_still_exist() -> None:
    """A stale allowlist entry silently widens the exemption."""
    missing = sorted(
        m
        for m in _CANONICAL_MUTATOR_MODULES
        if not (_corpus.REPO_ROOT / m).is_file()
    )
    assert not missing, (
        f"_CANONICAL_MUTATOR_MODULES names files that no longer exist: {missing}."
        " Remove them so the exemption does not outlive its reason."
    )
