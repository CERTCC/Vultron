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

"""Precondition guards, diversions and the refusal stage (CLP-10-022/026).

Split out of ``receive_activity_tree.py`` (CS-18-005).
"""

from collections.abc import Sequence

import py_trees

from vultron.core.behaviors.case.nodes.diversion_stage import (
    Diversion,
    DiversionStage,
)
from vultron.core.behaviors.case.nodes.earlier_run import (
    FirstRunOfMessageNode,
)
from vultron.core.behaviors.case.nodes.lifecycle import (
    CommitCaseLedgerEntryNode,
)
from vultron.core.behaviors.case.nodes.path_branch import (
    OnPaths,
    PathBranch,
    path_skip_arm,
    resolve_path_branches,
)
from vultron.core.behaviors.case.nodes.received_path import (
    ReceivedPath,
    ReceivedPathNode,
)
from vultron.core.behaviors.case.nodes.refusal_stage import (
    PreconditionGuardStage,
    RefusalEffectsBestEffort,
)
from vultron.core.behaviors.case.nodes.role_gates import (
    create_case_manager_gated_tree,
)
from vultron.core.behaviors.case.receive_stages.effects import (
    check_replica_effects,
    node_types,
)
from vultron.core.behaviors.case_id_scope import unscoped
from vultron.core.behaviors.case_manager_commit import (
    _CommitCaseManagerActivityBase,
)
from vultron.core.behaviors.emit_capable import EmitCapable
from vultron.core.behaviors.note.case_manager_note import (
    _CommitCaseManagerNoteBase,
)
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.behaviors.sync.nodes.chain import CreateLogEntryNode
from vultron.errors import VultronWiringError


def refusal_stage(
    name: str,
    precondition_guards: list[py_trees.behaviour.Behaviour],
    refusal_effects: list[py_trees.behaviour.Behaviour],
    case_id: str | None,
    *,
    intake_ran: bool,
    stage_name: str = "PreconditionGuardStage",
    guards_name: str = "PreconditionGuards",
    gate_suffix: str = "RefusalIfCaseManager",
    argument: str = "refusal_effects",
    path_stage: ReceivedPathNode | None = None,
) -> PreconditionGuardStage:
    """Wrap the guards so *refusal_effects* run only when they refuse.

    Builds both refusal stages: the precondition-guard stage
    (``refusal_effects``) and the post-close stage (``post_close_reply``),
    which differ only in their names and the guards they wrap.

    The refusal effects sit inside the CASE_MANAGER gate on *case_id*, the
    case the guards judged: the CASE_MANAGER adjudicates, so only it answers a
    refusal (BT-17-008).  A door stage of a tree with a *path_stage* reads
    that stage's answer instead, so the door guards ask the role question
    once (HP-01-012, HP-01-036): its effects run on the manager path and are
    skipped on any other.  The gate reads a case this store does not hold as
    "not the CASE_MANAGER" at ``debug`` level, because the guard that refused
    an unknown case has already reported it.  Each effect is best-effort on
    its own, so one that fails (a refusal notice that cannot be built) does
    not keep the next (the RSH-06-004 note) from running.  The stage skips
    the effects on the re-run of a record a run left in holding, which it
    reads from the record (CLP-10-044, ADR-0154); *intake_ran* says whether
    the stage sits after intake, which decides how the record answers.

    Raises:
        VultronWiringError: a refusal effect is not emit-capable, or
            contains a state writer.  A refusal commits nothing for the
            refused assertion, so a refusal effect may only speak to the
            sender; a state write here would change state the ledger never
            records (CLP-10-048).  The one writer admitted is the
            CASE_MANAGER's own note (RSH-06-004), which commits its own
            ``add_note_to_case`` entry before it attaches the note.
    """
    # A node that reads its case from ``/case_id`` arrives in the scope that
    # seeds it; the check is about the node, so it looks through the scope
    # (BTND-01-006).
    not_emitters = [
        type(unscoped(n)).__name__
        for n in refusal_effects
        if not isinstance(unscoped(n), EmitCapable)
    ]
    writers = sorted(
        {
            type(n).__name__
            for root in refusal_effects
            for n in root.iterate()
            if isinstance(n, StateWriteCapable)
            and not isinstance(n, _CommitCaseManagerNoteBase)
        }
    )
    if not_emitters or writers:
        raise VultronWiringError(
            f"create_receive_activity_tree({name}): {argument} must"
            f" emit and write no case state; not emit-capable:"
            f" {not_emitters}, state writers: {writers} (CLP-10-047, CLP-10-048)"
        )
    effects: list[py_trees.behaviour.Behaviour] = [
        RefusalEffectsBestEffort(name=f"{effect.name}BestEffort", child=effect)
        for effect in refusal_effects
    ]
    gate = (
        create_case_manager_gated_tree(
            name=f"{name}{gate_suffix}",
            case_id=case_id,
            children=effects,
            case_may_be_absent=True,
        )
        if path_stage is None
        else _on_manager_path(f"{name}{gate_suffix}", path_stage, effects)
    )
    return PreconditionGuardStage(
        name=stage_name,
        guards=py_trees.composites.Sequence(
            name=guards_name,
            memory=False,
            children=precondition_guards,
        ),
        refusal=RefusalEffectsBestEffort(name="RefusalEffects", child=gate),
        first_run=FirstRunOfMessageNode(
            intake_ran=intake_ran, name=f"{stage_name}FirstRun"
        ),
    )


