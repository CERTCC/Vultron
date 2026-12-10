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
"""Keeping the first status that reports each public-state signal
(CEH-04-019, ADR-0226)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.history.entry import LedgerEntryContext
from vultron.measure.history.flags import PXA_FLAGS, read_flags
from vultron.measure.history.public_state import THREAT_SIGNALS, SignalReport
from vultron.measure.ledger import Dimension, dimension_state


@dataclass
class SignalReportKeeper:
    """The first status reporting each public-state signal, as the walk
    reads them."""

    #: The first status reporting each public-state signal.
    reports: dict[CSEvent, SignalReport] = field(default_factory=dict)
    #: The signals the entry being read reports first, with the participant
    #: whose status reports each; :meth:`keep` dates them.
    pending: dict[CSEvent, str | None] = field(default_factory=dict)

    def report(
        self, participant: str | None, case_status: Mapping[str, Any]
    ) -> tuple[list[CSEvent], str | None]:
        """The flags *case_status* raises, each held for :meth:`keep` when
        no status reported it before, and the problem of an unreadable
        spelling.

        A participant's status reports the signals its case status raises,
        and is ledgered on receipt; a case status reports them too, so a
        case that adopts a signal no participant reported starts there
        (ADR-0226).  An unreadable spelling reports nothing.  Its problem is
        named only for a participant status, since nothing else reads a
        case status embedded in one; a case status's own reading reports
        its own.
        """
        raw = dimension_state([dict(case_status)], Dimension.PXA)
        if raw is None:
            return [], None
        named = read_flags(raw, PXA_FLAGS)
        if named is None:
            if participant is None:
                return [], None
            return [], (
                f"a participant status reports an unreadable "
                f"{Dimension.PXA.value} state {raw!r}"
            )
        raised = [
            signal
            for (_, signal), on in zip(PXA_FLAGS, named, strict=True)
            if on
        ]
        for signal in raised:
            if signal not in self.reports:
                self.pending.setdefault(signal, participant)
        return raised, None

    def keep(
        self,
        context: LedgerEntryContext,
        embargo_id: str | None,
        embargo_end_time: datetime | None,
    ) -> None:
        """Date the signals the entry reports first, with the embargo then
        in force and its end time (CEH-04-019)."""
        for signal, participant in self.pending.items():
            self.reports[signal] = SignalReport(
                signal=signal,
                participant=participant,
                semantic_type=context.semantic_type,
                log_index=context.log_index,
                committed_at=context.committed_at,
                claimed_at=context.claimed_at,
                embargo_id=embargo_id,
                embargo_end_time=embargo_end_time,
            )
        self.pending.clear()

    def first_reports(self) -> list[SignalReport]:
        """The kept reports, in signal order."""
        return [
            self.reports[signal]
            for signal in THREAT_SIGNALS
            if signal in self.reports
        ]
