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
still open is the ledger's to say (ASK-02-004).  The entry's snapshot is the
offer verbatim, so the offered record is read back from it in full, as a
replica reads an ``Add`` entry (CLP-07-011).
"""

from dataclasses import dataclass

from pydantic import ValidationError

from vultron.core.models._helpers import (
    _as_id,
    project_wire_snapshot_to_core,
)
from vultron.core.models.case_content_offer import (
    CASE_CONTENT_OFFER_KINDS,
    CaseContentOfferKind,
)
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.vulnerability_item import VulnerabilityItem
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
        record: The item or reference the offered ``Add`` carries, in full.
        answer: The CASE_MANAGER's ``Accept`` or ``Reject`` entry for it, or
            ``None`` while the offer is open.
    """

    offer_id: str
    case_id: str
    offerer_id: str
    kind: CaseContentOfferKind
    record: VulnerabilityItem | CaseReference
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
        VultronValidationError: The recorded offer carries no valid record
            of its kind.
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
        record=_offered_record(kind, snapshot, offer_id),
        answer=answer,
    )


def _offered_record(
    kind: CaseContentOfferKind, snapshot: dict, offer_id: str
) -> VulnerabilityItem | CaseReference:
    """The record the offered ``Add`` in *snapshot* carries, in full.

    Raises:
        VultronValidationError: The ``Add`` carries no inline record, or one
            that is not a valid record of *kind*.
    """
    add = snapshot.get("object")
    data = add.get("object") if isinstance(add, dict) else None
    if not isinstance(data, dict):
        raise VultronValidationError(
            f"content offer '{offer_id}' carries no {kind.label} inline"
        )
    try:
        return kind.record_class.model_validate(
            project_wire_snapshot_to_core(kind.record_class, data)
        )
    except ValidationError as exc:
        raise VultronValidationError(
            f"content offer '{offer_id}' carries no valid {kind.label}: {exc}"
        ) from exc


__all__ = ["RecordedContentOffer", "recorded_content_offer"]
