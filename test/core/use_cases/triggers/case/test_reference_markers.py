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
"""A case reference's public and disclosure markers, end to end (ADR-0228).

The offerer states both in its ``offer-case-reference-to-case`` trigger, the
Offer carries them, and the CASE_MANAGER records them as offered when it
admits the offer (CM-05-022 to CM-05-028).  A reference may name a Note of
the same case as its Link's ``href`` (CM-05-027).
"""

from typing import Any

import pytest
from pydantic import ValidationError

from test.core.use_cases.received.conftest import queued_bodies
from test.support.content_offer import (
    CASE_ID,
    CASE_MANAGER_ID,
    KINDS,
    MARKER_PAIRS,
    OFFERER_ID,
    decide,
    deliver,
    entries,
    listed,
    offer_of,
    run_offer_trigger,
    store,
)
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.case_reference import (
    CVE_REFERENCE_TAG_RELS,
    CaseReference,
    CaseReferenceLink,
)
from vultron.core.models.note import VultronNote
from vultron.core.use_cases.triggers.requests import (
    OfferCaseReferenceToCaseTriggerRequest,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Offer

(REFERENCE,) = [kind for kind in KINDS if kind.name == "reference"]

_MITIGATION = CVE_REFERENCE_TAG_RELS["mitigation"]
_NOTE_ID = f"{CASE_ID}/notes/workaround"


def _offered_reference(offer: dict[str, Any]) -> dict[str, Any]:
    """The reference an ``Offer(Add(CaseReference))`` body carries."""
    record = offer["object"]["object"]
    assert record["type"] == "CaseReference"
    return record


def _reference(slug: str, **fields: Any) -> CaseReference:
    return make(
        CaseReference,
        id_=f"{CASE_ID}/references/{slug}",
        context=CASE_ID,
        **{"url": CaseReferenceLink(href="https://example.org/a"), **fields},
    )


def _admitted(dl: SqliteDataLayer, offer: as_Offer) -> CaseReference:
    """Deliver *offer* to the CASE_MANAGER, admit it, and return the
    reference the case now lists."""
    deliver(dl, REFERENCE, offer)
    decide(dl, offer.id_, admit=True)
    (reference_id,) = listed(dl, REFERENCE)
    stored = dl.read(reference_id)
    assert isinstance(stored, CaseReference)
    return stored


def _admitted_markers(dl: SqliteDataLayer) -> tuple[bool, bool]:
    """The markers the CASE_MANAGER's change entry records."""
    change = entries(dl)[-1]
    assert change.semantic_type == REFERENCE.change_type
    added = change.payload_snapshot["object"]
    return added["public"], added["disclosesVul"]


@pytest.mark.spec("CM-05-022")
@pytest.mark.spec("CM-05-024")
@pytest.mark.spec("CM-05-028")
@pytest.mark.parametrize(("public", "discloses_vul"), MARKER_PAIRS)
def test_the_trigger_offers_both_markers_and_the_case_manager_records_them(
    public: bool, discloses_vul: bool
) -> None:
    """The trigger's Offer, as sent, reaches the CASE_MANAGER, whose change
    entry and stored reference keep both markers as offered."""
    offerer = store(OFFERER_ID)
    run_offer_trigger(
        offerer,
        REFERENCE,
        OFFERER_ID,
        public=public,
        discloses_vul=discloses_vul,
    )
    (sent,) = queued_bodies(offerer)
    record = _offered_reference(sent)
    assert (record["public"], record["disclosesVul"]) == (
        public,
        discloses_vul,
    )

    offer = parse_activity(sent)
    assert isinstance(offer, as_Offer)
    manager = store(CASE_MANAGER_ID)
    stored = _admitted(manager, offer)

    assert (stored.public, stored.discloses_vul) == (public, discloses_vul)
    assert _admitted_markers(manager) == (public, discloses_vul)


@pytest.mark.spec("CM-05-025")
def test_a_trigger_that_states_no_disclosure_offers_a_not_disclosing_one() -> (
    None
):
    offerer = store(OFFERER_ID)
    run_offer_trigger(offerer, REFERENCE, OFFERER_ID)
    (sent,) = queued_bodies(offerer)
    assert _offered_reference(sent)["disclosesVul"] is False


@pytest.mark.spec("CM-05-023")
def test_the_trigger_request_requires_the_public_marker() -> None:
    with pytest.raises(ValidationError) as exc_info:
        OfferCaseReferenceToCaseTriggerRequest.model_validate(
            {
                "actor_id": OFFERER_ID,
                "case_id": CASE_ID,
                "url": {"href": "https://example.org/patches/w"},
            }
        )
    assert [(e["loc"], e["type"]) for e in exc_info.value.errors()] == [
        (("public",), "missing")
    ]


@pytest.mark.spec("CM-05-026")
@pytest.mark.parametrize("spelling", ["discloses_vul", "disclosesVul"])
def test_the_trigger_refuses_a_not_public_reference_that_discloses(
    spelling: str,
) -> None:
    """Refused at the request edge, before anything is built or queued
    (RSH-09), in either spelling of the disclosure marker."""
    offerer = store(OFFERER_ID)

    with pytest.raises(ValidationError, match="CM-05-026"):
        run_offer_trigger(
            offerer, REFERENCE, OFFERER_ID, public=False, **{spelling: True}
        )

    assert offerer.outbox_list() == []


@pytest.mark.spec("CM-05-026")
def test_the_trigger_refuses_two_different_disclosure_claims() -> None:
    """A body that spells the marker both ways with two values is refused,
    so neither claim is dropped unread."""
    with pytest.raises(ValidationError, match="different values"):
        OfferCaseReferenceToCaseTriggerRequest.model_validate(
            {
                "actor_id": OFFERER_ID,
                "case_id": CASE_ID,
                "url": {"href": "https://example.org/patches/w"},
                "public": True,
                "discloses_vul": False,
                "disclosesVul": True,
            }
        )


@pytest.mark.spec("CM-05-024")
def test_the_trigger_accepts_both_spellings_when_they_agree() -> None:
    request = OfferCaseReferenceToCaseTriggerRequest.model_validate(
        {
            "actor_id": OFFERER_ID,
            "case_id": CASE_ID,
            "url": {"href": "https://example.org/patches/w"},
            "public": True,
            "discloses_vul": True,
            "disclosesVul": True,
        }
    )
    assert request.discloses_vul is True


@pytest.mark.spec("CM-05-028")
@pytest.mark.parametrize(("public", "discloses_vul"), MARKER_PAIRS)
def test_the_received_offer_path_records_both_markers_as_offered(
    public: bool, discloses_vul: bool
) -> None:
    reference = _reference(
        "marked", public=public, discloses_vul=discloses_vul
    )
    manager = store(CASE_MANAGER_ID)

    stored = _admitted(manager, offer_of(REFERENCE, record=reference))

    assert (stored.public, stored.discloses_vul) == (public, discloses_vul)
    assert _admitted_markers(manager) == (public, discloses_vul)


@pytest.mark.spec("CM-05-027")
def test_a_not_public_mitigation_reference_to_a_case_note_is_admitted() -> (
    None
):
    """A workaround written as a case Note becomes a tagged, not-public
    reference whose Link names the Note (CM-05-027)."""
    manager = store(CASE_MANAGER_ID)
    note = make(
        VultronNote,
        id_=_NOTE_ID,
        content="Disable the widget renderer until a fix ships.",
        attributed_to=OFFERER_ID,
        context=CASE_ID,
    )
    case = manager.read_case(CASE_ID)
    assert case is not None
    case.notes.append(note.id_)
    manager.create(note)
    manager.save(case)
    reference = _reference(
        "workaround",
        url=CaseReferenceLink(href=_NOTE_ID, rel=[_MITIGATION]),
        name="Workaround",
        public=False,
    )

    stored = _admitted(manager, offer_of(REFERENCE, record=reference))

    assert stored.url.href == _NOTE_ID
    assert stored.url.rel == [_MITIGATION]
    assert (stored.public, stored.discloses_vul) == (False, False)
    case = manager.read_case(CASE_ID)
    assert case is not None
    assert _NOTE_ID in case.notes
    assert _admitted_markers(manager) == (False, False)
