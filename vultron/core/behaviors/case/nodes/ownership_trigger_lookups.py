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
"""The lookups the ownership-transfer triggers run first (BT-25-009).

A trigger reads no store before its tree runs, so what the ownership-transfer
triggers find in the store is found by these nodes at the front of the tree:

- :class:`RequireOfferableTransfereeNode` refuses an Offer the CASE_MANAGER
  must refuse for its transferee (CM-21-021, CM-21-026).
- :class:`FindReceivedOwnershipOfferCaseNode` publishes the case of the
  CASE_MANAGER's Offer the transferee answers (CM-21-006, CM-21-010).
- :class:`FindOwnOwnershipOfferCaseNode` publishes the case of the Case
  Owner's own Offer it withdraws (CM-21-036, ADR-0199).

Each refusal is the :class:`~vultron.errors.VultronError` the use case
raised when it read the store before the run.
"""

from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import act_value
from vultron.core.behaviors.act_keys import CASE_ID, OFFER_ID, TRANSFEREE_ID
from vultron.core.behaviors.trigger_lookups import (
    ReceivedActivityLookupNode,
    TriggerLookupNode,
)
from vultron.core.participants.authority import resolve_case_manager_id
from vultron.core.participants.recipients import why_may_not_act_on_case
from vultron.core.services.ownership_offer_case import (
    own_offer_case_id,
    received_offer_case_id,
    unofferable_transferee,
)
from vultron.core.services.received_activity import (
    read_held_activity,
    read_received_activity,
)
from vultron.errors import VultronNotFoundError, VultronValidationError
from vultron.primitives import normalise_actor_id, same_actor_id

__all__ = [
    "FindOwnOwnershipOfferCaseNode",
    "FindReceivedOwnershipOfferCaseNode",
    "RequireOfferableTransfereeNode",
]

#: The resource a missing ownership-transfer Offer is not found as.
_OFFER_RESOURCE = "Offer(VulnerabilityCase)"


class RequireOfferableTransfereeNode(TriggerLookupNode):
    """Refuse an ownership Offer the CASE_MANAGER would refuse for its transferee.

    Reads ``/case_id`` and ``/transferee_id``.  Refuses with
    ``VultronValidationError`` (HTTP 422), before anything is queued
    (TRIG-01-003), when the transferee is the case's CASE_MANAGER, which
    sends itself no Offer (CM-21-026, BT-17-008), or may not act on the
    case, judged on the owner's own replica with the id spelled as the
    roster keys it (CM-21-021, OID-01-006).  An owner that means to transfer
    the case to anyone else invites it first.  ``/case_id`` is seeded as
    :class:`~vultron.core.behaviors.trigger_lookups.RequireTriggerCaseNode`'s
    is; a missing case or CASE_MANAGER is the lookups' ahead of this one.
    """

    READS = (CASE_ID, TRANSFEREE_ID)
    SEEDED = (TRANSFEREE_ID,)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        case_id = act_value(self, CASE_ID, str)
        transferee_id = act_value(self, TRANSFEREE_ID, str)
        # The case lookup ahead of this node found the case; one gone since
        # is a Regime 1 anomaly (ADR-0087), not the trigger's refusal.
        case, failure = self._require_case(case_id)
        if failure is not None:
            return failure
        case_manager_id = resolve_case_manager_id(case, self.datalayer)
        if case_manager_id is not None and same_actor_id(
            transferee_id, case_manager_id
        ):
            return self._refuse(
                unofferable_transferee(
                    transferee_id, "the case's CASE_MANAGER"
                )
            )
        inactive = why_may_not_act_on_case(
            case, self.datalayer, normalise_actor_id(transferee_id)
        )
        if inactive is not None:
            return self._refuse(
                VultronValidationError(
                    f"transferee_id '{transferee_id}' {inactive}, so case"
                    f" '{case.id_}' may not be offered to it; only an active"
                    " participant may be, so invite it to the case first"
                    " (CM-21-021)"
                )
            )
        return Status.SUCCESS


class FindReceivedOwnershipOfferCaseNode(ReceivedActivityLookupNode):
    """Publish the case of the ownership Offer this actor received.

    The transferee answers the CASE_MANAGER's ``Offer(VulnerabilityCase)``
    it received, loaded from the body intake recorded under the receiver's
    key, never read under an id a sender chose (DL-06-006, ADR-0149).
    Nothing else stands in for it: an actor that never received the Offer
    has nothing to answer (ADR-0148).  Reads ``/offer_id``, seeded from the
    request, and publishes the Offer's ``object`` as ``/case_id``.  Refuses
    with ``VultronNotFoundError`` (HTTP 404) when this actor received no
    such Offer, or it names no case.
    """

    READS = SEEDED = (OFFER_ID,)
    PUBLISHED = (CASE_ID,)

    def update(self) -> Status:
        offer_id = act_value(self, OFFER_ID, str)
        try:
            offer = read_received_activity(
                self._received_activities(), offer_id, _OFFER_RESOURCE
            )
            case_id = received_offer_case_id(offer, offer_id)
        except VultronNotFoundError as exc:
            return self._refuse(exc)
        self._set_output(CASE_ID.name, case_id)
        return Status.SUCCESS


class FindOwnOwnershipOfferCaseNode(ReceivedActivityLookupNode):
    """Publish the case of the Case Owner's own ownership Offer.

    The owner withdraws its own ``Offer(VulnerabilityCase)``, never the
    CASE_MANAGER's Offer made from it (ADR-0199): an activity this actor
    sent, held under its own id (DL-06-006).  Reads ``/offer_id``, seeded
    from the request, and publishes the Offer's ``object`` as ``/case_id``.
    Refuses with ``VultronNotFoundError`` (HTTP 404) when this actor holds
    no such activity, or what it holds is not an ownership-transfer Offer
    this actor sent, or names no case.
    """

    READS = SEEDED = (OFFER_ID,)
    PUBLISHED = (CASE_ID,)

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None
        offer_id = act_value(self, OFFER_ID, str)
        try:
            own_offer = read_held_activity(
                self._received_activities(),
                self.datalayer,
                offer_id,
                _OFFER_RESOURCE,
            )
            case_id = own_offer_case_id(own_offer, self.actor_id, offer_id)
        except VultronNotFoundError as exc:
            return self._refuse(exc)
        self._set_output(CASE_ID.name, case_id)
        return Status.SUCCESS
