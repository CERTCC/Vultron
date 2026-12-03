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
"""The received ``Add(ProductStatus)[target=CaseParticipant]`` tree (CM-37-003).

An author declares a product status to the CASE_MANAGER, which admits it
whole or refuses it whole, as it does a participant status (RSH-09-001,
RSH-09-002)::

    AddProductStatusToParticipantBT (Sequence)
    ├─ [door guards, the manager path, the sender guard, intake]
    ├─ PreconditionGuards
    │   └─ CheckProductStatusAdmissible  # every check, refuse whole (RSH-09-011)
    └─ AddProductStatusToParticipantBTAct (ActTransaction)  # one act (CLP-07-015)
        ├─ GuardedCommit                  # the Add is the act's entry (CLP-07-013)
        └─ AppendProductStatusIfCaseManager (CaseManagerGate)
            └─ AppendProductStatus        # beside every other author's (CM-37-002)

A replica takes the status from the committed
``add_product_status_to_participant`` entry, never from the ``Add`` itself
(PCR-03-001), so the tree declares the manager path alone.
"""

import py_trees

from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID
from vultron.core.behaviors.case.nodes.product_status import (
    AppendProductStatusNode,
    CheckProductStatusAdmissibleNode,
)
from vultron.core.behaviors.case.nodes.received_path import ReceivedPath
from vultron.core.behaviors.case.receive_activity_tree import (
    create_receive_activity_tree,
)
from vultron.core.behaviors.sender_entitlement import SenderRule
from vultron.core.behaviors.sender_guard import SenderCheckContext


def create_add_product_status_received_tree(
    case_id: str,
    sender_id: str,
    *,
    sender_rule: SenderRule,
) -> py_trees.behaviour.Behaviour:
    """Received-side BT for a product status on the CASE_MANAGER's inbox.

    The nodes read ``/case_id`` (BTND-01-008) and the status, its target
    record and its sender from the act received.  This factory still seeds
    the case, and takes the sender for the sender guard, because the
    receive stages need both at build time (#6582); #6586 moves both to the
    runner's seeds.

    Args:
        case_id: The case the ``Add`` names in ``context``.
        sender_id: The ``Add``'s sender, which the sender guard checks.
        sender_rule: The use case's declared sender rule; the factory
            composes the sender guard from it (HP-01-025).
    """
    return create_receive_activity_tree(
        name="AddProductStatusToParticipantBT",
        # The author declares the status to the CASE_MANAGER alone, which
        # adjudicates and commits it; a replica takes it from the ledger
        # fan-out (PCR-03-001, HP-01-038).
        paths={ReceivedPath.CASE_MANAGER},
        case_id=case_id,
        sender_rule=sender_rule,
        sender_context=SenderCheckContext(
            sender_id=sender_id, case_id=case_id
        ),
        precondition_guards=[
            with_act_keys(
                CheckProductStatusAdmissibleNode(), {CASE_ID: case_id}
            )
        ],
        manager_effects=[
            with_act_keys(AppendProductStatusNode(), {CASE_ID: case_id})
        ],
        manager_case_id=case_id,
        manager_gate_name="AppendProductStatusIfCaseManager",
    )


__all__ = ["create_add_product_status_received_tree"]
