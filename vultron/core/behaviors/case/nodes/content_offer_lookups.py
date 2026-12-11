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
"""The lookups a content-offer trigger's tree runs first (CM-34, BT-25-009).

Each check of a content-offer trigger reads the store, so each is a lookup
node at the front of the trigger's tree, ahead of the case clock decisions,
and a refusal records the trigger's own error
(:class:`~vultron.core.behaviors.trigger_lookups.TriggerLookupNode`).

A participant's offer is refused before anything is built or sent when the
CASE_MANAGER would decline it (RSH-09):

- :class:`RequireActiveOffererNode` — the offerer may act on the case
  (CM-34-009);
- :class:`BuildOfferedItemNode`, :class:`BuildOfferedReferenceNode` and
  :class:`BuildItemUpdateOfferNode` build the offered record from
  ``/offered_fields`` and the case as the store holds it, and publish
  ``/offered_record``; the item update refuses an item the case does not
  hold (CM-34-008), and the reference one a reference implying a public
  state the offerer's own status does not assert (CM-34-016).  A product's are in
  :mod:`vultron.core.behaviors.case.nodes.product_offer_lookups`.

The CASE_MANAGER's decision is refused before anything is sent when it
cannot be taken (TRIG-03, RSH-09):

- :class:`FindOpenContentOfferNode` — the case ledger records the offer,
  and has no answer to it yet (ASK-02-002);
- :class:`RequireAdmissibleContentOfferNode` — the offer may be admitted
  (``require_admissible``).

Each reads the case from ``/case_id``, which the trigger seeds for the
node's tick, as it does for the case lookup.
"""

from datetime import datetime

from py_trees.common import Status
from pydantic import ValidationError

from vultron.core.behaviors.act_key_ports import act_value
from vultron.core.behaviors.act_keys import (
    CASE_ID,
    ITEM_ID,
    OFFER_ID,
    OFFERED_FIELDS,
    OFFERED_RECORD,
)
from vultron.core.behaviors.trigger_lookups import TriggerLookupNode
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_content_offer import OfferedContent
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.product import Product
from vultron.core.models.vulnerability_item import VulnerabilityItem
from vultron.core.participants.recipients import (
    listed_participant_record,
    may_act_on_case,
)
from vultron.core.services.case_content import listed_item
from vultron.core.services.case_content_offer import (
    RecordedContentOffer,
    recorded_content_offer,
)
from vultron.core.services.content_offer_admission import require_admissible
from vultron.core.services.reference_public_state import (
    reference_status_conflict,
)
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronNotFoundError,
    VultronValidationError,
)

__all__ = [
    "BuildItemUpdateOfferNode",
    "BuildOfferedItemNode",
    "BuildOfferedRecordNode",
    "BuildOfferedReferenceNode",
    "CONTENT_OFFER_KEY",
    "FindOpenContentOfferNode",
    "RequireActiveOffererNode",
    "RequireAdmissibleContentOfferNode",
    "validated_offered_record",
]

#: The ``result_out`` key :class:`FindOpenContentOfferNode` records the
#: offer under, as the ledger records it.
CONTENT_OFFER_KEY = "content_offer"


class RequireActiveOffererNode(TriggerLookupNode):
    """Refuse an offer from an actor that may not act on the case (CM-34-009).

    The CASE_MANAGER refuses such an actor's offers, so the trigger refuses
    it before anything is built, with ``VultronValidationError`` (HTTP 422).
    Reads ``/case_id`` and the ``actor_id`` run key.
    """

    READS = (CASE_ID,)

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None
        case, failure = self._found_case()
        if failure is not None:
            return failure
        if may_act_on_case(case, self.datalayer, self.actor_id):
            return Status.SUCCESS
        return self._refuse(
            VultronValidationError(
                f"'{self.actor_id}' is not an active participant of case"
                f" '{case.id_}', whose CASE_MANAGER refuses its offers"
                " (CM-34-009)"
            )
        )


