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

"""The participant-registration steps of the CaseProposal tree (BT-25-001).

Each step is a seating node from ``case/nodes/`` followed by the status
writers for the subjects it published, run once per subject under a
:class:`~vultron.core.behaviors.work_list_loop.WorkListLoop`
(:func:`~vultron.core.behaviors.case.nodes.participant.status_subjects
.for_each_status_subject`).  The writers are the sole status writer
(BTND-10-001), built once with no actor of their own: each reads the subject
the node published (BT-25-003), so an internal error in one is the act's.
Tree composition, so it lives at the area root, not in ``nodes/``
(BTND-07-003).
"""

import py_trees

from vultron.core.behaviors.case.nodes.participant.status import (
    CreateParticipantStatusNode,
)
from vultron.core.behaviors.case.nodes.participant.status_subjects import (
    STATUS_SUBJECT_KEY,
    for_each_status_subject,
)
from vultron.core.behaviors.case.nodes.proposal_participants import (
    CASE_ACTOR_STATUS_SUBJECTS_KEY,
    OWNER_STATUS_SUBJECTS_KEY,
    AddCaseActorParticipantNode,
    AddOwnerParticipantNode,
)
from vultron.core.behaviors.case.nodes.proposal_reporter import (
    REPORTER_STATUS_SUBJECTS_KEY,
    AddReporterParticipantNode,
)
from vultron.core.states.cs import CS_vf
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole

__all__ = [
    "case_actor_registration",
    "owner_registration",
    "reporter_registration",
]

#: The CaseActor's bootstrap RM lifecycle, in order (CM-23-005, ADR-0051).
_CASE_ACTOR_BOOTSTRAP: tuple[RM, ...] = (RM.RECEIVED, RM.VALID, RM.ACCEPTED)


def case_actor_registration(
    node: AddCaseActorParticipantNode,
) -> py_trees.composites.Sequence:
    """*node*, then the CaseActor's three bootstrap statuses as its writes."""
    return for_each_status_subject(
        node,
        py_trees.composites.Sequence(
            name=f"{node.name}.BootstrapStatuses",
            memory=False,
            children=[
                CreateParticipantStatusNode(
                    actor_id=None,
                    rm_state=rm_state,
                    vf_state=None,
                    d_state=None,
                    pxa_state=None,
                    subject_key=STATUS_SUBJECT_KEY,
                    name=f"{node.name}.CreateParticipantStatus.{rm_state.name}",
                )
                for rm_state in _CASE_ACTOR_BOOTSTRAP
            ],
        ),
        work_list_key=CASE_ACTOR_STATUS_SUBJECTS_KEY,
        name=f"{node.name}Step",
    )


def owner_registration(
    node: AddOwnerParticipantNode,
) -> py_trees.composites.Sequence:
    """*node*, then the Case Owner's first status, at RM.RECEIVED, as its write.

    A Case Owner seated as a Vendor received the report, which is how it
    learned of the vul, so the same status records VF ``Vf`` (Vendor Aware,
    VP-03-002, RMB-01-002); any other owner's VF is left unset, so ``vf``.
    The record and that status are committed as one entry and fanned out to
    the case, which announces the transition (CLP-07-013).  The roles are the
    ones the proposal states (CP-09-007), fixed when the tree is built.

    The writer runs in the CaseActor's store.
    """
    vendor_aware = CVDRole.VENDOR in node.case_roles
    return for_each_status_subject(
        node,
        CreateParticipantStatusNode(
            actor_id=None,
            rm_state=RM.RECEIVED,
            vf_state=CS_vf.Vf if vendor_aware else None,
            d_state=None,
            pxa_state=None,
            subject_key=STATUS_SUBJECT_KEY,
            name=f"{node.name}.CreateParticipantStatus.RECEIVED"
            + ("Vf" if vendor_aware else ""),
        ),
        work_list_key=OWNER_STATUS_SUBJECTS_KEY,
        name=f"{node.name}Step",
    )


def reporter_registration(
    node: AddReporterParticipantNode,
) -> py_trees.composites.Sequence:
    """*node*, then the reporter's RM.ACCEPTED status as its write.

    The reporter's first status is at RM.ACCEPTED, a rung other than
    ``RECEIVED``, so the writer pins the bootstrap override
    (``force_rm_state``; ``test_participant_status_validation.py``).
    """
    return for_each_status_subject(
        node,
        CreateParticipantStatusNode(
            actor_id=None,
            rm_state=RM.ACCEPTED,
            vf_state=None,
            d_state=None,
            pxa_state=None,
            force_rm_state=True,
            subject_key=STATUS_SUBJECT_KEY,
            name=f"{node.name}.CreateParticipantStatus.ACCEPTED",
        ),
        work_list_key=REPORTER_STATUS_SUBJECTS_KEY,
        name=f"{node.name}Step",
    )
