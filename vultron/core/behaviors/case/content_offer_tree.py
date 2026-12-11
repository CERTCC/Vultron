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
handling of a fresh offer, of any kind: a new item, a new reference, an
item update (CM-34-001 to CM-34-003), or a new product or a product update
(CM-36-005).
"""

import py_trees

from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID
from vultron.core.behaviors.act_transaction import (
    ActTransaction,
    RefusalActTransaction,
)
from vultron.core.behaviors.call_out.bundles.case_content_offer import (
    CASE_CONTENT_OFFER_DETERMINISTIC,
    CaseContentOfferCallOutBundle,
)
from vultron.core.behaviors.case.nodes.content_offer import (
    ApplyAdmittedCaseContentNode,
    EmitAcceptCaseContentOfferNode,
    EmitRejectCaseContentOfferNode,
    HoldCaseContentOfferNode,
)
from vultron.core.behaviors.case.nodes.content_offer_guards import (
    OfferedReferenceAgreesWithOffererStatusNode,
    OfferFailsCheckNode,
    OfferIsAdmissibleNode,
    OfferIsNotAnsweredNode,
    OfferIsNotARepeatNode,
)
from vultron.core.behaviors.case.nodes.received_path import ReceivedPath
from vultron.core.behaviors.case.receive_activity_tree import (
    create_receive_activity_tree,
)
from vultron.core.behaviors.sender_entitlement import SenderRule
from vultron.core.behaviors.sender_guard import SenderCheckContext
from vultron.core.models.case_content_offer import CaseContentOfferKind
from vultron.core.models.case_reference import CaseReference
from vultron.core.services.content_offer_admission import OFFER_CHECKS


def admit_case_content_offer_bt(
    captured: dict | None = None,
) -> ActTransaction:
    """Admit the content offer ``/offer_id`` names: answer, then change the case.

    ``Accept`` goes to the offerer and is committed, then the change the
    offered act states is committed as the CASE_MANAGER's own entry and
    applied (CM-34-004, CM-34-005).  One act: a failed step leaves no answer
    queued and the case unchanged (ADR-0146).  The apply step refuses a
    record that would not be new to the case (``require_admissible``), so
    every admission asks it, not only the trigger's.  The caller seeds
    ``/case_id`` and ``/offer_id`` (BTND-01-008).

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
    reason: str, captured: dict | None = None, *, in_selector: bool = False
) -> ActTransaction:
    """Decline the content offer ``/offer_id`` names, and change nothing.

    ``Reject``, with *reason* in its ``summary``, goes to the offerer and is
    committed; the case is not touched (CM-34-004, CM-34-006).  The caller
    seeds ``/case_id`` and ``/offer_id`` (BTND-01-008).

    Args:
        reason: Why the offer is declined.
        captured: Optional dict; ``captured["activity"]`` is set to the
            ``Reject`` sent.
        in_selector: The decline is an arm of a ``Selector`` whose later
            arms admit or hold the offer.  It is then a
            :class:`RefusalActTransaction`, so a decline whose ``Reject``
            fails fails the tree rather than falling through to them
            (``notes/bt-pitfalls.md`` § 'A Refusal Arm in a Selector Fails
            Toward "Admit"').
    """
    transaction = RefusalActTransaction if in_selector else ActTransaction
    return transaction(
        name="DeclineCaseContentOffer",
        children=[
            EmitRejectCaseContentOfferNode(reason=reason, captured=captured)
        ],
    )


def _declines(
    kind: CaseContentOfferKind, label: str
) -> list[py_trees.behaviour.Behaviour]:
    """The branches that decline *kind*'s offer at once, each with its reason.

    One per check of the kind (:data:`OFFER_CHECKS`), each pairing the
    check, read from the committed offer, with
    :func:`decline_case_content_offer_bt`, so the offer is answered rather
    than held for a decision that could only refuse it (CM-34-004,
    CM-36-006).
    """
    return [
        py_trees.composites.Sequence(
            name=f"{label}{check.name}",
            memory=False,
            children=[
                OfferFailsCheckNode(check),
                decline_case_content_offer_bt(check.reason, in_selector=True),
            ],
        )
        for check in OFFER_CHECKS[kind.offer.value]
    ]