class BuildOfferedRecordNode(TriggerLookupNode):
    """Build the record the participant offers, and publish ``/offered_record``.

    Reads ``/offered_fields``, seeded from the trigger request, and builds
    the record from them and from the case as the store holds it when the
    tree runs (:meth:`_build`).  A record the CASE_MANAGER would decline,
    or one that breaks a rule of its own, is refused with
    ``VultronValidationError`` (HTTP 422) and nothing is built.  The record
    is also recorded in ``result_out["offered_record"]``, for the trigger's
    Offer and its log line.
    """

    READS = (CASE_ID, OFFERED_FIELDS)
    SEEDED = (OFFERED_FIELDS,)
    PUBLISHED = (OFFERED_RECORD,)

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        case, failure = self._found_case()
        if failure is not None:
            return failure
        fields = act_value(self, OFFERED_FIELDS, dict)
        try:
            record = self._build(case, fields, self._require_act_instant())
        except VultronValidationError as exc:
            return self._refuse(exc)
        self._set_output(OFFERED_RECORD.name, record)
        self._result_out[OFFERED_RECORD.name] = record
        self.logger.debug(
            "%s: built %s '%s' for case '%s'",
            self.name,
            record.type_,
            record.id_,
            case.id_,
        )
        return Status.SUCCESS

    def _build(
        self,
        case: VulnerabilityCase,
        fields: dict[str, object],
        at: datetime,
    ) -> OfferedContent:
        """The offered record; raise ``VultronValidationError`` to refuse it."""
        raise NotImplementedError

    def _authored(
        self, case: VulnerabilityCase, at: datetime
    ) -> dict[str, object]:
        """The fields of a new record this actor authors at this act."""
        return {
            "context": case.id_,
            "attributed_to": self.actor_id,
            "published": at,
            "updated": at,
        }


def validated_offered_record[T: VulnerabilityItem | CaseReference | Product](
    kind: type[T], refusal: str, fields: dict[str, object]
) -> T:
    """A *kind* from *fields*, or the refusal of an invalid one.

    Args:
        kind: The record's class.
        refusal: What the refusal says the offered record is not, after
            "the offered", such as "product is not a valid CSAF full product
            name".
        fields: The record's fields, by field name.

    Raises:
        VultronValidationError: *fields* break a rule of *kind*.
    """
    try:
        return kind.model_validate(fields)
    except ValidationError as exc:
        raise VultronValidationError(f"the offered {refusal}: {exc}") from exc


class BuildOfferedItemNode(BuildOfferedRecordNode):
    """Build the new vulnerability item a participant offers (CM-34-001)."""

    def _build(
        self,
        case: VulnerabilityCase,
        fields: dict[str, object],
        at: datetime,
    ) -> VulnerabilityItem:
        return validated_offered_record(
            VulnerabilityItem,
            "vulnerability item is not valid",
            {**fields, **self._authored(case, at)},
        )


class BuildOfferedReferenceNode(BuildOfferedRecordNode):
    """Build the new case reference a participant offers (CM-34-003).

    The reference's ``attributedTo`` is the publisher the request states,
    or none, never this actor: the offerer is not the publisher
    (CM-05-030).  An ambiguous reference, or a public mitigation or
    detection that states no publisher, fails to construct, so the build
    refuses it with the reason :class:`CaseReference` gives (CM-34-015,
    CM-05-031).  One that
    implies a public state this actor's own status, as its replica records
    it, does not assert is refused too: the CASE_MANAGER would refuse it
    whole (CM-34-016, CM-34-017).  The reason names each missing state
    (:func:`reference_status_conflict`).
    """

    def _build(
        self,
        case: VulnerabilityCase,
        fields: dict[str, object],
        at: datetime,
    ) -> CaseReference:
        assert self.datalayer is not None
        assert self.actor_id is not None
        # The request states the publisher (CM-05-030); the authored
        # ``attributed_to`` would name the offerer in its place.
        authored = {
            k: v
            for k, v in self._authored(case, at).items()
            if k != "attributed_to"
        }
        reference = validated_offered_record(
            CaseReference,
            "case reference is not valid",
            {**fields, **authored},
        )
        reason = reference_status_conflict(
            reference,
            listed_participant_record(case, self.datalayer, self.actor_id),
            self.actor_id,
        )
        if reason is not None:
            raise VultronValidationError(reason)
        return reference


class BuildItemUpdateOfferNode(BuildOfferedRecordNode):
    """Build the update a participant offers to an item the case holds.

    The ``Update`` carries the item's id and only the fields the request
    supplies, so an admitted update changes those alone (CM-34-007).  The
    item's own ``published`` and ``updated`` come from this actor's
    replica: every item states ``published``, and this actor is not the
    item's author, so it reads no time of its own into it (AKM-02-006).
    An item ``/item_id`` names that the replica's case does not hold is
    refused: there is no item to name, and the CASE_MANAGER would decline
    the update (CM-34-008, RSH-09).
    """

    READS = (*BuildOfferedRecordNode.READS, ITEM_ID)
    SEEDED = (*BuildOfferedRecordNode.SEEDED, ITEM_ID)

    def _build(
        self,
        case: VulnerabilityCase,
        fields: dict[str, object],
        at: datetime,
    ) -> VulnerabilityItem:
        assert self.datalayer is not None
        item_id = act_value(self, ITEM_ID, str)
        held = listed_item(self.datalayer, case, item_id)
        if held is None:
            raise VultronValidationError(
                f"case '{case.id_}' holds no vulnerability item"
                f" '{item_id}' to update (CM-34-008)"
            )
        return validated_offered_record(
            VulnerabilityItem,
            "vulnerability item update is not valid",
            {
                **fields,
                "id_": held.id_,
                "published": held.published,
                "updated": held.updated,
            },
        )


