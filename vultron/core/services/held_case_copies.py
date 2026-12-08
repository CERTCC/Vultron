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

"""Hold a case copy ahead of the replica's chain until the chain reaches it.

A participant's case is the projection of its ledger: it never reflects an
entry the chain does not store (SYNC-16-005).  A copy ahead of the chain is
held instead of adopted: the ``Announce(VulnerabilityCase)`` that carried it
is held as it was received, on its own
:class:`~vultron.core.models.received_activity_record.ReceivedActivityRecord`,
owing a replay (IO-03-009, ADR-0154), and a
:class:`~vultron.core.models.held_case_copy.HeldCaseCopy` row indexes it by
case (SYNC-16-007).  The entries the copy reflects are stored as they arrive,
without their effects (SYNC-16-023); when the chain reaches the copy's
position the held ``Announce`` is replayed through the inbox and adopted then
(SYNC-14-009).

A row whose ``Announce`` no longer owes its replay is not a held copy: the
replay that adopts it releases the body before it runs, and a replay that did
not adopt leaves the row with nothing to replay.  So every read goes through
:func:`held_case_copy`, which answers only for a copy still waiting.

Spec: SYNC-16-005, SYNC-16-006, SYNC-16-007, SYNC-16-023, SYNC-16-025.
"""

import logging

from vultron.core.models._helpers import _as_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.held_case_copy import HeldCaseCopy
from vultron.core.models.received_activity_record import HOLDING_STAGES
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.received_activity import (
    held_received_record,
    sealed_body_of,
)
from vultron.core.services.received_holding import (
    discard_holding,
    hold_for_replay,
    owes_replay,
)
from vultron.errors import VultronWiringError

logger = logging.getLogger(__name__)

_HELD_TYPE = "HeldCaseCopy"


def held_case_copy(dl: CasePersistence, case_id: str) -> HeldCaseCopy | None:
    """The copy of *case_id* *dl* holds until its chain reaches it, if any.

    ``None`` when no copy waits, or the row's ``Announce`` no longer owes its
    replay: then nothing will replay it, so it is no copy to wait on.
    """
    held = dl.read(HeldCaseCopy.build_id(case_id))
    if not isinstance(held, HeldCaseCopy):
        return None
    return held if owes_replay(dl, held.activity_id) else None


def forget_held_case_copy(dl: CasePersistence, case_id: str) -> None:
    """Drop the index row of *case_id*'s held copy, if there is one.

    The adoption calls it, in the transaction that stores the case: the copy
    is the case now, and its body was handed to the replay that adopted it.
    """
    if isinstance(dl.read(HeldCaseCopy.build_id(case_id)), HeldCaseCopy):
        dl.delete(_HELD_TYPE, HeldCaseCopy.build_id(case_id))


def named_record_ids(case: VulnerabilityCase) -> list[str]:
    """The ids of the records *case* names but a copy of it does not carry.

    A copy carries its participants, reports and active embargo inline, and
    names its notes, statuses and other embargoes by id (CM-23-016).
    """
    named = {str(note) for note in case.notes}
    named |= {
        str(i) for ref in case.case_statuses if (i := _as_id(ref)) is not None
    }
    named |= {embargo.id_ for embargo in case.embargo_register}
    named |= {str(v) for v in case.pending_embargo_proposal_index.values()}
    return sorted(named)


