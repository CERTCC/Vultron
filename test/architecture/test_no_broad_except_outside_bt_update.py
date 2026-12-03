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
re-raises those first, and so does every helper it calls;
``test_vultron_error_catches_reraise_internal_faults_first`` fails on one
that does not.  A catch of a bare built-in type (``ValueError``,
``KeyError``, ...) cannot tell the condition it means from our own bug
raising the same type, so ``test_no_builtin_catches_in_behaviors`` fails on
one anywhere in ``vultron/core/behaviors/`` outside
``_DECLARED_BUILTIN_CATCHES``.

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


# The BTBridge classifies every error that reaches it, a ``VultronError``
# included, into the result it returns: catching one there without
# re-raising is the boundary's job, not a hidden fault (CS-23-001).
_REFUSAL_CLASSIFIERS: dict[str, str] = {
    "vultron/core/behaviors/bridge/bt_bridge.py": (
        "BTBridge setup and execution boundary: each VultronError is"
        " classified by BTBridge._exception_result, which marks"
        " INTERNAL_FAULTS internal."
    ),
    "vultron/core/behaviors/bridge/tree_execution.py": (
        "BTBridge tick loop: a VultronError leaving a tick is classified by"
        " BTBridge._exception_result, which marks INTERNAL_FAULTS internal."
    ),
}


def _names_in(elts: list[ast.expr]) -> set[str]:
    """The bare or dotted-tail names in *elts* (``b.C`` gives ``C``)."""
    return {
        name
        for elt in elts
        if (name := getattr(elt, "id", getattr(elt, "attr", None)))
    }


def _handler_names(
    handler: ast.ExceptHandler, constants: dict[str, set[str]]
) -> set[str]:
    """The names *handler* catches (``except (A, b.C):`` gives ``{A, C}``).

    A name bound at module level to a tuple of exception names, such as
    ``_SENDER_DATA_ERRORS = (VultronError, ValidationError)``, stands for
    the names it holds, so a catch through the constant is still seen.
    """
    exc_type = handler.type
    if exc_type is None:
        return set()
    elts = exc_type.elts if isinstance(exc_type, ast.Tuple) else [exc_type]
    names: set[str] = set()
    for name in _names_in(elts):
        names |= constants.get(name, {name})
    return names


def _tuple_constants(tree: ast.AST) -> dict[str, set[str]]:
    """Module-level ``NAME = (A, b.C, ...)`` bindings, as ``{NAME: {A, C}}``."""
    found: dict[str, set[str]] = {}
    for stmt in getattr(tree, "body", []):
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            target, value = stmt.targets[0], stmt.value
        elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
            target, value = stmt.target, stmt.value
        else:
            continue
        if isinstance(target, ast.Name) and isinstance(value, ast.Tuple):
            found[target.id] = _names_in(value.elts)
    return found


def _is_bare_reraise(handler: ast.ExceptHandler) -> bool:
    """True when *handler*'s whole body is ``raise`` (comments aside)."""
    return (
        len(handler.body) == 1
        and isinstance(handler.body[0], ast.Raise)
        and handler.body[0].exc is None
    )


def _ends_in_raise(handler: ast.ExceptHandler) -> bool:
    """True when *handler* ends by raising, e.g. ``raise Internal() from e``."""
    return isinstance(handler.body[-1], ast.Raise)


def _unguarded_vultron_error_catches(tree: ast.AST) -> list[int]:
    """Lines of handlers that catch ``VultronError`` and can swallow our faults.

    ``VultronError`` covers ``INTERNAL_FAULTS``, so a handler that catches it
    and does not raise is guarded only when an earlier handler of the same
    ``try`` catches ``INTERNAL_FAULTS`` and re-raises it with a bare
    ``raise`` (BTND-09-004).  An ``INTERNAL_FAULTS`` handler that does
    anything else is itself flagged.  Every function counts, not only
    ``update()``: a helper ``update()`` calls swallows a fault just as well.
    """
    constants = _tuple_constants(tree)
    lines: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        guarded = False
        for handler in node.handlers:
            names = _handler_names(handler, constants)
            if "INTERNAL_FAULTS" in names:
                guarded = _is_bare_reraise(handler)
                if not guarded:
                    lines.append(handler.lineno)
            elif (
                "VultronError" in names
                and not guarded
                and not _ends_in_raise(handler)
            ):
                lines.append(handler.lineno)
    return lines


