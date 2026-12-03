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

"""Received ``Announce(<the Update>)``: a paused signatory learns an embargo ended.

After a termination ``Update(EmbargoEvent)`` commits, the CASE_MANAGER
announces it, inline as it was ledgered, to every active participant and to
every signatory the ledger fan-out no longer reaches (EMB-19-003, CM-31-009,
ADR-0203).  The receiver reads it here::

    AnnounceEmbargoTerminationReceivedBT (Sequence)
    ├─ ActivityAddressedToReceiverNode / ActivityNotSeenBeforeNode
    ├─ ReceivedPathNode                  # a participant replica only
    ├─ CaseOpenToExternalWrites
    ├─ <sender guard: the CASE_MANAGER only>
    ├─ ValidateCaseExistsNode / OwnerUpdateKeepsEmbargoTermsNode
    ├─ TerminationIsTimelyNode
    ├─ IntakeReceivedActivityNode        # records what arrived (CLP-10-017)
    └─ ReplicaTeardownIfEndingNoticeAwaited (Selector)
       ├─ SkipUnlessEndingNoticeAwaited (Inverter)    # active replica: skip
       │  └─ AwaitsEmbargoEndingNoticeNode
       └─ ReplicaApplyEndingNotice (Sequence)
          ├─ AdoptEndedEmbargoRevisionNode  # overtaken activation (SYNC-19-001)
          └─ ReplicaTeardownIfActive (Selector)
             ├─ EmbargoWasNotActive / EmbargoAlreadyExited  # nothing to do
             └─ ReplicaActiveTeardown: ClearActiveEmbargoNode  # sends nothing

An active replica takes the end from the ledger entry carrying the same act
(RSH-08-003), so for it the tree only records the notice and reports
``SKIPPED``: it is an intended recipient with nothing to change (HP-01-014).
A signatory whose ledger stream is paused — removed, or at RM ``CLOSED`` —
cannot, so the notice is its only channel: it applies the end through the one
apply function (CM-31-010, ADR-0124), storing the termination as a replica
copying the entry stores it (``EmbargoTermination.ledgered``, EMB-13-016), so
a later replay of the entry changes nothing (CM-31-033).  An ``Update``
naming a revision that replica has not activated means that revision replaced
its embargo: its activation notice is late, or none was owed for a longer
revision, so the replica activates the revision first and then ends it
(CM-31-042, SYNC-19-001).  The guards judge the announced act as a replica
copying its entry does: one that changes the embargo's terms or claims the
end time early is refused.  Its author is not judged again: the act is the
entry the CASE_MANAGER admitted.  Nothing is committed: the notice is
delivery, not a case event (CLP-02-013).
"""

import py_trees

from vultron.core.behaviors.act_inputs import declare_inputs
from vultron.core.behaviors.act_keys import (
    EMBARGO,
    EMBARGO_ID,
    TERMINATED_AT,
    TERMINATION,
)
from vultron.core.behaviors.case.nodes.received_path import ReceivedPath
from vultron.core.behaviors.case.receive_activity_tree import (
    create_receive_activity_tree,
)
from vultron.core.behaviors.case_id_scope import with_case_id
from vultron.core.behaviors.embargo.announce_teardown_tree.teardown import (
    teardown_if_active,
    termination_guards,
)
from vultron.core.behaviors.embargo.nodes import (
    AdoptEndedEmbargoRevisionNode,
    AwaitsEmbargoEndingNoticeNode,
    ValidateCaseExistsNode,
)
from vultron.core.behaviors.sender_entitlement import SenderRule
from vultron.core.behaviors.sender_guard import embargo_sender_context

ANNOUNCE_EMBARGO_TERMINATION_TREE = "AnnounceEmbargoTerminationReceivedBT"


def announce_embargo_termination_received_tree(
    case_id: str,
    *,
    sender_id: str,
    sender_rule: SenderRule,
) -> py_trees.behaviour.Behaviour:
    """Build the received ``Announce(<the termination Update>)`` tree.

    The door guards come first: a copy not addressed to this receiver is
    refused (HP-01-005), and so is any sender but the case's CASE_MANAGER
    (HP-01-006, CM-31-032).  The type declares the participant-replica path
    alone (HP-01-038): the CASE_MANAGER never announces to itself
    (EMB-19-004), and a store that holds no replica of the case is refused
    at the path stage (HP-01-039).

    The tree declares the announced ``Update``'s values seeded from the act
    (BT-25-006, BT-25-007): ``/embargo_id`` and ``/embargo``, the embargo it
    carries inline, stored when the replica activates a revision it has not
    seen (EMB-18-003); ``/termination``, as the ledger entry records it
    (``EmbargoTermination.ledgered``); and ``/terminated_at``, the
    ``Update``'s ``published`` time.

    Args:
        case_id: The case the announcement is for (its ``context``).
        sender_id: The announcement's ``actor``.
        sender_rule: The use case's declared sender rule (HP-01-008).
    """
    root = create_receive_activity_tree(
        name=ANNOUNCE_EMBARGO_TERMINATION_TREE,
        case_id=None,
        paths={ReceivedPath.PARTICIPANT_REPLICA},
        sender_rule=sender_rule,
        sender_context=embargo_sender_context(sender_id, case_id),
        precondition_guards=[
            ValidateCaseExistsNode(case_id=case_id),
            *(with_case_id(guard, case_id) for guard in termination_guards()),
        ],
        replica_effects=[
            py_trees.composites.Selector(
                name="ReplicaTeardownIfEndingNoticeAwaited",
                memory=False,
                children=[
                    py_trees.decorators.Inverter(
                        name="SkipUnlessEndingNoticeAwaited",
                        child=with_case_id(
                            AwaitsEmbargoEndingNoticeNode(), case_id
                        ),
                    ),
                    py_trees.composites.Sequence(
                        name="ReplicaApplyEndingNotice",
                        memory=False,
                        children=[
                            # The CASE_MANAGER terminates only the embargo in
                            # force, so a named revision this replica has not
                            # activated replaced its embargo: activate it
                            # first, so either order ends the same
                            # (SYNC-19-001, SYNC-19-003, CM-31-042).
                            with_case_id(
                                AdoptEndedEmbargoRevisionNode(), case_id
                            ),
                            teardown_if_active(case_id, prefix="Replica"),
                        ],
                    ),
                ],
            ),
        ],
    )
    declare_inputs(
        root, seeded=[EMBARGO, EMBARGO_ID, TERMINATION, TERMINATED_AT]
    )
    return root


__all__ = [
    "ANNOUNCE_EMBARGO_TERMINATION_TREE",
    "announce_embargo_termination_received_tree",
]
