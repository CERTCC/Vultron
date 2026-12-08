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

"""Tree factory for received Announce(VulnerabilityCase) activities.

Composes ``SeedAnnouncedCaseNode`` through ``create_receive_activity_tree`` so
intake records the Announce once its doors admit it (CLP-10-017).

``("Announce", "VulnerabilityCase")`` is a canonical signature, yet the tree
carries no ``case_id`` and commits nothing — a documented exemption from
CLP-10-013, not an oversight.  Only the CASE_MANAGER sends this Announce, and
the sender guard admits it only from the CASE_MANAGER the receiver already
knows (PCR-03-001, PCR-03-004), so the receiver is a participant replica, not
the manager the commit stage is gated on (a manager's self-Announce would only
duplicate the entry it already holds).  A replica learns of case state from
the ledger fan-out (SYNC-02-001, SYNC-02-003).  The commit gate here could
only ever skip, and the effect node cannot move ahead of a commit as a guard:
seeding the case is itself the write.
"""

import logging

import py_trees

from vultron.core.behaviors.case.intake_only_received_tree import (
    create_incomplete_activity_received_tree,
)
from vultron.core.behaviors.case.nodes.announce import (
    SeedAnnouncedCaseNode,
    announced_case_id,
)
from vultron.core.behaviors.case.nodes.case_copy import (
    CaseCopyAtChainTailNode,
    CaseCopyNotStaleNode,
    HoldCaseCopyNode,
    RequestCaseCopyBackfillNode,
    StateSeededLedgerPositionNode,
)
from vultron.core.behaviors.case.nodes.received_path import (
    ReceivedPath,
)
from vultron.core.behaviors.case.receive_activity_tree import (
    create_receive_activity_tree,
)
from vultron.core.behaviors.case_id_scope import with_case_id
from vultron.core.behaviors.sender_check_context import SenderCheckContext
from vultron.core.behaviors.sender_entitlement import SenderRule
from vultron.core.behaviors.sync.nodes.replay_held import (
    ReplayHeldSuccessorNode,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.events.actor import (
    AnnounceVulnerabilityCaseReceivedEvent,
)
from vultron.errors import VultronValidationError

logger = logging.getLogger(__name__)

_NAME = "AnnounceVulnerabilityCaseReceivedBT"


def create_announce_vulnerability_case_received_tree(
    # Whatever the Announce carried; announced_case_id refuses a non-case.
    case_obj: VulnerabilityCase | object,
    request: AnnounceVulnerabilityCaseReceivedEvent,
    *,
    sender_rule: SenderRule,
) -> py_trees.behaviour.Behaviour:
    """Create the BT for ``AnnounceVulnerabilityCaseReceivedUseCase``.

    Structure (the CLP-10-010 stages, ADR-0111)::

        AnnounceVulnerabilityCaseReceivedBT (Sequence)
        ├── ActivityAddressedToReceiverNode   # addressee door
        ├── ActivityNotSeenBeforeNode         # seen-before door
        ├── ReceivedPathNode                  # no case yet, replica or manager
        ├── CaseOpenToExternalWrites          # post-close boundary
        ├── SenderIsCaseManagerNode           # sender guard (anchored)
        ├── IntakeReceivedActivityNode        # intake
        ├── CaseCopyNotStaleNode              # guard (SYNC-16-006)
        └── AdoptOrHoldCaseCopy (Selector)
            ├── AdoptCaseCopy (Sequence)
            │   ├── CaseCopyAtChainTailNode         # the chain is at the copy
            │   ├── SeedAnnouncedCaseNode           # effect (seed or replace)
            │   ├── ReplayHeldSuccessorNode         # effect (SYNC-14-009)
            │   └── StateSeededLedgerPositionNode   # effect (SYNC-17-008)
            └── HoldCaseCopy (Sequence)
                ├── Inverter(CaseCopyAtChainTailNode)
                ├── HoldCaseCopyNode                # effect (SYNC-16-007)
                ├── RequestCaseCopyBackfillNode     # effect (SYNC-16-007)
                └── ReplayHeldSuccessorNode         # effect (SYNC-14-009)

    The case is the projection of its ledger, so a replica adopts a copy only
    with its chain at the copy's position (SYNC-16-005).  A copy that is
    current against the replica's own position, its chain's tail, and not
    behind a copy it already holds is adopted when the chain is at it, and
    otherwise held, the ``Announce`` kept as received, while the replica asks
    for the entries it lacks (SYNC-16-007, SYNC-16-027).  The entries the
    copy reflects are stored without their effects as they arrive
    (SYNC-16-023), and the one that brings the chain to the copy's position
    replays the held ``Announce``, which this tree then adopts.  A stale copy
    is skipped and a conflicting one refused, with nothing changed
    (SYNC-16-021).  A first seed, once adopted, states its position to the
    case's CASE_MANAGER, so it can resend an Invite the participant dropped
    before the copy was adopted (SYNC-17-008, ADR-0163).

    An Announce that carries no ``VulnerabilityCase`` with an id is refused
    by the same tree's guard instead
    (:func:`~vultron.core.behaviors.case.intake_only_received_tree.create_incomplete_activity_received_tree`),
    so either way the delivery runs one tree and is archived (CLP-10-005,
    CLP-10-018).

    The factory composes the sender guard from *sender_rule* (HP-01-025):
    the sender must be the CASE_MANAGER this store has trusted for the case,
    the one its bootstrap recorded on a completed ``ReportCaseLink``
    (CBT-01-006, CBT-02-003), else the one the replica names, else the one
    the stub Invite recorded as the trust anchor; with none the Announce is
    refused (``case_manager_anchored``, PCR-03-001, PCR-03-004).  No refusal
    effect: only a participant replica receives this Announce, and it owes
    the CASE_MANAGER no answer.  No clock decision either: the tree names no
    case for the CASE_MANAGER gate, and a replica takes none (CLP-10-025).

    Args:
        case_obj: The Announce's ``object``, as received; anything but a
            ``VulnerabilityCase`` with an id is refused.
        request: The received event carrying the full activity context.
        sender_rule: The use case's declared sender rule (HP-01-008).

    Returns:
        The root ``Sequence``, ready for ``BTBridge.execute_with_setup()``.
    """
    try:
        case_id = announced_case_id(request, case_obj)
    except VultronValidationError as exc:
        return create_incomplete_activity_received_tree(_NAME, str(exc))
    # announced_case_id refuses anything but a VulnerabilityCase.
    assert isinstance(case_obj, VulnerabilityCase)
    root = create_receive_activity_tree(
        name=_NAME,
        case_id=None,
        # The Announce is how a participant learns the case exists, so the
        # first one lands on the no-case path and seeds the replica
        # (HP-01-041, PCR-02-003); a later one updates the copy it seeded.
        # The CASE_MANAGER receives its own broadcast as one of the case's
        # participants, where the copy's source is its own case and so
        # changes nothing (SYNC-16-006, ADR-0124): that is a path this type
        # handles, not one it refuses (HP-01-038).
        paths={
            ReceivedPath.CASE_MANAGER,
            ReceivedPath.PARTICIPANT_REPLICA,
            ReceivedPath.NO_CASE,
        },
        sender_rule=sender_rule,
        sender_context=SenderCheckContext(
            sender_id=request.actor_id,
            case_id=case_id,
            case_manager_anchored=True,
        ),
        precondition_guards=[
            CaseCopyNotStaleNode(
                case_id=case_id,
                case_obj=case_obj,
                request=request,
            ),
        ],
        replica_effects=[
            py_trees.composites.Selector(
                name="AdoptOrHoldCaseCopy",
                memory=False,
                children=[
                    py_trees.composites.Sequence(
                        name="AdoptCaseCopy",
                        memory=False,
                        children=[
                            CaseCopyAtChainTailNode(
                                case_id=case_id, case_obj=case_obj
                            ),
                            SeedAnnouncedCaseNode(
                                case_id=case_id,
                                case_obj=case_obj,
                                request=request,
                            ),
                            # Seeding anchors the genesis hash, and adopting
                            # a held copy leaves the entries after it able to
                            # extend the chain, so the Add held for the
                            # chain's tail may now apply: replay it, as it was
                            # received, through this actor's inbox as a
                            # delivery of its own (SYNC-15-005, SYNC-14-009).
                            with_case_id(
                                ReplayHeldSuccessorNode(
                                    name="ReplayHeldSuccessorOfCopy"
                                ),
                                case_id,
                            ),
                            # Last, so a failed statement leaves every other
                            # effect done.
                            StateSeededLedgerPositionNode(case_id=case_id),
                        ],
                    ),
                    # A copy ahead of the chain is held, never adopted: its
                    # case would reflect entries the chain does not store
                    # (SYNC-16-005).  The adoption arm's guard is repeated,
                    # so a refused adoption does not fall through to a hold.
                    py_trees.composites.Sequence(
                        name="HoldCaseCopy",
                        memory=False,
                        children=[
                            py_trees.decorators.Inverter(
                                name="CaseCopyAheadOfChain",
                                child=CaseCopyAtChainTailNode(
                                    case_id=case_id,
                                    case_obj=case_obj,
                                    name="CheckCaseCopyAtChainTail",
                                ),
                            ),
                            HoldCaseCopyNode(
                                case_id=case_id,
                                case_obj=case_obj,
                                request=request,
                            ),
                            RequestCaseCopyBackfillNode(
                                case_id=case_id,
                                case_obj=case_obj,
                                request=request,
                            ),
                            # An Add held for the chain's tail, the
                            # pre-genesis window's first entry or one a
                            # diverged case refused, may now be stored for
                            # the held copy (SYNC-15-005, SYNC-16-023).
                            with_case_id(
                                ReplayHeldSuccessorNode(
                                    name="ReplayHeldSuccessorForCopy"
                                ),
                                case_id,
                            ),
                        ],
                    ),
                ],
            ),
        ],
    )
    logger.debug("Created %s for case='%s'", _NAME, case_id)
    return root
