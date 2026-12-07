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

"""Use case for querying CVD action rules for an actor in a case.

Implements CM-07-002, CM-07-003, AR-07-001, AR-07-002.
"""

from typing import cast

from pydantic import BaseModel

from vultron.core.case_states.patterns.potential_actions import (
    action as get_actions,
)
from vultron.core.models.case import VulnerabilityCase, has_case_statuses
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.use_case_result import UseCaseResult
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.scoring.utils import enum2title
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.core.use_cases._helpers import (
    resolve_case_participant_id_for_actor,
)
from vultron.core.use_cases.triggers._helpers import resolve_case
from vultron.errors import (
    VultronNotFoundError,
    VultronOwnRecordMissingError,
    VultronValidationError,
)


class ActionRulesRequest(BaseModel):
    """Request model for GetActionRulesUseCase."""

    case_id: str
    actor_id: str


class ActionRule(BaseModel):
    """One CVD action valid in the participant's current case state."""

    name: str
    description: str


class ActionRulesResult(UseCaseResult):
    """Typed result of ``GetActionRulesUseCase`` (UCORG-05-001, -005).

    Field names are the keys of the ``GET .../action-rules`` response body,
    which the router produces with ``model_dump(mode="json")``.
    """

    participant_id: str
    participant_actor_id: str
    case_id: str
    role: list[str]
    rm_state: str
    em_state: str
    vf_state: str
    d_state: str
    pxa_state: str
    cs_state: str
    actions: list[ActionRule]


def _resolve_participant_id_from_actor(
    case: VulnerabilityCase, actor_id: str, dl: CasePersistence
) -> str:
    """Resolve a case-scoped participant ID from an actor ID."""
    participant_id = resolve_case_participant_id_for_actor(case, actor_id, dl)
    if participant_id is None:
        raise VultronNotFoundError("CaseParticipant", actor_id)
    return participant_id


class GetActionRulesUseCase:
    """Return valid CVD actions for an actor's participant record in a case.

    Resolves the selected VulnerabilityCase, finds the actor's matching
    CaseParticipant, reads their current RM/VFD state (from the latest
    ParticipantStatus) and the case EM/PXA state (from the current
    CaseStatus), then returns the set of valid CVD actions for the
    resulting combined case-state string together with the full state
    context.

    Implements: CM-07-002, CM-07-003, AR-07-001, AR-07-002.
    """

    def __init__(
        self, dl: CasePersistence, request: ActionRulesRequest
    ) -> None:
        self._dl = dl
        self._request = request

    def execute(self) -> ActionRulesResult:
        dl = self._dl
        case_id = self._request.case_id
        actor_id = self._request.actor_id

        # 1. Resolve the VulnerabilityCase
        case = resolve_case(case_id, dl)

        # 2. Resolve the actor's CaseParticipant in the selected case.
        participant_id = _resolve_participant_id_from_actor(case, actor_id, dl)

        participant = cast(CaseParticipant | None, dl.read(participant_id))
        if participant is None:
            raise VultronOwnRecordMissingError(
                "CaseParticipant", participant_id
            )
        participant_actor_id = (
            participant.attributed_to
            if isinstance(participant.attributed_to, str)
            else getattr(participant.attributed_to, "id_", None)
        )
        if participant_actor_id is None:
            raise VultronValidationError(
                f"CaseParticipant {participant_id} has no associated actor."
            )

        # 3. Get per-participant states from the latest ParticipantStatus
        rm_state: RM = RM.START
        vf_state: CS_vf | None = None
        d_state: CS_d | None = None
        if participant.participant_statuses:
            latest = participant.participant_statuses[-1]
            rm_state = latest.rm.state
            vf_state = latest.vf.state if latest.vf is not None else None
            d_state = latest.d.state if latest.d is not None else None

        # 4. Get shared case states from the current CaseStatus
        em_state: EM = EM.EMBARGO_MANAGEMENT_NONE
        pxa_state: CS_pxa = CS_pxa.pxa
        if has_case_statuses(case):
            em_state = case.em_state
            pxa_state = case.current_status.pxa.state

        # 5. Build the combined 6-character CS state string (VFD + PXA)
        vf_str = vf_state.value if vf_state is not None else CS_vf.vf.value
        d_str = d_state.value if d_state is not None else CS_d.d.value
        cs_state = vf_str + d_str + pxa_state.name

        # 6. Look up valid CVD actions for the current state
        valid_actions = get_actions(cs_state)

        # 7. Collect participant roles as string names
        roles = [r.value for r in participant.roles]

        return ActionRulesResult(
            participant_id=str(participant.id_),
            participant_actor_id=participant_actor_id,
            case_id=case_id,
            role=roles,
            rm_state=rm_state.name,
            em_state=em_state.name,
            vf_state=vf_str,
            d_state=d_str,
            pxa_state=pxa_state.name,
            cs_state=cs_state,
            actions=[
                ActionRule(name=a.name, description=enum2title(a))
                for a in valid_actions
            ],
        )