def test_vultron_error_catches_reraise_internal_faults_first() -> None:
    """A catch of ``VultronError`` in behaviors/ re-raises our own faults.

    BTND-09-004: only a ``VultronError`` outside ``INTERNAL_FAULTS`` says a
    node's condition is unmet, so ``except INTERNAL_FAULTS: raise`` comes
    before the ``except VultronError``, in ``update()`` and in every helper
    it calls.  The bridge files in ``_REFUSAL_CLASSIFIERS`` classify the
    error themselves.
    """
    found = {
        f"{rel}:{line}"
        for py_file, tree in _corpus.files_mentioning(
            "VultronError", "INTERNAL_FAULTS", under=_BEHAVIORS_ROOT
        )
        if (rel := py_file.relative_to(_corpus.REPO_ROOT).as_posix())
        not in _REFUSAL_CLASSIFIERS
        for line in _unguarded_vultron_error_catches(tree)
    }
    assert not found, (
        "A catch of VultronError can swallow our own fault (BTND-09-004):"
        " add `except INTERNAL_FAULTS: raise` before it, with a bare `raise`"
        f" as its whole body: {sorted(found)}"
    )


#: Built-in exception types a catch in behaviors/ may not name (BTND-09-004).
#: Our own bugs and store faults raise these too, so a catch of one reads
#: our fault as the condition it was written for: a refusal, or a skip.  A
#: domain check that means "refused" raises a ``VultronError`` subtype (a
#: ``VultronValidationError`` where Pydantic must absorb it) at its source,
#: and a node catches that.
_BUILTIN_FAULT_TYPES = frozenset(
    {
        "AttributeError",
        "IndexError",
        "KeyError",
        "RuntimeError",
        "TypeError",
        "ValueError",
    }
)

#: Exceptions a handler may raise in place of what it caught: each leaves
#: the tree as an internal error, so the handler hides no fault.
_INTERNAL_RAISES = _BUILTIN_FAULT_TYPES | {
    "NotImplementedError",
    "VultronBTInternalError",
    "VultronWiringError",
}

#: The built-in catches that remain, by ``path::Qualified.function``, each
#: with the reason it cannot hide our own fault.  An exact match, like
#: ``_DECLARED_EXCLUSIONS``: a new catch fails, and so does an entry whose
#: catch is gone.
_DECLARED_BUILTIN_CATCHES: dict[str, str] = {}


def _raises_internally(handler: ast.ExceptHandler) -> bool:
    """True when *handler* ends by raising an error that stays internal.

    A bare ``raise``, or ``raise X(...)`` for an ``X`` in
    ``_INTERNAL_RAISES``.  Raising anything else, a ``VultronError``
    refusal above all, turns what was caught into that refusal.
    """
    last = handler.body[-1]
    if not isinstance(last, ast.Raise):
        return False
    if last.exc is None:
        return True
    raised = last.exc.func if isinstance(last.exc, ast.Call) else last.exc
    return bool(_names_in([raised]) & _INTERNAL_RAISES)


def _builtin_catches(tree: ast.AST) -> list[tuple[str, int]]:
    """``(Qualified.function, line)`` of each handler naming a built-in type.

    A handler that raises internally (:func:`_raises_internally`) is not
    one: it hides nothing.
    """
    constants = _tuple_constants(tree)
    found: list[tuple[str, int]] = []

    def visit(node: ast.AST, scope: tuple[str, ...]) -> None:
        for child in ast.iter_child_nodes(node):
            inner = scope
            if isinstance(
                child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
            ):
                inner = (*scope, child.name)
            if (
                isinstance(child, ast.ExceptHandler)
                and _handler_names(child, constants) & _BUILTIN_FAULT_TYPES
                and not _raises_internally(child)
            ):
                found.append((".".join(scope) or "<module>", child.lineno))
            visit(child, inner)

    visit(tree, ())
    return found


