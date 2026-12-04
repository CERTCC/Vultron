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

"""Received refusal notice: the participant closes its refused assertion.

The CASE_MANAGER answers an assertion a precondition guard refused with one
``Refuse`` of it (CLP-02-005, CLP-05-001, ADR-0141, ADR-0196).  The
participant that sent it reads the notice here::

    RefusalNoticeReceivedBT (Sequence)
    ├─ ActivityAddressedToReceiverNode / ActivityNotSeenBeforeNode
    ├─ ReceivedPathNode                # the participant replica alone
    ├─ CaseOpenToExternalWrites
    ├─ <sender guard: the case's CASE_MANAGER only>
    ├─ IntakeReceivedActivityNode      # records the notice (CLP-10-017)
    ├─ ClearRefusedAssertionNode
    └─ ResumeOutboundSequenceNode        # only when the notice names a number

Nothing is committed: the notice is about the ledger, not a case event
(CLP-02-013).  The participant writes no case state and re-sends nothing
(CLP-05-008, CLP-06-005).  The type declares the participant-replica path
alone, so a notice reaching the case's own CASE_MANAGER, or a store that
holds no replica of the case it names, is refused at the path stage
(HP-01-038, HP-01-039); a notice from a participant that does hold the
replica but is not the CASE_MANAGER is refused by the sender guard
(HP-01-006).
"""

import py_trees

from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import (
    CASE_ID,
    EXPECTED_SENDER_SEQUENCE,
    REFUSAL_REASON,
    REFUSED_ACTIVITY_ID,
    SENDER_ID,
)
from vultron.core.behaviors.case.nodes.received_path import (
    ReceivedPath,
)
from vultron.core.behaviors.case.nodes.refusal_notice_participant import (
    ClearRefusedAssertionNode,
    ResumeOutboundSequenceNode,
)
from vultron.core.behaviors.case.receive_activity_tree import (
    ReceivedActivityTree,
    create_receive_activity_tree,
)
from vultron.core.behaviors.sender_check_context import SenderCheckContext
from vultron.core.behaviors.sender_entitlement import SenderRule


def refusal_notice_received_tree(
    *,
    case_id: str | None,
    refused_activity_id: str,
    refusal_reason: str | None,
    sender_id: str,
    sender_rule: SenderRule,
    expected_sender_sequence: int | None = None,
) -> ReceivedActivityTree:
    """Build the received refusal-notice tree.

    Args:
        case_id: The case the notice concerns.
        refused_activity_id: The refused activity the notice names.
        refusal_reason: The refusing guard's reason, from the notice's
            ``summary``.
        sender_id: The notice's ``actor``.
        sender_rule: The use case's declared sender rule (HP-01-008).
        expected_sender_sequence: The notice's ``expectedSenderSequence``,
            when it refused the activity for its number (SYNC-21-007).
    """
    effects: list[py_trees.behaviour.Behaviour] = []
    if case_id is not None:
        # The nodes read the case, the refused activity and the sender from
        # their keys, seeded here until this factory loses its parameters
        # (BTND-01-008).
        notice = {CASE_ID: case_id, SENDER_ID: sender_id}
        effects.append(
            with_act_keys(
                ClearRefusedAssertionNode(),
                {
                    **notice,
                    REFUSED_ACTIVITY_ID: refused_activity_id,
                    REFUSAL_REASON: refusal_reason,
                },
            )
        )
        if expected_sender_sequence is not None:
            effects.append(
                with_act_keys(
                    ResumeOutboundSequenceNode(),
                    {
                        **notice,
                        EXPECTED_SENDER_SEQUENCE: expected_sender_sequence,
                    },
                )
            )
    return create_receive_activity_tree(
        name="RefusalNoticeReceivedBT",
        # The notice is the CASE_MANAGER's answer to a participant's refused
        # assertion, so only that participant's replica receives it; the
        # CASE_MANAGER never receives its own (CLP-05-001, HP-01-038).
        paths={ReceivedPath.PARTICIPANT_REPLICA},
        case_id=None,
        sender_rule=sender_rule,
        # A case naming no CASE_MANAGER refuses the sender rather than
        # passing it (Regime 1, ADR-0087); a case this store does not hold is
        # refused one door earlier, at the path stage (HP-01-039).
        sender_context=SenderCheckContext(
            sender_id=sender_id, case_id=case_id, case_manager_required=True
        ),
        precondition_guards=[],
        replica_effects=effects,
    )


__all__ = ["refusal_notice_received_tree"]
