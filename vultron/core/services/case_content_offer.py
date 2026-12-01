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

"""A content offer as the CASE_MANAGER's ledger records it (CM-34).

Every decision on an offer reads the offer from its ledger entry, the
CASE_MANAGER's record of what arrived: the action an answer authorizes comes
from the ask, never from anything else (ASK-01-004), and whether an offer is
still open is the ledger's to say (ASK-02-004).  The entry names the offer's
sender, its kind and the id of the record it offers; the record itself, in
full, is read from the offer as it was received, through the trigger port
(``held_offered_content``), where the parse edge set aside every key the
record does not define (MV-11, DL-06-007).
"""

from dataclasses import dataclass
from typing import cast

from vultron.core.models._helpers import _as_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_content_offer import (
    CASE_CONTENT_OFFER_KINDS,
    CaseContentOfferKind,
)
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.vulnerability_item import VulnerabilityItem
from vultron.core.models.wire_keys import wire_key
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.case_content import case_lists, listed_item
from vultron.core.services.vulnerability_item_update import (
    item_update_changes,
)
from vultron.core.sync_helpers.recorded_entries import (
    recorded_entries_for_case,
)
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronNotFoundError,
    VultronValidationError,
)
from vultron.primitives import normalise_actor_id

#: The snapshot key an answer names the offer it answers in.
_IN_REPLY_TO = wire_key("in_reply_to")


@dataclass(frozen=True, slots=True)
class RecordedContentOffer:
    """A content offer the case ledger holds, and its answer if it has one.

    Attributes:
        offer_id: The offer's activity id.
        case_id: The case the offer is about.
        offerer_id: The participant that sent it.
        kind: What kind of content it offers.
        record_id: The id of the item or reference the offered ``Add`` or
            ``Update`` carries.
        answer: The CASE_MANAGER's ``Accept`` or ``Reject`` entry for it, or
            ``None`` while the offer is open.
    """

    offer_id: str
    case_id: str
    offerer_id: str
    kind: CaseContentOfferKind
    record_id: str
    answer: CaseLedgerEntry | None

    @property
    def is_open(self) -> bool:
        """Whether the CASE_MANAGER has not answered the offer yet."""
        return self.answer is None


def recorded_content_offer(
    dl: CasePersistence, case_id: str, offer_id: str
) -> RecordedContentOffer:
    """The content offer *offer_id* as *case_id*'s ledger records it.

    Raises:
        VultronNotFoundError: The ledger holds no content offer *offer_id*.
        VultronValidationError: The recorded offer names no sender, or its
            ``Add`` carries no record with an id.
    """
    entries = recorded_entries_for_case(case_id=case_id, dl=dl)
    offer_entry = next(
        (
            entry
            for entry in entries
            if entry.log_object_id == offer_id
            and entry.semantic_type in CASE_CONTENT_OFFER_KINDS
        ),
        None,
    )
    if offer_entry is None:
        raise VultronNotFoundError(
            "case content offer", f"{offer_id} (in case '{case_id}')"
        )
    kind = CASE_CONTENT_OFFER_KINDS[offer_entry.semantic_type]
    snapshot = offer_entry.payload_snapshot
    answer = next(
        (
            entry
            for entry in entries
            if _answers_offer(entry, kind.answers, offer_id)
        ),
        None,
    )
    return RecordedContentOffer(
        offer_id=offer_id,
        case_id=case_id,
        offerer_id=_offerer_id(snapshot, offer_id),
        kind=kind,
        record_id=_offered_record_id(kind, snapshot, offer_id),
        answer=answer,
    )


def offer_is_answered(
    dl: CasePersistence, case_id: str, offer_id: str
) -> bool:
    """Whether *case_id*'s ledger holds the CASE_MANAGER's answer to *offer_id*.

    An offer is decided once (ASK-02-002), so a run that meets an answered
    offer has nothing left to decide; one the ledger does not hold, or
    holds unanswered, is still open.
    """
    answers = frozenset(
        answer
        for kind in CASE_CONTENT_OFFER_KINDS.values()
        for answer in kind.answers
    )
    return any(
        _answers_offer(entry, answers, offer_id)
        for entry in recorded_entries_for_case(case_id=case_id, dl=dl)
    )


def _answers_offer(
    entry: CaseLedgerEntry, answers: frozenset[str], offer_id: str
) -> bool:
    """Whether *entry* is one of *answers*, replying to *offer_id*."""
    return (
        entry.semantic_type in answers
        and _as_id(entry.payload_snapshot.get(_IN_REPLY_TO)) == offer_id
    )


def has_offered_record(
    dl: CasePersistence, case_id: str, sender_id: str, record_id: str
) -> bool:
    """Whether *case_id*'s ledger holds an offer of *record_id* by *sender_id*.

    Tells a sender's repeat of its own offer of a listed record, which is
    ``SKIPPED``, from another sender's offer of it, which is declined so
    that sender is answered (CM-34-004).  Only offers of a new record
    count: an update offer names a record the case lists by design.
    """
    sender = normalise_actor_id(sender_id)
    for entry in recorded_entries_for_case(case_id=case_id, dl=dl):
        kind = CASE_CONTENT_OFFER_KINDS.get(entry.semantic_type)
        if kind is None or kind.updates:
            continue
        snapshot = entry.payload_snapshot
        offer_id = entry.log_object_id
        if (
            _offerer_id(snapshot, offer_id) == sender
            and _offered_record_id(kind, snapshot, offer_id) == record_id
        ):
            return True
    return False


