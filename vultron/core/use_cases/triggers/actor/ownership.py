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


"""Use cases for case ownership transfer: offer, accept, reject, withdraw.

No HTTP framework imports permitted here.
"""

import logging
from typing import ClassVar, cast

import py_trees.behaviour

from vultron.core.behaviors.call_out.bundles.actor_resolution import (
    ACTOR_RESOLUTION_DETERMINISTIC,
    ActorResolutionCallOutBundle,
)
from vultron.core.behaviors.case.actor_trigger_trees import (
    accept_case_ownership_transfer_trigger_bt,
    offer_case_ownership_transfer_trigger_bt,
    reject_case_ownership_transfer_trigger_bt,
    withdraw_case_ownership_transfer_trigger_bt,
)
from vultron.core.behaviors.case.nodes.ownership_trigger_lookups import (
    FindOwnOwnershipOfferCaseNode,
    FindReceivedOwnershipOfferCaseNode,
    RequireOfferableTransfereeNode,
)
from vultron.core.behaviors.trigger_lookups import (
    RequireCaseManagerNode,
    RequireExecutingActorNode,
    RequireTriggerCaseNode,
    TriggerLookupNode,
)
from vultron.core.models._helpers import require_future_aware
from vultron.core.ports.clock import ClockPort
from vultron.core.ports.sync_activity import SyncActivityPort
from vultron.core.ports.wire_render import WireRenderPort
from vultron.core.services.ownership_offer_case import unofferable_transferee
from vultron.core.use_cases.triggers._base import SvcActivityTriggerBase
from vultron.core.use_cases.triggers.actor._peers import _record_named_peer
from vultron.core.use_cases.triggers.requests import (
    AcceptCaseOwnershipTransferTriggerRequest,
    OfferCaseOwnershipTransferTriggerRequest,
    RejectCaseOwnershipTransferTriggerRequest,
    WithdrawCaseOwnershipTransferTriggerRequest,
)
from vultron.primitives import same_actor_id

logger = logging.getLogger(__name__)


class SvcOfferCaseOwnershipTransferUseCase(SvcActivityTriggerBase):
    """Offer case ownership to another actor (trigger-side path).

    The Case Owner sends its own ``Offer(VulnerabilityCase)``, ``target``
    the transferee, to the case's CASE_MANAGER only, from the owner's
    identity and outbox (CM-21-005, TRIG-11-001, ADR-0199).  It executes no
    tree as the CASE_MANAGER and never emits in its name (CM-24-010,
    ADR-0109): the CASE_MANAGER's received tree makes its own
    ``Offer(VulnerabilityCase)`` from it, which the transferee answers, with
    ``attributedTo`` naming the owner (CM-24-005, CM-21-028).

    The ``202`` this trigger earns therefore means the Owner's Offer was
    queued, not that the transferee was told; the result's ``activity`` is
    the Owner's Offer, which the owner names to withdraw it (TRIG-11-006).
    """

    def __init__(
        self,
        dl: object,
        request: object,
        trigger_activity: object = None,
        call_out: ActorResolutionCallOutBundle = ACTOR_RESOLUTION_DETERMINISTIC,
        wire_render_port: WireRenderPort | None = None,
        sync_port: SyncActivityPort | None = None,
        *,
        clock: ClockPort,
    ) -> None:
        super().__init__(
            dl=dl,  # type: ignore[arg-type]
            request=request,
            trigger_activity=trigger_activity,  # type: ignore[arg-type]
            wire_render_port=wire_render_port,
            sync_port=sync_port,
            clock=clock,
        )
        self._actor_resolution_call_out = call_out

    def _prepare(self) -> None:
        request = cast(OfferCaseOwnershipTransferTriggerRequest, self._request)
        self._actor_id = request.actor_id
        self._case_id = request.case_id
        # The owner already owns the case, so the CASE_MANAGER refuses an
        # Offer to it (CM-21-026): refused from the request alone.  The
        # transferee the store can refuse, the CASE_MANAGER or an inactive
        # participant, is refused by a lookup in the tree (BT-25-009).
        if same_actor_id(request.transferee_id, self._actor_id):
            raise unofferable_transferee(
                request.transferee_id, "the offering Case Owner itself"
            )
        # The answer deadline is in the future at this act's instant
        # (TRIG-11-007, ADR-0176), judged before the peer record is written.
        end_time = require_future_aware(request.end_time, at=self._at)

        # A transferee is a peer named by URI — the same reasoning as an invitee
        # or a recommended actor; see ``_record_named_peer``. Handing ownership
        # to an actor on another node is the normal case, and that node's record
        # will never be in this store.  The record is written here until #6607
        # moves the write into the tree, so it precedes the store-backed
        # refusals the lookups make: an actor named to it is a peer it knows
        # (ADR-0073).
        _record_named_peer(
            self._dl,
            request.transferee_id,
            "transferee_id",
            self._actor_id,
            self._actor_resolution_call_out,
        )

        self._transferee_id = request.transferee_id
        self._content = request.content
        self._end_time = end_time

    def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        """The owner, the case, its CASE_MANAGER, then the transferee.

        The Offer goes to the CASE_MANAGER or nowhere (CM-21-005,
        PCR-08-011): a case always has one (CM-02-014), so none is a fault,
        not a direct send to the transferee.  The transferee is judged on
        the owner's own replica before anything is queued (CM-21-021,
        CM-21-026, TRIG-01-003).
        """
        return [
            *self._case_trigger_lookups(),
            self._seeded_with_case(RequireCaseManagerNode(self._result_out)),
            self._seeded_with_case(
                RequireOfferableTransfereeNode(self._result_out)
            ),
        ]

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        return offer_case_ownership_transfer_trigger_bt(
            case_id=self._case_id,
            transferee_id=self._transferee_id,
            content=self._content,
            captured=self._captured,
            end_time=self._end_time,
        )

    def _handle_result(self) -> None:
        logger.info(
            "Actor '%s' sent the CASE_MANAGER an ownership transfer offer for"
            " case '%s' to '%s'",
            self._actor_id,
            self._case_id,
            self._transferee_id,
        )


