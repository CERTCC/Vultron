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

"""Trigger use cases for a participant's offer of case content (CM-34).

A participant proposes a new vulnerability item or case reference by
offering the act itself, ``Offer(Add(<record>)[target=VulnerabilityCase])``,
and a change to an item the case holds as
``Offer(Update(VulnerabilityItem))[target=VulnerabilityCase]``, to the
case's CASE_MANAGER alone (CM-34-001 to CM-34-003, PCR-08-001):

- ``offer-vulnerability-item-to-case``
  (:class:`SvcOfferVulnerabilityItemToCaseUseCase`);
- ``offer-case-reference-to-case``
  (:class:`SvcOfferCaseReferenceToCaseUseCase`);
- ``offer-vulnerability-item-update``
  (:class:`SvcOfferVulnerabilityItemUpdateUseCase`).

A product offer's triggers are in
:mod:`vultron.core.use_cases.triggers.case.product_offer`.

The sender changes nothing on its own replica: an admitted offer's change
reaches it as the CASE_MANAGER's own ledger entry (CM-34-005).

The CASE_MANAGER decides a held offer with its own triggers (CM-34-004,
CM-34-010), which read the offer from the case ledger, never from the
request (ASK-01-004):

- ``accept-case-content-offer`` (:class:`SvcAcceptCaseContentOfferUseCase`)
  answers ``Accept`` and commits and applies the change (CM-34-005);
- ``reject-case-content-offer`` (:class:`SvcRejectCaseContentOfferUseCase`)
  answers ``Reject`` and changes nothing (CM-34-006).

No HTTP framework imports permitted here.
"""

import json
import logging
from typing import ClassVar, cast

import py_trees.behaviour

