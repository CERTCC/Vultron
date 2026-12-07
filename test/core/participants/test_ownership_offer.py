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

"""Tests for vultron.core.participants.ownership_offer (CM-21-011)."""

from datetime import UTC, datetime, timedelta

import pytest

from test.core.use_cases.received.conftest import (
    seed_case_manager_participant,
)
from test.support.act_clock import ACT_AT
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.participants.ownership_offer import (
    offer_made_from_proposal,
    open_ownership_offer,
    ownership_offer_id,
    recorded_ownership_offer,
)
from vultron.errors import VultronNotFoundError, VultronOwnRecordMissingError
from vultron.wire.as2.factories import offer_case_ownership_transfer_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Offer
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

_MANAGER = "https://example.org/actors/case-manager"
_TRANSFEREE = "https://example.org/actors/transferee"
_CASE_ID = "https://example.org/cases/ownership-offer"
_T0 = datetime(2026, 10, 1, 12, 0, tzinfo=UTC)
_OWNER_ID = "https://example.org/actors/owner"
#: The Owner's own Offer, the one the CASE_MANAGER's Offer is made from.
_OWNERS_OFFER_ID = "urn:proposal:1"
#: The CASE_MANAGER's Offer made from it, under the id it derives (CM-21-028).
_OFFER_ID = ownership_offer_id(_MANAGER, _CASE_ID, _OWNERS_OFFER_ID, _OWNER_ID)


@pytest.fixture
def dl() -> SqliteDataLayer:
    """The CASE_MANAGER's store: the case, naming ``_MANAGER`` as its manager.

    The readers keep only the Offers the case's CASE_MANAGER made
    (ADR-0199), so the case must name one.
    """
    store = SqliteDataLayer("sqlite:///:memory:", actor_id=_MANAGER)
    case = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=_CASE_ID,
        name="Ownership offer",
    )
    seed_case_manager_participant(store, case, _MANAGER)
    store.create(case)
    return store


def _ledger(
    dl: SqliteDataLayer,
    index: int,
    object_id: str,
    semantic_type: str,
    at: datetime,
    target: str | None = _TRANSFEREE,
    **snapshot_extra: str,
) -> None:
    """Seed one ledger entry directly; only the fields read here matter.

    The entry's ``actor`` is the CASE_MANAGER unless *snapshot_extra* names
    another.  An Offer the CASE_MANAGER made names, unless *snapshot_extra*
    says otherwise, the Owner's Offer it was made from (``inReplyTo``) and
    the Owner (``attributedTo``), as CM-21-028 builds it.
    """
    snapshot = {"id": object_id, "actor": _MANAGER, **snapshot_extra}
    if (
        semantic_type == "offer_case_ownership_transfer"
        and snapshot["actor"] == _MANAGER
    ):
        snapshot.setdefault("attributedTo", _OWNER_ID)
        snapshot.setdefault("inReplyTo", _OWNERS_OFFER_ID)
    if target is not None:
        snapshot["target"] = target
    dl.save(
        make(
            CaseLedgerEntry,
            context=_CASE_ID,
            log_index=index,
            log_object_id=object_id,
            semantic_type=semantic_type,
            payload_snapshot=snapshot,
            prev_log_hash="",
            entry_hash="",
            received_at=at,
            published=ACT_AT,
        )
    )


def _planted(
    dl: SqliteDataLayer, offer_id: str, at: datetime, in_reply_to: str
) -> as_Offer:
    """Store an Offer the CASE_MANAGER never made, linked to a recorded one."""
    case = dl.read_case(_CASE_ID)
    assert case is not None
    offer = offer_case_ownership_transfer_activity(
        case,
        target=_TRANSFEREE,
        actor=_MANAGER,
        id_=offer_id,
        at=at,
        in_reply_to=in_reply_to,
    )
    dl.create(offer)
    return offer


def test_ledgered_offer_is_found_open(dl: SqliteDataLayer) -> None:
    _ledger(dl, 0, _OFFER_ID, "offer_case_ownership_transfer", _T0)

    offer = recorded_ownership_offer(dl, _CASE_ID, _OFFER_ID)

    assert offer.offer_id == _OFFER_ID
    assert offer.transferee_id == _TRANSFEREE
    assert offer.pair.is_pending()
    assert not offer.is_answered_other_than("urn:accept:any")