class _RecordedContentOfferLookupNode(TriggerLookupNode):
    """A lookup of the content offer ``/offer_id`` names in the case ledger.

    Reads ``/case_id`` and ``/offer_id``, both seeded by the trigger for the
    node's tick.
    """

    READS = (CASE_ID, OFFER_ID)

    def _recorded_offer(self, case_id: str) -> RecordedContentOffer | Status:
        """The offer the ledger of *case_id* records, or the failure to return.

        A ledger that records no such offer is the request refused with
        ``VultronNotFoundError`` (HTTP 404); a recorded offer that names no
        sender or record is the ledger contradicting itself, refused with
        ``VultronValidationError`` (HTTP 422) as a fault (SL-03-001).
        """
        assert self.datalayer is not None
        try:
            return recorded_content_offer(
                self.datalayer, case_id, act_value(self, OFFER_ID, str)
            )
        except VultronNotFoundError as exc:
            return self._refuse(exc)
        except VultronValidationError as exc:
            return self._refuse(exc, fault=True)


class FindOpenContentOfferNode(_RecordedContentOfferLookupNode):
    """Find the content offer ``/offer_id`` names, open, in the case ledger.

    The CASE_MANAGER decides an offer the ledger records, never one the
    request describes (ASK-01-004), and decides it once (ASK-02-002).
    Refuses, in this order, with ``VultronNotFoundError`` (HTTP 404) when
    the ledger records no such offer, ``VultronValidationError`` (HTTP 422)
    when the recorded offer names no sender or record, and
    ``VultronInvalidStateTransitionError`` (HTTP 409) when the offer is
    already answered.  The offer is recorded in
    ``result_out["content_offer"]`` for the trigger's log line.  Reads
    ``/case_id`` and ``/offer_id``, both seeded by the trigger for the
    node's tick.
    """

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        case_id = act_value(self, CASE_ID, str)
        offer = self._recorded_offer(case_id)
        if isinstance(offer, Status):
            return offer
        if offer.answer is not None:
            return self._refuse(
                VultronInvalidStateTransitionError(
                    f"content offer '{offer.offer_id}' in case '{case_id}' is"
                    " already answered by"
                    f" '{offer.answer.log_object_id}'; an offer is"
                    " decided once (ASK-02-002)"
                )
            )
        self._result_out[CONTENT_OFFER_KEY] = offer
        return Status.SUCCESS


class RequireAdmissibleContentOfferNode(_RecordedContentOfferLookupNode):
    """Refuse to admit a content offer the case cannot take.

    Asks ``require_admissible`` of the offer the ledger records and the
    record as it was received, read through the trigger port: a record the
    case already lists, an update of one it does not hold, a product for a
    record that is not a vendor's, or an id that already names an object
    this store holds.  A refusal is the trigger's
    ``VultronInvalidStateTransitionError`` (HTTP 409), or its
    ``VultronValidationError`` (HTTP 422) when the record as received is
    not the one the ledger names.  The port's ``VultronNotFoundError``
    (HTTP 404), when this store holds no offer as received under the
    ledger's id, and its ``VultronValidationError`` (HTTP 422), when the
    offer it holds carries no record, are refused as they are.  The ledger
    read is :class:`FindOpenContentOfferNode`'s, with its refusals.  The
    admit subtree asks the same question again, for an automatic admission
    too.  Reads ``/case_id`` and ``/offer_id``, as
    :class:`FindOpenContentOfferNode` does.
    """

    READS_TRIGGER_PORT = True

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        case, failure = self._found_case()
        if failure is not None:
            return failure
        port = self._trigger_port()
        offer = self._recorded_offer(case.id_)
        if isinstance(offer, Status):
            return offer
        try:
            record = port.held_offered_content(offer.offer_id)
            require_admissible(self.datalayer, case, offer, record)
        except (
            VultronNotFoundError,
            VultronValidationError,
            VultronInvalidStateTransitionError,
        ) as exc:
            return self._refuse(exc)
        return Status.SUCCESS
