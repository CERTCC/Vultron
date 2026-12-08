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

A narrow catch can hide our own fault too.  Only a ``VultronRefusalError``
is the sender's fault, so a node catches the specific types it expects:
``test_domain_family_catches_are_declared`` fails on a catch of the whole
``VultronError`` family, which takes our own faults too, or of every refusal,
that ``_DECLARED_DOMAIN_CATCHES`` does not give a reason for.  A catch of a bare
built-in type (``ValueError``, ``KeyError``, ...) cannot tell the condition
it means from our own bug raising the same type, so
``test_no_builtin_catches_in_behaviors`` fails on one anywhere in
``vultron/core/behaviors/`` outside ``_DECLARED_BUILTIN_CATCHES``.  Every
function counts, not only ``update()``: a helper ``update()`` calls hides a
fault just as well.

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
        lines.extend(
            f"  {p}: found {actual[p]}, allowed {expected.get(p, 0)}"
            for p in sorted(new_or_grown)
        )
    if shrunk:
        lines.append(
            "Fewer broad catches than declared (the record is exact): lower"
            " the file's _DECLARED_EXCLUSIONS count, or drop its entry, in"
            " this change (ARCH-18-002):"
        )
        lines.extend(
            f"  {p}: found {actual.get(p, 0)}, declared {shrunk[p]}"
            for p in sorted(shrunk)
        )

    assert actual == expected, "\n\n" + "\n".join(lines)


# The BTBridge classifies every error that reaches it into the result it
# returns: catching a refusal there is the boundary's job, not a hidden
# fault (CS-23-001).
_CLASSIFIERS: dict[str, str] = {
    "vultron/core/behaviors/bridge/bt_bridge.py": (
        "BTBridge setup and execution boundary: each VultronRefusalError is"
        " classified a refusal by BTBridge._exception_result."
    ),
    "vultron/core/behaviors/bridge/tree_execution.py": (
        "BTBridge tick loop: a VultronRefusalError leaving a tick is"
        " classified a refusal by BTBridge._exception_result."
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


def _leaves_early(handler: ast.ExceptHandler) -> bool:
    """True when *handler* can leave by ``return``, ``break`` or ``continue``.

    A nested function's own ``return`` does not leave the handler, so its
    body is not searched.
    """
    pending: list[ast.AST] = list(handler.body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.Return, ast.Break, ast.Continue)):
            return True
        if not isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
        ):
            pending.extend(ast.iter_child_nodes(node))
    return False


