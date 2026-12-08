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

"""Judge a received case copy by the ledger position it names (SYNC-16-006).

Each case stores the ledger position its case file is a projection of, and
the position travels with the case on its wire form (SYNC-16-018).  A replica
compares the copy's position with its own before it adopts or holds anything:

- it holds a different entry at the position's index, or holds a copy that
  names another entry there: the chains conflict, and no copy repairs that;
- it is already past the position, or already holds a copy at or past it:
  the copy is stale, and adopting it would drop the effects of the entries
  it holds past it;
- otherwise the copy is current.

The replica's own position is its chain's tail.  Its case is never ahead of
its chain (SYNC-16-005): a current copy ahead of the chain is held until the
chain reaches it (:mod:`~vultron.core.services.held_case_copies`), and the
entries it reflects are stored without their effects as they arrive
(SYNC-16-023), so the chain may run ahead of the case while the copy waits,
never behind it.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from pydantic import ValidationError

from vultron.core.models._helpers import project_wire_snapshot_to_core
from vultron.core.models.base import CoreObject
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_naming import CASE_NAMING_ACTIVITY_TYPES
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.ledger_position import (
    EMPTY_LEDGER_LOG_INDEX,
    LedgerPosition,
)
from vultron.core.models.note import VultronNote
from vultron.core.models.type_terms import (
    first_named,
    names_type,
    type_terms,
)
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.held_case_copies import (
    entry_conflicts_with_held_copy,
    held_case_copy,
)
from vultron.core.sync_helpers import recorded_entries_for_case

logger = logging.getLogger(__name__)


class CaseCopyVerdict(StrEnum):
    """What a replica holding the case does with a copy (SYNC-16-006)."""

    CURRENT = "current"
    STALE = "stale"
    CONFLICT = "conflict"


@dataclass(frozen=True)
class CaseCopyJudgement:
    """A copy's verdict, the replica's chain tail, and why."""

    verdict: CaseCopyVerdict
    #: The last entry the replica's own chain stores, or ``None`` when it
    #: stores none for the case.
    chain_tail: CaseLedgerEntry | None
    reason: str

    @property
    def chain_index(self) -> int:
        """``log_index`` of the chain tail, ``-1`` for an empty chain."""
        if self.chain_tail is None:
            return EMPTY_LEDGER_LOG_INDEX
        return self.chain_tail.log_index


def _stored_entries(
    case_id: str, dl: CasePersistence
) -> dict[int, CaseLedgerEntry]:
    return {
        entry.log_index: entry
        for entry in recorded_entries_for_case(case_id=case_id, dl=dl)
    }


def judge_case_copy(
    case_id: str, position: LedgerPosition, dl: CasePersistence
) -> CaseCopyJudgement:
    """Judge a copy of *case_id* at *position*, against *dl*'s own position.

    A conflict is checked first: a replica already past the position that
    holds a different entry at its index disagrees with the copy's chain, not
    only with its age, and that is the fault to report (SYNC-16-006).  A copy
    the replica already holds, waiting for its chain, counts as well: one that
    names another entry at the same index conflicts with it, and one behind
    it is stale, since the replica keeps one copy per case and keeps the
    newer (SYNC-16-007).  A copy at the held copy's own position is current:
    it replaces the held one and asks for the backfill again, under the same
    request id, so a lost backfill request is re-sent when the CASE_MANAGER
    sends its copy again.

    Reads only *dl*.
    """
    entries = _stored_entries(case_id, dl)
    chain_tail = entries[max(entries)] if entries else None
    chain_index = (
        chain_tail.log_index if chain_tail else EMPTY_LEDGER_LOG_INDEX
    )
    case = dl.read_case(case_id)
    held_at = case.ledger_position if case is not None else None
    # The case is never ahead of the chain (SYNC-16-005), so the chain's tail
    # is the replica's own position; reading the case's as well is defence in
    # depth against a write that broke that, never a second rule.
    own_index = max(
        chain_index,
        held_at.log_index if held_at else EMPTY_LEDGER_LOG_INDEX,
    )
    waiting = held_case_copy(dl, case_id)

    held_hash: str | None = None
    if position.log_index == EMPTY_LEDGER_LOG_INDEX:
        held_hash = case.genesis_hash if case is not None else None
    elif position.log_index in entries:
        held_hash = entries[position.log_index].entry_hash
    elif held_at is not None and held_at.log_index == position.log_index:
        held_hash = held_at.entry_hash
    elif waiting is not None and waiting.log_index == position.log_index:
        held_hash = waiting.entry_hash

    def judged(verdict: CaseCopyVerdict, reason: str) -> CaseCopyJudgement:
        return CaseCopyJudgement(
            verdict=verdict, chain_tail=chain_tail, reason=reason
        )

    if held_hash is not None and held_hash != position.entry_hash:
        return judged(
            CaseCopyVerdict.CONFLICT,
            f"the copy names entry {position.log_index} as"
            f" {position.entry_hash:.16}…"
            f" but this replica holds {held_hash:.16}… there: the chains"
            " conflict (SYNC-16-006)",
        )
    if own_index > position.log_index:
        return judged(
            CaseCopyVerdict.STALE,
            f"the copy reflects entry {position.log_index} and this replica"
            f" is already at {own_index}: the copy is stale (SYNC-16-006)",
        )
    if waiting is not None and waiting.log_index > position.log_index:
        return judged(
            CaseCopyVerdict.STALE,
            f"the copy reflects entry {position.log_index} and this replica"
            f" already holds a newer copy at {waiting.log_index} until its chain"
            " reaches it: the copy is stale (SYNC-16-006, SYNC-16-007)",
        )
    return judged(
        CaseCopyVerdict.CURRENT,
        f"the copy reflects entry {position.log_index} and this replica is"
        f" at {own_index} (SYNC-16-006)",
    )


def entry_conflicts_with_case_position(
    entry: CaseLedgerEntry, dl: CasePersistence
) -> bool:
    """Whether *entry* sits at a position this replica names, with another hash.

    Its case's ``ledger_position`` names the entry its case file reflects
    (SYNC-16-005), and a copy it holds until its chain reaches it names the
    entry at the copy's position.  An entry at either index whose hash
    differs belongs to a different chain, so it is refused, never stored or
    applied (SYNC-16-025): storing it would leave the chain naming one entry
    at the index and the case, or the copy it is about to adopt, another.
    The entries before the position carry no hash the copy names, so a
    divergence among them shows here, when the chain reaches the position.
    """
    if entry_conflicts_with_held_copy(entry, dl):
        return True
    case = dl.read_case(entry.context)
    if case is None:
        return False
    position = case.ledger_position
    return (
        entry.log_index == position.log_index
        and entry.entry_hash != position.entry_hash
    )


def entry_skips_case_position(
    entry: CaseLedgerEntry, dl: CasePersistence
) -> bool:
    """Whether *entry* would apply to a case that lacks the entries before it.

    The case is the projection of its ledger (SYNC-16-005): with no copy
    waiting for the chain, the entry the case applies next follows its own
    position.  An entry further on extends a chain that stores entries the
    case never incorporated, so applying it would move the position past
    effects that never ran.  No protocol path leaves a replica there; a held
    copy whose replay did not adopt it would, so this is defence in depth.
    ``False`` while a copy waits, which owns the entries the case lacks, and
    for a replica that holds no case yet.
    """
    if held_case_copy(dl, entry.context) is not None:
        return False
    case = dl.read_case(entry.context)
    if case is None:
        return False
    return entry.log_index > case.ledger_position.log_index + 1


_CASE_TYPE: frozenset[str] = frozenset({"VulnerabilityCase"})

#: The record types a case copy names by id but does not carry, by wire
#: ``type``: an entry that creates one is the only way a replica holds it.
_NAMED_RECORD_TYPES: dict[str, type[CoreObject]] = {
    "Note": VultronNote,
    "CaseStatus": CaseStatus,
    "EmbargoEvent": EmbargoEvent,
}


def _names_its_case(value: dict[str, Any], key: str, child: object) -> bool:
    """Whether *child*, *value*'s ``object``, is a case the act only names.

    Such an act's case is its typed reference (ADR-0165).  One from another
    sender may still carry a full case, which is that sender's copy, never
    the CASE_MANAGER's, so nothing is copied out of it.
    """
    return (
        key in ("object", "object_")
        and names_type(value.get("type"), CASE_NAMING_ACTIVITY_TYPES)
        and isinstance(child, dict)
        and names_type(child.get("type"), _CASE_TYPE)
    )


def _snapshot_objects(value: object) -> Iterator[dict[str, Any]]:
    """Every object dict, with an id and a type, inside *value*.

    The case an act only names is not descended into
    (:func:`_names_its_case`).  A ``type`` may be a list, kept as received
    (VM-08-002, ADR-0196).
    """
    if isinstance(value, dict):
        if isinstance(value.get("id"), str) and type_terms(value.get("type")):
            yield value
        for key, child in value.items():
            if _names_its_case(value, key, child):
                continue
            yield from _snapshot_objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from _snapshot_objects(child)


def records_a_reflected_entry_adds(
    entry: CaseLedgerEntry, dl: CasePersistence
) -> list[CoreObject]:
    """The records *entry* carries that the held copy names and *dl* lacks.

    A case copy carries its participants, reports and active embargo
    inline, but names its notes, statuses and other embargoes by id.  An
    entry the held copy reflects is stored without its effects
    (SYNC-16-023), so the records it carries would otherwise never reach the
    replica, and the replica would end short of where seed-plus-replay
    leaves it (ADR-0142).  Copying each one, unchanged, is the copy model
    (CM-23-016): nothing is minted, no clock is read and the case file is
    not touched.

    An object the copy does not name, such as a note removed later, is left
    out; one that does not validate as its type is left out with a WARNING.
    """
    held = held_case_copy(dl, entry.context)
    if held is None:
        return []
    named = set(held.named_record_ids)
    found: dict[str, CoreObject] = {}
    for data in _snapshot_objects(entry.payload_snapshot):
        record_id = data["id"]
        named_type = first_named(data["type"], _NAMED_RECORD_TYPES)
        cls = _NAMED_RECORD_TYPES.get(named_type) if named_type else None
        if (
            cls is None
            or record_id not in named
            or record_id in found
            or dl.read(record_id) is not None
        ):
            continue
        try:
            found[record_id] = cls.model_validate(
                project_wire_snapshot_to_core(
                    cls, {**data, "type": named_type}
                )
            )
        except ValidationError as exc:
            logger.warning(
                "entry '%s' carries %s '%s' that does not validate, so the"
                " replica cannot store it: %s",
                entry.id_,
                named_type,
                record_id,
                exc,
            )
    return list(found.values())


__all__ = [
    "CaseCopyJudgement",
    "CaseCopyVerdict",
    "entry_conflicts_with_case_position",
    "entry_skips_case_position",
    "judge_case_copy",
    "records_a_reflected_entry_adds",
]