class _SvcOwnershipAnswerBase(SvcActivityTriggerBase):
    """An actor replies to an ownership-transfer Offer it holds.

    Shared by the transferee's accept and reject triggers and the owner's
    withdraw trigger: each finds what it replies to by id in the actor's
    own store, with a lookup at the front of its tree (BT-25-009) — the
    CASE_MANAGER's Offer from the body intake recorded, or the owner's own
    Offer as it sent it — and emits its reply to the case's CASE_MANAGER
    (CM-21-006, CM-21-010, CM-21-015).  Subclasses name the Offer lookup,
    build the tree and name the verb they log.
    """

    _verb: ClassVar[str]
    """Past-tense verb for the success log line; each subclass sets it."""

    #: The lookup that finds the Offer replied to and publishes its case.
    _offer_lookup: ClassVar[type[TriggerLookupNode]] = (
        FindReceivedOwnershipOfferCaseNode
    )

    def _prepare(self) -> None:
        request = cast(
            AcceptCaseOwnershipTransferTriggerRequest
            | RejectCaseOwnershipTransferTriggerRequest
            | WithdrawCaseOwnershipTransferTriggerRequest,
            self._request,
        )
        self._actor_id = request.actor_id
        self._offer_id = request.offer_id

    def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        """The actor, then the Offer it replies to and the Offer's case."""
        return [
            RequireExecutingActorNode(self._result_out),
            self._offer_lookup(self._result_out),
        ]

    def _handle_result(self) -> None:
        logger.info(
            "Actor '%s' %s case ownership transfer offer '%s'",
            self._actor_id,
            self._verb,
            self._offer_id,
        )


class SvcAcceptCaseOwnershipTransferUseCase(_SvcOwnershipAnswerBase):
    """Accept a case ownership transfer offer (trigger-side path).

    Emits ``Accept(Offer(VulnerabilityCase))`` from the accepting actor to
    the case's CASE_MANAGER (TRIG-11-002, CM-21-006).
    """

    _verb = "accepted"

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        return accept_case_ownership_transfer_trigger_bt(
            offer_id=self._offer_id, captured=self._captured
        )


class SvcRejectCaseOwnershipTransferUseCase(_SvcOwnershipAnswerBase):
    """Decline a case ownership transfer offer (trigger-side path).

    Emits ``Reject(Offer(VulnerabilityCase))`` from the declining actor to
    the case's CASE_MANAGER (TRIG-11-005, CM-21-010), which ledgers it and
    broadcasts the decline (CM-21-012, CM-21-032).
    """

    _verb = "rejected"

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        return reject_case_ownership_transfer_trigger_bt(
            offer_id=self._offer_id, captured=self._captured
        )


class SvcWithdrawCaseOwnershipTransferUseCase(_SvcOwnershipAnswerBase):
    """Withdraw an open case ownership transfer offer (trigger-side path).

    Emits ``Undo(Offer(VulnerabilityCase))`` from the Case Owner to the
    case's CASE_MANAGER (TRIG-11-006, CM-21-015): the request's ``offer_id``
    names the owner's own Offer, the one activity of the transfer it holds,
    and the CASE_MANAGER withdraws the Offer it made from it (CM-21-037,
    ADR-0199).  The CASE_MANAGER admits it only from the owner that
    Offer was made for while it is still open, ledgers it and broadcasts the
    withdrawal.  The trigger does not pre-judge that: the CASE_MANAGER's
    ledger is what says whether the Offer is open (CM-21-034).
    """

    _verb = "withdrew"
    _offer_lookup = FindOwnOwnershipOfferCaseNode

    def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        """The owner, its own Offer, the Offer's case and its CASE_MANAGER.

        The withdrawal goes to the CASE_MANAGER or nowhere (CM-21-036,
        PCR-08-011).  The offerer holds the case it offered, and a case
        always has a CASE_MANAGER (CM-02-014), so either missing is a
        not-found, refused before the withdrawal is built, as the offer
        trigger does.  Both read the ``/case_id`` the Offer lookup
        publishes.
        """
        return [
            *super()._input_lookups(),
            RequireTriggerCaseNode(self._result_out),
            RequireCaseManagerNode(self._result_out),
        ]

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        return withdraw_case_ownership_transfer_trigger_bt(
            offer_id=self._offer_id, captured=self._captured
        )
