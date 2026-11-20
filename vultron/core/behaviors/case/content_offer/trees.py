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

"""Trees for a participant's offer of case content (CM-34, ADR-0187).

The offer follows the protocol-ask pattern (``notes/protocol-asks.md``):
the CASE_MANAGER records the offer's receipt, then decides it once.  Two
subtrees carry the decision, and both read the offer from its ledger entry,
so the received tree and the CASE_MANAGER's triggers compose the same ones:

- :func:`admit_case_content_offer_bt` — ``Accept`` the offer, then commit
  and apply the change it states (CM-34-004, CM-34-005).
- :func:`decline_case_content_offer_bt` — ``Reject`` it, changing nothing
  (CM-34-004, CM-34-006).

:func:`create_case_content_offer_received_tree` is the CASE_MANAGER's
handling of a fresh offer.
"""

import py_trees

from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID, SENDER_ID
from vultron.core.behaviors.act_transaction import ActTransaction
from vultron.core.behaviors.case.content_offer.nodes import (
    ApplyAdmittedCaseContentNode,
    EmitAcceptCaseContentOfferNode,
    EmitRejectCaseContentOfferNode,
    HoldCaseContentOfferNode,
    OfferedRecordIsNewNode,
)
from vultron.core.behaviors.case.nodes.received_path import ReceivedPath
from vultron.core.behaviors.case.receive_activity_tree import (
    create_receive_activity_tree,
)
from vultron.core.behaviors.sender_entitlement import SenderRule
from vultron.core.behaviors.sender_entitlement.membership import (
    SenderIsActiveParticipantNode,
)
from vultron.core.behaviors.sender_guard import SenderCheckContext
from vultron.core.models.case_content_offer import CaseContentOfferKind

#: The reason the CASE_MANAGER gives a sender that may not act on the case.
INACTIVE_SENDER_REASON = (
    "only an active participant of the case may offer it content (CM-34-009)"
)


def admit_case_content_offer_bt(
    captured: dict | None = None,
) -> ActTransaction:
    """Admit the content offer ``/offer_id`` names: answer, then change the case.

    ``Accept`` goes to the offerer and is committed, then the change the
    offered act states is committed as the CASE_MANAGER's own entry and
    applied (CM-34-004, CM-34-005).  One act: a failed step leaves no answer
    queued and the case unchanged (ADR-0146).  The caller seeds ``/case_id``
    and ``/offer_id`` (BTND-01-008).

    Args:
        captured: Optional dict; ``captured["activity"]`` is set to the
            ``Accept`` sent.
    """
    return ActTransaction(
        name="AdmitCaseContentOffer",
        children=[
            EmitAcceptCaseContentOfferNode(captured=captured),
            ApplyAdmittedCaseContentNode(),
        ],
    )


def decline_case_content_offer_bt(
    reason: str, captured: dict | None = None
) -> ActTransaction:
    """Decline the content offer ``/offer_id`` names, and change nothing.

    ``Reject``, with *reason* in its ``summary``, goes to the offerer and is
    committed; the case is not touched (CM-34-004, CM-34-006).  The caller
    seeds ``/case_id`` and ``/offer_id`` (BTND-01-008).

    Args:
        reason: Why the offer is declined.
        captured: Optional dict; ``captured["activity"]`` is set to the
            ``Reject`` sent.
    """
    return ActTransaction(
        name="DeclineCaseContentOffer",
        children=[
            EmitRejectCaseContentOfferNode(reason=reason, captured=captured)
        ],
    )


