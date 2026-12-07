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

"""Architecture invariant: the participant waits must receive dynamic actor IDs.

``wait_for_case_participants`` changed from count-based to identity-based in
PR #2625, and ``wait_for_participants_on_replicas`` (#2852) forwards the same
set.  Their ``expected_actor_ids`` parameter is checked against
``actor_participant_index.keys()``, which stores the actual IDs assigned when
actors were seeded.  Passing hardcoded ``*_ACTOR_ID`` module-level string
constants instead of the live ``actor.id_`` attributes causes the identity
check to diverge from the stored keys whenever the server derives an ID that
differs from the constant — producing a 15-second timeout and CI failure.

The fix is always to use ``{actor_obj.id_, other_obj.id_}`` (attributes of the
objects returned by the seeding helpers), not ``{FINDER_ACTOR_ID, VENDOR_ACTOR_ID}``.

Issue: #2628
"""

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

from test.architecture import _corpus, _fact_record

_DEMO_DIR = _corpus.REPO_ROOT / "vultron" / "demo"

#: The helpers whose ``expected_actor_ids`` the check reads.
_WAIT_HELPERS = (
    "wait_for_case_participants",
    "wait_for_participants_on_replicas",
)

#: The demo modules the fact record shows calling either helper, unparsed.
#: The whole demo tree, not only ``scenario/``: the calls live in
#: ``exchange/`` and ``helpers/`` (#6954).  Read from the record at
#: collection, which reads no source text in this process (#6959); paths,
#: not trees, because a module global lives for the process.
_CALLERS = tuple(
    path
    for path in _fact_record.callers_of(
        _WAIT_HELPERS, _fact_record.facts_under(_DEMO_DIR)
    )
    if path.name != "__init__.py"
)


def _expected_id_sets(tree: ast.AST) -> Iterator[tuple[int, ast.Set]]:
    """Yield ``(line, set)`` for each set literal passed as
    ``expected_actor_ids`` to one of :data:`_WAIT_HELPERS`: the values the
    check reads."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        callee = (
            func.attr
            if isinstance(func, ast.Attribute)
            else getattr(func, "id", "")
        )
        if callee not in _WAIT_HELPERS:
            continue
        for kw in node.keywords:
            if kw.arg == "expected_actor_ids" and isinstance(
                kw.value, ast.Set
            ):
                yield node.lineno, kw.value


def _hardcoded_actor_id_violations(
    tree: ast.AST,
) -> list[tuple[int, str]]:
    """Return ``(line, name)`` for each hardcoded ``*_ACTOR_ID`` constant found
    inside ``expected_actor_ids`` of a call to one of :data:`_WAIT_HELPERS`.

    A violation is a ``Name`` node whose identifier ends with ``_ACTOR_ID``
    (e.g., ``FINDER_ACTOR_ID``, ``C1_ACTOR_ID``).  The correct form is an
    ``Attribute`` access such as ``finder.id_`` or ``c1.id_``.
    """
    return [
        (line, elt.id)
        for line, ids in _expected_id_sets(tree)
        for elt in ids.elts
        if isinstance(elt, ast.Name) and elt.id.endswith("_ACTOR_ID")
    ]


def test_the_scan_finds_calls_to_check() -> None:
    """The callers pass the check a set literal to read (#6954).

    A file that only names a helper, such as the module that defines it,
    gives the check nothing: without a set literal the per-file test below
    passes vacuously.
    """
    assert _CALLERS, f"no module under {_DEMO_DIR} mentions {_WAIT_HELPERS}"
    checked = [
        path
        for path in _CALLERS
        if any(_expected_id_sets(_corpus.tree_of(path)))
    ]
    assert checked, (
        f"no call of {_WAIT_HELPERS} under {_DEMO_DIR} passes expected_actor_ids"
        " as a set literal, so the check below reads nothing"
    )


@pytest.mark.parametrize(
    "caller",
    sorted(_CALLERS),
    ids=lambda p: p.relative_to(_DEMO_DIR).as_posix(),
)
def test_participant_waits_use_dynamic_actor_ids(caller: Path) -> None:
    """``expected_actor_ids`` must use live actor object ``.id_`` attributes.

    Hardcoded ``*_ACTOR_ID`` string constants diverge from server-derived IDs
    and cause a 15-second timeout in the Demo Integration CI tier (issue #2628).
    Use ``{seeded_actor.id_, other_actor.id_}`` instead.
    """
    violations = _hardcoded_actor_id_violations(_corpus.tree_of(caller))
    assert not violations, (
        f"{caller.relative_to(_corpus.REPO_ROOT)} passes hardcoded"
        f" constants to {' or '.join(_WAIT_HELPERS)} expected_actor_ids:"
        f" {violations}. Replace with actor_obj.id_ attributes from the"
        " seeded actor objects (issue #2628)."
    )


def test_the_record_names_a_caller_in_either_spelling() -> None:
    """Control for the parametrization: a module calling a helper bare or
    through its module is a caller, and one only importing it is not."""
    calls = _fact_record.facts_of_source(
        "helpers.wait_for_participants_on_replicas(expected_actor_ids=x)\n",
        "vultron.demo",
    )
    imports = _fact_record.facts_of_source(
        "from vultron.demo.helpers import wait_for_case_participants\n",
        "vultron.demo",
    )
    files = [(_DEMO_DIR / "a.py", calls), (_DEMO_DIR / "b.py", imports)]
    assert list(_fact_record.callers_of(_WAIT_HELPERS, files)) == [
        _DEMO_DIR / "a.py"
    ]


def test_the_check_can_actually_fail() -> None:
    """Guard: the detector must flag a genuine hardcoded-constant violation."""
    sample = _corpus.parse_inline(
        "FINDER_ACTOR_ID = 'http://finder:7999/api/v2/actors/finder'\n"
        "VENDOR_ACTOR_ID = 'http://vendor:7999/api/v2/actors/vendor'\n"
        "wait_for_case_participants(\n"
        "    vendor_client=vendor_client,\n"
        "    case_id=case.id_,\n"
        "    expected_actor_ids={FINDER_ACTOR_ID, VENDOR_ACTOR_ID},\n"
        ")\n"
        "helpers.wait_for_participants_on_replicas(\n"
        "    expected_actor_ids={finder.id_, CASE_ACTOR_ID},\n"
        ")\n"
    )
    violations = _hardcoded_actor_id_violations(sample)
    assert sorted(violations) == [
        (3, "FINDER_ACTOR_ID"),
        (3, "VENDOR_ACTOR_ID"),
        (8, "CASE_ACTOR_ID"),
    ]
