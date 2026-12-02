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

"""Examples of a participant's offer of case content and its answers (CM-34)."""

from vultron.core.models.case_reference import (
    CVE_REFERENCE_TAG_RELS,
    CaseReferenceLink,
)
from vultron.core.models.vulnerability_item import VulnerabilityItemId
from vultron.wire.as2.factories import (
    accept_case_content_offer_activity,
    offer_case_reference_to_case_activity,
    offer_vulnerability_item_to_case_activity,
    reject_case_content_offer_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Offer,
    as_Reject,
)
from vultron.wire.as2.vocab.examples._base import (
    EXAMPLE_TIMESTAMP,
    _example_stamp,
    case,
    case_actor,
    vendor,
)
from vultron.wire.as2.vocab.objects.case_reference import as_CaseReference
from vultron.wire.as2.vocab.objects.vulnerability_item import (
    as_VulnerabilityItem,
)


def offer_vulnerability_item_to_case() -> as_Offer:
    """A participant offers the CASE_MANAGER a new vul item (CM-34-001).

    The vendor proposes an item for a second vulnerability it found: the
    Offer carries the ``Add`` of the item, in full, with the case as the
    ``Add``'s target, and goes to the CASE_MANAGER alone (PCR-08-001).
    """
    _case = case()
    item = as_VulnerabilityItem(
        id_=f"{_case.id_}/items/2",
        ids=[VulnerabilityItemId.cve("CVE-2026-0002")],
        name="Use after free in the widget renderer",
        context=_case.id_,
        **_example_stamp(),
    )
    return offer_vulnerability_item_to_case_activity(
        item,
        target=_case.id_,
        add_id=f"{item.id_}/offered-add",
        id_=f"{item.id_}/offer",
        actor=vendor().id_,
        to=[case_actor().id_],
        at=EXAMPLE_TIMESTAMP,
    )


def offer_case_reference_to_case() -> as_Offer:
    """A participant offers the CASE_MANAGER a new case reference (CM-34-003).

    The ``Add`` carries the reference object, its id and its ``url`` Link,
    not the bare Link.
    """
    _case = case()
    reference = as_CaseReference(
        id_=f"{_case.id_}/references/2",
        url=CaseReferenceLink(
            href="https://example.org/patches/widget-overflow",
            rel=[CVE_REFERENCE_TAG_RELS["patch"]],
        ),
        name="Vendor patch",
        context=_case.id_,
        **_example_stamp(),
    )
    return offer_case_reference_to_case_activity(
        reference,
        target=_case.id_,
        add_id=f"{reference.id_}/offered-add",
        id_=f"{reference.id_}/offer",
        actor=vendor().id_,
        to=[case_actor().id_],
        at=EXAMPLE_TIMESTAMP,
    )


def accept_vulnerability_item_offer() -> as_Accept:
    """The CASE_MANAGER admits a participant's item offer (CM-34-004)."""
    offer = offer_vulnerability_item_to_case()
    return accept_case_content_offer_activity(
        offer,
        id_=f"{offer.id_}/accept",
        actor=case_actor().id_,
        context=case().id_,
        to=[vendor().id_],
        at=EXAMPLE_TIMESTAMP,
    )


def reject_vulnerability_item_offer() -> as_Reject:
    """The CASE_MANAGER declines a participant's item offer (CM-34-004)."""
    offer = offer_vulnerability_item_to_case()
    return reject_case_content_offer_activity(
        offer,
        id_=f"{offer.id_}/reject",
        actor=case_actor().id_,
        context=case().id_,
        to=[vendor().id_],
        summary="The case already tracks this vulnerability.",
        at=EXAMPLE_TIMESTAMP,
    )


def accept_case_reference_offer() -> as_Accept:
    """The CASE_MANAGER admits a participant's reference offer (CM-34-004)."""
    offer = offer_case_reference_to_case()
    return accept_case_content_offer_activity(
        offer,
        id_=f"{offer.id_}/accept",
        actor=case_actor().id_,
        context=case().id_,
        to=[vendor().id_],
        at=EXAMPLE_TIMESTAMP,
    )


def reject_case_reference_offer() -> as_Reject:
    """The CASE_MANAGER declines a participant's reference offer (CM-34-004)."""
    offer = offer_case_reference_to_case()
    return reject_case_content_offer_activity(
        offer,
        id_=f"{offer.id_}/reject",
        actor=case_actor().id_,
        context=case().id_,
        to=[vendor().id_],
        summary="The reference does not concern this case.",
        at=EXAMPLE_TIMESTAMP,
    )


__all__ = [
    "accept_case_reference_offer",
    "accept_vulnerability_item_offer",
    "offer_case_reference_to_case",
    "offer_vulnerability_item_to_case",
    "reject_case_reference_offer",
    "reject_vulnerability_item_offer",
]