def _offerer_id(snapshot: dict, offer_id: str) -> str:
    """The sender the offer in *snapshot* names, its answer's addressee.

    Raises:
        VultronValidationError: The offer names no sender.
    """
    actor_id = _as_id(snapshot.get("actor"))
    if not actor_id:
        raise VultronValidationError(
            f"content offer '{offer_id}' names no sender to answer"
        )
    return normalise_actor_id(actor_id)


def _offered_record_id(
    kind: CaseContentOfferKind, snapshot: dict, offer_id: str
) -> str:
    """The id of the record the offered act in *snapshot* carries.

    The offered ``Add`` or ``Update`` is the offer's object, and the record
    is that act's object (CM-34-001 to CM-34-003).

    Raises:
        VultronValidationError: The act carries no record with an id.
    """
    add = snapshot.get("object")
    record_id = _as_id(add.get("object")) if isinstance(add, dict) else None
    if not record_id:
        raise VultronValidationError(
            f"content offer '{offer_id}' carries no {kind.label} with an id"
        )
    return record_id


def require_offered_record(
    offer: RecordedContentOffer, record: object
) -> VulnerabilityItem | CaseReference:
    """Check *record*, as the held offer carries it, is the one *offer* names.

    The kind and the record id come from the ledger entry (ASK-01-004); the
    record, in full, from the offer as received.  Both describe one offer,
    so a mismatch is a broken store, never a choice to make.

    Raises:
        VultronValidationError: The record is not of the offer's kind, or
            has another id.
    """
    if not isinstance(record, offer.kind.record_class):
        raise VultronValidationError(
            f"offer '{offer.offer_id}' is recorded as a {offer.kind.label}"
            f" offer, but the held offer carries a {type(record).__name__}"
        )
    if record.id_ != offer.record_id:
        raise VultronValidationError(
            f"offer '{offer.offer_id}' is recorded as offering"
            f" '{offer.record_id}', but the held offer carries '{record.id_}'"
        )
    return record


def holds_item(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
) -> bool:
    """Whether *case* holds the vulnerability item update *offer* changes.

    The case must list the item, inline or by the id of an item the store
    holds (CM-34-008, :func:`listed_item`).
    """
    return listed_item(dl, case, offer.record_id) is not None


def held_item(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
) -> VulnerabilityItem:
    """The vulnerability item *offer* updates, as *case* holds it (CM-34-008).

    An update needs an item to change: one the case does not list would be
    created by a path meant only for changes.

    Raises:
        VultronInvalidStateTransitionError: The case does not hold the item
            (:func:`holds_item`).
    """
    held = listed_item(dl, case, offer.record_id)
    if held is None:
        raise VultronInvalidStateTransitionError(
            f"case '{offer.case_id}' holds no vulnerability item"
            f" '{offer.record_id}' for update offer '{offer.offer_id}'"
            " to change (CM-34-008)"
        )
    return held


def require_admissible(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
    record: VulnerabilityItem | CaseReference,
) -> None:
    """Refuse to admit *offer*, which offers *record*, unless it is admissible.

    An offer of a new record is admissible when the record is new to
    *case*.  A record the case already lists gains the case nothing, and an
    answer would claim a change it did not make.  The offer proposes a new
    record under an id its sender chose, so an id that already names an
    object this store holds is not new either: admitting it would list that
    object while the ledger records the offered one.

    An update is admissible when the case holds the item (CM-34-008) and
    the update changes it (CM-34-007, CM-34-011): one the item already
    reflects would commit an entry that changes nothing.

    Every admission asks this, the trigger's and an automatic one alike
    (CM-34-005, CM-34-010).

    Raises:
        VultronValidationError: *record* is not the record *offer* names.
        VultronInvalidStateTransitionError: The offer is not admissible.
    """
    require_offered_record(offer, record)
    if offer.kind.updates:
        held = held_item(dl, case, offer)
        if not item_update_changes(held, cast(VulnerabilityItem, record)):
            raise VultronInvalidStateTransitionError(
                f"vulnerability item '{offer.record_id}' already holds every"
                f" value update offer '{offer.offer_id}' supplies"
            )
        return
    if case_lists(case, offer.kind.list_field, offer.record_id):
        raise VultronInvalidStateTransitionError(
            f"case '{offer.case_id}' already lists {offer.kind.label}"
            f" '{offer.record_id}' that offer '{offer.offer_id}' proposes"
        )
    if dl.read(offer.record_id) is not None:
        raise VultronInvalidStateTransitionError(
            f"offer '{offer.offer_id}' proposes {offer.kind.label}"
            f" '{offer.record_id}', an id that already names an object"
            " this CASE_MANAGER holds"
        )


__all__ = [
    "RecordedContentOffer",
    "has_offered_record",
    "held_item",
    "holds_item",
    "offer_is_answered",
    "recorded_content_offer",
    "require_admissible",
    "require_offered_record",
]
