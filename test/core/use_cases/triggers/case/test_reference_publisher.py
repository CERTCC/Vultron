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
"""A case reference's publisher, end to end (ADR-0228, #7331).

The offerer states, in its ``offer-case-reference-to-case`` trigger, the
actor that published the resource, the Offer carries it as the reference's
``attributedTo``, and the CASE_MANAGER keeps it when it admits the offer
(CM-05-030).  The offerer is never read in the publisher's place.
"""

from typing import Any

import pytest

from test.core.use_cases.received.conftest import queued_bodies
from test.support.content_offer import (
    CASE_MANAGER_ID,
    KINDS,
    OFFERER_ID,
    decide,
    deliver,
    entries,
    listed,
    run_offer_trigger,
    store,
)
from vultron.core.models.case_reference import (
    CVE_REFERENCE_TAG_RELS,
    CaseReference,
    CaseReferenceLink,
    CaseReferenceVisibility,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Offer

(REFERENCE,) = [kind for kind in KINDS if kind.name == "reference"]

#: A vendor that published a workaround, which another participant offers.
_PUBLISHER = "https://vendor.example/actors/vendor"


def _offered(
    publisher: str | None, rel: str, visibility: str
) -> dict[str, Any]:
    """Run the offerer's trigger and return the reference its Offer carries."""
    offerer = store(OFFERER_ID)
    fields: dict[str, Any] = {
        "visibility": visibility,
        "url": CaseReferenceLink(
            href="https://vendor.example/workarounds/w",
            rel=[CVE_REFERENCE_TAG_RELS[rel]],
        ),
    }
    if publisher is not None:
        fields["attributed_to"] = publisher
    run_offer_trigger(offerer, REFERENCE, OFFERER_ID, **fields)
    (sent,) = queued_bodies(offerer)
    return sent


@pytest.mark.spec("CM-05-030")
def test_the_offer_names_the_stated_publisher_not_the_offerer() -> None:
    """A reporter offers its vendor's published workaround: the reference
    names the vendor, and the CASE_MANAGER keeps it as offered."""
    sent = _offered(
        _PUBLISHER,
        "mitigation",
        CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING.value,
    )
    assert sent["actor"] == OFFERER_ID
    assert sent["object"]["object"]["attributedTo"] == _PUBLISHER
    # The publisher is the reference's, never the acts' (BT-25-007).
    assert "attributedTo" not in sent
    assert "attributedTo" not in sent["object"]

    manager = store(CASE_MANAGER_ID)
    offer = parse_activity(sent)
    assert isinstance(offer, as_Offer)
    deliver(manager, REFERENCE, offer)
    decide(manager, offer.id_, admit=True)
    (reference_id,) = listed(manager, REFERENCE)
    stored = manager.read(reference_id)
    assert isinstance(stored, CaseReference)
    assert stored.attributed_to == _PUBLISHER
    change = entries(manager)[-1]
    assert change.semantic_type == REFERENCE.change_type
    assert change.payload_snapshot["object"]["attributedTo"] == _PUBLISHER


@pytest.mark.spec("CM-05-030")
@pytest.mark.parametrize(
    ("rel", "visibility"),
    [
        ("mitigation", "private"),
        ("patch", "public_not_disclosing"),
    ],
    ids=["private-mitigation", "public-patch"],
)
def test_an_offer_stating_no_publisher_names_none(
    rel: str, visibility: str
) -> None:
    """A reference that needs no publisher and states none carries no
    ``attributedTo``: the offerer is not read into it."""
    sent = _offered(None, rel, visibility)

    assert "attributedTo" not in sent["object"]["object"]
