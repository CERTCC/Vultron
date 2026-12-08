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
"""One embargo breach of the case, with its perspectives (ADR-0226)."""

from __future__ import annotations

from datetime import datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    model_validator,
)

from vultron.core.models._helpers import timestamp_serializer
from vultron.core.models.case_reference import CaseReference
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.history import PublicStateObservation
from vultron.primitives import NonEmptyString

#: The signals that break an embargo: each makes the information public, so
#: the embargo has nothing left to protect (VP-09-001).  Observed attacks do
#: not (VP-09-003).
BREACH_SIGNALS: tuple[CSEvent, ...] = (CSEvent.P, CSEvent.X)


class EmbargoBreach(BaseModel):
    """One embargo that public awareness or a public exploit reached while
    it was in force (ADR-0226).

    A breach belongs to the case, never to a participant.  "I posted it"
    and "I saw it posted" are perspectives on one breach, not two
    breaches, and no participant is counted against (maintainer,
    2026-12-08, #6898).  So the record holds what happened, the evidence,
    and what each status said about it, side by side.

    A revision continues the embargo it replaces, so an embargo revised
    while the signal stood is one breach.

    Fields:
        embargo_id: The embargo in force at the first report.
        signals: ``P``, ``X`` or both, in that order: the signals the case
            first observed while the embargo was in force.  A signal public
            before the embargo started is not one of them, though its
            observations during the embargo are perspectives.
        first_reported_at: The commit stamp of the first perspective of
            one of the signals (CEH-03-006): the first report.
        first_log_index: That entry's log index.
        perspectives: Every observation of P or X received while the
            embargo was in force, in log-index order, each with its
            reporter and its basis as stated, or none (CEH-08-008).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    embargo_id: NonEmptyString
    signals: list[CSEvent] = Field(min_length=1)
    first_reported_at: datetime
    first_log_index: int = Field(ge=0)
    perspectives: list[PublicStateObservation] = Field(min_length=1)

    _serialize_times = timestamp_serializer("first_reported_at")

    @model_validator(mode="after")
    def _signals_match_perspectives(self) -> EmbargoBreach:
        problems: list[str] = []
        reported = [p.signal for p in self.perspectives]
        if any(s not in BREACH_SIGNALS for s in reported):
            problems.append("a perspective is of P or X only")
        if any(p.embargo_id is None for p in self.perspectives):
            problems.append("a perspective names the embargo then in force")
        if self.signals != [s for s in BREACH_SIGNALS if s in self.signals]:
            problems.append("the signals are P, X or both, in that order")
        if not set(self.signals) <= set(reported):
            problems.append("each signal has a perspective")
        first = next(
            (p for p in self.perspectives if p.signal in self.signals), None
        )
        if first is not None and (first.log_index, first.committed_at) != (
            self.first_log_index,
            self.first_reported_at,
        ):
            problems.append(
                "the first report is the first perspective of its signals"
            )
        if first is not None and first.embargo_id != self.embargo_id:
            problems.append(
                "the embargo is the one in force at the first report"
            )
        indices = [p.log_index for p in self.perspectives]
        if indices != sorted(indices):
            problems.append("the perspectives are in log-index order")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    @computed_field
    @property
    def evidence(self) -> list[CaseReference]:
        """Every evidence reference the perspectives' bases carry, in
        order, each link once."""
        seen: set[str] = set()
        out: list[CaseReference] = []
        for perspective in self.perspectives:
            if perspective.basis is None:
                continue
            for reference in perspective.basis.evidence:
                if reference.url.href not in seen:
                    seen.add(reference.url.href)
                    out.append(reference)
        return out
