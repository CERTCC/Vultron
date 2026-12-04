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

"""Received ``Announce(<an activation>)``: a paused replica's shorter revision.

When a revision that ends no later than the embargo it replaces goes into
force, the CASE_MANAGER announces the act that activated it — the Case
Owner's ``Update(EmbargoEvent{status: ACTIVE})``, inline as it was ledgered —
to each signatory the ledger fan-out no longer reaches (CM-31-030, ADR-0203).
The announcement is canonical case state only the CASE_MANAGER asserts; the
tree's sender guard refuses any other sender before anything runs (ADR-0115,
CM-31-032).  An active replica takes every embargo change from the ledger
(RSH-08-010), so for it the tree only records the activity and reports
``SKIPPED``.  A signatory of the embargo in force whose ledger stream is
paused — removed, or at RM ``CLOSED`` — cannot, so it applies the revision
the act carries through ``EmbargoLifecycle`` (CM-31-010)::

    AnnounceEmbargoActivationReceivedBT (Sequence)
    ├─ ActivityAddressedToReceiverNode / ActivityNotSeenBeforeNode
    ├─ ReceivedPathNode                  # a participant replica only
    ├─ CaseOpenToExternalWrites
    ├─ <sender guard: the CASE_MANAGER only>
    ├─ IntakeReceivedActivityNode        # records what arrived (CLP-10-017)
    └─ ApplyIfEndingNoticeAwaited (Selector)
       ├─ SkipUnlessEndingNoticeAwaited (Inverter)
       │  └─ AwaitsEmbargoEndingNoticeNode
       └─ ApplyAnnouncedEmbargoRevisionNode

No ledger entry is committed: the announcement is a notice, not a record.
A later replay of the entry carrying the same act changes nothing: the
revision is already in force (CM-31-033).
"""

import py_trees

from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID, EMBARGO, EMBARGO_ID
from vultron.core.behaviors.case.nodes.received_path import ReceivedPath
from vultron.core.behaviors.case.receive_activity_tree import (
    create_receive_activity_tree,
)
from vultron.core.behaviors.case_id_scope import with_case_id
from vultron.core.behaviors.embargo.nodes import (
    ApplyAnnouncedEmbargoRevisionNode,
    AwaitsEmbargoEndingNoticeNode,
)
from vultron.core.behaviors.sender_entitlement import SenderRule
from vultron.core.behaviors.sender_guard import embargo_sender_context
from vultron.core.models.embargo_event import EmbargoEvent

ANNOUNCE_EMBARGO_ACTIVATION_TREE = "AnnounceEmbargoActivationReceivedBT"


def announce_embargo_activation_received_tree(
    case_id: str,
    embargo_id: str,
    embargo: EmbargoEvent,
    *,
    sender_id: str,
    sender_rule: SenderRule,
) -> py_trees.composites.Sequence:
    """Build the received ``Announce(<an activation>)`` tree (CM-31-010).

    The door guards come first: a copy not addressed to this receiver is
    refused (HP-01-005), and so is any sender but the case's CASE_MANAGER
    (HP-01-006, ADR-0115).  The type declares the participant-replica path
    alone (HP-01-038): the CASE_MANAGER never announces to itself
    (EMB-19-004), and a store that holds no replica of the case is refused at
    the path stage (HP-01-039).  The effect is gated on
    ``AwaitsEmbargoEndingNoticeNode``, so an announcement that reaches an
    unpaused replica is recorded and applies nothing (CM-31-010).  The stage
    reads the role in the case the ``sender_context`` names, because this
    tree commits nothing and so names no case of its own (HP-01-040).

    Args:
        case_id: The case the announcement is for (its ``context``).
        embargo_id: The revision the announced act activated.
        embargo: That revision, inline in the act; stored by the apply node
            before activation when the replica lacks it (EMB-18-003).
        sender_id: The announcement's ``actor``.
        sender_rule: The use case's declared sender rule (HP-01-008).
    """
    return create_receive_activity_tree(
        name=ANNOUNCE_EMBARGO_ACTIVATION_TREE,
        case_id=None,
        paths={ReceivedPath.PARTICIPANT_REPLICA},
        sender_rule=sender_rule,
        sender_context=embargo_sender_context(sender_id, case_id),
        precondition_guards=[],
        replica_effects=[
            py_trees.composites.Selector(
                name="ApplyIfEndingNoticeAwaited",
                memory=False,
                children=[
                    py_trees.decorators.Inverter(
                        name="SkipUnlessEndingNoticeAwaited",
                        child=with_case_id(
                            AwaitsEmbargoEndingNoticeNode(), case_id
                        ),
                    ),
                    with_act_keys(
                        ApplyAnnouncedEmbargoRevisionNode(),
                        {
                            CASE_ID: case_id,
                            EMBARGO_ID: embargo_id,
                            EMBARGO: embargo,
                        },
                    ),
                ],
            )
        ],
    )


__all__ = [
    "ANNOUNCE_EMBARGO_ACTIVATION_TREE",
    "announce_embargo_activation_received_tree",
]
