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
"""What the case history keeps about P, X and A being public (ADR-0226).

:class:`SignalReport` dates the first status that reports each public-state
signal, and :class:`PublicStateObservation` keeps each status's stated basis
for one, side by side with every other (CEH-04-019, CEH-04-022).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import TYPE_CHECKING

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    model_validator,
)

from vultron.core.models._helpers import timestamp_serializer
from vultron.core.models.embargo_termination import ThreatSignal
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.public_state_basis import (
    MadePublicBy,
    MadePublicHow,
    PublicStateBasis,
)
from vultron.core.states.cs_invariants import CSEvent
from vultron.primitives import NonEmptyString

if TYPE_CHECKING:
    from vultron.measure.history.kinds import CaseEventKind


#: The public-state signals a status can report (ADR-0226).
THREAT_SIGNALS: tuple[CSEvent, ...] = (CSEvent.P, CSEvent.X, CSEvent.A)


def is_basis_for(basis: PublicStateBasis, signal: CaseEventKind) -> bool:
    """Whether *basis* explains *signal*: the core names P, X and A as
    :class:`~vultron.core.models.embargo_termination.ThreatSignal`, the
    history as :class:`CSEvent`."""
    return basis.signal.value == signal.value


def bases_stated_for(
    bases: Iterable[PublicStateBasis], signal: CaseEventKind
) -> list[PublicStateBasis]:
    """The bases in *bases* that explain *signal*, in order, as stated.

    Unlike core's ``bases_for``, an empty result stays empty: the history
    records that none was stated (CEH-04-021).
    """
    return [basis for basis in bases if is_basis_for(basis, signal)]


class SignalReport(BaseModel):
    """The first status that reports one public-state signal (ADR-0226).

    It is not an event: the case-level ``P``, ``X`` or ``A`` event is
    stamped when the CASE_MANAGER adopts it (CEH-03-012), while a
    participant's status reporting it is ledgered on receipt, possibly
    earlier.  The embargo-outlive path preference starts its allowance here
    (CEH-08-001).

    Fields:
        signal: ``P``, ``X`` or ``A``.
        participant: The participant whose status reported it; ``None``
            when the first to report it is a case status, as when the
            CASE_MANAGER adopts it with no participant status before.
        semantic_type: The semantic type of the reporting entry.
        log_index: The reporting entry's log index.
        committed_at: Its commit stamp (CEH-03-006).
        claimed_at: The time its activity claims, or ``None``; never a copy
            of the commit stamp (CEH-03-008).
        embargo_id: The embargo in force when the entry was read, or
            ``None`` when none was.
        embargo_end_time: That embargo's end time as the ledger stated it up
            to and including the reporting entry, or ``None`` when no
            embargo was in force or none is stated by then.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    signal: CSEvent
    participant: NonEmptyString | None = None
    semantic_type: MessageSemantics
    log_index: int = Field(ge=0)
    committed_at: datetime
    claimed_at: datetime | None = None
    embargo_id: NonEmptyString | None = None
    embargo_end_time: datetime | None = None

    _serialize_times = timestamp_serializer(
        "committed_at", "claimed_at", "embargo_end_time"
    )

    @model_validator(mode="after")
    def _a_signal_and_its_embargo(self) -> SignalReport:
        problems: list[str] = []
        if self.signal not in THREAT_SIGNALS:
            problems.append(f"{self.signal} is not a public-state signal")
        if self.embargo_id is None and self.embargo_end_time is not None:
            problems.append("an end time needs the embargo it belongs to")
        if problems:
            raise ValueError("; ".join(problems))
        return self


class PublicStateObservation(BaseModel):
    """One status's observation of why P, X or A is public (ADR-0226).

    A basis is its sender's observation of the world, so every one a status
    states is kept, side by side with any other for the same flag
    (RSH-09-016, SDO-03-014); what the observations mean is the reader's
    call, and no rule here attributes the flag to anyone (maintainer,
    #6898).  A status that newly raises a flag, by its author's earlier
    statuses, and states no basis for it is kept too, with ``basis``
    ``None``: a raised flag with no basis reads as made public by an
    unknown party, in a way not known (RSH-09-015, RSH-09-019).
    :attr:`made_public_by` and :attr:`made_public_how` give that reading of
    the "who" and the "how", as stated: only the hindsight grade of a
    participant's own deliberate publication reads them (SHD-09-027,
    ADR-0236), and it judges neither.  The same basis restated by the same
    reporter, in its own account or not, is one observation, kept at its
    first entry.  It is not an
    event (CEH-04-022).

    Fields:
        signal: ``P``, ``X`` or ``A``.
        reporter: The status's author: the participant whose status it is,
            or the case status's ``attributedTo``; ``None`` when a case
            status names none.  "The sender" of a basis is this actor.  A
            case status the CASE_MANAGER adopts relays the reporter's bases,
            with "the sender" written as the reporter's actor id
            (RSH-09-018), so its observation is the reporter's, relayed.
        own_account: Whether it is its reporter's own account: a
            participant status of the reporter's, in an entry the reporter
            sent.  A case status is never one, since its author is the
            CASE_MANAGER whatever it relays, and nor is a status another
            actor sent naming the reporter (CEH-04-022, ADR-0236).
        basis: The basis as stated, or ``None`` when the status raised the
            flag and stated none for it.
        log_index: The entry recording the status.
        semantic_type: That entry's semantic type.
        committed_at: Its commit stamp (CEH-03-006).
        claimed_at: The time its activity claims, or ``None``; never a copy
            of the commit stamp (CEH-03-008).
        embargo_id: The embargo in force before the entry, or ``None`` when
            none was: information already public when an embargo starts
            breaks none.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    signal: CSEvent
    reporter: NonEmptyString | None = None
    own_account: bool
    basis: PublicStateBasis | None = None
    semantic_type: MessageSemantics
    log_index: int = Field(ge=0)
    committed_at: datetime
    claimed_at: datetime | None = None
    embargo_id: NonEmptyString | None = None

    _serialize_times = timestamp_serializer("committed_at", "claimed_at")

    @model_validator(mode="after")
    def _a_signal_and_its_basis(self) -> PublicStateObservation:
        problems: list[str] = []
        if self.signal not in THREAT_SIGNALS:
            problems.append(f"{self.signal} is not a public-state signal")
        elif self.basis is not None and not is_basis_for(
            self.basis, self.signal
        ):
            problems.append(f"a {self.signal} observation has another basis")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def _basis_as_read(self) -> PublicStateBasis:
        """The basis, or for a flag raised with none, the unknown basis it
        reads as (RSH-09-015, RSH-09-019)."""
        if self.basis is not None:
            return self.basis
        return PublicStateBasis.unknown(ThreatSignal(self.signal.value))

    @computed_field
    @property
    def made_public_by(self) -> MadePublicBy | None:
        """Who the observation says made the information public.

        ``None`` for observed attacks, which are observed, not published
        (SDO-03-013); ``UNKNOWN`` for P or X with no basis, or a basis that
        states no "who" (RSH-09-015).
        """
        return self._basis_as_read().read_made_public_by()

    @computed_field
    @property
    def made_public_how(self) -> MadePublicHow | None:
        """How the observation says the information was made public.

        ``None`` for observed attacks (SDO-03-017); ``UNKNOWN`` for P or X
        with no basis, or a basis that states no "how" (RSH-09-019).  As
        stated otherwise, and never judged (ADR-0236).
        """
        return self._basis_as_read().read_made_public_how()