def test_answered_offer_counts_its_own_answer_as_a_redelivery(
    dl: SqliteDataLayer,
) -> None:
    _ledger(dl, 0, _OFFER_ID, "offer_case_ownership_transfer", _T0)
    _ledger(dl, 1, "urn:accept:1", "accept_case_ownership_transfer", _T0)

    offer = recorded_ownership_offer(dl, _CASE_ID, _OFFER_ID)

    assert offer.is_answered_other_than("urn:accept:2")
    assert not offer.is_answered_other_than("urn:accept:1")


def test_offer_never_ledgered_is_not_found(dl: SqliteDataLayer) -> None:
    with pytest.raises(VultronNotFoundError):
        recorded_ownership_offer(dl, _CASE_ID, "urn:offer:none")


def test_ledgered_offer_naming_no_transferee_is_not_found(
    dl: SqliteDataLayer,
) -> None:
    _ledger(dl, 0, _OFFER_ID, "offer_case_ownership_transfer", _T0, None)

    with pytest.raises(VultronOwnRecordMissingError):
        recorded_ownership_offer(dl, _CASE_ID, _OFFER_ID)


@pytest.mark.spec("CM-21-011")
def test_an_offer_linked_to_the_recorded_one_stands_for_nothing(
    dl: SqliteDataLayer,
) -> None:
    """No back-link is followed: only the recorded Offer's own id names it
    (ADR-0148)."""
    _ledger(dl, 0, _OFFER_ID, "offer_case_ownership_transfer", _T0)
    _planted(dl, "urn:planted:1", _T0, _OFFER_ID)

    with pytest.raises(VultronNotFoundError):
        recorded_ownership_offer(dl, _CASE_ID, "urn:planted:1")


@pytest.mark.spec("CM-21-005")
@pytest.mark.spec("OID-01-006")
@pytest.mark.spec("CM-21-028")
def test_the_offer_id_is_derived_from_the_manager_case_proposal_and_proposer() -> (
    None
):
    """The CASE_MANAGER keys its Offer by an id it derives, never by one the
    owner chose; the same proposal always derives the same id, whatever
    spelling an actor id was read in, and another proposer's reuse of the
    proposal id derives another."""
    made = ownership_offer_id(_MANAGER, _CASE_ID, "urn:proposal:1", _OWNER_ID)

    assert made == ownership_offer_id(
        _MANAGER + "/", _CASE_ID, "urn:proposal:1", _OWNER_ID + "/"
    )
    assert made != "urn:proposal:1"
    assert made != ownership_offer_id(
        _MANAGER, _CASE_ID, "urn:proposal:2", _OWNER_ID
    )
    assert made != ownership_offer_id(
        "https://example.org/actors/other",
        _CASE_ID,
        "urn:proposal:1",
        _OWNER_ID,
    )
    assert made != ownership_offer_id(
        _MANAGER, _CASE_ID, "urn:proposal:1", "https://example.org/actors/x"
    )


def _unmanaged_store() -> SqliteDataLayer:
    """A store holding the case with no CASE_MANAGER on its roster."""
    store = SqliteDataLayer("sqlite:///:memory:", actor_id=_MANAGER)
    store.create(
        make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=_CASE_ID,
            name="No manager",
        )
    )
    return store


@pytest.mark.spec("CM-21-019")
@pytest.mark.spec("HP-01-003")
def test_the_offer_made_from_a_proposal_is_found_by_the_proposal(
    dl: SqliteDataLayer,
) -> None:
    made = ownership_offer_id(_MANAGER, _CASE_ID, "urn:proposal:1", _OWNER_ID)
    _ledger(
        dl,
        0,
        made,
        "offer_case_ownership_transfer",
        _T0,
        actor=_MANAGER,
        attributedTo=_OWNER_ID,
    )

    offer = offer_made_from_proposal(dl, _CASE_ID, "urn:proposal:1", _OWNER_ID)

    assert offer is not None
    assert offer.offer_id == made
    assert offer.offerer_id == _OWNER_ID
    assert (
        offer_made_from_proposal(dl, _CASE_ID, "urn:proposal:2", _OWNER_ID)
        is None
    )
    # Another sender reusing the proposal id names no Offer of its own.
    assert (
        offer_made_from_proposal(
            dl, _CASE_ID, "urn:proposal:1", "https://example.org/actors/x"
        )
        is None
    )