def create_case_content_offer_received_tree(
    kind: CaseContentOfferKind,
    case_id: str,
    sender_id: str,
    *,
    sender_rule: SenderRule,
    call_out: CaseContentOfferCallOutBundle = CASE_CONTENT_OFFER_DETERMINISTIC,
) -> py_trees.behaviour.Behaviour:
    """Received-side BT for a content offer on the CASE_MANAGER's inbox.

    The offer is ``Offer(Add(<record>)[target=VulnerabilityCase])``
    (CM-34-001, CM-34-003) or ``Offer(Update(VulnerabilityItem))`` with the
    case as its target (CM-34-002).  The CASE_MANAGER commits the offer's
    receipt, then declines, admits or holds it::

        <kind>OfferReceivedBT (Sequence)
        ├── doors, the manager path, the sender guard, intake
        ├── OfferIsNotAnswered             — an answered offer: SKIPPED
        ├── OfferIsNotARepeat              — sender's own repeat: SKIPPED
        │                                    (new records only)
        ├── OfferedReferenceAgreesWith     — references only: one implying
        │   OffererStatus                    a state the sender's status
        │                                    does not assert is REFUSED,
        │                                    with the refusal notice
        ├── GuardedCommitCaseLedgerEntryBT — record receipt (CLP-10-006)
        └── <kind>OfferDecision (Selector) — behind the CASE_MANAGER gate
            ├── Sequence(<decline condition>, decline(reason))  — per kind
            ├── Sequence(AdmitCaseContentOffer call-out,
            │            OfferIsAdmissible,
            │            admit_case_content_offer_bt())
            └── HoldCaseContentOfferNode

    A new record's offer is declined when the case already lists the
    record.  A sender's repeat of its own offer of a listed record was
    answered the first time, so it is ``SKIPPED`` before the commit; another
    sender's offer of a listed record is recorded and declined, so that
    sender is answered (CM-34-004).  An update offer is declined when the
    case does not hold its item (CM-34-008) or when the item already holds
    every value it supplies (CM-34-007): an admission would change nothing.
    A product offer is declined by the first of its checks that refuses it:
    a target that is not a vendor's record, a product the case already
    holds or does not hold, a combined product naming a product the case
    does not hold, and an update that changes nothing (CM-36-006).
    A resend of an offer already received meets the seen-before door; a run
    of an offer the ledger shows answered, such as one re-run from holding,
    is ``SKIPPED`` before anything is written, so no offer is answered
    twice (ASK-02-001, ASK-02-002).

    Any other offer is admitted at once when the deployment's
    ``AdmitCaseContentOffer`` call-out answers *yes* (CM-34-010), and is
    otherwise held open in the ledger until the CASE_MANAGER admits or
    declines it through its trigger: admission is a deployment's choice,
    and the default bundle asks.  An automatic admission first asks whether
    the offer is admissible (``OfferIsAdmissible``, the question the admit
    step and the CASE_MANAGER's trigger ask), so one that is not is held,
    not failed.

    A reference that implies public awareness or a public exploit its
    sender's recorded status does not assert is refused whole before the
    commit: nothing is recorded, nothing is answered, and the refusal notice
    names each missing state (CM-34-017).  An ambiguous reference (a
    ``public_not_disclosing`` one tagged ``exploit``) never reaches the
    tree: it fails to parse at the inbox edge (CM-34-015).  An admitted
    reference changes no case state (RSH-07-001).

    Only an active participant of the case may offer it content: the
    declared sender rule's guard refuses anyone else before anything is
    written.  A participant of the case that has not left it is sent the
    refusal notice, anyone else nothing (CM-34-009, HP-01-006, CLP-05-006,
    CLP-05-010).

    The nodes read ``/case_id`` (BTND-01-008), and the offer is the act
    received.  This factory still seeds the case, and takes the sender for
    the sender guard, because the receive stages need both at build time
    (#6582); #6586 moves both to the runner's seeds.

    Args:
        kind: What the offer offers.
        case_id: The case the offer is about.
        sender_id: The offer's sender, which the sender guard checks.
        sender_rule: The use case's declared sender rule; the factory
            composes the sender guard from it (HP-01-025).
        call_out: The deployment's admission policy (CM-34-010); the
            default holds every offer.
    """
    label = kind.label.title().replace(" ", "")
    # An answered offer has nothing left to decide (ASK-02-002).
    precondition_guards: list[py_trees.behaviour.Behaviour] = [
        with_act_keys(OfferIsNotAnsweredNode(), {CASE_ID: case_id})
    ]
    if not kind.updates:
        # The sender's own repeat of a listed record: its effect is in place
        # and it was answered, so SKIPPED with nothing committed.  An update
        # names a listed record by design, so it has no such repeat.
        precondition_guards.append(
            with_act_keys(OfferIsNotARepeatNode(kind), {CASE_ID: case_id})
        )
    if kind.record_class is CaseReference:
        # A reference implying a public state its sender's status does not
        # assert is refused whole, with the refusal notice (CM-34-017).
        precondition_guards.append(
            with_act_keys(
                OfferedReferenceAgreesWithOffererStatusNode(),
                {CASE_ID: case_id},
            )
        )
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
        precondition_guards=precondition_guards,
        manager_effects=[
            with_act_keys(
                py_trees.composites.Selector(
                    name=f"{label}OfferDecision",
                    memory=False,
                    children=[
                        *_declines(kind, label),
                        py_trees.composites.Sequence(
                            name=f"{label}AutoAdmit",
                            memory=False,
                            children=[
                                call_out.admit_offer_factory(
                                    "AdmitCaseContentOffer"
                                ),
                                OfferIsAdmissibleNode(),
                                admit_case_content_offer_bt(),
                            ],
                        ),
                        HoldCaseContentOfferNode(),
                    ],
                ),
                {CASE_ID: case_id},
            )
        ],
        manager_case_id=case_id,
        manager_gate_name=f"{label}OfferIfCaseManager",
    )


__all__ = [
    "admit_case_content_offer_bt",
    "create_case_content_offer_received_tree",
    "decline_case_content_offer_bt",
]
