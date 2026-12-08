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

"""
Structural ratchets for receive-side BT composition (CLP-10-006, CLP-10-010).

1. No tree factory under ``vultron/core/behaviors/`` may call
   ``create_guarded_commit_case_ledger_entry_tree`` directly.  Every
   receive-side BT composes through ``create_receive_activity_tree``, which
   fixes the stage order intake → door guards → clock decisions → guards →
   commit → effects.  Only
   ``vultron/core/behaviors/case/receive_activity_tree.py`` — the factory
   that composes the commit stage ``case/receive_stages/tree.py`` defines —
   is exempt.
2. No rejection validator sits in an effect stage (``replica_effects``,
   ``manager_effects`` or ``refusal_effects``; CLP-10-009).
3. No node that any factory uses as a protocol effect appears as a
   precondition guard anywhere — a corpus-derived check that no effect
   precedes the commit (CLP-10-006 verification).  The refusal-effects
   stage runs only when a guard refuses, so on an accepted delivery its
   nodes never run ahead of the commit; ``test_refusal_stage.py`` pins that
   at run time and ``test_receive_activity_tree.py`` that the factory gates
   it (CLP-10-022).
4. No built received tree commits ahead of its guarded commit except inside
   the clock-decision stage or a diversion in a manager-only path
   declaration, and there only from a stage's own commit nodes — one per AS2
   activity the decision or the diversion needs — never the received
   activity's, and no other protocol-effect node runs inside the
   clock-decision stage (CLP-10-025, CLP-10-026).
5. Ahead of its guarded commit, a built received tree writes or sends only
   inside a permitted pre-commit stage: the clock decisions, a diversion,
   a refusal or post-close reply, or the ledger-position answer, which itself
   commits nothing (CLP-10-006, CLP-10-010 stage 2a, SYNC-18-007).

The staged-order ratchet — every receive-side factory returns the shared
factory's result, with the bypassing and nesting factories as exact sets
(CLP-10-010, CLP-10-017) — is ``test_receive_side_staged_order.py``, which
imports its helpers from here.

Each is a ratchet: a new violation fails immediately rather than silently
accumulating debt.
"""

import ast

import py_trees
import pytest

from test.architecture import _corpus
from vultron.core.behaviors.case.nodes.path_branch import OnPaths
from vultron.core.behaviors.case_id_scope import with_case_id

# Exempt files: may contain direct calls (definition site only).
EXEMPT_FILES = {
    "vultron/core/behaviors/case/receive_activity_tree.py",
}

BEHAVIORS_ROOT = _corpus.REPO_ROOT / "vultron" / "core" / "behaviors"
FORBIDDEN_CALL = "create_guarded_commit_case_ledger_entry_tree"


