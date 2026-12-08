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

from test.core.use_cases.received.conftest import queued_bodies
from test.support.act_runner import run_in_act
from test.support.content_offer import (
    CASE_ID,
    CASE_MANAGER_ID,
    KINDS,
    OFFERER_ID,
    decide,
    deliver,
    entries,
    listed,
    ports,
    store,
)
from test.support.objects import make
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.case_reference import (
    CVE_REFERENCE_TAG_RELS,
    CaseReference,
    CaseReferenceLink,
)
from vultron.core.models.note import VultronNote
from vultron.core.use_cases.triggers.case import (
    SvcOfferCaseReferenceToCaseUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    OfferCaseReferenceToCaseTriggerRequest,
)
from vultron.errors import VultronValidationError
from vultron.wire.as2.factories import offer_case_reference_to_case_activity
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Offer

(REFERENCE,) = [kind for kind in KINDS if kind.name == "reference"]

_MITIGATION = CVE_REFERENCE_TAG_RELS["mitigation"]
_NOTE_ID = f"{CASE_ID}/notes/workaround"

#: Every pair of markers a reference may state: (public, discloses_vul).
_MARKERS = [
    pytest.param(True, True, id="public-disclosing"),
    pytest.param(True, False, id="public-not-disclosing"),
    pytest.param(False, False, id="not-public"),
]


def _offer_trigger(
    dl: SqliteDataLayer, **request: Any
) -> SvcOfferCaseReferenceToCaseUseCase:
    return SvcOfferCaseReferenceToCaseUseCase(
        dl,
        OfferCaseReferenceToCaseTriggerRequest(
            actor_id=OFFERER_ID,
            case_id=CASE_ID,
            url=CaseReferenceLink(href="https://example.org/patches/w"),
            **request,
        ),
        **ports(dl),
        clock=SystemClock(),
    )


def _offered_reference(offer: dict[str, Any]) -> dict[str, Any]:
    """The reference an ``Offer(Add(CaseReference))`` body carries."""
    record = offer["object"]["object"]
    assert record["type"] == "CaseReference"
    return record


def _admitted(dl: SqliteDataLayer, offer: as_Offer) -> CaseReference:
    """Deliver *offer* to the CASE_MANAGER, admit it, and return the
    reference the case now lists."""
    deliver(dl, REFERENCE, offer)
    decide(dl, offer.id_, admit=True)
    (reference_id,) = listed(dl, REFERENCE)
    stored = dl.read(reference_id)
    assert isinstance(stored, CaseReference)
    return stored


@pytest.mark.spec("CM-05-022")
@pytest.mark.spec("CM-05-024")
@pytest.mark.spec("CM-05-028")
@pytest.mark.parametrize(("public", "discloses_vul"), _MARKERS)
def test_the_trigger_offers_both_markers_and_the_case_manager_records_them(
    public: bool, discloses_vul: bool
) -> None:
    """The trigger's Offer, as sent, reaches the CASE_MANAGER, whose change
    entry and stored reference keep both markers as offered."""
    offerer = store(OFFERER_ID)
    run_in_act(
        _offer_trigger(offerer, public=public, discloses_vul=discloses_vul)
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
    change = entries(manager)[-1]
    assert change.semantic_type == REFERENCE.change_type
    added = change.payload_snapshot["object"]
    assert (added["public"], added["disclosesVul"]) == (public, discloses_vul)


@pytest.mark.spec("CM-05-025")
def test_a_trigger_that_states_no_disclosure_offers_a_not_disclosing_one() -> (
    None
):
    offerer = store(OFFERER_ID)
    run_in_act(_offer_trigger(offerer, public=True))
    (sent,) = queued_bodies(offerer)
    assert _offered_reference(sent)["disclosesVul"] is False


@pytest.mark.spec("CM-05-023")
def test_the_trigger_request_requires_the_public_marker() -> None:
    with pytest.raises(ValueError, match="public"):
        OfferCaseReferenceToCaseTriggerRequest.model_validate(
            {
                "actor_id": OFFERER_ID,
                "case_id": CASE_ID,
                "url": {"href": "https://example.org/patches/w"},
            }
        )


@pytest.mark.spec("CM-05-026")
def test_the_trigger_refuses_a_not_public_reference_that_discloses() -> None:
    """Refused before anything is built or queued (RSH-09)."""
    offerer = store(OFFERER_ID)

    with pytest.raises(VultronValidationError, match="CM-05-026"):
        run_in_act(_offer_trigger(offerer, public=False, discloses_vul=True))

    assert offerer.outbox_list() == []


@pytest.mark.spec("CM-05-028")
@pytest.mark.parametrize(("public", "discloses_vul"), _MARKERS)
def test_the_received_offer_path_records_both_markers_as_offered(
    public: bool, discloses_vul: bool
) -> None:
    reference = make(
        CaseReference,
        id_=f"{CASE_ID}/references/marked",
        url=CaseReferenceLink(href="https://example.org/advisories/w"),
        public=public,
        discloses_vul=discloses_vul,
        context=CASE_ID,
    )
    offer = offer_case_reference_to_case_activity(
        reference,
        target=CASE_ID,
        actor=OFFERER_ID,
        to=[CASE_MANAGER_ID],
        id_=f"{CASE_ID}/offers/marked",
        at=reference.published,
    )
    manager = store(CASE_MANAGER_ID)

    stored = _admitted(manager, offer)

    assert (stored.public, stored.discloses_vul) == (public, discloses_vul)
    added = entries(manager)[-1].payload_snapshot["object"]
    assert (added["public"], added["disclosesVul"]) == (public, discloses_vul)


@pytest.mark.spec("CM-05-027")
def test_a_not_public_mitigation_reference_to_a_case_note_is_admitted() -> (
    None
):
    """A workaround written as a case Note becomes a tagged, not-public
    reference whose Link names the Note (ADR-0228 part 2)."""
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
    reference = make(
        CaseReference,
        id_=f"{CASE_ID}/references/workaround",
        url=CaseReferenceLink(href=_NOTE_ID, rel=[_MITIGATION]),
        name="Workaround",
        public=False,
        context=CASE_ID,
    )
    offer = offer_case_reference_to_case_activity(
        reference,
        target=CASE_ID,
        actor=OFFERER_ID,
        to=[CASE_MANAGER_ID],
        id_=f"{CASE_ID}/offers/workaround",
        at=reference.published,
    )

    stored = _admitted(manager, offer)

    assert stored.url.href == _NOTE_ID
    assert stored.url.rel == [_MITIGATION]
    assert (stored.public, stored.discloses_vul) == (False, False)
    case = manager.read_case(CASE_ID)
    assert case is not None
    assert _NOTE_ID in case.notes
    assert entries(manager)[-1].semantic_type == REFERENCE.change_type
