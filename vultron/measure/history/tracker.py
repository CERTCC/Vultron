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

from collections.abc import Iterable
from dataclasses import dataclass, field

from vultron.core.states.cs import CS_d, CS_vf
from vultron.core.states.rm import RM
from vultron.measure.history.flags import D_FLAGS, VF_FLAGS, pxa_of, spelled
from vultron.measure.history.kinds import CaseEventKind
from vultron.measure.history.reached import ReachedParticipant, ReachedState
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