def _is_forbidden_call(node: ast.AST) -> bool:
    """Return True if node is a Call to the forbidden function name."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name) and func.id == FORBIDDEN_CALL:
        return True
    return bool(
        isinstance(func, ast.Attribute) and func.attr == FORBIDDEN_CALL
    )


def _find_violations() -> list[tuple[str, int]]:
    """Return (relative_path, line_no) for each forbidden call outside exempt files."""
    violations: list[tuple[str, int]] = []
    for py_file, tree in _corpus.files_mentioning(
        FORBIDDEN_CALL, under=BEHAVIORS_ROOT
    ):
        rel_path = str(py_file.relative_to(_corpus.REPO_ROOT))
        if rel_path in EXEMPT_FILES:
            continue
        for node in ast.walk(tree):
            if _is_forbidden_call(node):
                assert isinstance(node, ast.Call)
                violations.append((rel_path, node.lineno))
    return violations


def test_no_direct_calls_to_guarded_commit_outside_factory_module() -> None:
    """Only receive_activity_tree.py may call create_guarded_commit_case_ledger_entry_tree.

    All receive-side tree factories must use create_receive_activity_tree,
    which enforces commit-before-effects ordering (CLP-10-006).
    """
    violations = _find_violations()
    if violations:
        lines = "\n".join(
            f"  {path}:{line_no}" for path, line_no in violations
        )
        pytest.fail(
            f"Found {len(violations)} direct call(s) to"
            f" `{FORBIDDEN_CALL}` outside the exempt factory module.\n"
            f"Use `create_receive_activity_tree` instead (CLP-10-006):\n"
            f"{lines}"
        )


# ---------------------------------------------------------------------------
# CLP-10-009 ratchet: rejection validators must not appear in an effect stage
# ---------------------------------------------------------------------------

#: Node classes whose only role is to REFUSE an assertion (return FAILURE to
#: reject).  These are precondition guards and MUST appear in
#: ``precondition_guards``, never in an effect stage.
REJECTION_VALIDATORS = {
    "ValidateRMTransitionNode",
    "CheckCaseStatusIdempotencyNode",
    "CheckCsEphemeralStateNode",
    "CheckCsHistoryPrefixNode",
    "CheckParticipantStatusAcceptableNode",
    "CheckCaseStatusAcceptableNode",
    "RequireCaseForReport",
}

RECEIVE_ACTIVITY_TREE_CALL = "create_receive_activity_tree"

#: The factory's effect-stage keywords: the BT-17-008 ``replica_effects`` /
#: ``manager_effects`` (which replaced the retired ``effect_nodes``, #4307) and
#: the ``refusal_effects`` that run only when a guard refuses (CLP-10-042).
#: A refusal effect is a protocol effect too: the same node used as a guard
#: elsewhere would run ahead of a commit on an accepted delivery.
EFFECT_KEYWORDS = frozenset(
    {"replica_effects", "manager_effects", "refusal_effects"}
)


def _validator_violations_in_call(
    call: ast.Call, rel_path: str
) -> list[tuple[str, int, str]]:
    """Return violations for one create_receive_activity_tree(...) call."""
    violations: list[tuple[str, int, str]] = []
    for kw in call.keywords:
        if kw.arg not in EFFECT_KEYWORDS:
            continue
        if not isinstance(kw.value, ast.List):
            continue
        for elem in kw.value.elts:
            if not isinstance(elem, ast.Call):
                continue
            name = _corpus.callee_name(elem.func)
            if name in REJECTION_VALIDATORS:
                violations.append((rel_path, elem.lineno, name))
    return violations


def _violations_in_tree(
    tree: ast.AST, rel_path: str
) -> list[tuple[str, int, str]]:
    """Return all CLP-10-009 violations found in an already-parsed tree."""
    violations: list[tuple[str, int, str]] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and _corpus.callee_name(node.func) == RECEIVE_ACTIVITY_TREE_CALL
        ):
            violations.extend(_validator_violations_in_call(node, rel_path))
    return violations


def _find_validators_in_effect_nodes() -> list[tuple[str, int, str]]:
    """Return (rel_path, line_no, validator_name) for each violation."""
    violations: list[tuple[str, int, str]] = []
    for py_file, tree in _corpus.files_mentioning(
        RECEIVE_ACTIVITY_TREE_CALL, under=BEHAVIORS_ROOT
    ):
        rel_path = str(py_file.relative_to(_corpus.REPO_ROOT))
        violations.extend(_violations_in_tree(tree, rel_path))
    return violations


@pytest.mark.spec("CLP-10-009")
def test_no_rejection_validators_in_effect_nodes() -> None:
    """Rejection validators must not appear in an effect stage of create_receive_activity_tree.

    A node that refuses an inbound assertion (returns FAILURE) is a
    precondition guard and MUST be placed in ``precondition_guards``.
    Placing it in an effect stage causes it to run after GuardedCommit,
    producing a canonical ledger entry the actor then refuses to apply
    (canonical/replica divergence, ISSUE-2254, CLP-10-009).
    """
    violations = _find_validators_in_effect_nodes()
    if violations:
        lines = "\n".join(
            f"  {path}:{line_no}  ({name})"
            for path, line_no, name in violations
        )
        pytest.fail(
            f"Found {len(violations)} rejection validator(s) in an effect"
            " stage of create_receive_activity_tree.\n"
            "Move them to precondition_guards (CLP-10-009, ISSUE-2254):\n"
            f"{lines}"
        )


# ---------------------------------------------------------------------------
# CLP-10-006 ratchet: no protocol-effect node precedes the commit.  A node any
# factory places in an effect stage is, by that factory's own declaration, a
# protocol effect; the same node in another factory's ``precondition_guards``
# would run before the commit.
# ---------------------------------------------------------------------------


#: ``OnPaths`` and its two constructors.  A declaration is not a node: the
#: factory builds a ``PathBranch`` from it and the *children* are what runs
#: in the stage, so the roster reads through it to them (HP-01-038).  Read
#: from the live object, so a rename moves the check with the code.
_BRANCH_DECLARATIONS = frozenset(
    {
        OnPaths.__name__,
        OnPaths.at_case_manager.__name__,
        OnPaths.off_case_manager.__name__,
    }
)


#: The interim key seeders: each wraps one node, its first argument, in a
#: seeding scope, so the stage member is the node it wraps.
_SEEDERS = frozenset({"with_act_keys", "with_case_id"})


def _stage_member_names(elements: list[ast.expr]) -> set[str]:
    """Bare callee names of the nodes *elements* puts in a stage.

    An ``OnPaths`` declaration contributes the nodes it names rather than
    itself: its positional arguments after the branch name, and its
    ``children=`` keyword.  A seeder call contributes the node it seeds.
    """
    names: set[str] = set()
    for elem in elements:
        if not isinstance(elem, ast.Call):
            continue
        name = _corpus.callee_name(elem.func)
        if name is None:
            continue
        if name in _SEEDERS:
            names |= _stage_member_names(list(elem.args[:1]))
            continue
        if name not in _BRANCH_DECLARATIONS:
            names.add(name)
            continue
        children = list(elem.args[1:])
        for kw in elem.keywords:
            if kw.arg == "children" and isinstance(
                kw.value, (ast.List, ast.Tuple)
            ):
                children.extend(kw.value.elts)
        names |= _stage_member_names(children)
    return names


def _list_arg_names(call: ast.Call, arg: str) -> set[str]:
    """Bare callee names of the elements of the ``arg=[...]`` keyword list."""
    for kw in call.keywords:
        if kw.arg != arg or not isinstance(kw.value, ast.List):
            continue
        return _stage_member_names(list(kw.value.elts))
    return set()


def _stage_rosters() -> tuple[set[str], dict[str, list[str]]]:
    """Return (names used as effects anywhere, guard names → factory sites)."""
    effects: set[str] = set()
    guards: dict[str, list[str]] = {}
    for py_file, tree in _corpus.files_mentioning(
        RECEIVE_ACTIVITY_TREE_CALL, under=BEHAVIORS_ROOT
    ):
        rel_path = str(py_file.relative_to(_corpus.REPO_ROOT))
        for node in ast.walk(tree):
            if not (
                isinstance(node, ast.Call)
                and _corpus.callee_name(node.func)
                == RECEIVE_ACTIVITY_TREE_CALL
            ):
                continue
            for keyword in EFFECT_KEYWORDS:
                effects |= _list_arg_names(node, keyword)
            for name in _list_arg_names(node, "precondition_guards"):
                guards.setdefault(name, []).append(f"{rel_path}:{node.lineno}")
    return effects, guards


@pytest.mark.spec("CLP-10-006")
@pytest.mark.spec("SYNC-09-005")
def test_no_effect_node_is_used_as_a_precondition_guard() -> None:
    """A node used as a protocol effect anywhere never precedes the commit anywhere."""
    effects, guards = _stage_rosters()
    assert effects, "no effect_nodes found — corpus prefilter drifted?"
    offenders = {
        name: sites for name, sites in guards.items() if name in effects
    }
    if offenders:
        lines = "\n".join(
            f"  {name} used as a guard at {', '.join(sites)}"
            for name, sites in sorted(offenders.items())
        )
        pytest.fail(
            "Protocol-effect nodes placed before the commit (CLP-10-006):\n"
            f"{lines}"
        )


# ---------------------------------------------------------------------------
# CLP-10-025 ratchet: no commit runs ahead of the guards except inside the
# clock-decision stage, and there only the stage's own commit — never the
# received activity's.  Asked of the *built* trees, so a commit reached
# through a helper or a nested factory is seen where it runs.
# ---------------------------------------------------------------------------

GUARDED_COMMIT_NAME = "GuardedCommitCaseLedgerEntryBT"


def _commit_node_types() -> tuple[type, ...]:
    """Every node class that commits a ledger entry.

    ``CreateLogEntryNode`` mints in-tree; ``CommitCaseLedgerEntryNode`` is the
    received activity's commit.  ``ComposesLedgerCommit`` is every node
    that holds the commit subtree as its child (BT-25-001), the received
    commit, ``EmitCaseStatusUpdateNode`` and the CASE_MANAGER's notes among
    them.  The others commit a CASE_MANAGER-authored activity they build
    themselves in a nested tree only they can see (#6552), so they are named
    here to be checked: ``CommitAndApplyInviteExpiryNode``
    (the invitation expiry and its ``TIMED_OUT`` row, decided first so the
    row is written only once both commit, ADR-0124),
    ``RelayEmbargoInviteToEachNode`` (each relayed Invite and its
    invitee's row, the late-Accept re-invite among them, a CASE_MANAGER
    diversion's commit, CLP-10-026, ADR-0152), ``ExpireInvitationsNode`` (the overdue-invitation
    sweep and the owner-close settle step, each running that expiry per row
    in a nested tree, CM-28-015, CM-23-014),
    ``_CaseManagerActivityBase`` (the termination ``Remove``,
    ``CommitAndApplyEmbargoTerminationNode``),
    ``EmitCaseStatusUpdateNode`` (the ``Add(CaseStatus)`` that follows an EM
    change) and ``ReissueStubInvitesNode`` (each re-issued stub ``Invite``).
    """
    from vultron.core.behaviors.case.nodes.lifecycle import (
        CommitCaseLedgerEntryNode,
    )
    from vultron.core.behaviors.case.nodes.stub_reissue import (
        ReissueStubInvitesNode,
    )
    from vultron.core.behaviors.case_manager_commit import (
        _CaseManagerActivityBase,
    )
    from vultron.core.behaviors.case_status_snapshot import (
        EmitCaseStatusUpdateNode,
    )
    from vultron.core.behaviors.embargo.nodes.expiry_commit import (
        CommitAndApplyInviteExpiryNode,
    )
    from vultron.core.behaviors.embargo.nodes.invitation_expiry import (
        ExpireInvitationsNode,
    )
    from vultron.core.behaviors.embargo.nodes.relay import (
        RelayEmbargoInviteToEachNode,
    )
    from vultron.core.behaviors.sync.commit_tree import ComposesLedgerCommit
    from vultron.core.behaviors.sync.nodes import CreateLogEntryNode

    return (
        ComposesLedgerCommit,
        RelayEmbargoInviteToEachNode,
        CommitAndApplyInviteExpiryNode,
        ExpireInvitationsNode,
        CommitCaseLedgerEntryNode,
        CreateLogEntryNode,
        _CaseManagerActivityBase,
        EmitCaseStatusUpdateNode,
        ReissueStubInvitesNode,
    )


def _decision_commit_types() -> tuple[type, ...]:
    """The commit nodes a clock decision may hold: every one but the
    received activity's (CLP-10-025)."""
    from vultron.core.behaviors.case.nodes.lifecycle import (
        CommitCaseLedgerEntryNode,
    )

    return tuple(
        t for t in _commit_node_types() if t is not CommitCaseLedgerEntryNode
    )


def _manager_only(root: py_trees.behaviour.Behaviour) -> bool:
    """True when *root*'s path declaration names the CASE_MANAGER path alone.

    That declaration is what keeps a diversion at the CASE_MANAGER now
    (HP-01-038): the path stage refuses every other receiver before the
    guards run, so the diversion needs no gate of its own and may commit its
    own entry.  A tree with no declaration keeps neither.

    Read from the production predicate,
    :attr:`~vultron.core.behaviors.case.nodes.received_path.ReceivedPathNode.manager_path_only`,
    so this ratchet and the factory cannot drift apart on what the
    declaration means (CS-22-001).
    """
    from vultron.core.behaviors.case.nodes.received_path import (
        ReceivedPathNode,
    )

    stages = [n for n in root.iterate() if isinstance(n, ReceivedPathNode)]
    return bool(stages) and stages[0].manager_path_only


def _commits_own_entry(
    node: py_trees.behaviour.Behaviour, manager_only: bool = False
) -> bool:
    """True for a stage that may commit its own entry ahead of the guards.

    The clock-decision stage (CLP-10-025), whose commits are the decision's
    own CASE_MANAGER-authored entries, one per AS2 activity it needs
    (:func:`_decision_commit_types`); and a diversion in a tree whose
    declaration names the CASE_MANAGER path alone (CLP-10-026, HP-01-038):
    it answers its delivery in place of the received activity's commit, which
    then never runs.  The received activity's commit
    (``CommitCaseLedgerEntryNode``) inside either would commit the activity's
    own assertion before the guards judge it.
    """
    from vultron.core.behaviors.case.nodes.clock_decision_stage import (
        ClockDecisionStage,
    )
    from vultron.core.behaviors.case.nodes.diversion_stage import (
        DiversionStage,
    )

    if isinstance(node, ClockDecisionStage):
        return True
    return manager_only and isinstance(node, DiversionStage)


def _early_commits(root: py_trees.behaviour.Behaviour) -> list[str]:
    """Commits *root* runs before its guarded commit that CLP-10-025 forbids.

    A commit ahead of the guarded commit is allowed only inside a
    :class:`ClockDecisionStage` or a diversion in a tree declaring the
    CASE_MANAGER path alone, and there only from the stage's own entries
    (:func:`_decision_commit_types`); the received activity's
    commit (``CommitCaseLedgerEntryNode``) inside the stage would commit the
    activity's own assertion before the guards judge it.  A tree with no
    guarded commit has no "ahead of the commit" and reports nothing.
    """
    from vultron.core.behaviors.case.nodes.lifecycle import (
        CommitCaseLedgerEntryNode,
    )
    from vultron.core.behaviors.case.nodes.refusal_stage import (
        RefusalEffectsBestEffort,
    )
    from vultron.core.behaviors.case.receive_activity_tree import (
        received_stages,
    )
    from vultron.core.behaviors.note.case_manager_note import (
        _CommitCaseManagerNoteBase,
    )

    # The act block holds the guarded commit; read its stages.
    stages = received_stages(root)
    names = [child.name for child in stages]
    if GUARDED_COMMIT_NAME not in names:
        return []
    ahead = stages[: names.index(GUARDED_COMMIT_NAME)]
    commits = _commit_node_types()
    manager_only = _manager_only(root)
    found: list[str] = []

    def walk(
        node: py_trees.behaviour.Behaviour, in_stage: bool, in_refusal: bool
    ) -> None:
        in_stage = in_stage or _commits_own_entry(node, manager_only)
        in_refusal = in_refusal or isinstance(node, RefusalEffectsBestEffort)
        # A refusal effect runs only when the guards refuse, so the guarded
        # commit never follows it; the CASE_MANAGER's own note is the one
        # commit it may make (CLP-10-022, RSH-06-004).
        refusal_note = in_refusal and isinstance(
            node, _CommitCaseManagerNoteBase
        )
        if refusal_note:
            # Its children are the note's own commit (ComposesLedgerCommit).
            return
        if (
            isinstance(node, commits)
            and not refusal_note
            and (not in_stage or isinstance(node, CommitCaseLedgerEntryNode))
        ):
            where = "in an own-entry stage" if in_stage else "outside"
            found.append(f"{type(node).__name__} ({where})")
            # The node's children are its own commit (ComposesLedgerCommit),
            # already reported with it.
            return
        for child in node.children:
            walk(child, in_stage, in_refusal)

    for child in ahead:
        walk(child, in_stage=False, in_refusal=False)
    return found


@pytest.mark.spec("CLP-10-025")
@pytest.mark.spec("CLP-10-010")
def test_only_the_clock_decision_stage_commits_ahead_of_the_guards() -> None:
    """Every received tree commits ahead of its guards only from a clock
    decision's own commit nodes, one per AS2 activity the decision needs."""
    from test.architecture._received_tree_builds import built_received_trees
    from vultron.core.behaviors.case.nodes.clock_decision_stage import (
        ClockDecisionStage,
    )
    from vultron.core.behaviors.case.nodes.diversion_stage import (
        DiversionStage,
    )

    trees = built_received_trees()
    offenders = {
        f"{path}:{factory}": found
        for (path, factory), tree in trees.items()
        if (found := _early_commits(tree))
    }
    assert offenders == {}, (
        "Commits ahead of the guarded commit outside a clock decision's or"
        f" a diversion's own entry (CLP-10-025, CLP-10-026): {offenders}"
    )
    staged = {
        type(n).__name__
        for t in trees.values()
        for stage in t.iterate()
        if isinstance(stage, ClockDecisionStage)
        for n in stage.iterate()
        if isinstance(n, _commit_node_types())
    }
    # Every expiry, the sweep included, and every entry of the end-time
    # termination are seen committing inside the stage, so the walk covers
    # the nested committers that decide first.
    assert {
        "CommitAndApplyInviteExpiryNode",
        "ExpireOverdueInvitesNode",
        "CommitAndApplyEmbargoTerminationNode",
        "EmitCaseStatusUpdateNode",
        "ReissueStubInvitesNode",
    } <= staged
    diverted = {
        type(n).__name__
        for t in trees.values()
        for stage in t.iterate()
        if isinstance(stage, DiversionStage)
        and _commits_own_entry(stage, _manager_only(t))
        for n in stage.iterate()
        if isinstance(n, _commit_node_types())
    }
    # The re-invite beside the refusal of an Accept of an unavailable
    # embargo is seen committing its own entries (EMB-17-003).
    assert "ReinviteRefusedAccepterNode" in diverted


@pytest.mark.spec("CLP-10-025")
def test_no_protocol_effect_runs_in_the_clock_decision_stage() -> None:
    """A clock decision commits only its own CASE_MANAGER-authored entries
    and the changes they record, so no node a factory uses as a protocol
    effect runs inside the stage, where it would precede the guards, unless
    it commits an AS2 activity of the decision's own (a re-issued stub
    ``Invite`` of an end-time termination, CLP-10-025)."""
    from test.architecture._received_tree_builds import built_received_trees
    from vultron.core.behaviors.case.nodes.clock_decision_stage import (
        ClockDecisionStage,
    )

    effects, _ = _stage_rosters()
    offenders = {
        f"{path}:{factory}": sorted(found)
        for (path, factory), tree in built_received_trees().items()
        if (
            found := {
                type(n).__name__
                for stage in tree.iterate()
                if isinstance(stage, ClockDecisionStage)
                for n in stage.iterate()
                # py_trees composites are structure, not effects.
                if type(n).__name__ in effects
                and not type(n).__module__.startswith("py_trees")
                and not isinstance(n, _decision_commit_types())
            }
        )
    }
    assert offenders == {}, (
        "Protocol-effect nodes inside a clock-decision stage (CLP-10-025):"
        f" {offenders}"
    )


class TestEarlyCommitDetector:
    """The detector flags what the ratchet exists to catch."""

    @staticmethod
    def _tree(
        *ahead: py_trees.behaviour.Behaviour,
    ) -> py_trees.composites.Sequence:
        commit = py_trees.behaviours.Success(name=GUARDED_COMMIT_NAME)
        return py_trees.composites.Sequence(
            name="Root", memory=False, children=[*ahead, commit]
        )

    @staticmethod
    def _decision_commit() -> py_trees.behaviour.Behaviour:
        from vultron.core.behaviors.sync.commit_tree import (
            create_commit_log_entry_tree,
        )

        return create_commit_log_entry_tree()

    def test_a_commit_among_the_guards_is_flagged(self) -> None:
        tree = self._tree(self._decision_commit())

        assert _early_commits(tree) == ["CreateEntryLogEntryNode (outside)"]

    def test_the_decisions_own_commit_inside_the_stage_is_allowed(
        self,
    ) -> None:
        from vultron.core.behaviors.case.nodes.clock_decision_stage import (
            ClockDecisionStage,
        )

        stage = ClockDecisionStage(
            name="ClockDecisions", decisions=[self._decision_commit()]
        )

        assert _early_commits(self._tree(stage)) == []

    @staticmethod
    def _end_time_decision() -> py_trees.behaviour.Behaviour:
        from vultron.core.behaviors.embargo.end_time_tree import (
            end_time_clock_decision,
        )

        return end_time_clock_decision(case_id="https://example.org/cases/c")

    def test_a_termination_decision_inside_the_stage_is_allowed(
        self,
    ) -> None:
        """Its several entries, one per AS2 activity, are all its own."""
        from vultron.core.behaviors.case.nodes.clock_decision_stage import (
            ClockDecisionStage,
        )

        stage = ClockDecisionStage(
            name="ClockDecisions", decisions=[self._end_time_decision()]
        )

        assert _early_commits(self._tree(stage)) == []

    def test_a_termination_decision_among_the_guards_is_flagged(
        self,
    ) -> None:
        found = _early_commits(self._tree(self._end_time_decision()))

        assert sorted(found) == [
            "CommitAndApplyEmbargoTerminationNode (outside)",
            "EmitCaseStatusUpdateNode (outside)",
            "ReissueStubInvitesNode (outside)",
        ]

    def test_the_activitys_commit_inside_the_stage_is_flagged(self) -> None:
        from vultron.core.behaviors.case.nodes.clock_decision_stage import (
            ClockDecisionStage,
        )
        from vultron.core.behaviors.case.nodes.lifecycle import (
            CommitCaseLedgerEntryNode,
        )

        stage = ClockDecisionStage(
            name="ClockDecisions",
            decisions=[
                with_case_id(
                    CommitCaseLedgerEntryNode(), "https://example.org/c"
                )
            ],
        )

        assert _early_commits(self._tree(stage)) == [
            "CommitCaseLedgerEntryNode (in an own-entry stage)"
        ]

    @pytest.mark.spec("CLP-10-026")
    @pytest.mark.spec("CLP-10-066")
    @pytest.mark.spec("HP-01-038")
    def test_a_manager_only_declarations_diversion_commit_is_allowed(
        self,
    ) -> None:
        from vultron.core.behaviors.case.nodes.diversion_stage import (
            DiversionStage,
        )
        from vultron.core.behaviors.case.nodes.received_path import (
            ReceivedPath,
            ReceivedPathNode,
        )

        stage = DiversionStage(
            "Divert",
            py_trees.behaviours.Success(name="Condition"),
            self._decision_commit(),
        )
        tree = self._tree(
            ReceivedPathNode(declared=frozenset({ReceivedPath.CASE_MANAGER})),
            stage,
        )

        assert _early_commits(tree) == []

    @pytest.mark.spec("CLP-10-026")
    @pytest.mark.spec("CLP-10-066")
    @pytest.mark.spec("HP-01-038")
    def test_a_two_path_declarations_diversion_commit_is_flagged(
        self,
    ) -> None:
        """A diversion a non-manager receiver may reach commits nothing."""
        from vultron.core.behaviors.case.nodes.diversion_stage import (
            DiversionStage,
        )
        from vultron.core.behaviors.case.nodes.received_path import (
            ReceivedPath,
            ReceivedPathNode,
        )

        stage = DiversionStage(
            "Divert",
            py_trees.behaviours.Success(name="Condition"),
            self._decision_commit(),
        )
        tree = self._tree(
            ReceivedPathNode(
                declared=frozenset(
                    {
                        ReceivedPath.CASE_MANAGER,
                        ReceivedPath.PARTICIPANT_REPLICA,
                    }
                )
            ),
            stage,
        )

        assert _early_commits(tree) == ["CreateEntryLogEntryNode (outside)"]

    def test_a_commit_after_the_guarded_commit_is_not_early(self) -> None:
        tree = self._tree()
        tree.add_child(self._decision_commit())

        assert _early_commits(tree) == []


# ---------------------------------------------------------------------------
# CLP-10-006 / CLP-10-010 stage 2a ratchet: the ledger-position answer is the
# one pre-commit writer besides the clock decisions, and it commits nothing.
# ---------------------------------------------------------------------------


def _writer_types() -> tuple[type, ...]:
    """Node classes that write the store or the outbox.

    The marker classes cover emits and state writes.  The unmarked writers
    are the classes ``WRITES_NO_CASE_STATE`` pins as reaching a write seam
    without a marker (archive, ledger, replication, local bookkeeping), less
    intake (stage 1, CLP-10-017) and the decisions it records as writing
    nothing.
    """
    import importlib

    from test.architecture.test_received_tree_state_writes_are_gated import (
        WRITES_NO_CASE_STATE,
    )
    from vultron.core.behaviors.case.nodes.intake import (
        IntakeReceivedActivityNode,
    )
    from vultron.core.behaviors.emit_capable import EmitCapable
    from vultron.core.behaviors.state_write_capable import StateWriteCapable

    unmarked = tuple(
        cls
        for (module, name), reason in sorted(WRITES_NO_CASE_STATE.items())
        if "writes nothing" not in reason
        and (cls := getattr(importlib.import_module(module), name))
        is not IntakeReceivedActivityNode
    )
    return (EmitCapable, StateWriteCapable, *unmarked)


def _permitted_pre_commit_stage(node: py_trees.behaviour.Behaviour) -> bool:
    """A stage CLP-10-010 lets write ahead of the act's commit.

    The clock decisions; any diversion, which answers its delivery in place
    of the commit and the effects (CLP-10-026) — a replica's diversion
    writes and replies too, and only a CASE_MANAGER one may *commit*
    (:func:`_commits_own_entry`); a refusal reply, which runs only when a
    guard refuses; the ledger-position answer, whose writes
    :func:`test_the_ledger_position_answer_commits_nothing` pins; and the
    sender sequence stage, whose writes
    :func:`test_the_sender_sequence_stage_commits_nothing` pins.
    """
    from vultron.core.behaviors.case.nodes.clock_decision_stage import (
        ClockDecisionStage,
    )
    from vultron.core.behaviors.case.nodes.diversion_stage import (
        DiversionStage,
    )
    from vultron.core.behaviors.case.nodes.refusal_stage import (
        RefusalEffectsBestEffort,
    )
    from vultron.core.behaviors.sync.nodes.ledger_position import (
        LedgerPositionAnswer,
    )
    from vultron.core.behaviors.sync.nodes.sender_sequence import (
        SequenceOrderStage,
    )

    return isinstance(
        node,
        (
            ClockDecisionStage,
            DiversionStage,
            RefusalEffectsBestEffort,
            LedgerPositionAnswer,
            SequenceOrderStage,
        ),
    )


def _early_writers(root: py_trees.behaviour.Behaviour) -> list[str]:
    """Writers *root* runs ahead of its guarded commit outside a permitted
    stage."""
    from vultron.core.behaviors.case.receive_activity_tree import (
        received_stages,
    )

    stages = received_stages(root)
    names = [child.name for child in stages]
    if GUARDED_COMMIT_NAME not in names:
        return []
    writers = _writer_types()
    found: list[str] = []

    def walk(node: py_trees.behaviour.Behaviour) -> None:
        if _permitted_pre_commit_stage(node):
            return
        if isinstance(node, writers):
            found.append(type(node).__name__)
        for child in node.children:
            walk(child)

    for child in stages[: names.index(GUARDED_COMMIT_NAME)]:
        walk(child)
    return found


#: Trees whose guarded commit sits below a top-level stage, so neither the
#: early-commit nor the early-writer walk reads them.  Held to equality, so a
#: new tree that nests its commit is seen, not skipped.
NESTED_COMMIT_TREES: frozenset[str] = frozenset(
    {
        # The close arm is a received tree nested in the close tree; the
        # factory gives the nested arm no stage of its own (one answer per
        # delivery), and its commit is the arm's.
        "vultron/core/behaviors/case/receive_close_case_tree/factory.py:"
        "create_close_case_received_tree",
    }
)


def test_trees_with_a_nested_commit_are_known() -> None:
    from test.architecture._received_tree_builds import built_received_trees
    from vultron.core.behaviors.case.receive_activity_tree import (
        received_stages,
    )

    nested = {
        f"{path}:{factory}"
        for (path, factory), tree in built_received_trees().items()
        if GUARDED_COMMIT_NAME
        not in [child.name for child in received_stages(tree)]
        and any(node.name == GUARDED_COMMIT_NAME for node in tree.iterate())
    }
    assert nested == NESTED_COMMIT_TREES


@pytest.mark.spec("CLP-10-006")
@pytest.mark.spec("CLP-10-010")
@pytest.mark.spec("SYNC-09-005")
def test_only_permitted_stages_write_ahead_of_the_commit() -> None:
    from test.architecture._received_tree_builds import built_received_trees

    offenders = {
        f"{path}:{factory}": found
        for (path, factory), tree in built_received_trees().items()
        if (found := _early_writers(tree))
    }
    assert offenders == {}, (
        "Writes ahead of the guarded commit outside the clock decisions, a"
        " diversion, a refusal reply, the ledger-position answer or the"
        " sender sequence stage"
        f" (CLP-10-006, CLP-10-010): {offenders}"
    )


@pytest.mark.spec("CLP-10-010")
@pytest.mark.spec("SYNC-18-007")
@pytest.mark.spec("SYNC-20-007")
def test_the_ledger_position_answer_commits_nothing() -> None:
    """It records replication state and may resend owed Invites or queue a
    replay or re-seed, but no ledger entry: a position statement changes
    nothing in the case file (SYNC-17-006, SYNC-20-007)."""
    from test.architecture._received_tree_builds import built_received_trees
    from vultron.core.behaviors.sync.nodes.ledger_position import (
        LedgerPositionAnswer,
    )

    trees = built_received_trees()
    answers = [
        answer
        for tree in trees.values()
        for answer in tree.iterate()
        if isinstance(answer, LedgerPositionAnswer)
    ]
    assert answers, "no received tree answers a stamped ledger position"
    commits = {
        type(n).__name__
        for answer in answers
        for n in answer.iterate()
        if isinstance(n, _commit_node_types())
    }
    assert commits == set()
    writers = {
        type(n).__name__
        for answer in answers
        for n in answer.iterate()
        if isinstance(n, _writer_types())
    }
    # The early-writer walk skips the answer, so its writes are pinned here:
    # resend the Invites the sender owes (SYNC-20-001), record replication
    # state, replay a lag, re-seed a split (CLP-10-010).
    assert writers == {
        "ResendOwedInvitesNode",
        "UpdateReplicationStateNode",
        "SendMissingEntriesNode",
        "ReseedPeerNode",
    }


@pytest.mark.spec("CLP-10-010")
@pytest.mark.spec("SYNC-21-014")
@pytest.mark.spec("SYNC-21-023")
def test_the_sender_sequence_stage_commits_nothing() -> None:
    """It moves the CASE_MANAGER's expected number, holds an activity past a
    gap or sends a refusal notice for its number, but commits no ledger
    entry: a held or refused activity changes no case state (SYNC-21-014,
    SYNC-21-024)."""
    from test.architecture._received_tree_builds import built_received_trees
    from vultron.core.behaviors.sync.nodes.sender_sequence import (
        SequenceOrderStage,
    )

    stages = [
        stage
        for tree in built_received_trees().values()
        for stage in tree.iterate()
        if isinstance(stage, SequenceOrderStage)
    ]
    assert stages, "no received tree judges a sender sequence"
    commits = {
        type(n).__name__
        for stage in stages
        for n in stage.iterate()
        if isinstance(n, _commit_node_types())
    }
    assert commits == set()
    writers = {
        type(n).__name__
        for stage in stages
        for n in stage.iterate()
        if isinstance(n, _writer_types())
    }
    assert writers == {
        "AdmitInOrderNode",
        "HoldPastGapNode",
        "EmitSequenceRefusalNoticeNode",
    }
