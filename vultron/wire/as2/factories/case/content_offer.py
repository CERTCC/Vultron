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
"""Factories for a participant's offer of case content and its answers.

A participant offers the act it proposes, ``Offer(Add(VulnerabilityItem,
target=<case>))`` or ``Offer(Add(CaseReference, target=<case>))``
(CM-34-001, CM-34-003); the CASE_MANAGER answers with an ``Accept`` or a
``Reject`` that embeds the offer as it arrived (CM-34-004).

Spec: ``specs/activity-factories.yaml`` AF-01-001 through AF-04-003.
"""

import logging
from datetime import datetime
from typing import Any, NamedTuple

from vultron.errors import VultronActivityConstructionError
from vultron.wire.as2.factories._construct import build_activity
from vultron.wire.as2.factories._context import with_case_context
from vultron.wire.as2.factories._held import as_answered
from vultron.wire.as2.factories.case.content import (
    add_case_reference_to_case_activity,
    add_vulnerability_item_to_case_activity,
)
from vultron.wire.as2.vocab.activities.case.content_offer import (
    _AcceptCaseReferenceOfferActivity,
    _AcceptVulnerabilityItemOfferActivity,
    _OfferCaseReferenceToCaseActivity,
    _OfferVulnerabilityItemToCaseActivity,
    _RejectCaseReferenceOfferActivity,
    _RejectVulnerabilityItemOfferActivity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Offer,
    as_Reject,
)
from vultron.wire.as2.vocab.objects.case_reference import as_CaseReference
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCaseRef,
)
from vultron.wire.as2.vocab.objects.vulnerability_item import (
    as_VulnerabilityItem,
)

logger = logging.getLogger(__name__)


def _add_fields(
    offer_kwargs: dict[str, Any], add_id: str | None
) -> dict[str, Any]:
    """The offered ``Add``'s own fields: the offering actor, and *add_id*."""
    fields: dict[str, Any] = {"actor": offer_kwargs.get("actor")}
    if add_id is not None:
        fields["id_"] = add_id
    return fields


def offer_vulnerability_item_to_case_activity(
    item: as_VulnerabilityItem,
    target: as_VulnerabilityCaseRef,
    *,
    at: datetime,
    add_id: str | None = None,
    **kwargs,
) -> as_Offer:
    """Build ``Offer(Add(VulnerabilityItem)[target=VulnerabilityCase])``.

    The participant offers the act it proposes (CM-34-001): an ``Add`` of
    the new item, carried in full, with the case as the ``Add``'s
    ``target``.  The ``Add`` is the offering participant's, and the Offer's
    ``context`` defaults to the case (CLP-07-007).

    Args:
        item: The proposed item, carried inline.
        target: The case (or its URI) the item is proposed for.
        add_id: The offered ``Add``'s id; minted when absent.
        **kwargs: AS2 fields of the Offer (``actor``, ``to``, ``id_``).

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    add = add_vulnerability_item_to_case_activity(
        item, target=target, **_add_fields(kwargs, add_id), at=at
    )
    return build_activity(
        "offer_vulnerability_item_to_case_activity",
        _OfferVulnerabilityItemToCaseActivity,
        at,
        lambda: {"object_": add, **with_case_context(kwargs, target)},
    )


def offer_case_reference_to_case_activity(
    reference: as_CaseReference,
    target: as_VulnerabilityCaseRef,
    *,
    at: datetime,
    add_id: str | None = None,
    **kwargs,
) -> as_Offer:
    """Build ``Offer(Add(CaseReference)[target=VulnerabilityCase])``.

    As :func:`offer_vulnerability_item_to_case_activity`, for a reference
    (CM-34-003): the ``Add`` carries the reference object with its id and
    its ``url`` Link.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    add = add_case_reference_to_case_activity(
        reference, target=target, **_add_fields(kwargs, add_id), at=at
    )
    return build_activity(
        "offer_case_reference_to_case_activity",
        _OfferCaseReferenceToCaseActivity,
        at,
        lambda: {"object_": add, **with_case_context(kwargs, target)},
    )


class _OfferAnswers(NamedTuple):
    """The offer class one kind of content offer has, and its two answers."""

    offer: type[as_Offer]
    accept: type[as_Accept]
    reject: type[as_Reject]


#: Each kind of content offer, keyed by the type of the record its ``Add``
#: carries.
_ANSWERS: dict[str, _OfferAnswers] = {
    "VulnerabilityItem": _OfferAnswers(
        _OfferVulnerabilityItemToCaseActivity,
        _AcceptVulnerabilityItemOfferActivity,
        _RejectVulnerabilityItemOfferActivity,
    ),
    "CaseReference": _OfferAnswers(
        _OfferCaseReferenceToCaseActivity,
        _AcceptCaseReferenceOfferActivity,
        _RejectCaseReferenceOfferActivity,
    ),
}


def _answers_for(label: str, offer: as_Offer) -> _OfferAnswers:
    """The answer classes for *offer*, read from the record its ``Add`` carries.

    Raises:
        VultronActivityConstructionError: *offer* carries no ``Add`` of a
            record a content offer may propose.
    """
    record = getattr(getattr(offer, "object_", None), "object_", None)
    record_type = str(getattr(record, "type_", ""))
    answers = _ANSWERS.get(record_type)
    if answers is None:
        message = (
            f"{label}: offer '{offer.id_}' carries no Add of a vulnerability"
            f" item or case reference (got {record_type or 'nothing'})"
        )
        logger.warning("%s", message)
        raise VultronActivityConstructionError(message)
    return answers


def accept_case_content_offer_activity(
    offer: as_Offer,
    *,
    at: datetime,
    **kwargs,
) -> as_Accept:
    """Build the CASE_MANAGER's ``Accept`` of a content offer (CM-34-004).

    The answer's class follows the record the offered ``Add`` carries.  The
    ``offer`` is the offer as the CASE_MANAGER received it, embedded as
    received (:func:`as_answered`); ``inReplyTo`` names it.

    Args:
        offer: The item or reference offer being admitted.
        **kwargs: AS2 fields of the Accept (``actor``, ``to``, ``id_``,
            ``context``).

    Raises:
        VultronActivityConstructionError: *offer* is not a content offer, or
            Pydantic validation fails.
    """
    label = "accept_case_content_offer_activity"
    answers = _answers_for(label, offer)
    return build_activity(
        label,
        answers.accept,
        at,
        lambda: {
            "object_": as_answered(answers.offer, offer),
            "in_reply_to": offer.id_,
            **kwargs,
        },
    )


def reject_case_content_offer_activity(
    offer: as_Offer,
    *,
    at: datetime,
    **kwargs,
) -> as_Reject:
    """Build the CASE_MANAGER's ``Reject`` of a content offer (CM-34-004).

    As :func:`accept_case_content_offer_activity`; the reason for the
    decline travels in ``summary``.

    Raises:
        VultronActivityConstructionError: *offer* is not a content offer, or
            Pydantic validation fails.
    """
    label = "reject_case_content_offer_activity"
    answers = _answers_for(label, offer)
    return build_activity(
        label,
        answers.reject,
        at,
        lambda: {
            "object_": as_answered(answers.offer, offer),
            "in_reply_to": offer.id_,
            **kwargs,
        },
    )


__all__ = [
    "accept_case_content_offer_activity",
    "offer_case_reference_to_case_activity",
    "offer_vulnerability_item_to_case_activity",
    "reject_case_content_offer_activity",
]