def _raises_internally(handler: ast.ExceptHandler) -> bool:
    """True when *handler* always ends by raising an error that stays internal.

    A bare ``raise``, or ``raise X(...)`` for an ``X`` in
    ``_INTERNAL_RAISES``, as its last statement, with no ``return``,
    ``break`` or ``continue`` before it that would swallow the error on one
    branch.  Raising anything else, a ``VultronError`` refusal above all,
    turns what was caught into that refusal.
    """
    last = handler.body[-1]
    if not isinstance(last, ast.Raise) or _leaves_early(handler):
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
    message = (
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
    assert not undeclared, message
    assert not stale, message


#: The whole domain family: a catch of either takes every refusal, or
#: every error, whatever the try holds (BTND-09-004).
_DOMAIN_FAMILY = frozenset({"VultronError", "VultronRefusalError"})

_FAIL = "a refusal fails the node"

#: The catches of the whole family that remain, file by file: the count and
#: why a catch of every refusal is what the site means.  An exact match, like
#: ``_DECLARED_EXCLUSIONS``.  Each catch here takes only refusals (any other
#: error leaves the tree as internal), so the reason says why the site
#: answers *every* refusal its try can raise the same way.
_DECLARED_DOMAIN_CATCHES: dict[str, tuple[int, str]] = {
    "vultron/core/behaviors/call_out/bundles/participant_suggestion.py": (
        1,
        "catches all of VultronError: any domain error is the call-out's"
        " error answer, which is internal (ADR-0183, BT-24-004)",
    ),
    "vultron/core/behaviors/case/create_case_trigger_tree.py": (
        1,
        f"the Create build refuses the request: {_FAIL}",
    ),
    "vultron/core/behaviors/case/nodes/announce.py": (
        1,
        f"the announced case does not seed: {_FAIL}",
    ),
    "vultron/core/behaviors/case/nodes/delegation.py": (
        1,
        f"the answer's build refuses the offer: {_FAIL}",
    ),
    "vultron/core/behaviors/case/nodes/embargo.py": (
        1,
        f"the embargo lifecycle refuses the creation embargo: {_FAIL}",
    ),
    "vultron/core/behaviors/case/nodes/invite_ledger_backfill.py": (
        1,
        "an Announce the build refuses is an optional send: skipped, and"
        " the backfill still runs",
    ),
    "vultron/core/behaviors/embargo/nodes/invitation_expiry.py": (
        1,
        "a refusal one expiry raises fails that expiry only: the CASE_MANAGER"
        " expiring its own invitations refuses no sender, and the sweep is"
        " best-effort (CM-28-015)",
    ),
    "vultron/core/behaviors/case/nodes/ownership_transfer_apply.py": (
        1,
        "a participant entry the transfer cannot build refuses the transfer"
        " (CLP-07-013)",
    ),
    "vultron/core/behaviors/case/nodes/proposal.py": (
        2,
        f"the report or proposal is refused: {_FAIL} (CP-01-004)",
    ),
    "vultron/core/behaviors/case/nodes/proposal_emits.py": (
        2,
        f"the Accept or Create build refuses the proposal: {_FAIL}",
    ),
    "vultron/core/behaviors/case/nodes/reporter_introduction.py": (
        1,
        f"the introduction cannot be decided from the case: {_FAIL}",
    ),
    "vultron/core/behaviors/case/nodes/standing_refusal_notice.py": (
        1,
        f"the sender's standing cannot be read: {_FAIL}",
    ),
    "vultron/core/behaviors/embargo/nodes/activation_commit.py": (
        2,
        f"the embargo lifecycle refuses the activation: {_FAIL}",
    ),
    "vultron/core/behaviors/embargo/nodes/activation_effect.py": (
        1,
        "a carried embargo the replica refuses fails the effect (SYNC-12)",
    ),
    "vultron/core/behaviors/embargo/nodes/answer_record.py": (
        1,
        f"the embargo lifecycle refuses the decision: {_FAIL}",
    ),
    "vultron/core/behaviors/embargo/nodes/em_state.py": (
        1,
        "a register that breaks its invariants has no EM state: refused",
    ),
    "vultron/core/behaviors/embargo/nodes/emit.py": (
        1,
        f"the embargo build refuses the request: {_FAIL}",
    ),
    "vultron/core/behaviors/embargo/nodes/ending_notice_replica.py": (
        3,
        "the replica refuses the announced revision; the Add is held",
    ),
    "vultron/core/behaviors/embargo/nodes/lifecycle.py": (
        2,
        "the embargo lifecycle refuses the transition; the trigger reads"
        " the error from the result channel",
    ),
    "vultron/core/behaviors/embargo/nodes/owner_decision.py": (
        1,
        "the owner has declined the embargo: the guard fails",
    ),
    "vultron/core/behaviors/embargo/nodes/proposal_repeat.py": (
        1,
        "unreadable proposed terms are not a repeat of the held terms",
    ),
    "vultron/core/behaviors/embargo/nodes/reject_proposed.py": (
        2,
        f"the embargo lifecycle refuses the rejection: {_FAIL}",
    ),
    "vultron/core/behaviors/embargo/nodes/relay_effect.py": (
        1,
        "a carried embargo the replica refuses fails the effect (SYNC-12)",
    ),
    "vultron/core/behaviors/embargo/nodes/teardown_guards.py": (
        1,
        "the termination's timing cannot be read: a violation to report",
    ),
    "vultron/core/behaviors/embargo/nodes/termination_commit.py": (
        1,
        f"the termination is refused: {_FAIL}",
    ),
    "vultron/core/behaviors/helpers/emit.py": (
        1,
        "the factory refuses the build: nothing is queued, the node fails",
    ),
    "vultron/core/behaviors/helpers/object_nodes.py": (
        2,
        f"the object is refused: {_FAIL}",
    ),
    "vultron/core/behaviors/inbox/nodes/dereference.py": (
        1,
        "a fetched object that is unfit goes on unresolved (AKM-05-015)",
    ),
    "vultron/core/behaviors/inbox/nodes/pipeline.py": (
        3,
        "the delivery's own data does not parse, rehydrate or extract:"
        " rejected (IO-02)",
    ),
    "vultron/core/behaviors/note/nodes/creation.py": (
        1,
        f"the note build refuses the request: {_FAIL}",
    ),
    "vultron/core/behaviors/report/nodes/case_creation.py": (
        1,
        f"the report or case is refused: {_FAIL}",
    ),
    "vultron/core/behaviors/report/nodes/develop_fix.py": (
        1,
        f"the status activity's build is refused: {_FAIL}",
    ),
    "vultron/core/behaviors/report/nodes/emit.py": (
        1,
        f"the report activity's build is refused: {_FAIL}",
    ),
    "vultron/core/behaviors/sender/nodes/actions.py": (
        1,
        f"the activities' build is refused: {_FAIL}",
    ),
    "vultron/core/behaviors/sender_entitlement/case_manager.py": (
        1,
        "the entry names no sender to judge: the sender is refused",
    ),
    "vultron/core/behaviors/sender_entitlement/membership.py": (
        1,
        "the replay names no case to judge: the sender is refused",
    ),
    "vultron/core/behaviors/status/nodes/lifecycle.py": (
        1,
        f"the close build is refused: {_FAIL}",
    ),
    "vultron/core/behaviors/sync/commit_entries.py": (
        1,
        "a plan that opts in (refused_build_fails) has its refused build"
        " fail at its entry as a refused commit does; any other plan's"
        " refusal is re-raised",
    ),
    "vultron/core/behaviors/sync/nodes/embargo_backfill.py": (
        1,
        "the embargo gate is undecidable: the backfill fails",
    ),
    "vultron/core/behaviors/sync/nodes/fanout.py": (
        1,
        "the embargo gate is undecidable: the fan-out fails (BT-14-001)",
    ),
    "vultron/core/behaviors/sync/nodes/genesis_announce.py": (
        2,
        "the embargo gate is undecidable, or the optional pre-seed's build"
        " is refused and skipped (SYNC-15)",
    ),
    "vultron/core/behaviors/sync/nodes/ledger_position.py": (
        1,
        "the embargo gate is undecidable: the peer has no standing",
    ),
    "vultron/core/behaviors/sync/nodes/replay/send.py": (
        1,
        "the embargo gate is undecidable: the replay fails",
    ),
    "vultron/core/behaviors/sync/nodes/reseed.py": (
        1,
        "the embargo gate is undecidable: the re-seed fails",
    ),
}


def _domain_family_catches(tree: ast.AST) -> list[int]:
    """Lines of handlers that catch the whole domain family and hide it.

    A handler that raises internally (:func:`_raises_internally`) hides
    nothing; every other catch of ``VultronError`` or ``VultronRefusalError``,
    directly or through a module-level tuple, counts.
    """
    constants = _tuple_constants(tree)
    return [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.ExceptHandler)
        and _handler_names(node, constants) & _DOMAIN_FAMILY
        and not _raises_internally(node)
    ]