def hold_case_copy(
    dl: CasePersistence,
    case_obj: VulnerabilityCase,
    activity_id: str,
    *,
    actor_id: str | None = None,
) -> None:
    """Hold the received ``Announce`` *activity_id* until its chain reaches it.

    Marks the body intake recorded as owing a replay (IO-03-009) and indexes
    it under its case.  A copy already held for the case is dropped, body
    and all: the caller holds only a copy not behind it (SYNC-16-006), and
    one case waits on one copy.  Every read
    and write runs in one transaction.  *actor_id*, the receiving actor,
    names it in the log line only.

    Raises:
        VultronWiringError: When intake recorded no body for *activity_id*
            in holding (CLP-10-017).
    """
    position = case_obj.ledger_position
    with dl.transaction():
        record = held_received_record(dl, activity_id)
        if record is None or record.stage not in HOLDING_STAGES:
            raise VultronWiringError(
                f"Announce(VulnerabilityCase) '{activity_id}' is not in"
                " holding, so there is no received body to hold until the"
                " chain reaches the copy (CLP-10-017, SYNC-16-007)"
            )
        replaced = held_case_copy(dl, case_obj.id_)
        if replaced is not None and replaced.activity_id != activity_id:
            discard_holding(dl, replaced.activity_id)
        hold_for_replay(
            dl,
            activity_id,
            sealed_body_of(record),
            received_at=record.received_at,
        )
        dl.save(
            HeldCaseCopy(
                case_id=case_obj.id_,
                activity_id=activity_id,
                log_index=position.log_index,
                entry_hash=position.entry_hash,
                genesis_hash=case_obj.genesis_hash,
                named_record_ids=named_record_ids(case_obj),
            )
        )
    logger.info(
        "held case copies: holding Announce '%s' of case '%s' at log_index=%d"
        " until the chain reaches it (actor %s%s)",
        activity_id,
        case_obj.id_,
        position.log_index,
        actor_id,
        (
            f"; it replaces the held Announce '{replaced.activity_id}'"
            if replaced is not None and replaced.activity_id != activity_id
            else ""
        ),
    )


def copy_reflects(held: HeldCaseCopy | None, entry: CaseLedgerEntry) -> bool:
    """Whether the *held* copy already reflects *entry*.

    True for an entry before the copy's position, and for the entry at it
    that the position names (SYNC-16-023).  Such an entry is stored without
    its effects: the copy, adopted once the chain reaches it, already holds
    them.
    """
    if held is None:
        return False
    if entry.log_index < held.log_index:
        return True
    return (
        entry.log_index == held.log_index
        and entry.entry_hash == held.entry_hash
    )


def copy_conflicts(held: HeldCaseCopy | None, entry: CaseLedgerEntry) -> bool:
    """Whether *entry* sits at the *held* copy's position with another hash.

    The copy names the entry at its position, so an entry there with another
    hash is from a different chain and is refused (SYNC-16-025): storing it
    would leave the chain naming one entry where the copy names another.
    """
    return (
        held is not None
        and entry.log_index == held.log_index
        and entry.entry_hash != held.entry_hash
    )


def entry_reflected_by_held_copy(
    entry: CaseLedgerEntry, dl: CasePersistence
) -> bool:
    """Whether the copy held for *entry*'s case already reflects *entry*."""
    return copy_reflects(held_case_copy(dl, entry.context), entry)


def entry_conflicts_with_held_copy(
    entry: CaseLedgerEntry, dl: CasePersistence
) -> bool:
    """Whether *entry* conflicts with the copy held for its case."""
    return copy_conflicts(held_case_copy(dl, entry.context), entry)


def entry_ahead_of_held_copy(
    entry: CaseLedgerEntry, dl: CasePersistence
) -> bool:
    """Whether *entry* is past the position of the copy held for its case.

    Such an entry waits for the copy: applied before the copy is adopted, its
    effects would land on a case that does not yet reflect the entries before
    it (SYNC-16-005).
    """
    held = held_case_copy(dl, entry.context)
    return held is not None and entry.log_index > held.log_index


def chain_reached_held_copy(
    dl: CasePersistence, case_id: str, tail_index: int, tail_hash: str
) -> HeldCaseCopy | None:
    """The copy held for *case_id* when the chain's tail is its position."""
    held = held_case_copy(dl, case_id)
    if held is None:
        return None
    if held.log_index != tail_index or held.entry_hash != tail_hash:
        return None
    return held


__all__ = [
    "chain_reached_held_copy",
    "copy_conflicts",
    "copy_reflects",
    "entry_ahead_of_held_copy",
    "entry_conflicts_with_held_copy",
    "entry_reflected_by_held_copy",
    "forget_held_case_copy",
    "held_case_copy",
    "hold_case_copy",
    "named_record_ids",
]
