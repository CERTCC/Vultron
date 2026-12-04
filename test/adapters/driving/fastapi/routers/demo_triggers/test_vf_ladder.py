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

"""The steps ``notify-fix-ready`` still sends, from the actor's VF (#5125)."""

import pytest

from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driving.fastapi.routers.demo_triggers.vf_ladder import (
    vf_steps_to,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension, VfDimension
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.states.cs import CS_vf
from vultron.core.states.rm import RM
from vultron.wire.as2.vocab.base.objects.actors import as_Service


@pytest.mark.spec("DEMOMA-07-001")
@pytest.mark.parametrize(
    ("current", "expected"),
    [
        (None, [CS_vf.Vf, CS_vf.VF]),
        (CS_vf.vf, [CS_vf.Vf, CS_vf.VF]),
        (CS_vf.Vf, [CS_vf.VF]),
        (CS_vf.VF, []),
    ],
    ids=["no-vf", "vf", "Vf", "VF"],
)
def test_vf_steps_to_starts_after_the_current_vf(
    current: CS_vf | None, expected: list[CS_vf]
) -> None:
    """A step the actor has taken is not sent again (#5125)."""
    actor = make(as_Service, name="Vendor")
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor.id_)
    dl.create(actor)
    case = make(
        VulnerabilityCase, attributed_to=CASE_OWNER_ID, name="VF-STEPS"
    )
    participant = make(
        CaseParticipant,
        attributed_to=actor.id_,
        context=case.id_,
        participant_statuses=[
            make(
                ParticipantStatus,
                attributed_to=actor.id_,
                context=case.id_,
                rm=RmDimension(state=RM.ACCEPTED),
                vf=None if current is None else VfDimension(state=current),
            )
        ],
    )
    case.case_participants.append(participant.id_)
    case.actor_participant_index[actor.id_] = participant.id_
    dl.create(case)
    dl.create(participant)

    steps = vf_steps_to(
        dl,
        actor_id=actor.id_,
        case_id=case.id_,
        target=CS_vf.VF,
    )

    assert steps == expected


@pytest.mark.spec("DEMOMA-07-001")
def test_vf_steps_to_leaves_an_unknown_case_to_the_trigger() -> None:
    """The whole ladder: the first trigger run refuses it and says why."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id="urn:test:actor")
    steps = vf_steps_to(
        dl,
        actor_id="urn:test:actor",
        case_id="urn:uuid:no-such-case",
        target=CS_vf.VF,
    )

    assert steps == [CS_vf.Vf, CS_vf.VF]