def test_domain_family_catches_are_declared() -> None:
    """A catch of every refusal, or every domain error, states its reason.

    BTND-09-004: a node catches only the specific error types it expects.
    A catch of the whole ``VultronRefusalError`` family answers every refusal
    its try can raise the same way, and a catch of ``VultronError`` also
    takes our own faults, so each file's count must equal its
    ``_DECLARED_DOMAIN_CATCHES`` count, and no file outside it has one.  The
    bridge files in ``_CLASSIFIERS`` classify what they catch.
    """
    actual = {
        rel: len(lines)
        for py_file, tree in _corpus.files_mentioning(
            "VultronError", "VultronRefusalError", under=_BEHAVIORS_ROOT
        )
        if (rel := py_file.relative_to(_corpus.REPO_ROOT).as_posix())
        not in _CLASSIFIERS
        if (lines := _domain_family_catches(tree))
    }
    expected = {
        path: count for path, (count, _) in _DECLARED_DOMAIN_CATCHES.items()
    }
    assert actual == expected, (
        "Catches of the whole VultronError or VultronRefusalError family in"
        " vultron/core/behaviors/ (BTND-09-004): catch the specific error"
        " types the node expects, or declare the file's count and reason in"
        " _DECLARED_DOMAIN_CATCHES.\n"
        + "\n".join(
            f"  {p}: found {actual.get(p, 0)}, declared {expected.get(p, 0)}"
            for p in sorted(set(actual) | set(expected))
            if actual.get(p, 0) != expected.get(p, 0)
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


def test_builtin_guard_flags_a_handler_that_returns_before_it_raises() -> None:
    """A handler that re-raises on one branch and returns on another still
    swallows the error on that branch."""
    tree = _corpus.parse_inline(
        "def helper(items):\n"
        "    for item in items:\n"
        "        try:\n"
        "            do(item)\n"
        "        except ValueError:\n"
        "            if item:\n"
        "                return FAILURE\n"
        "            raise\n"
        "        except KeyError:\n"
        "            if item:\n"
        "                continue\n"
        "            raise\n"
        "        except TypeError:\n"
        "            def later():\n"
        "                return None\n"
        "            raise\n"
    )
    assert _builtin_catches(tree) == [("helper", 5), ("helper", 9)]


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


def test_domain_guard_flags_a_refusal_family_catch() -> None:
    tree = _corpus.parse_inline(
        "class N:\n"
        "    def update(self):\n"
        "        try:\n"
        "            do()\n"
        "        except (KeyError, errors.VultronRefusalError):\n"
        "            return FAILURE\n"
    )
    assert _domain_family_catches(tree) == [5]


def test_domain_guard_follows_a_module_level_tuple_constant() -> None:
    """``except _ERRORS:`` naming a tuple that holds the family counts."""
    tree = _corpus.parse_inline(
        "_ERRORS = (VultronRefusalError, ValidationError)\n"
        "def helper():\n"
        "    try:\n"
        "        do()\n"
        "    except _ERRORS:\n"
        "        return False\n"
    )
    assert _domain_family_catches(tree) == [5]


def test_domain_guard_passes_a_handler_that_raises_internal() -> None:
    """A handler that turns the error into an internal one hides nothing."""
    tree = _corpus.parse_inline(
        "def helper():\n"
        "    try:\n"
        "        do()\n"
        "    except VultronError as exc:\n"
        "        raise VultronBTInternalError(str(exc)) from exc\n"
    )
    assert _domain_family_catches(tree) == []


def test_domain_guard_passes_a_specific_refusal_type() -> None:
    tree = _corpus.parse_inline(
        "def helper():\n"
        "    try:\n"
        "        do()\n"
        "    except VultronValidationError:\n"
        "        return None\n"
    )
    assert _domain_family_catches(tree) == []


def test_classifiers_and_domain_catches_have_reasons() -> None:
    """Every exemption and declared catch states its reason."""
    for path, reason in _CLASSIFIERS.items():
        assert (_corpus.REPO_ROOT / path).is_file(), f"{path}: no such file"
        assert reason.strip(), f"{path}: exemption needs a reason"
    for path, (count, reason) in _DECLARED_DOMAIN_CATCHES.items():
        assert (_corpus.REPO_ROOT / path).is_file(), f"{path}: no such file"
        assert count >= 1, f"{path}: declared count must be >= 1"
        assert reason.strip(), f"{path}: a declared catch needs a reason"


def test_declared_exclusions_have_reasons() -> None:
    """Every allow-list entry carries a non-empty reason (CS-23-001)."""
    for path, (count, reason) in _DECLARED_EXCLUSIONS.items():
        assert count >= 1, f"{path}: declared count must be >= 1"
        assert reason.strip(), f"{path}: allow-list entry needs a reason"
