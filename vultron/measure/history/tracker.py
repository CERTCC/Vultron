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
"""What the case event history walk has reached for each participant.

A :class:`ParticipantTracker` holds one participant's states and roles as the
ledger's entries leave them; :func:`reached_state` turns the walk's trackers
into the :class:`~vultron.measure.history.reached.ReachedState` it reports
after each entry.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Protocol

from vultron.core.states.cs import CS_d, CS_vf
from vultron.core.states.rm import RM
from vultron.measure.history.flags import D_FLAGS, VF_FLAGS, pxa_of, spelled
from vultron.measure.history.kinds import CaseEventKind
from vultron.measure.history.reached import (
    ParticipantRoles,
    ReachedParticipant,
    ReachedState,
)
from vultron.measure.history.register import RebuiltRegister


@dataclass
class ParticipantTracker:
    """What the history has reached for one participant."""

    actor: str
    rm: RM = RM.START
    vf: tuple[bool, ...] = (False, False)
    d: tuple[bool, ...] = (False,)
    roles: set[str] = field(default_factory=set)
    #: The case roles the latest record stating them names; ``None`` until
    #: one does.  Unlike *roles* it drops a role the participant gave up,
    #: as the Case Owner role is on an ownership transfer.
    case_roles: set[str] | None = None
    joined: bool = True
    #: Events recorded while inert, emitted when the participant joins.
    held: list[CaseEventKind] = field(default_factory=list)

    @property
    def current_roles(self) -> set[str]:
        """Its case roles as the latest record stating them names, or every
        role its records name when none does."""
        return self.roles if self.case_roles is None else self.case_roles


def reached_state(
    trackers: Iterable[ParticipantTracker],
    pxa: tuple[bool, ...],
    register: RebuiltRegister,
) -> ReachedState:
    """What the walk has reached: each participant's *trackers*, the case's
    *pxa* flags and the rebuilt embargo *register*."""
    return ReachedState(
        participants=[
            ReachedParticipant(
                participant=tracker.actor,
                rm=tracker.rm,
                vf=CS_vf(spelled(tracker.vf, VF_FLAGS)),
                d=CS_d(spelled(tracker.d, D_FLAGS)),
                roles=tuple(sorted(tracker.current_roles)),
                joined=tracker.joined,
            )
            for tracker in trackers
        ],
        pxa=pxa_of(pxa),
        embargo_register=dict(register.statuses),
    )


class WalkState(Protocol):
    """What the walk holds after a row: its trackers, flags and register."""

    @property
    def participants(self) -> Mapping[str, ParticipantTracker]: ...

    @property
    def pxa(self) -> tuple[bool, ...]: ...

    @property
    def register(self) -> RebuiltRegister: ...


@dataclass
class StepRecorder:
    """The states the walk reached after each ledger row, and each change of
    a participant's roles or joined flag among them (CEH-04-028)."""

    steps: list[ReachedState] = field(default_factory=list)
    roles: list[ParticipantRoles] = field(default_factory=list)
    _held: dict[str, tuple[tuple[str, ...], bool]] = field(
        default_factory=dict
    )

    def record(self, log_index: int, walk: WalkState) -> None:
        """Keep what *walk* reached after the row at *log_index*."""
        state = reached_state(
            walk.participants.values(), walk.pxa, walk.register
        )
        self.steps.append(state)
        for reached in state.participants:
            held = (reached.roles, reached.joined)
            if self._held.get(reached.participant) == held:
                continue
            self._held[reached.participant] = held
            self.roles.append(
                ParticipantRoles(
                    participant=reached.participant,
                    log_index=log_index,
                    roles=reached.roles,
                    joined=reached.joined,
                )
            )
