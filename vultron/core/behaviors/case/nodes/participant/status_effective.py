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

"""The CS dimension values a participant-status write persists (SM-09-003).

Split from :mod:`~vultron.core.behaviors.case.nodes.participant.status`
(BTND-07-004): :func:`effective_states` is the single derivation of the
values :class:`~vultron.core.behaviors.case.nodes.participant.status
.CreateParticipantStatusNode` builds its snapshot from, so validation and
persistence cannot disagree about them.
"""

from typing import NamedTuple

from vultron.core.behaviors.case.nodes.participant.common import (
    ParticipantTransitionContext,
)
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf, is_pxa_public_aware

__all__ = ["EffectiveStates", "effective_states"]


class EffectiveStates(NamedTuple):
    """The CS dimension values a status write persists.

    Each is the requested value when one was asserted and the participant's
    current value otherwise, with the SM-09-003 promotions applied.  The
    promotions run *after* validation deliberately — they are a forced
    correction at the write boundary, not something the caller asked for — so
    ``vf`` and ``pxa`` can differ from what the evaluator saw.  ``d`` is never
    promoted, and this is the single derivation of it, so validation and
    persistence cannot disagree about the deployer path.
    """

    vf: CS_vf | None
    d: CS_d | None
    pxa: CS_pxa


def _apply_ac1_promotions(
    eff_vf: CS_vf | None,
    eff_pxa: CS_pxa,
    *,
    pxa_requested: bool,
) -> tuple[CS_vf | None, CS_pxa]:
    """Apply SM-09-003 pX→PX and vP→VP promotions to the actor's own state.

    Only a write that asserts a PXA value (*pxa_requested*) is promoted.
    """
    if not pxa_requested:
        return eff_vf, eff_pxa
    if eff_pxa is CS_pxa.pXa:
        eff_pxa = CS_pxa.PXa
    elif eff_pxa is CS_pxa.pXA:
        eff_pxa = CS_pxa.PXA
    if eff_vf is CS_vf.vf and is_pxa_public_aware(eff_pxa):
        eff_vf = CS_vf.Vf
    return eff_vf, eff_pxa


def effective_states(
    context: ParticipantTransitionContext,
    *,
    vf_state: CS_vf | None,
    d_state: CS_d | None,
    pxa_state: CS_pxa | None,
) -> EffectiveStates:
    """Return the post-promotion CS dimension values to persist."""
    eff_vf = vf_state if vf_state is not None else context.current_vf
    eff_d = d_state if d_state is not None else context.current_d
    eff_pxa = pxa_state if pxa_state is not None else context.current_pxa
    # AC-1: pX → PX and vP → VP forced promotions (SM-09-003)
    eff_vf, eff_pxa = _apply_ac1_promotions(
        eff_vf, eff_pxa, pxa_requested=pxa_state is not None
    )
    return EffectiveStates(vf=eff_vf, d=eff_d, pxa=eff_pxa)
