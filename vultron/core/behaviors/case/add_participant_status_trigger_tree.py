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
Trigger-side behavior tree for the add-participant-status workflow.

The tree runs two steps in sequence:

1. **CreateParticipantStatusNode** — validates the move and stores the
   ParticipantStatus snapshot the activity carries, without appending it to
   the participant's history (``attach=False``).  The CASE_MANAGER appends
   it when it accepts the assertion, and the actor's replica copies that
   from the ledger (RSH-08-003, CLP-07-013, CM-23-016).  The resulting
   ``status_id`` and ``participant_id`` are written to a shared
   ``result_out`` dict so the activity-builder closure can reference them.

2. **sender_side_bt** — resolves the Case Manager actor ID, calls the
   ``activity_builder`` closure with that ID, and queues the resulting
   outbound activity in the actor's outbox (PCR-08-001).

This satisfies BT-15-001: the ParticipantStatus write (protocol-significant
behavior) lives inside the BT, not directly in ``execute()``.
"""

from collections.abc import Callable

import py_trees

from vultron.core.behaviors.act_inputs import declare_inputs
from vultron.core.behaviors.act_keys import PUBLIC_STATE_BASIS
from vultron.core.behaviors.case.nodes.participant import (
    CreateParticipantStatusNode,
    ValidateTriggerTransitionsNode,
)
from vultron.core.behaviors.case.nodes.vfd_role_guards import (
    CheckDeployerRoleNode,
    CheckNotSoleObserverVfdNode,
    CheckSomeVendorAtVFNode,
)
from vultron.core.behaviors.sender.send_tree import sender_side_bt
from vultron.core.models.participant_status import ParticipantTrackingId
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.rm import RM


def add_participant_status_trigger_bt(
    case_id: str,
    actor_id: str,
    rm_state: RM | None,
    vf_state: CS_vf | None,
    d_state: CS_d | None,
    pxa_state: CS_pxa | None,
    result_out: dict,
    activity_builder: Callable[[str], list[str]],
    follows: list[str] | None = None,
    tracking_ids: list[ParticipantTrackingId] | None = None,
) -> py_trees.behaviour.Behaviour:
    """Return the trigger-side BT for the add-participant-status workflow.

    When ``vf_state`` is ``CS_vf.Vf`` the tree is preceded by
    :class:`~vultron.core.behaviors.case.nodes.vfd_role_guards.CheckNotSoleObserverVfdNode`
    (CM-25-005).  When ``d_state`` is non-``None`` the tree is also preceded by
    :class:`~vultron.core.behaviors.case.nodes.vfd_role_guards.CheckDeployerRoleNode`
    (CSB-15-002) then
    :class:`~vultron.core.behaviors.case.nodes.vfd_role_guards.CheckSomeVendorAtVFNode`
    (CSB-15-004): the deployer must hold the DEPLOYER role and at least one
    VENDOR participant must have vf.state=VF before d→D is permitted.

    Args:
        case_id: ID of the VulnerabilityCase.
        actor_id: ID of the actor self-reporting their status.
        rm_state: RM state override from the trigger request
            (``None`` → use the actor's current RM state).
        vf_state: CS_vf state override from the trigger request
            (``None`` → use the actor's current VF state).
        d_state: CS_d state override from the trigger request
            (``None`` → use the actor's current D state).
        pxa_state: CS_pxa value for an optional CaseStatus snapshot
            (``None`` → no CaseStatus attached).
        result_out: Mutable dict populated by
            :class:`CreateParticipantStatusNode` with ``'status_id'`` and
            ``'participant_id'``; read by the ``activity_builder`` closure
            in ``SvcAddParticipantStatusUseCase``.  Both validation nodes also
            write the aggregate :exc:`~vultron.errors.VultronValidationError`
            to ``'error'`` on refusal, which ``SvcBTTriggerBase.execute()``
            re-raises so the violation list reaches the HTTP layer
            (EH-05-002, EH-07-003).
        activity_builder: ``(case_manager_id: str) -> list[str]`` —
            called by ``sender_side_bt`` after resolving the Case Manager;
            must create the ``Add(ParticipantStatus)`` activity and return
            its ID in a list.
        follows: Ids of statuses an earlier step of the same request stored
            and sent; the move is validated as the step after them, since
            neither is on the record yet (RSH-08-003, CSB-16-001).
        tracking_ids: The actor's whole set of tracking IDs for the case,
            replacing its previous set; ``[]`` clears it.  ``None`` keeps
            the previous set (CM-35-004, CM-35-005).

    Returns:
        A ``py_trees.composites.Sequence`` that:

        - (optional) Role-guard node when ``vf_state`` is ``CS_vf.Vf``.
        - (optional, when ``d_state`` is non-None) ``CheckDeployerRoleNode``
          followed by ``CheckSomeVendorAtVFNode``.
        - Validates the trigger transitions.
        - Creates the ParticipantStatus snapshot (BT-15-001).
        - Resolves the Case Manager, builds the activity, and queues it.
    """
    children: list[py_trees.behaviour.Behaviour] = []

    if vf_state == CS_vf.Vf:
        children.append(
            CheckNotSoleObserverVfdNode(case_id=case_id, actor_id=actor_id)
        )

    if d_state is not None:
        children.append(
            CheckDeployerRoleNode(case_id=case_id, actor_id=actor_id)
        )
        children.append(
            CheckSomeVendorAtVFNode(case_id=case_id, actor_id=actor_id)
        )

    children.extend(
        [
            ValidateTriggerTransitionsNode(
                case_id=case_id,
                actor_id=actor_id,
                rm_state=rm_state,
                vf_state=vf_state,
                d_state=d_state,
                pxa_state=pxa_state,
                result_out=result_out,
                follows=follows,
            ),
            CreateParticipantStatusNode(
                actor_id=actor_id,
                rm_state=rm_state,
                vf_state=vf_state,
                d_state=d_state,
                pxa_state=pxa_state,
                result_out=result_out,
                attach=False,
                follows=follows,
                tracking_ids=tracking_ids,
            ),
            sender_side_bt(case_id=case_id, activity_builder=activity_builder),
        ]
    )

    # The bases the request states ride on the status's case status
    # (RSH-07-008); the runner seeds them, empty when it states none.
    return declare_inputs(
        py_trees.composites.Sequence(
            name="AddParticipantStatusTriggerBT",
            memory=False,
            children=children,
        ),
        seeded=[PUBLIC_STATE_BASIS],
    )
