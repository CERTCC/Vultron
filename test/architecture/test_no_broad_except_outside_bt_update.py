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
"""Architecture test: no broad ``except`` in ``vultron/core/behaviors/``.

CS-23-001 forbids a blanket ``except Exception`` (or a bare ``except:``) around
domain logic in ``vultron/``: an exception handler MUST catch the narrowest
concrete type it can meaningfully handle so that an unexpected error surfaces
loudly instead of being silently absorbed.  In this codebase an undocumented
broad catch is more likely to be masking a defect than handling a real case
(CONCERN-3295; witnesses #3217 and #3192).

A behavior-tree node's ``update()`` is no exception: it catches only the
errors that say its condition is unmet and lets every other error leave the
tree, where ``BTBridge`` marks it as internal (BTND-09-004, ADR-0223).  A
broad catch there turns our own fault into a plain ``FAILURE``, which a
received handler reports as a refusal of the sender's message (HP-01-003).

Two constants record the broad catches that remain, file by file:

- ``_DECLARED_EXCLUSIONS`` is a pinned exemption set of genuine framework and
  execution boundaries (the ``BTBridge`` tick loop and setup, the inbox
  orchestrator's tick loop and its dispatch and outcome-stage nodes), one
  reason per entry.  Each boundary is permanent by CS-23-001's exception, so
  the set has no empty end state (ARCH-18-005).
- ``_NODE_CATCH_BASELINE`` is a ratchet of node ``update()`` sites that still
  catch broadly.  Issue #3768 narrows each one and empties it.

The assertion is an exact match per file (ARCH-18-001): a new broad catch
fails, and so does a narrowed one that leaves its count behind.

Spec: CS-23-001, CS-23-002 and CS-23-003 (``specs/code-style.yaml``) and
BTND-09-004 (``specs/behavior-tree-node-design.yaml``), refining ARCH-15-002.
See ``notes/domain-validation.md`` § "Broad ``except Exception`` Is a Masking
Smell" and ``notes/architecture-ratchet-corpus.md`` for the corpus pattern.
"""

import ast
from typing import NamedTuple

from test.architecture import _corpus

_BEHAVIORS_ROOT = _corpus.REPO_ROOT / "vultron" / "core" / "behaviors"

_NODE_METHOD = "update"


_BROAD_NAMES = frozenset({"Exception", "BaseException"})


class _BroadCatches(NamedTuple):
    """The broad ``except`` handlers in one module."""

    total: int
    in_update: int


def _is_broad_except(handler: ast.ExceptHandler) -> bool:
    """Return True if *handler* is a blanket catch (``except Exception`` or bare).

    Detects:
    - ``except:``                         (bare — ``handler.type is None``)
    - ``except Exception:``               (``Name`` id in ``_BROAD_NAMES``)
    - ``except BaseException:``           (broader than Exception — also blanket)
    - ``except (Exception, ...):``        (a tuple that includes a broad name)
    """
    exc_type = handler.type
    if exc_type is None:
        return True
    if isinstance(exc_type, ast.Name) and exc_type.id in _BROAD_NAMES:
        return True
    if isinstance(exc_type, ast.Tuple):
        return any(
            isinstance(elt, ast.Name) and elt.id in _BROAD_NAMES
            for elt in exc_type.elts
        )
    return False


def _count_broad_excepts(tree: ast.AST) -> _BroadCatches:
    """Count broad ``except`` handlers, and those directly in an update().

    A handler counts as in ``update()`` only when its nearest enclosing
    function is ``update``: one in a helper defined *within* ``update`` is in
    the helper.
    """
    total = 0
    in_update = 0

    def visit(node: ast.AST, enclosing_is_update: bool) -> None:
        nonlocal total, in_update
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                visit(child, child.name == _NODE_METHOD)
                continue
            if isinstance(child, ast.ExceptHandler) and _is_broad_except(
                child
            ):
                total += 1
                in_update += enclosing_is_update
            visit(child, enclosing_is_update)

    visit(tree, False)
    return _BroadCatches(total=total, in_update=in_update)


def _collect_broad_catches() -> dict[str, _BroadCatches]:
    """Return ``{repo_relative_path: counts}`` for behaviors/ files with any."""
    found: dict[str, _BroadCatches] = {}
    for py_file, tree in _corpus.files_mentioning(
        "except", under=_BEHAVIORS_ROOT
    ):
        counts = _count_broad_excepts(tree)
        if counts.total:
            rel = py_file.relative_to(_corpus.REPO_ROOT).as_posix()
            found[rel] = counts
    return found


