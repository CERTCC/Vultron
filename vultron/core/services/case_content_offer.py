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

Whether a recorded offer may be admitted is
:mod:`vultron.core.services.content_offer_admission`'s to say.
"""

from dataclasses import dataclass

from vultron.core.models._helpers import _as_id
from vultron.core.models.case_content_offer import (
    CASE_CONTENT_OFFER_KINDS,
    CaseContentOfferKind,
    OfferedContent,
)
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.wire_keys import wire_key
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.sync_helpers.recorded_entries import (
    recorded_entries_for_case,
)
from vultron.errors import (
    VultronNotFoundError,
    VultronValidationError,
    own_record_expected,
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
        record_id: The id of the item, reference or product the offered
            ``Add`` or ``Update`` carries.
        target_id: The id the offered ``Add`` targets, the participant
            record a product joins (CM-36-005); ``None`` for an ``Update``
            and for a target the snapshot does not name.
        answer: The CASE_MANAGER's ``Accept`` or ``Reject`` entry for it, or
            ``None`` while the offer is open.
    """

    offer_id: str
    case_id: str
    offerer_id: str
    kind: CaseContentOfferKind
    record_id: str
    answer: CaseLedgerEntry | None
    target_id: str | None = None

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
        target_id=_offered_target_id(snapshot),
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


def _offered_target_id(snapshot: dict) -> str | None:
    """The id the offered act in *snapshot* targets, if it names one."""
    act = snapshot.get("object")
    return _as_id(act.get("target")) if isinstance(act, dict) else None


def require_offered_record(
    offer: RecordedContentOffer, record: object
) -> OfferedContent:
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


def own_recorded_content_offer(
    dl: CasePersistence, case_id: str, offer_id: str
) -> RecordedContentOffer:
    """:func:`recorded_content_offer` for an offer this actor's run found.

    For a node after the offer was found by an earlier node of the run, or
    after the received offer was committed: a miss here is this actor's own
    fault, not the sender's (#6922).

    Raises:
        VultronOwnRecordMissingError: The ledger no longer holds the offer.
        VultronValidationError: As :func:`recorded_content_offer`.
    """
    with own_record_expected():
        return recorded_content_offer(dl, case_id, offer_id)


__all__ = [
    "RecordedContentOffer",
    "has_offered_record",
    "offer_is_answered",
    "own_recorded_content_offer",
    "recorded_content_offer",
    "require_offered_record",
]