def test_no_offer_is_made_from_a_proposal_on_a_case_with_no_manager() -> None:
    dl = _unmanaged_store()
    made = ownership_offer_id(_MANAGER, _CASE_ID, "urn:proposal:1", _OWNER_ID)
    _ledger(dl, 0, made, "offer_case_ownership_transfer", _T0)

    assert (
        offer_made_from_proposal(dl, _CASE_ID, "urn:proposal:1", _OWNER_ID)
        is None
    )


_OWNER = _OWNER_ID


@pytest.mark.spec("CM-21-015")
def test_offerer_is_the_participant_a_delegated_offer_speaks_for(
    dl: SqliteDataLayer,
) -> None:
    """CM-24-002: the CASE_MANAGER sends it; ``attributedTo`` names the owner."""
    _ledger(
        dl,
        0,
        _OFFER_ID,
        "offer_case_ownership_transfer",
        _T0,
        actor=_MANAGER,
        attributedTo=_OWNER,
    )

    offer = recorded_ownership_offer(dl, _CASE_ID, _OFFER_ID)

    assert offer.offerer_id == _OWNER


@pytest.mark.spec("CM-21-029")
@pytest.mark.spec("CM-21-011")
def test_the_owners_own_offer_is_not_the_recorded_offer(
    dl: SqliteDataLayer,
) -> None:
    """The Owner's own Offer is ledgered under the same semantic type as the
    CASE_MANAGER's (ADR-0199), but it is the proposal: no reader finds it as
    the Offer to answer, close or expire, so an answer naming it names
    nothing."""
    _ledger(
        dl,
        0,
        "urn:offer:owner",
        "offer_case_ownership_transfer",
        _T0,
        actor=_OWNER,
    )

    with pytest.raises(VultronNotFoundError):
        recorded_ownership_offer(dl, _CASE_ID, "urn:offer:owner")
    assert open_ownership_offer(dl, _CASE_ID, _T0) is None


@pytest.mark.spec("CM-02-010")
@pytest.mark.spec("CM-21-029")
def test_an_owner_that_is_the_case_manager_has_its_own_offer_left_out() -> (
    None
):
    """An Owner that is also the CASE_MANAGER sends its own Offer as the
    CASE_MANAGER (ADR-0199), so the ``actor`` does not tell it from the Offer
    made from it; the derived id does (CM-21-028).  Its own Offer is never
    found, and once the Offer made from it is answered none is open."""
    store = SqliteDataLayer("sqlite:///:memory:", actor_id=_MANAGER)
    case = make(
        as_VulnerabilityCase,
        attributed_to=_MANAGER,
        id_=_CASE_ID,
        name="Owner manages its case",
    )
    seed_case_manager_participant(store, case, _MANAGER)
    store.create(case)
    made = ownership_offer_id(_MANAGER, _CASE_ID, _OWNERS_OFFER_ID, _MANAGER)
    # The Owner's own Offer: actor the CASE_MANAGER, no inReplyTo.
    _ledger(
        store,
        0,
        _OWNERS_OFFER_ID,
        "offer_case_ownership_transfer",
        _T0,
        attributedTo="",
        inReplyTo="",
    )
    _ledger(
        store,
        1,
        made,
        "offer_case_ownership_transfer",
        _T0,
        attributedTo=_MANAGER,
        inReplyTo=_OWNERS_OFFER_ID,
    )

    with pytest.raises(VultronNotFoundError):
        recorded_ownership_offer(store, _CASE_ID, _OWNERS_OFFER_ID)
    assert recorded_ownership_offer(store, _CASE_ID, made).offerer_id == (
        _MANAGER
    )
    _ledger(store, 2, "urn:accept:1", "accept_case_ownership_transfer", _T0)
    assert open_ownership_offer(store, _CASE_ID, _T0) is None


def test_a_store_not_holding_the_case_has_no_recorded_offer() -> None:
    """A store that does not hold the case reads no CASE_MANAGER for it,
    so it holds no Offer the CASE_MANAGER made."""
    store = SqliteDataLayer("sqlite:///:memory:", actor_id=_MANAGER)
    _ledger(store, 0, _OFFER_ID, "offer_case_ownership_transfer", _T0)

    assert open_ownership_offer(store, _CASE_ID, _T0) is None
    with pytest.raises(VultronNotFoundError):
        recorded_ownership_offer(store, _CASE_ID, _OFFER_ID)


def test_a_case_naming_no_case_manager_has_no_recorded_offer() -> None:
    """A store whose case names no CASE_MANAGER holds no Offer it made."""
    store = _unmanaged_store()
    _ledger(store, 0, _OFFER_ID, "offer_case_ownership_transfer", _T0)

    assert open_ownership_offer(store, _CASE_ID, _T0) is None


