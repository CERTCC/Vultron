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

from vultron.core.models._helpers import _as_id
from vultron.core.models.case_content_offer import (
    CASE_CONTENT_OFFER_KINDS,
    CaseContentOfferKind,
)
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.wire_keys import wire_key
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.sync_helpers.recorded_entries import (
    recorded_entries_for_case,
)
from vultron.errors import VultronNotFoundError, VultronValidationError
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
        record_id: The id of the item or reference the offered ``Add``
            carries.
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
        VultronValidationError: The recorded offer's ``Add`` carries no
            record with an id.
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
            if entry.semantic_type in kind.answers
            and _as_id(entry.payload_snapshot.get(_IN_REPLY_TO)) == offer_id
        ),
        None,
    )
    return RecordedContentOffer(
        offer_id=offer_id,
        case_id=case_id,
        offerer_id=normalise_actor_id(_as_id(snapshot.get("actor")) or ""),
        kind=kind,
        record_id=_offered_record_id(kind, snapshot, offer_id),
        answer=answer,
    )


def _offered_record_id(
    kind: CaseContentOfferKind, snapshot: dict, offer_id: str
) -> str:
    """The id of the record the offered ``Add`` in *snapshot* carries.

    Raises:
        VultronValidationError: The ``Add`` carries no record with an id.
    """
    add = snapshot.get("object")
    record_id = _as_id(add.get("object")) if isinstance(add, dict) else None
    if not record_id:
        raise VultronValidationError(
            f"content offer '{offer_id}' carries no {kind.label} with an id"
        )
    return record_id


__all__ = ["RecordedContentOffer", "recorded_content_offer"]