from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID, OFFER_ID, OFFERED_RECORD
from vultron.core.behaviors.case.content_offer_tree import (
    admit_case_content_offer_bt,
    decline_case_content_offer_bt,
)
from vultron.core.behaviors.case.nodes.content_offer_lookups import (
    CONTENT_OFFER_KEY,
    BuildItemUpdateOfferNode,
    BuildOfferedItemNode,
    BuildOfferedReferenceNode,
    FindOpenContentOfferNode,
    RequireActiveOffererNode,
    RequireAdmissibleContentOfferNode,
)
from vultron.core.behaviors.sender.send_tree import sender_side_bt
from vultron.core.behaviors.trigger_lookups import (
    RequireExecutingActorRoleNode,
)
from vultron.core.models.case_content_offer import (
    VULNERABILITY_ITEM_UPDATE_OFFER,
    OfferedContent,
)
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.product import Product
from vultron.core.models.vulnerability_item import VulnerabilityItem
from vultron.core.services.case_content_offer import RecordedContentOffer
from vultron.core.use_cases.triggers._base import SvcActivityTriggerBase
from vultron.core.use_cases.triggers.requests import (
    AcceptCaseContentOfferTriggerRequest,
    OfferCaseReferenceToCaseTriggerRequest,
    OfferProductToParticipantTriggerRequest,
    OfferProductUpdateTriggerRequest,
    OfferVulnerabilityItemToCaseTriggerRequest,
    OfferVulnerabilityItemUpdateTriggerRequest,
    RejectCaseContentOfferTriggerRequest,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronWiringError

logger = logging.getLogger(__name__)

#: The reason a ``Reject`` carries when the CASE_MANAGER gives none.
DEFAULT_DECLINE_REASON = "the CASE_MANAGER declined the offer (CM-34-006)"


class _SvcOfferCaseContentBase(SvcActivityTriggerBase):
    """Shared frame: offer the CASE_MANAGER a new record for the case.

    The tree finds the actor and the case, refuses an actor that may not act
    on the case, whose offers the CASE_MANAGER would refuse (CM-34-009,
    RSH-09), then builds the record and runs the kind's own checks
    (:meth:`_record_lookups`), all ahead of the case clock decisions and the
    send (BT-25-009).  Subclasses name those lookups and build the Offer
    (:meth:`_build_offer`) from the record they built.
    """

    #: The record's kind, for the log line.
    _LABEL: ClassVar[str]

    def _prepare(self) -> None:
        request = cast(
            OfferVulnerabilityItemToCaseTriggerRequest
            | OfferCaseReferenceToCaseTriggerRequest
            | OfferVulnerabilityItemUpdateTriggerRequest
            | OfferProductToParticipantTriggerRequest
            | OfferProductUpdateTriggerRequest,
            self._request,
        )
        self._actor_id = request.actor_id
        self._case_id = request.case_id

    def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return [
            *self._case_trigger_lookups(),
            *(
                self._seeded_with_case(node)
                for node in (
                    RequireActiveOffererNode(self._result_out),
                    *self._record_lookups(),
                )
            ),
        ]

    def _record_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        """The nodes that build the offered record and check it, in order.

        Exactly one of them publishes ``/offered_record``.
        """
        raise NotImplementedError

    def _offered_record(self) -> OfferedContent:
        """The record the tree built, once its build node has run.

        Raises:
            VultronWiringError: The tree built none, which a tree that
                reached the send never does.
        """
        record = self._result_out.get(OFFERED_RECORD.name)
        if not isinstance(record, (VulnerabilityItem, CaseReference, Product)):
            raise VultronWiringError(
                f"{type(self).__name__}: the tree built no offered record"
            )
        return record

    def _build_offer(self, case_manager_id: str) -> tuple[str, str]:
        """Build and persist the Offer through the port."""
        raise NotImplementedError

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        def _build_activities(case_manager_id: str) -> list[str]:
            activity_id, activity_blob = self._build_offer(case_manager_id)
            self._captured["activity"] = json.loads(activity_blob)
            return [activity_id]

        # The Offer goes to the CASE_MANAGER or nowhere (PCR-08-011): the
        # tree fails before anything is built when the case names none.
        return sender_side_bt(
            case_id=self._case_id, activity_builder=_build_activities
        )

    def _handle_result(self) -> None:
        logger.info(
            "Actor '%s' offered the CASE_MANAGER %s '%s' for case '%s'"
            " (CM-34)",
            self._actor_id,
            self._LABEL,
            self._offered_record().id_,
            self._case_id,
        )


class SvcOfferVulnerabilityItemToCaseUseCase(_SvcOfferCaseContentBase):
    """Offer the CASE_MANAGER a new vulnerability item (CM-34-001).

    Sends ``Offer(Add(VulnerabilityItem)[target=VulnerabilityCase])``, the
    item in full, to the case's CASE_MANAGER only.
    """

    _LABEL = "vulnerability item"

    def _record_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return [BuildOfferedItemNode(self._result_out)]

    def _build_offer(self, case_manager_id: str) -> tuple[str, str]:
        return self._factory.offer_vulnerability_item_to_case(
            item=cast(VulnerabilityItem, self._offered_record()),
            case_id=self._case_id,
            actor=self._actor_id,
            to=[case_manager_id],
            at=self._at,
        )


class SvcOfferCaseReferenceToCaseUseCase(_SvcOfferCaseContentBase):
    """Offer the CASE_MANAGER a new case reference (CM-34-003).

    Sends ``Offer(Add(CaseReference)[target=VulnerabilityCase])``, the
    reference object with its id and its ``url`` Link, to the case's
    CASE_MANAGER only.
    """

    _LABEL = "case reference"

    def _record_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return [BuildOfferedReferenceNode(self._result_out)]

    def _build_offer(self, case_manager_id: str) -> tuple[str, str]:
        return self._factory.offer_case_reference_to_case(
            reference=cast(CaseReference, self._offered_record()),
            case_id=self._case_id,
            actor=self._actor_id,
            to=[case_manager_id],
            at=self._at,
        )


class SvcOfferVulnerabilityItemUpdateUseCase(_SvcOfferCaseContentBase):
    """Offer the CASE_MANAGER a change to an item the case holds (CM-34-002).

    Sends ``Offer(Update(VulnerabilityItem))[target=VulnerabilityCase]`` to
    the case's CASE_MANAGER only.  The ``Update`` carries the item's id and
    only the fields the request supplies (CM-34-007), with the item's own
    times from this actor's replica (AKM-02-006).  An item the replica's
    case does not hold is refused before anything is built
    (:class:`BuildItemUpdateOfferNode`, CM-34-008, RSH-09).
    """

    _LABEL = VULNERABILITY_ITEM_UPDATE_OFFER.label

    def _record_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return [BuildItemUpdateOfferNode(self._result_out)]

    def _build_offer(self, case_manager_id: str) -> tuple[str, str]:
        return self._factory.offer_vulnerability_item_update(
            item=cast(VulnerabilityItem, self._offered_record()),
            case_id=self._case_id,
            actor=self._actor_id,
            to=[case_manager_id],
            at=self._at,
        )


class _SvcCaseContentOfferDecisionBase(SvcActivityTriggerBase):
    """Shared frame: the CASE_MANAGER decides a content offer it holds.

    The tree finds the actor and the case, then refuses before anything is
    sent (TRIG-03, RSH-09) when the actor is not the case's CASE_MANAGER
    (CM-34-004), when the case ledger records no such offer, and when the
    offer is already answered: an offer is decided once (ASK-02-002).  A
    decision adds its own checks (:meth:`_decision_checks`).
    """

    #: The decision in words, for the log line.
    _VERB: ClassVar[str]

    def _prepare(self) -> None:
        request = cast(
            AcceptCaseContentOfferTriggerRequest
            | RejectCaseContentOfferTriggerRequest,
            self._request,
        )
        self._actor_id = request.actor_id
        self._case_id = request.case_id
        self._offer_id = request.offer_id

    def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return [
            *self._case_trigger_lookups(),
            *(
                self._seeded(node)
                for node in (
                    RequireExecutingActorRoleNode(
                        CVDRole.CASE_MANAGER,
                        "only the CASE_MANAGER decides a content offer"
                        " (CM-34-004)",
                        self._result_out,
                    ),
                    FindOpenContentOfferNode(self._result_out),
                    *self._decision_checks(),
                )
            ),
        ]

    def _decision_checks(self) -> list[py_trees.behaviour.Behaviour]:
        """Lookups that refuse a decision the case cannot take; none by default."""
        return []

    def _seeded(
        self, tree: py_trees.behaviour.Behaviour
    ) -> py_trees.behaviour.Behaviour:
        """*tree* with the case and the offer it decides seeded (BTND-01-008)."""
        return with_act_keys(
            tree, {CASE_ID: self._case_id, OFFER_ID: self._offer_id}
        )

    def _recorded_offer(self) -> RecordedContentOffer:
        """The offer the tree found in the case ledger.

        Raises:
            VultronWiringError: The tree found none, which a tree that
                reached the decision never does.
        """
        offer = self._result_out.get(CONTENT_OFFER_KEY)
        if not isinstance(offer, RecordedContentOffer):
            raise VultronWiringError(
                f"{type(self).__name__}: the tree found no content offer"
                f" '{self._offer_id}'"
            )
        return offer

    def _handle_result(self) -> None:
        offer = self._recorded_offer()
        logger.info(
            "CASE_MANAGER '%s' %s %s offer '%s' from '%s' in case '%s'"
            " (CM-34-004)",
            self._actor_id,
            self._VERB,
            offer.kind.label,
            offer.offer_id,
            offer.offerer_id,
            self._case_id,
        )


class SvcAcceptCaseContentOfferUseCase(_SvcCaseContentOfferDecisionBase):
    """The CASE_MANAGER admits a content offer (CM-34-004, CM-34-005).

    Sends the offerer ``Accept``, then commits the change the offered act
    states as its own entry after the offer's and applies it to the case.
    An offer whose record the case already lists is refused: the case would
    gain nothing, and the answer would claim a change it did not make.  So is
    one whose record id already names an object this store holds
    (:class:`RequireAdmissibleContentOfferNode`).
    """

    _VERB = "admitted"

    def _prepare(self) -> None:
        super()._prepare()
        # The admission check reads the offer as received through the port,
        # so a use case built without one is a wiring fault, refused before
        # the tree is built.
        if self._trigger_activity is None:
            raise VultronWiringError(
                f"{type(self).__name__} requires a TriggerActivityPort to"
                f" read offer '{self._offer_id}' as received"
            )

    def _decision_checks(self) -> list[py_trees.behaviour.Behaviour]:
        # Asked here so the caller hears a refusal before any act runs; the
        # admit subtree asks it again, for an automatic admission too.
        return [RequireAdmissibleContentOfferNode(self._result_out)]

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        return self._seeded(
            admit_case_content_offer_bt(captured=self._captured)
        )


class SvcRejectCaseContentOfferUseCase(_SvcCaseContentOfferDecisionBase):
    """The CASE_MANAGER declines a content offer (CM-34-004, CM-34-006).

    Sends the offerer ``Reject``, with the request's ``reason`` (or a
    default) in its ``summary``, and changes nothing in the case.
    """

    _VERB = "declined"

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        request = cast(RejectCaseContentOfferTriggerRequest, self._request)
        return self._seeded(
            decline_case_content_offer_bt(
                reason=request.reason or DEFAULT_DECLINE_REASON,
                captured=self._captured,
            )
        )


__all__ = [
    "DEFAULT_DECLINE_REASON",
    "SvcAcceptCaseContentOfferUseCase",
    "SvcOfferCaseReferenceToCaseUseCase",
    "SvcOfferVulnerabilityItemToCaseUseCase",
    "SvcOfferVulnerabilityItemUpdateUseCase",
    "SvcRejectCaseContentOfferUseCase",
]
