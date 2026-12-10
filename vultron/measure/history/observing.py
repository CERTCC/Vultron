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
"""Reading the public-state bases a status states, and keeping each one as
an observation (CEH-04-021 to CEH-04-023, ADR-0226)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from pydantic import ValidationError

from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.public_state_basis import PublicStateBasis
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.history.public_state import (
    THREAT_SIGNALS,
    PublicStateObservation,
    bases_stated_for,
)
from vultron.measure.ledger import first_present
from vultron.primitives import validation_problems


class ObservedEntry(Protocol):
    """The ledger entry an observation is read from."""

    @property
    def semantic_type(self) -> MessageSemantics: ...
    @property
    def log_index(self) -> int: ...
    @property
    def committed_at(self) -> datetime: ...
    @property
    def claimed_at(self) -> datetime | None: ...
    @property
    def in_force_before(self) -> str | None: ...
    @property
    def actor(self) -> str | None: ...


def read_bases(
    case_status: Mapping[str, Any],
) -> tuple[list[PublicStateBasis], list[str]]:
    """The public-state bases *case_status* states, as stated, and why each
    other one cannot be read.

    A basis that cannot be read is left out and the others are kept
    (CEH-04-023): a receiver refuses such a basis (RSH-09-014), so a ledger
    holding one is not this codebase's.
    """
    raw = first_present(case_status, "publicStateBasis", "public_state_basis")
    if raw is None:
        return [], []
    if not isinstance(raw, list):
        return [], ["a case status's public-state basis is not a list"]
    bases: list[PublicStateBasis] = []
    problems: list[str] = []
    for position, item in enumerate(raw):
        try:
            bases.append(PublicStateBasis.model_validate(item))
        except ValidationError as exc:
            problems.append(
                f"public-state basis {position} cannot be read: "
                f"{validation_problems(exc, root='basis')}"
            )
    return bases, problems


@dataclass
class ObservationKeeper:
    """Every public-state observation the statuses of one case make."""

    #: Each observation kept, in log-index order (CEH-04-022).
    observations: list[PublicStateObservation] = field(default_factory=list)
    #: The public-state flags each author's statuses have raised so far,
    #: keyed by the participant, or ``None`` for the case's own statuses.
    raised_by: dict[str | None, set[CSEvent]] = field(default_factory=dict)
    #: Each observation kept, by reporter, own account or not, signal and
    #: basis, so a basis restated by the same reporter in the same kind of
    #: status is kept once (CEH-04-022).
    seen: set[tuple[str | None, bool, CSEvent, str]] = field(
        default_factory=set
    )

    def newly_raised(
        self, author: str | None, raised: list[CSEvent]
    ) -> list[CSEvent]:
        """The flags in *raised* that *author*'s statuses had not raised."""
        seen = self.raised_by.setdefault(author, set())
        new = [signal for signal in raised if signal not in seen]
        seen |= set(new)
        return new

    def observe(
        self,
        entry: ObservedEntry,
        reporter: str | None,
        bases: list[PublicStateBasis],
        newly_raised: list[CSEvent],
        *,
        on_case_status: bool = False,
    ) -> None:
        """Keep each basis a status states, and each flag it newly raises
        with none stated, as an observation (CEH-04-022).  A participant
        status is its reporter's own account when the entry's actor is the
        reporter; a case status, *on_case_status*, never is."""
        own_account = not on_case_status and entry.actor == reporter
        for signal in THREAT_SIGNALS:
            stated = bases_stated_for(bases, signal)
            if not stated and signal not in newly_raised:
                continue
            for basis in stated or [None]:
                key = (
                    reporter,
                    own_account,
                    signal,
                    "" if basis is None else basis.model_dump_json(),
                )
                if key in self.seen:
                    continue
                self.seen.add(key)
                self.observations.append(
                    PublicStateObservation(
                        signal=signal,
                        reporter=reporter,
                        own_account=own_account,
                        basis=basis,
                        semantic_type=entry.semantic_type,
                        log_index=entry.log_index,
                        committed_at=entry.committed_at,
                        claimed_at=entry.claimed_at,
                        embargo_id=entry.in_force_before,
                    )
                )

    def observe_case_status(
        self,
        entry: ObservedEntry,
        reporter: str | None,
        bases: list[PublicStateBasis],
        newly_raised: list[CSEvent],
    ) -> None:
        """Keep a case status's observations, as :meth:`observe` does: its
        *reporter* is its author, the CASE_MANAGER, relaying what it
        adopted (RSH-09-018)."""
        self.observe(entry, reporter, bases, newly_raised, on_case_status=True)