def _collect_builtin_catches() -> dict[str, list[int]]:
    """``{path::Qualified.function: [lines]}`` for every behaviors/ file."""
    found: dict[str, list[int]] = {}
    for py_file, tree in _corpus.files_mentioning(
        "except", under=_BEHAVIORS_ROOT
    ):
        rel = py_file.relative_to(_corpus.REPO_ROOT).as_posix()
        for where, line in _builtin_catches(tree):
            found.setdefault(f"{rel}::{where}", []).append(line)
    return found


def test_no_builtin_catches_in_behaviors() -> None:
    """No node or helper in behaviors/ catches a bare built-in error type.

    BTND-09-004: a catch of ``RuntimeError``, ``ValueError``,
    ``TypeError``, ``IndexError``, ``KeyError`` or ``AttributeError``
    cannot tell the condition it means from our own bug or store fault
    raising the same type, so it reads that fault as a refusal or a skip.
    Catch the domain's ``VultronError`` subtype, the parser's
    ``ValidationError``, or a specific subclass; test for an optional
    blackboard key with ``value_if_set``.  Only ``_DECLARED_BUILTIN_CATCHES``
    may remain, exactly.
    """
    actual = _collect_builtin_catches()
    undeclared = {
        where: lines
        for where, lines in actual.items()
        if where not in _DECLARED_BUILTIN_CATCHES
    }
    stale = sorted(set(_DECLARED_BUILTIN_CATCHES) - set(actual))
    assert not undeclared and not stale, (
        "Built-in exception catches in vultron/core/behaviors/ (BTND-09-004)."
        " Catch the domain's VultronError subtype or a specific subclass, or"
        " raise one at the source; a handler that only re-raises, or raises"
        " an internal error, is fine:\n"
        + "\n".join(
            f"  {w}: lines {ls}" for w, ls in sorted(undeclared.items())
        )
        + (
            "\nDeclared but gone (drop the _DECLARED_BUILTIN_CATCHES entry):\n"
            + "\n".join(f"  {w}" for w in stale)
            if stale
            else ""
        )
    )


# ---------------------------------------------------------------------------
# Synthetic detector-validation tests (parse via _corpus.parse_inline so the
# ratchet-hygiene meta-test stays satisfied, TB-13-003).
# ---------------------------------------------------------------------------


def test_builtin_guard_flags_a_value_error_catch_in_update() -> None:
    tree = _corpus.parse_inline(
        "class N:\n"
        "    def update(self):\n"
        "        try:\n"
        "            do()\n"
        "        except ValueError:\n"
        "            return FAILURE\n"
    )
    assert _builtin_catches(tree) == [("N.update", 5)]


def test_builtin_guard_flags_a_builtin_in_a_tuple_or_constant() -> None:
    """A built-in in a tuple, or behind a module-level constant, counts."""
    tree = _corpus.parse_inline(
        "_ERRORS = (VultronError, KeyError)\n"
        "def helper():\n"
        "    try:\n"
        "        do()\n"
        "    except NoDataAvailable, AttributeError:\n"
        "        return None\n"
        "    except _ERRORS:\n"
        "        return None\n"
    )
    assert _builtin_catches(tree) == [("helper", 5), ("helper", 7)]


def test_builtin_guard_passes_a_handler_that_stays_internal() -> None:
    """A bare re-raise, or a raise of an internal error, hides nothing."""
    tree = _corpus.parse_inline(
        "def helper():\n"
        "    try:\n"
        "        do()\n"
        "    except RuntimeError:\n"
        "        raise\n"
        "    except (ValueError, TypeError) as exc:\n"
        "        raise errors.VultronWiringError(str(exc)) from exc\n"
    )
    assert _builtin_catches(tree) == []


