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

``_DECLARED_EXCLUSIONS`` records the broad catches that remain, file by
file: a pinned exemption set of genuine framework and execution boundaries
(the ``BTBridge`` tick loop and setup, the inbox orchestrator's tick loop and
its dispatch and outcome-stage nodes), one reason per entry.  Each boundary
is permanent by CS-23-001's exception, so the set has no empty end state
(ARCH-18-005).  Every other broad catch in ``vultron/core/behaviors/``,
a node's ``update()`` included, fails the test.

The assertion is an exact match per file (ARCH-18-001): a new broad catch
fails, and so does a narrowed boundary that leaves its count behind.

A narrow catch can hide our own fault too.  ``VultronError`` covers
``INTERNAL_FAULTS`` (a composition fault, or an internal error carried across
a nested bridge), so a node's ``update()`` that catches ``VultronError``
re-raises those first; ``test_update_reraises_internal_faults_first`` fails
on one that does not.

Spec: CS-23-001, CS-23-002 and CS-23-003 (``specs/code-style.yaml``) and
BTND-09-004 (``specs/behavior-tree-node-design.yaml``), refining ARCH-15-002.
See ``notes/domain-validation.md`` § "Broad ``except Exception`` Is a Masking
Smell" and ``notes/architecture-ratchet-corpus.md`` for the corpus pattern.
"""

import ast

from test.architecture import _corpus

_BEHAVIORS_ROOT = _corpus.REPO_ROOT / "vultron" / "core" / "behaviors"

_BROAD_NAMES = frozenset({"Exception", "BaseException"})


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


def _count_broad_excepts(tree: ast.AST) -> int:
    """Count the broad ``except`` handlers anywhere in *tree*."""
    return sum(
        1
        for node in ast.walk(tree)
        if isinstance(node, ast.ExceptHandler) and _is_broad_except(node)
    )


def _collect_broad_catches() -> dict[str, int]:
    """Return ``{repo_relative_path: count}`` for behaviors/ files with any."""
    found: dict[str, int] = {}
    for py_file, tree in _corpus.files_mentioning(
        "except", under=_BEHAVIORS_ROOT
    ):
        count = _count_broad_excepts(tree)
        if count:
            rel = py_file.relative_to(_corpus.REPO_ROOT).as_posix()
            found[rel] = count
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


def test_no_broad_except_in_behaviors() -> None:
    """Every broad ``except`` in behaviors/ is a declared boundary.

    CS-23-001, BTND-09-004.  Each file's broad-catch count must exactly equal
    its ``_DECLARED_EXCLUSIONS`` count; a file not listed holds none.
    """
    actual = _collect_broad_catches()
    expected = {
        path: count for path, (count, _) in _DECLARED_EXCLUSIONS.items()
    }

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
            "Fewer broad catches than declared (the record is exact): lower"
            " the file's _DECLARED_EXCLUSIONS count, or drop its entry, in"
            " this change (ARCH-18-002):"
        )
        for p in sorted(shrunk):
            lines.append(
                f"  {p}: found {actual.get(p, 0)}, declared {shrunk[p]}"
            )

    assert actual == expected, "\n\n" + "\n".join(lines)


_NODE_METHOD = "update"


def _handler_names(handler: ast.ExceptHandler) -> set[str]:
    """The names *handler* catches (``except (A, b.C):`` gives ``{A, C}``)."""
    exc_type = handler.type
    if exc_type is None:
        return set()
    elts = exc_type.elts if isinstance(exc_type, ast.Tuple) else [exc_type]
    return {
        name
        for elt in elts
        if (name := getattr(elt, "id", getattr(elt, "attr", None)))
    }


def _unguarded_vultron_error_catches(tree: ast.AST) -> list[int]:
    """Lines of ``update()`` handlers catching ``VultronError`` unguarded.

    A handler is guarded when an earlier handler of the same ``try`` catches
    ``INTERNAL_FAULTS``, which ``update()`` re-raises (BTND-09-004).
    """
    lines: list[int] = []
    for fn in ast.walk(tree):
        if not (
            isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
            and fn.name == _NODE_METHOD
        ):
            continue
        for node in ast.walk(fn):
            if not isinstance(node, ast.Try):
                continue
            guarded = False
            for handler in node.handlers:
                names = _handler_names(handler)
                if "INTERNAL_FAULTS" in names:
                    guarded = True
                elif "VultronError" in names and not guarded:
                    lines.append(handler.lineno)
    return lines


def test_update_reraises_internal_faults_first() -> None:
    """A node's ``update()`` catching ``VultronError`` re-raises our faults.

    BTND-09-004: only a ``VultronError`` outside ``INTERNAL_FAULTS`` says the
    node's condition is unmet, so ``except INTERNAL_FAULTS: raise`` comes
    before the ``except VultronError``.
    """
    found = {
        f"{py_file.relative_to(_corpus.REPO_ROOT).as_posix()}:{line}"
        for py_file, tree in _corpus.files_mentioning(
            "VultronError", under=_BEHAVIORS_ROOT
        )
        for line in _unguarded_vultron_error_catches(tree)
    }
    assert not found, (
        "A node's update() catches VultronError without re-raising"
        " INTERNAL_FAULTS first (BTND-09-004); add `except INTERNAL_FAULTS:"
        f" raise` before it: {sorted(found)}"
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
    assert _count_broad_excepts(tree) == 1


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
    assert _count_broad_excepts(tree) == 1


def test_detector_flags_bare_except() -> None:
    tree = _corpus.parse_inline(
        "def f():\n    try:\n        do()\n    except:\n        pass\n"
    )
    assert _count_broad_excepts(tree) == 1


def test_detector_flags_exception_in_tuple() -> None:
    tree = _corpus.parse_inline(
        "def f():\n"
        "    try:\n"
        "        do()\n"
        "    except (KeyError, Exception):\n"
        "        pass\n"
    )
    assert _count_broad_excepts(tree) == 1


def test_detector_flags_base_exception() -> None:
    """``except BaseException`` is broader than Exception — also a blanket catch."""
    tree = _corpus.parse_inline(
        "def f():\n"
        "    try:\n"
        "        do()\n"
        "    except BaseException:\n"
        "        pass\n"
    )
    assert _count_broad_excepts(tree) == 1


def test_detector_ignores_narrow_except() -> None:
    tree = _corpus.parse_inline(
        "def f():\n"
        "    try:\n"
        "        do()\n"
        "    except (KeyError, ValueError):\n"
        "        pass\n"
    )
    assert _count_broad_excepts(tree) == 0


def test_guard_flags_vultron_error_without_internal_faults() -> None:
    tree = _corpus.parse_inline(
        "class N:\n"
        "    def update(self):\n"
        "        try:\n"
        "            do()\n"
        "        except VultronError:\n"
        "            return FAILURE\n"
    )
    assert _unguarded_vultron_error_catches(tree) == [5]


def test_guard_passes_vultron_error_after_internal_faults() -> None:
    tree = _corpus.parse_inline(
        "class N:\n"
        "    def update(self):\n"
        "        try:\n"
        "            do()\n"
        "        except INTERNAL_FAULTS:\n"
        "            raise\n"
        "        except (KeyError, errors.VultronError):\n"
        "            return FAILURE\n"
    )
    assert _unguarded_vultron_error_catches(tree) == []


def test_guard_ignores_a_catch_outside_update() -> None:
    tree = _corpus.parse_inline(
        "def helper():\n"
        "    try:\n"
        "        do()\n"
        "    except VultronError:\n"
        "        pass\n"
    )
    assert _unguarded_vultron_error_catches(tree) == []


def test_declared_exclusions_have_reasons() -> None:
    """Every allow-list entry carries a non-empty reason (CS-23-001)."""
    for path, (count, reason) in _DECLARED_EXCLUSIONS.items():
        assert count >= 1, f"{path}: declared count must be >= 1"
        assert reason.strip(), f"{path}: allow-list entry needs a reason"
