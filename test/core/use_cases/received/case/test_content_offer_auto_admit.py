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
"""Automatic admission of content offers (CM-34-010).

One call-out point serves every kind of offer.  The default bundle holds
each offer for the CASE_MANAGER to decide; a deployment that configures
:data:`CASE_CONTENT_OFFER_AUTO_ADMIT` has every admissible offer admitted
on receipt, with no further input.  An offer that is not admissible is
still declined or held, never admitted.
"""

import pytest

from test.support.content_offer import (
    ALL_KINDS,
    CASE_MANAGER_ID,
    CVE_ID,
    HELD_ID,
    ITEM_UPDATE,
    KINDS,
    OFFERER_ID,
    OfferKind,
    answers,
    deliver,
    listed,
    offer_of,
    seed_held_item,
    semantic_types,
    store,
    stored_item,
)
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.call_out.bundles.case_content_offer import (
    CASE_CONTENT_OFFER_AUTO_ADMIT,
    CASE_CONTENT_OFFER_DETERMINISTIC,
    CaseContentOfferCallOutBundle,
)
from vultron.core.models.actor import VultronOrganization
from vultron.core.models.use_case_result import HandlerDisposition

each_offer = pytest.mark.parametrize("kind", ALL_KINDS, ids=lambda k: k.name)
each_new_record = pytest.mark.parametrize("kind", KINDS, ids=lambda k: k.name)


def _store(kind: OfferKind) -> SqliteDataLayer:
    dl = store(CASE_MANAGER_ID)
    if kind is ITEM_UPDATE:
        seed_held_item(dl)
    return dl


def _changed(dl: SqliteDataLayer, kind: OfferKind) -> bool:
    """Whether the admitted change is in the case."""
    if kind is ITEM_UPDATE:
        return CVE_ID in stored_item(dl).ids
    return listed(dl, kind) == [kind.record().id_]


@pytest.mark.spec("CM-34-010")
@each_offer
def test_a_configured_auto_admit_admits_an_offer_with_no_further_input(
    kind: OfferKind,
) -> None:
    """Offer, Accept and change, all from the one delivery."""
    dl = _store(kind)
    offer = offer_of(kind)

    result = deliver(dl, kind, offer, call_out=CASE_CONTENT_OFFER_AUTO_ADMIT)

    assert result.disposition is HandlerDisposition.APPLIED
    assert semantic_types(dl) == [
        kind.offer_type,
        kind.accept_type,
        kind.change_type,
    ]
    (accept,) = answers(dl)
    assert accept["type"] == "Accept"
    assert accept["to"] == [OFFERER_ID]
    assert accept["inReplyTo"] == offer.id_
    assert _changed(dl, kind)


@pytest.mark.spec("CM-34-010")
@pytest.mark.parametrize(
    "call_out",
    [None, CASE_CONTENT_OFFER_DETERMINISTIC],
    ids=["no-bundle", "deterministic"],
)
@each_offer
def test_by_default_an_offer_is_held_for_the_case_manager(
    kind: OfferKind, call_out: CaseContentOfferCallOutBundle | None
) -> None:
    """The default asks: the offer is recorded and nothing else happens."""
    dl = _store(kind)

    deliver(dl, kind, offer_of(kind), call_out=call_out)

    assert semantic_types(dl) == [kind.offer_type]
    assert answers(dl) == []
    assert not _changed(dl, kind)


@each_new_record
def test_auto_admit_holds_an_offer_whose_record_id_names_a_held_object(
    kind: OfferKind,
) -> None:
    """Not admissible, and not declined by any branch ahead: held, not
    failed, so the CASE_MANAGER can still decline it."""
    dl = _store(kind)
    dl.create(make(VultronOrganization, id_=kind.record().id_, name="Other"))

    result = deliver(
        dl, kind, offer_of(kind), call_out=CASE_CONTENT_OFFER_AUTO_ADMIT
    )

    assert result.disposition is HandlerDisposition.APPLIED
    assert semantic_types(dl) == [kind.offer_type]
    assert answers(dl) == []
    assert listed(dl, kind) == []


def test_auto_admit_still_declines_an_update_of_an_item_not_held() -> None:
    """The declines come first: an inadmissible update is answered, not
    admitted (CM-34-008)."""
    dl = store(CASE_MANAGER_ID)

    deliver(
        dl,
        ITEM_UPDATE,
        offer_of(ITEM_UPDATE),
        call_out=CASE_CONTENT_OFFER_AUTO_ADMIT,
    )

    assert semantic_types(dl) == [
        ITEM_UPDATE.offer_type,
        ITEM_UPDATE.reject_type,
    ]
    assert listed(dl, ITEM_UPDATE) == []


def test_auto_admit_of_a_resent_answered_offer_answers_nothing_more() -> None:
    """A run of an offer already admitted is SKIPPED (ASK-02-002)."""
    dl = _store(ITEM_UPDATE)
    offer = offer_of(ITEM_UPDATE)
    deliver(dl, ITEM_UPDATE, offer, call_out=CASE_CONTENT_OFFER_AUTO_ADMIT)
    recorded = semantic_types(dl)
    queued = answers(dl)

    result = deliver(
        dl, ITEM_UPDATE, offer, call_out=CASE_CONTENT_OFFER_AUTO_ADMIT
    )

    assert result.disposition is HandlerDisposition.SKIPPED
    assert semantic_types(dl) == recorded
    assert answers(dl) == queued
    assert stored_item(dl).ids == [HELD_ID, CVE_ID]