# ---------------------------------------------------------------------------
# Declared genuine boundaries — path -> (broad_except_count, reason).
#
# A pinned exemption set (ARCH-18-005, ARCH-18-010): each entry is a framework
# or execution boundary where the narrowest core-nameable covering type is
# ``Exception``, and the site carries an inline comment stating what it guards
# and why (CS-23-003).  The assertion is an exact match, so adding a broad
# catch anywhere — including one more in a file already listed here — fails
# the test until it is justified and declared.
# ---------------------------------------------------------------------------
# permanent: CS-23-001 (framework/execution boundary exception)
_DECLARED_EXCLUSIONS: dict[str, tuple[int, str]] = {
    "vultron/core/behaviors/bridge/tree_execution.py": (
        2,
        "BTBridge execution boundary (CONCERN-3019): a half-ticked tree must"
        " not escape into a FastAPI background task, so any node error in"
        " execute_tree's ticks is classified as internal_error through"
        " BTBridge._exception_result (#3084); the second is the bt.shutdown()"
        " guard in finally, which builds no result at all and must not replace"
        " the classified one.",
    ),
    "vultron/core/behaviors/bridge/bt_bridge.py": (
        2,
        "BTBridge execution boundary (CONCERN-3019): execute_with_setup"
        " classifies a setup_tree error and an escaped execute_tree error in"
        " two separate handlers, both through BTBridge._exception_result, so"
        " an execution error is never labelled 'BT setup failed' (#3085).",
    ),
    "vultron/core/behaviors/inbox/_process_payload.py": (
        1,
        "inbox orchestrator tick loop: ticking a raw py_trees BehaviourTree is"
        " the execution boundary; any node error is logged and becomes"
        " Status.FAILURE rather than escaping process_payload().",
    ),
    "vultron/core/behaviors/inbox/nodes/dispatch.py": (
        3,
        "inbox dispatch boundary (HP-06-003): a handler's raise is an internal"
        " error, logged once with its traceback and recorded as such, never a"
        " verdict; queuing its ProcessingFault and replaying after a bootstrap"
        " are logged rather than turning an applied delivery into a failure.",
    ),
    "vultron/core/behaviors/inbox/nodes/outcome_stage.py": (
        1,
        "inbox outcome stage (ADR-0154): recording the received record's final"
        " stage is bookkeeping after the verdict, so a fault there is logged"
        " and the delivery's verdict stands.",
    ),
}

# ---------------------------------------------------------------------------
# Node update() sites still catching broadly — path -> count.
#
# A ratchet (ARCH-18-005): each entry is a node that turns any error into a
# plain FAILURE, which a received handler reads as a refusal (HP-01-003).
# Narrowing a site to the errors that say its condition is unmet removes it
# here in the same change (ARCH-18-002); the set ends empty (BTND-09-004).
# ---------------------------------------------------------------------------
# owner: #3768
_NODE_CATCH_BASELINE: dict[str, int] = {
    "vultron/core/behaviors/case/create_case_trigger_tree.py": 1,
    "vultron/core/behaviors/case/nodes/announce.py": 1,
    "vultron/core/behaviors/case/nodes/conditions.py": 2,
    "vultron/core/behaviors/case/nodes/delegation.py": 1,
    "vultron/core/behaviors/case/nodes/invite_ledger_backfill.py": 1,
    "vultron/core/behaviors/case/nodes/proposal.py": 1,
    "vultron/core/behaviors/case/nodes/proposal_emits.py": 1,
    "vultron/core/behaviors/embargo/nodes/emit.py": 2,
    "vultron/core/behaviors/helpers/emit.py": 2,
    "vultron/core/behaviors/helpers/object_nodes.py": 3,
    "vultron/core/behaviors/inbox/nodes/pipeline.py": 3,
    "vultron/core/behaviors/report/nodes/case_creation.py": 2,
    "vultron/core/behaviors/report/nodes/develop_fix.py": 1,
    "vultron/core/behaviors/report/nodes/emit.py": 1,
    "vultron/core/behaviors/report/nodes/rm_transitions/report_phase.py": 1,
    "vultron/core/behaviors/report/nodes/rm_transitions/valid.py": 1,
    "vultron/core/behaviors/sender/nodes/actions.py": 2,
    "vultron/core/behaviors/status/nodes/lifecycle.py": 1,
    "vultron/core/behaviors/sync/nodes/genesis_announce.py": 1,
    "vultron/core/behaviors/sync/nodes/participant_status_effect.py": 1,
}


def _expected_counts() -> dict[str, int]:
    """The broad-catch count each file may hold: its boundaries plus its sites."""
    expected = {
        path: count for path, (count, _) in _DECLARED_EXCLUSIONS.items()
    }
    for path, count in _NODE_CATCH_BASELINE.items():
        expected[path] = expected.get(path, 0) + count
    return expected