@pytest.mark.spec("CM-21-014")
@pytest.mark.spec("CM-21-015")
@pytest.mark.spec("CM-21-034")
def test_withdrawal_closes_the_offer(dl: SqliteDataLayer) -> None:
    """A withdrawal entry closes the Offer as an answer does (AC-7)."""
    _ledger(dl, 0, _OFFER_ID, "offer_case_ownership_transfer", _T0)
    assert open_ownership_offer(dl, _CASE_ID, _T0) is not None
    _ledger(dl, 1, "urn:undo:1", "undo_case_ownership_transfer", _T0)

    offer = recorded_ownership_offer(dl, _CASE_ID, _OFFER_ID)

    assert offer.answer_id == "urn:undo:1"
    assert offer.closed_by_semantic_type == "undo_case_ownership_transfer"
    assert open_ownership_offer(dl, _CASE_ID, _T0) is None


@pytest.mark.spec("CM-21-014")
@pytest.mark.spec("CM-21-017")
@pytest.mark.spec("CM-21-043")
def test_an_offer_past_its_end_time_is_closed_with_no_entry(
    dl: SqliteDataLayer,
) -> None:
    """The ledgered Offer's own endTime closes it; nothing records the
    expiry (ADR-0152)."""
    _ledger(
        dl,
        0,
        _OFFER_ID,
        "offer_case_ownership_transfer",
        _T0,
        endTime=_T0.isoformat(),
    )

    offer = recorded_ownership_offer(dl, _CASE_ID, _OFFER_ID)

    assert offer.answer_id is None
    assert offer.is_open_at(_T0 - timedelta(seconds=1))
    assert not offer.is_open_at(_T0)
    assert open_ownership_offer(dl, _CASE_ID, _T0 - timedelta(seconds=1))
    assert open_ownership_offer(dl, _CASE_ID, _T0) is None


@pytest.mark.spec("CM-21-014")
@pytest.mark.spec("CM-21-034")
def test_an_answered_offer_is_closed_before_its_end_time(
    dl: SqliteDataLayer,
) -> None:
    _ledger(
        dl,
        0,
        _OFFER_ID,
        "offer_case_ownership_transfer",
        _T0,
        endTime=_T0.isoformat(),
    )
    _ledger(dl, 1, "urn:undo:1", "undo_case_ownership_transfer", _T0)

    offer = recorded_ownership_offer(dl, _CASE_ID, _OFFER_ID)

    assert not offer.is_open_at(_T0 - timedelta(days=1))


@pytest.mark.spec("CM-21-016")
@pytest.mark.spec("CM-21-040")
def test_deadline_is_read_from_the_ledgered_offer_in_utc(
    dl: SqliteDataLayer,
) -> None:
    """The ledgered Offer's endTime is the deadline, in UTC (CS-13-001)."""
    _ledger(
        dl,
        0,
        _OFFER_ID,
        "offer_case_ownership_transfer",
        _T0,
        endTime="2026-10-01T17:00:00+05:00",
    )

    offer = recorded_ownership_offer(dl, _CASE_ID, _OFFER_ID)

    assert offer.end_time == _T0
    assert offer.end_time is not None
    assert offer.end_time.tzinfo == UTC
    assert not offer.is_past_deadline(_T0 - timedelta(seconds=1))
    # The deadline instant itself is too late.
    assert offer.is_past_deadline(_T0)


@pytest.mark.spec("CM-21-016")
@pytest.mark.spec("CM-21-040")
def test_offer_without_a_deadline_never_passes_one(
    dl: SqliteDataLayer,
) -> None:
    _ledger(dl, 0, _OFFER_ID, "offer_case_ownership_transfer", _T0)

    offer = recorded_ownership_offer(dl, _CASE_ID, _OFFER_ID)

    assert offer.end_time is None
    assert not offer.is_past_deadline(_T0 + timedelta(days=365))


@pytest.mark.spec("ASK-03-002")
@pytest.mark.spec("CM-21-016")
def test_ownership_offer_expiry_is_void() -> None:
    """A late answer authorizes nothing: the deadline is binding."""
    from vultron.core.models.protocol_pair import (
        OFFER_CASE_OWNERSHIP_TRANSFER_EXPIRY,
        AskExpiry,
    )

    assert OFFER_CASE_OWNERSHIP_TRANSFER_EXPIRY is AskExpiry.VOID