def create_case_content_offer_received_tree(
    kind: CaseContentOfferKind,
    case_id: str,
    sender_id: str,
    *,
    sender_rule: SenderRule,
) -> py_trees.behaviour.Behaviour:
    """Received-side BT for a content offer on the CASE_MANAGER's inbox.

    The offer is ``Offer(Add(<record>)[target=VulnerabilityCase])``
    (CM-34-001, CM-34-003).  The CASE_MANAGER commits the offer's receipt,
    then decides it in one of two disjoint arms (ASK-02-002)::

        <kind>OfferReceivedBT (Sequence)
        ├── doors, the manager path, the sender guard, intake
        ├── OfferedRecordIsNew             — a record the case lists: SKIPPED
        ├── GuardedCommitCaseLedgerEntryBT — record receipt (CLP-10-006)
        └── DecideCaseContentOffer (Selector)   — behind the CASE_MANAGER gate
            ├── DeclineInactiveSender (Sequence)
            │   ├── Inverter(SenderIsActiveParticipant)   (CM-34-009)
            │   └── DeclineCaseContentOffer               (CM-34-006)
            └── HoldForCaseManager (Sequence)
                ├── SenderIsActiveParticipant
                └── HoldCaseContentOfferNode              (CM-34-010)

    An active participant's offer is held, open in the ledger, until the
    CASE_MANAGER admits or declines it through its trigger: admission is a
    deployment's choice, and the default asks (CM-34-010).  An automatic
    admission arm goes between the two, guarded the same way, and composes
    :func:`admit_case_content_offer_bt`.

    Only a participant of the case may offer it content: the sender guard
    refuses anyone the case does not list before anything is written
    (HP-01-006).  A participant that may not act on the case (inert,
    removed, lapsed or closed) has its offer recorded and declined
    (CM-34-009).

    The nodes read ``/case_id`` and ``/sender_id`` (BTND-01-008), and the
    offer is the act received.  This factory still seeds the case and the
    sender, which the receive stages also need at build time, until #6586
    moves both to the runner's seeds.

    Args:
        kind: What the offer offers.
        case_id: The case the offered ``Add`` targets.
        sender_id: The offer's sender.
        sender_rule: The use case's declared sender rule; the factory
            composes the sender guard from it (HP-01-025).
    """
    act_keys = {CASE_ID: case_id, SENDER_ID: sender_id}
    decline_inactive = py_trees.composites.Sequence(
        name="DeclineInactiveSender",
        memory=False,
        children=[
            py_trees.decorators.Inverter(
                name="SenderMayNotActOnCase",
                child=SenderIsActiveParticipantNode(
                    name="SenderIsActiveParticipantCheck"
                ),
            ),
            decline_case_content_offer_bt(reason=INACTIVE_SENDER_REASON),
        ],
    )
    hold = py_trees.composites.Sequence(
        name="HoldForCaseManager",
        memory=False,
        children=[
            SenderIsActiveParticipantNode(),
            HoldCaseContentOfferNode(),
        ],
    )
    label = kind.label.title().replace(" ", "")
    return create_receive_activity_tree(
        name=f"{label}OfferReceivedBT",
        # The offerer addresses the CASE_MANAGER alone (PCR-08-001); a
        # replica learns of the offer, and of any change it makes, from the
        # ledger fan-out (PCR-03-001), so the tree declares the manager path
        # alone and the path stage refuses any other receiver (HP-01-005,
        # HP-01-038, HP-01-039).
        paths={ReceivedPath.CASE_MANAGER},
        case_id=case_id,
        sender_rule=sender_rule,
        sender_context=SenderCheckContext(
            sender_id=sender_id, case_id=case_id
        ),
        precondition_guards=[
            # A record the case already lists is not new: a repeat whose
            # effect is in place, SKIPPED with nothing committed.
            with_act_keys(OfferedRecordIsNewNode(kind), {CASE_ID: case_id})
        ],
        manager_effects=[
            with_act_keys(
                py_trees.composites.Selector(
                    name="DecideCaseContentOffer",
                    memory=False,
                    children=[decline_inactive, hold],
                ),
                act_keys,
            )
        ],
        manager_case_id=case_id,
        manager_gate_name=f"{label}OfferIfCaseManager",
    )


__all__ = [
    "INACTIVE_SENDER_REASON",
    "admit_case_content_offer_bt",
    "create_case_content_offer_received_tree",
    "decline_case_content_offer_bt",
]
