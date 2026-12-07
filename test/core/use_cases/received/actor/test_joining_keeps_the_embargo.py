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

"""Adding a participant who accepts the embargo is not a release (VP-05-004).

The CASE_MANAGER holds a case under an ``ACTIVE`` embargo the Case Owner
signed.  A vendor it invited accepts the stub Invite, which accepts the
embargo in force (CM-11-001).  The vendor joins bound by the embargo, and the
embargo is not released: EM stays ``ACTIVE`` under the same embargo, the
register is as it was, the case stays public-unaware, and nothing committed
ends the embargo or reports the case public.
"""

from collections.abc import Callable
from typing import Any, cast
from unittest.mock import MagicMock

import pytest

from test.core.use_cases.received.actor.test_invite import _accept_invite
from test.core.use_cases.received.conftest import (
    seed_case_owner_participant,
    seed_inert_invitee,
    seed_store_owner_as_case_manager,
)
from test.support.act_runner import run_in_act
from test.support.embargo_register import activate
from test.support.future_dates import days_from_now
from test.support.ledger import committed_semantic_types
from test.support.objects import authored_at, make
from test.support.received import case_stub
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.events import MessageSemantics
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.use_cases.received.actor.invite import (
    AcceptInviteActorToCaseReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import rm_invite_to_case_activity
from vultron.wire.as2.vocab.base.objects.actors import as_Organization
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

_MANAGER = "https://example.org/actors/case-manager-vp05"
_OWNER = "https://example.org/actors/owner-vp05"
_JOINER = "https://example.org/actors/vendor-vp05"
_CASE_ID = "https://example.org/cases/case-vp05-004"
_EMBARGO_ID = f"{_CASE_ID}/embargoes/1"

#: What would end or replace the embargo, or report the case public.
_RELEASE_TYPES = {
    MessageSemantics.TERMINATE_EMBARGO_ON_CASE.value,
    MessageSemantics.ANNOUNCE_EMBARGO_TERMINATION.value,
    MessageSemantics.ACTIVATE_EMBARGO_ON_CASE.value,
    MessageSemantics.ADD_CASE_STATUS_TO_CASE.value,
}


def _participant(dl: SqliteDataLayer, actor_id: str) -> CaseParticipant:
    case = cast(VulnerabilityCase, dl.read(_CASE_ID))
    return cast(
        CaseParticipant, dl.read(case.actor_participant_index[actor_id])
    )


@pytest.mark.spec("VP-05-004")
def test_a_joiner_who_accepts_the_embargo_does_not_release_it(
    make_payload: Callable[..., Any],
) -> None:
    """The joiner is a signatory of the embargo in force, and the embargo,
    its register and the case's public state are as they were."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_MANAGER)
    joiner = make(as_Organization, id_=_JOINER)
    case = make(
        VulnerabilityCase, id_=_CASE_ID, name="VP-05-004", attributed_to=_OWNER
    )
    activate(
        case,
        make(
            as_EmbargoEvent,
            id_=_EMBARGO_ID,
            context=_CASE_ID,
            end_time=days_from_now(45),
        ),
    )
    seed_store_owner_as_case_manager(dl, case)
    owner = seed_case_owner_participant(dl, case, _OWNER)
    owner.sign_embargo(_EMBARGO_ID)
    dl.save(owner)
    seed_inert_invitee(dl, case, _JOINER)
    invite = rm_invite_to_case_activity(
        joiner,
        to=[_JOINER],
        case=case_stub(_CASE_ID),
        actor=_MANAGER,
        roles=[CVDRole.VENDOR],
        id_=f"{_CASE_ID}/invitations/1",
        at=authored_at(),
    )
    dl.create(joiner)
    dl.create(case)
    dl.create(invite)
    register_before = case.embargo_register
    assert not _participant(dl, _JOINER).is_signatory(_EMBARGO_ID)
    committed_before = committed_semantic_types(dl, _CASE_ID)

    run_in_act(
        AcceptInviteActorToCaseReceivedUseCase(
            dl,
            make_payload(_accept_invite(invite, actor=_JOINER), at=dl),
            sync_port=MagicMock(),
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(dl),
        )
    )

    assert _participant(dl, _JOINER).is_signatory(_EMBARGO_ID)
    after = cast(VulnerabilityCase, dl.read(_CASE_ID))
    assert after.em_state == EM.ACTIVE
    assert after.active_embargo_id == _EMBARGO_ID
    assert after.embargo_register == register_before
    assert after.current_status.pxa.state == CS_pxa.pxa
    assert _participant(dl, _OWNER).is_signatory(_EMBARGO_ID)
    committed = committed_semantic_types(dl, _CASE_ID)[len(committed_before) :]
    assert committed
    assert not set(committed) & _RELEASE_TYPES, committed