def _on_manager_path(
    name: str,
    stage: ReceivedPathNode,
    effects: list[py_trees.behaviour.Behaviour],
) -> PathBranch:
    """Run *effects* on the manager path the *stage* resolved, else skip.

    A :class:`PathBranch` on the manager path, built as
    :func:`~vultron.core.behaviors.case.nodes.path_branch.path_branch_stage`
    builds one, so the gate walkers read it as a manager-only branch
    (BT-17-008).  It is built here rather than by that
    function, which refuses a branch that covers every declared path or
    none: a door's answer must work on a tree that declares only the
    manager path, and on one that does not declare it at all.  It succeeds
    without running *effects* off that path, as the CASE_MANAGER gate does,
    so a skipped answer is never logged as a failed refusal effect.
    """
    manager = frozenset({ReceivedPath.CASE_MANAGER})
    return PathBranch(
        name=name,
        paths=manager,
        skip_arm=path_skip_arm(name, stage, manager),
        branch=py_trees.composites.Sequence(
            name=f"{name}Body", memory=False, children=effects
        ),
    )


def case_manager_commit_types() -> tuple[type, ...]:
    """The node classes that commit a CASE_MANAGER-authored entry.

    ``CreateLogEntryNode`` commits an entry it mints in-tree, and
    ``_CommitCaseManagerActivityBase`` one activity it builds and commits;
    neither belongs in the diversion of a tree that declares a non-manager
    path (CLP-10-026).
    """
    return (CreateLogEntryNode, _CommitCaseManagerActivityBase)


