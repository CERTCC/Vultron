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

"""Examples of a participant's offer of case content and its answers (CM-34).

Also the CASE_MANAGER's own ``Update(VulnerabilityItem)`` entry, which an
admitted item update commits (CM-34-005).
"""

from vultron.core.models.case_reference import (
    CVE_REFERENCE_TAG_RELS,
    CaseReferenceLink,
    CaseReferenceVisibility,
)
from vultron.core.models.vulnerability_item import VulnerabilityItemId
from vultron.wire.as2.factories import (
    accept_case_content_offer_activity,
    offer_case_reference_to_case_activity,
    offer_vulnerability_item_to_case_activity,
    offer_vulnerability_item_update_activity,
    reject_case_content_offer_activity,
    update_vulnerability_item_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Offer,
    as_Reject,
    as_Update,
)
from vultron.wire.as2.vocab.examples._base import (
    EXAMPLE_TIMESTAMP,
    _example_stamp,
    case,
    case_actor,
    vendor,
    vulnerability_item,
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
    not the bare Link.  The patch is ``public_not_disclosing``: it is
    public, and no adversary could reproduce the vul from it in short order
    (CM-05-022).  Its ``attributedTo`` names the vendor that published it
    (CM-05-030).
    """
    _case = case()
    reference = as_CaseReference(
        id_=f"{_case.id_}/references/2",
        url=CaseReferenceLink(
            href="https://example.org/patches/widget-overflow",
            rel=[CVE_REFERENCE_TAG_RELS["patch"]],
        ),
        name="Vendor patch",
        visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
        context=_case.id_,
        attributed_to=vendor().id_,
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


#: The identifier the example update adds to the example case's item.
_ADVISORY_ID = VulnerabilityItemId(
    system_name="GHSA", identifier="GHSA-w1dg-7x2p-q9rv"
)


def offer_vulnerability_item_update() -> as_Offer:
    """A participant offers the CASE_MANAGER a change to an item (CM-34-002).

    The vendor has published an advisory for the case's one vulnerability,
    so it proposes the advisory's identifier as a new ``ids`` entry.  The
    ``Update`` carries the item's id and that one field; the case is the
    Offer's target, and the Offer goes to the CASE_MANAGER alone
    (PCR-08-001).
    """
    _case = case()
    held = vulnerability_item()
    update = as_VulnerabilityItem(
        id_=held.id_,
        ids=[_ADVISORY_ID],
        published=held.published,
        updated=EXAMPLE_TIMESTAMP,
    )
    return offer_vulnerability_item_update_activity(
        update,
        target=_case.id_,
        update_id=f"{held.id_}/offered-update",
        id_=f"{held.id_}/update-offer",
        actor=vendor().id_,
        to=[case_actor().id_],
        at=EXAMPLE_TIMESTAMP,
    )


def accept_vulnerability_item_update_offer() -> as_Accept:
    """The CASE_MANAGER admits a participant's item update (CM-34-004)."""
    offer = offer_vulnerability_item_update()
    return accept_case_content_offer_activity(
        offer,
        id_=f"{offer.id_}/accept",
        actor=case_actor().id_,
        context=case().id_,
        to=[vendor().id_],
        at=EXAMPLE_TIMESTAMP,
    )


def reject_vulnerability_item_update_offer() -> as_Reject:
    """The CASE_MANAGER declines a participant's item update (CM-34-004)."""
    offer = offer_vulnerability_item_update()
    return reject_case_content_offer_activity(
        offer,
        id_=f"{offer.id_}/reject",
        actor=case_actor().id_,
        context=case().id_,
        to=[vendor().id_],
        summary="The advisory is for another vulnerability.",
        at=EXAMPLE_TIMESTAMP,
    )


def update_vulnerability_item() -> as_Update:
    """The CASE_MANAGER's ``Update(VulnerabilityItem)`` of an admitted update.

    The item in full as the admission left it: its CVE ID, then the
    advisory identifier the vendor's offer added (CM-34-007, CM-34-011).
    The CASE_MANAGER commits it as its own ``update_vulnerability_item``
    entry after the offer's entry and its ``Accept`` (CM-34-005).  It is
    addressed to nobody: each participant takes the item from the ledger.
    """
    _case = case()
    held = vulnerability_item()
    revised = held.model_copy(update={"ids": [*held.ids, _ADVISORY_ID]})
    return update_vulnerability_item_activity(
        revised,
        _case.id_,
        id_=f"{held.id_}/update",
        actor=case_actor().id_,
        at=EXAMPLE_TIMESTAMP,
    )


__all__ = [
    "accept_vulnerability_item_update_offer",
    "offer_vulnerability_item_update",
    "reject_vulnerability_item_update_offer",
    "update_vulnerability_item",
    "accept_case_reference_offer",
    "accept_vulnerability_item_offer",
    "offer_case_reference_to_case",
    "offer_vulnerability_item_to_case",
    "reject_case_reference_offer",
    "reject_vulnerability_item_offer",
]
