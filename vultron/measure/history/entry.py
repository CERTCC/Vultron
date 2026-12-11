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
"""The fields every case event derived from one ledger entry shares.

The derivation reads each entry once into a :class:`LedgerEntryContext`, and
every event that entry records is built from it, so the events of one entry
agree on its log index, times, semantic type and creation label.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import JsonValue

from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.models.public_state_basis import PublicStateBasis
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.history.kinds import CaseEventKind
from vultron.measure.history.model import CaseEvent, GapLabel
from vultron.measure.history.public_state import bases_stated_for
from vultron.measure.ledger import actor_uri, log_index_of, payload_of


@dataclass
class LedgerEntryContext:
    """The fields every event derived from one ledger entry shares."""

    log_index: int
    semantic_type: MessageSemantics
    committed_at: datetime
    claimed_at: datetime | None
    creation: bool
    actor: str | None
    payload: dict[str, Any]
    #: The embargo in force before this entry was read.
    in_force_before: str | None = None

    def event(
        self,
        kind: CaseEventKind,
        *,
        participant: str | None = None,
        gaps: Iterable[GapLabel] = (),
        deadline: datetime | None = None,
        rsvp_deadline: datetime | None = None,
        embargo_id: str | None = None,
        proposer: str | None = None,
        closed_by: str | None = None,
        end_time: datetime | None = None,
        ledger_position: LedgerPosition | None = None,
        replaces_embargo_id: str | None = None,
        exit_cause: dict[str, JsonValue] | None = None,
        bases: Iterable[PublicStateBasis] = (),
        reference_id: str | None = None,
        published_by: str | None = None,
    ) -> CaseEvent:
        """Build the event of *kind* this entry records."""
        labels = set(gaps)
        if self.creation:
            labels.add(GapLabel.SEATED_AT_CREATION)
        return CaseEvent(
            kind=kind,
            participant=participant,
            semantic_type=self.semantic_type,
            log_index=self.log_index,
            committed_at=self.committed_at,
            claimed_at=self.claimed_at,
            gaps=[label for label in GapLabel if label in labels],
            deadline=deadline,
            rsvp_deadline=rsvp_deadline,
            embargo_id=embargo_id,
            proposer=proposer,
            closed_by=closed_by,
            end_time=end_time,
            ledger_position=ledger_position,
            replaces_embargo_id=replaces_embargo_id,
            exit_cause=exit_cause,
            bases=list(bases),
            reference_id=reference_id,
            published_by=published_by,
        )

    def public_state_event(
        self, event: CSEvent, bases: Sequence[PublicStateBasis]
    ) -> CaseEvent:
        """A public-state event: adopted, and out of band for X and A,
        with the bases its case status states for it (CEH-04-021)."""
        gaps = [GapLabel.STAMPED_AT_ADOPTION]
        if event in (CSEvent.X, CSEvent.A):
            gaps.append(GapLabel.REPORTED_OUT_OF_BAND)
        return self.event(
            event, gaps=gaps, bases=bases_stated_for(bases, event)
        )


def creation_end_of(
    entries: list[dict[str, Any]], case_managers: set[str]
) -> int:
    """The log index of the first entry after the creation sequence.

    The creation sequence is the genesis entry and the CASE_MANAGER's own
    entries that follow it without a break: the entries of case initialization
    (CM-14-001) commit before any other actor's activity is ledgered.
    """
    end = 1
    for entry in entries:
        index = log_index_of(entry)
        if index is None or index < end:
            continue
        actor = actor_uri(payload_of(entry).get("actor"))
        if index != end or actor not in case_managers:
            break
        end += 1
    return end