def diversion_stage(
    name: str,
    diversion: Diversion,
    case_id: str | None,
    path_stage: ReceivedPathNode | None,
    *,
    run_time_case: bool = False,
) -> DiversionStage:
    """Build the stage for one :class:`Diversion` (CLP-10-026).

    Where the diversion may run is read off the tree's path declaration and
    nowhere else (HP-01-038, ADR-0153): a tree declaring the manager path
    alone has already refused every other receiver at the path stage, so its
    diversion needs no gate of its own and may commit its own
    CASE_MANAGER-authored entry (BT-17-001).  A tree that also declares a
    non-manager path runs the diversion wherever the door guards admitted the
    copy, so it is the receiver's own answer: its emits must be covered by its
    registered exemption and it may write no case state (BT-17-008,
    RSH-08-003).

    The two bounds are therefore checked in different places, because they see
    different things.  This factory holds the declaration, so for a
    manager-only diversion it skips the ungated-emit check outright — and
    refuses a now-stale exemption.  The state-write ratchet instead walks
    built trees with ``ungated_nodes``, which reads a ``PathBranch``'s own
    paths and never the tree's declaration, so a manager-only diversion's
    write is recorded in that ratchet's pinned set with its reason rather
    than skipped there (CLP-10-066, RSH-08-003).

    Raises:
        VultronWiringError: the tree declared no paths, so nothing says where
            the diversion runs; a manager-only tree names no case, so a
            diversion that commits would commit against whatever case the
            activity named; the condition emits, writes state or commits; an
            effect holds the received activity's commit, which a diverted
            delivery never makes; a manager-only tree's diversion carries an
            emit exemption it no longer needs; or a diversion a non-manager
            receiver may reach writes case state, commits an entry, or has an
            uncovered emit.
    """
    where = f"create_receive_activity_tree({name}): diversion {diversion.name}"
    if path_stage is None:
        raise VultronWiringError(
            f"{where}: a diversion runs on the paths the tree declares;"
            " declare them with the factory's paths argument"
            " (CLP-10-026, HP-01-038, ADR-0153)"
        )
    condition = [diversion.condition]
    if offenders := node_types(
        condition, (EmitCapable, StateWriteCapable, CommitCaseLedgerEntryNode)
    ):
        raise VultronWiringError(
            f"{where}: its condition must be read-only; found {offenders}"
            " (CLP-10-026)"
        )
    effects = list(diversion.effects)
    if commits := node_types(effects, CommitCaseLedgerEntryNode):
        raise VultronWiringError(
            f"{where}: a diverted delivery is never committed as received;"
            f" found {commits} (CLP-10-026)"
        )
    manager_only = path_stage.manager_path_only
    if manager_only and case_id is None and not run_time_case:
        raise VultronWiringError(
            f"{where}: a diversion in a manager-only declaration may commit"
            " its own entry, so the tree must name the case it commits"
            " against; pass case_id or manager_case_id (BT-17-001,"
            " HP-01-040)"
        )
    if not manager_only:
        if writers := node_types(effects, StateWriteCapable):
            raise VultronWiringError(
                f"{where}: a receiver's own answer writes no case state;"
                f" found {writers} (RSH-08-003, CLP-10-026)"
            )
        if commits := node_types(effects, case_manager_commit_types()):
            raise VultronWiringError(
                f"{where}: a diversion that commits runs only at the"
                f" CASE_MANAGER; found {commits} (CLP-10-026, BT-17-001)"
            )
        check_replica_effects(name, effects, diversion.emit_exemption)
    elif diversion.emit_exemption is not None:
        raise VultronWiringError(
            f"{where}: this tree declares the CASE_MANAGER path alone, so"
            " the declaration is the gate; drop its emit exemption"
            " (BT-17-008, HP-01-038)"
        )
    body: py_trees.behaviour.Behaviour = py_trees.composites.Sequence(
        name=f"{diversion.name}Answer", memory=False, children=effects
    )
    return DiversionStage(
        diversion.name,
        diversion.condition,
        body,
        refuses=diversion.refuses,
        refuses_unanswered=diversion.refuses_unanswered,
    )


def precondition_guard_nodes(
    name: str,
    guards: Sequence[py_trees.behaviour.Behaviour | Diversion | OnPaths],
    case_id: str | None,
    path_stage: ReceivedPathNode | None,
    *,
    run_time_case: bool = False,
) -> list[py_trees.behaviour.Behaviour]:
    """The tree's guards, each :class:`Diversion` and :class:`OnPaths` in place.

    A diverted delivery is answered by its diversion, so the refusal stage
    that wraps these guards runs no refusal effect for it (CLP-10-070).  A
    guard declared on some of the tree's paths becomes a path branch reading
    the stage's answer, in the order the tree listed it (HP-01-038).
    """
    return resolve_path_branches(
        f"create_receive_activity_tree({name})",
        [
            diversion_stage(
                name, guard, case_id, path_stage, run_time_case=run_time_case
            )
            if isinstance(guard, Diversion)
            else guard
            for guard in guards
        ],
        path_stage,
    )