def test_no_broad_except_in_behaviors() -> None:
    """Every broad ``except`` in behaviors/ is a declared boundary or a listed site.

    CS-23-001, BTND-09-004.  Each file's broad-catch count must exactly equal
    its ``_DECLARED_EXCLUSIONS`` count plus its ``_NODE_CATCH_BASELINE`` count.
    """
    actual = {
        path: counts.total for path, counts in _collect_broad_catches().items()
    }
    expected = _expected_counts()

    new_or_grown = {p: c for p, c in actual.items() if c > expected.get(p, 0)}
    shrunk = {p: c for p, c in expected.items() if actual.get(p, 0) < c}

    lines: list[str] = []
    if new_or_grown:
        lines.append(
            "Broad `except Exception`/bare `except` in"
            " vultron/core/behaviors/ (CS-23-001, BTND-09-004). In a node's"
            " update(), catch only the errors that say its condition is unmet"
            " and let any other error leave the tree; elsewhere, narrow it,"
            " delete it, or — only at a genuine boundary — add an inline"
            " justification and a _DECLARED_EXCLUSIONS entry:"
        )
        for p in sorted(new_or_grown):
            lines.append(
                f"  {p}: found {actual[p]}, allowed {expected.get(p, 0)}"
            )
    if shrunk:
        lines.append(
            "Fewer broad catches than recorded (the record is exact): lower"
            " the file's _NODE_CATCH_BASELINE count, or drop its entry, in this"
            " change (ARCH-18-002):"
        )
        for p in sorted(shrunk):
            lines.append(
                f"  {p}: found {actual.get(p, 0)}, recorded {shrunk[p]}"
            )

    assert actual == expected, "\n\n" + "\n".join(lines)


def test_node_catch_baseline_lists_only_update_sites() -> None:
    """A ratchet entry counts only catches inside a node's ``update()``.

    The ratchet holds node sites awaiting a fix; a broad catch anywhere else
    is a boundary, declared with its reason, or a defect.  The two maps are
    disjoint, so a boundary catch inside a file's ``update()`` cannot stand in
    for a ratchet site that moved out of one.
    """
    shared = _NODE_CATCH_BASELINE.keys() & _DECLARED_EXCLUSIONS.keys()
    assert not shared, (
        "A file is in both _NODE_CATCH_BASELINE and _DECLARED_EXCLUSIONS;"
        f" split its boundary out or narrow its node sites first: {shared}"
    )
    found = _collect_broad_catches()
    over = {
        path: (count, found[path].in_update if path in found else 0)
        for path, count in _NODE_CATCH_BASELINE.items()
        if count > (found[path].in_update if path in found else 0)
    }
    assert not over, (
        "_NODE_CATCH_BASELINE counts more catches than the file has inside"
        f" update() (path: (recorded, in update)): {over}"
    )


# ---------------------------------------------------------------------------
# Synthetic detector-validation tests (parse via _corpus.parse_inline so the
# ratchet-hygiene meta-test stays satisfied, TB-13-003).
# ---------------------------------------------------------------------------


def test_detector_flags_broad_except_outside_update() -> None:
    tree = _corpus.parse_inline(
        "class N:\n"
        "    def _helper(self):\n"
        "        try:\n"
        "            do()\n"
        "        except Exception:\n"
        "            pass\n"
    )
    assert _count_broad_excepts(tree) == _BroadCatches(total=1, in_update=0)


def test_detector_flags_broad_except_inside_update() -> None:
    """A broad catch in a node's update() counts too (BTND-09-004)."""
    tree = _corpus.parse_inline(
        "class N:\n"
        "    def update(self):\n"
        "        try:\n"
        "            do()\n"
        "        except Exception:\n"
        "            return FAILURE\n"
    )
    assert _count_broad_excepts(tree) == _BroadCatches(total=1, in_update=1)


def test_detector_flags_bare_except() -> None:
    tree = _corpus.parse_inline(
        "def f():\n    try:\n        do()\n    except:\n        pass\n"
    )
    assert _count_broad_excepts(tree).total == 1


def test_detector_flags_exception_in_tuple() -> None:
    tree = _corpus.parse_inline(
        "def f():\n"
        "    try:\n"
        "        do()\n"
        "    except (KeyError, Exception):\n"
        "        pass\n"
    )
    assert _count_broad_excepts(tree).total == 1


def test_detector_flags_base_exception() -> None:
    """``except BaseException`` is broader than Exception — also a blanket catch."""
    tree = _corpus.parse_inline(
        "def f():\n"
        "    try:\n"
        "        do()\n"
        "    except BaseException:\n"
        "        pass\n"
    )
    assert _count_broad_excepts(tree).total == 1


def test_detector_ignores_narrow_except() -> None:
    tree = _corpus.parse_inline(
        "def f():\n"
        "    try:\n"
        "        do()\n"
        "    except (KeyError, ValueError):\n"
        "        pass\n"
    )
    assert _count_broad_excepts(tree).total == 0


def test_detector_counts_a_helper_nested_in_update_as_the_helper() -> None:
    """A broad catch in a helper defined inside update() is the helper's.

    Only the update() body's own catch is a node site the ratchet may list.
    """
    tree = _corpus.parse_inline(
        "class N:\n"
        "    def update(self):\n"
        "        def _inner():\n"
        "            try:\n"
        "                do()\n"
        "            except Exception:\n"
        "                pass\n"
        "        _inner()\n"
    )
    assert _count_broad_excepts(tree) == _BroadCatches(total=1, in_update=0)


def test_declared_exclusions_have_reasons() -> None:
    """Every allow-list entry carries a non-empty reason (CS-23-001)."""
    for path, (count, reason) in _DECLARED_EXCLUSIONS.items():
        assert count >= 1, f"{path}: declared count must be >= 1"
        assert reason.strip(), f"{path}: allow-list entry needs a reason"