def test_builtin_guard_flags_a_handler_that_raises_a_refusal() -> None:
    """Turning a ``ValueError`` into a ``VultronError`` refusal hides a bug."""
    tree = _corpus.parse_inline(
        "def helper():\n"
        "    try:\n"
        "        do()\n"
        "    except ValueError as exc:\n"
        "        raise VultronValidationError(str(exc)) from exc\n"
    )
    assert _builtin_catches(tree) == [("helper", 4)]


def test_builtin_guard_passes_specific_and_domain_types() -> None:
    tree = _corpus.parse_inline(
        "def helper():\n"
        "    try:\n"
        "        do()\n"
        "    except (VultronValidationError, ValidationError):\n"
        "        return None\n"
        "    except NoDataAvailable, NotImplementedError:\n"
        "        return None\n"
    )
    assert _builtin_catches(tree) == []


def test_declared_builtin_catches_have_reasons() -> None:
    """Every declared built-in catch states why it cannot hide our fault."""
    for where, reason in _DECLARED_BUILTIN_CATCHES.items():
        path = where.split("::", maxsplit=1)[0]
        assert (_corpus.REPO_ROOT / path).is_file(), f"{where}: no such file"
        assert reason.strip(), f"{where}: a declared catch needs a reason"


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


def test_guard_flags_a_catch_in_a_helper() -> None:
    """A helper ``update()`` calls swallows a fault as well as ``update()``."""
    tree = _corpus.parse_inline(
        "def helper():\n"
        "    try:\n"
        "        do()\n"
        "    except VultronError:\n"
        "        return False\n"
    )
    assert _unguarded_vultron_error_catches(tree) == [4]


def test_guard_passes_a_handler_that_raises_internal() -> None:
    """A handler that turns the error into an internal one hides nothing."""
    tree = _corpus.parse_inline(
        "def helper():\n"
        "    try:\n"
        "        do()\n"
        "    except VultronError as exc:\n"
        "        raise VultronBTInternalError(str(exc)) from exc\n"
    )
    assert _unguarded_vultron_error_catches(tree) == []


def test_guard_follows_a_module_level_tuple_constant() -> None:
    """``except _ERRORS:`` naming a tuple that holds VultronError counts."""
    tree = _corpus.parse_inline(
        "_ERRORS = (VultronError, ValidationError)\n"
        "def helper():\n"
        "    try:\n"
        "        do()\n"
        "    except _ERRORS:\n"
        "        return False\n"
    )
    assert _unguarded_vultron_error_catches(tree) == [5]


def test_guard_flags_an_internal_faults_catch_that_does_not_reraise() -> None:
    """``except INTERNAL_FAULTS: return FAILURE`` swallows the fault itself."""
    tree = _corpus.parse_inline(
        "def helper():\n"
        "    try:\n"
        "        do()\n"
        "    except INTERNAL_FAULTS:\n"
        "        return FAILURE\n"
        "    except VultronError:\n"
        "        return FAILURE\n"
    )
    assert _unguarded_vultron_error_catches(tree) == [4, 6]


def test_refusal_classifiers_have_reasons() -> None:
    """Every bridge exemption from the re-raise guard states its reason."""
    for path, reason in _REFUSAL_CLASSIFIERS.items():
        assert (_corpus.REPO_ROOT / path).is_file(), f"{path}: no such file"
        assert reason.strip(), f"{path}: exemption needs a reason"


def test_declared_exclusions_have_reasons() -> None:
    """Every allow-list entry carries a non-empty reason (CS-23-001)."""
    for path, (count, reason) in _DECLARED_EXCLUSIONS.items():
        assert count >= 1, f"{path}: declared count must be >= 1"
        assert reason.strip(), f"{path}: allow-list entry needs a reason"
