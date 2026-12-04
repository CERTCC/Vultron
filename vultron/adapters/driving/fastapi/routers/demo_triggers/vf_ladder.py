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
"""The VF steps the ``notify-fix-ready`` demo verb still sends (#5125).

The verb reads the actor's current ``vf`` to decide how many trigger runs to
make, one per step, so the read happens here at the edge, before any run:
a trigger use case reads no store before its tree runs (BT-25-009).
"""

from vultron.core.behaviors.case.nodes.participant import (
    resolve_participant_state_from_dl,
)
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.states.cs import CS_vf
from vultron.core.use_cases.triggers._helpers import (
    resolve_actor,
    resolve_case,
)
from vultron.errors import VultronNotFoundError


def vf_steps_to(
    dl: CasePersistence, *, actor_id: str, case_id: str, target: CS_vf
) -> list[CS_vf]:
    """The VF steps *actor_id* still takes to reach *target*, in order.

    Each step is one adjacent move on the ``vf → Vf → VF`` ladder, measured
    from the actor's current ``vf`` in *dl*, so a step the actor has already
    taken is not sent again as a no-change confirmation (#5125).  The list
    never starts with ``vf``, the ladder's initial state, and is empty when
    the actor is already at or past *target*.

    An actor, case or participant record *dl* does not hold gets the whole
    ladder: the trigger that sends the first step is the one that refuses it
    and says why, as it does for any other request (ADR-0087).

    Raises:
        VultronValidationError: the actor's latest status is not core-shaped
            (ARCH-15-001).
    """
    ladder = list(CS_vf)
    current_vf: CS_vf | None = None
    try:
        actor = resolve_actor(actor_id, dl)
        case = resolve_case(case_id, dl)
    except VultronNotFoundError:
        actor = case = None
    participant_id = (
        case.actor_participant_index.get(actor.id_)
        if actor is not None and case is not None
        else None
    )
    if participant_id is not None:
        current_vf = resolve_participant_state_from_dl(dl, participant_id)[1]
    # A participant with no ``vf`` has no step to leave; its first is ``Vf``.
    start = ladder.index(current_vf if current_vf is not None else CS_vf.vf)
    return ladder[start + 1 : ladder.index(target) + 1]


__all__ = ["vf_steps_to"]
