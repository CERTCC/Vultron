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
"""Each actor's protocol state is its own (CM-01-001, CM-01-002).

An actor's RM, EM and CS states live in that actor's store.  The tests write
RM moves through the production status writer,
:func:`append_participant_status_tree`, run as the actor that owns the
store, and check two things:

* **CM-01-001** — two actors that share one configured storage location
  (single-server demo mode, or a container hosting several actors) each hold
  their own replica of a case.  One actor's RM, EM and PXA writes change
  nothing the other actor reads.
* **CM-01-002** — one actor in two cases holds one RM state per case: a move
  in one case leaves its RM state in the other case as it was.
"""

from pathlib import Path

import pytest
from py_trees.common import Status

from test.support.act_runner import run_tree
from test.support.case_owner import CASE_OWNER_ID
from test.support.embargo_register import activate
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.status.append_participant_status_tree import (
    append_participant_status_tree,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.states.cs import CS_pxa
from vultron.core.states.cs.transitions import PXA_Trigger
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole

ALICE = "https://a.example/api/v2/actors/alice"
BOB = "https://b.example/api/v2/actors/bob"
CASE_ID = "https://example.org/cases/cm-01"
OTHER_CASE_ID = "https://example.org/cases/cm-01-other"
REPORT_ID = "https://example.org/reports/cm-01"
_ROLES = [CVDRole.COORDINATOR]


def _participant_id(case_id: str, actor_id: str) -> str:
    return f"{case_id}/participants/{actor_id.rsplit('/', 1)[-1]}"


def _status(case_id: str, rm: RM) -> ParticipantStatus:
    return make(
        ParticipantStatus,
        context=case_id,
        cvd_role=_ROLES,
        rm=RmDimension(state=rm),
    )


def _seed_case(
    dl: SqliteDataLayer, case_id: str, actor_ids: list[str]
) -> None:
    """Store a case and one RM.RECEIVED participant per actor in *dl*."""
    participants = [
        make(
            CaseParticipant,
            id_=_participant_id(case_id, actor_id),
            context=case_id,
            attributed_to=actor_id,
            case_roles=_ROLES,
            participant_statuses=[_status(case_id, RM.RECEIVED)],
        )
        for actor_id in actor_ids
    ]
    case = make(
        VulnerabilityCase,
        id_=case_id,
        attributed_to=CASE_OWNER_ID,
        vulnerability_reports=[REPORT_ID],
        case_participants=[p.id_ for p in participants],
        actor_participant_index={
            actor_id: p.id_
            for actor_id, p in zip(actor_ids, participants, strict=True)
        },
    )
    for obj in (*participants, case):
        dl.create(obj)


def _append_rm(
    dl: SqliteDataLayer, executing_actor: str, case_id: str, rm: RM
) -> None:
    """Record *executing_actor*'s move to *rm* in *case_id*, in its own store."""
    status = _status(case_id, rm)
    tree = append_participant_status_tree(
        status_id=status.id_,
        participant_id=_participant_id(case_id, executing_actor),
        status_obj_fallback=status,
    )
    bridge = BTBridge(
        datalayer=dl,
        wire_render_port=As2WireRenderAdapter(),
        sync_port=SyncActivityAdapter(dl),
    )
    result = run_tree(bridge, tree=tree, actor_id=executing_actor)
    assert result.status == Status.SUCCESS, result.feedback_message


def _rm(dl: SqliteDataLayer, case_id: str, actor_id: str) -> RM:
    participant = dl.read(_participant_id(case_id, actor_id))
    assert isinstance(participant, CaseParticipant)
    status = participant.participant_status
    assert status is not None
    return status.rm.state


def _case(dl: SqliteDataLayer, case_id: str) -> VulnerabilityCase:
    case = dl.read(case_id)
    assert isinstance(case, VulnerabilityCase)
    return case


@pytest.fixture
def shared_url(tmp_path: Path) -> str:
    """One configured storage location that both actors' stores use."""
    return f"sqlite:///{tmp_path / 'vultron.sqlite'}"


@pytest.mark.spec("CM-01-001")
def test_one_actors_protocol_writes_change_nothing_another_actor_reads(
    shared_url: str,
) -> None:
    """Bob's RM, EM and PXA writes stay in Bob's replica of the case.

    Alice and Bob each hold a replica of the same case, under the same id,
    in one configured storage location.  Bob advances his RM state,
    activates an embargo and records public awareness in his replica;
    Alice's replica still reads the states it held before.
    """
    dl_alice = SqliteDataLayer(shared_url, actor_id=ALICE)
    dl_bob = SqliteDataLayer(shared_url, actor_id=BOB)
    for dl in (dl_alice, dl_bob):
        _seed_case(dl, CASE_ID, [ALICE, BOB])

    _append_rm(dl_bob, BOB, CASE_ID, RM.VALID)
    bob_case = _case(dl_bob, CASE_ID)
    activate(bob_case, f"{CASE_ID}/embargoes/1")
    bob_case.append_case_status(
        authored_at(),
        pxa=bob_case.current_status.pxa.transition(PXA_Trigger.P),
    )
    dl_bob.save(bob_case)

    bob_view = _case(dl_bob, CASE_ID)
    assert _rm(dl_bob, CASE_ID, BOB) == RM.VALID
    assert bob_view.em_state == EM.ACTIVE
    assert bob_view.current_status.pxa.state == CS_pxa.Pxa

    alice_view = _case(dl_alice, CASE_ID)
    assert _rm(dl_alice, CASE_ID, BOB) == RM.RECEIVED
    assert _rm(dl_alice, CASE_ID, ALICE) == RM.RECEIVED
    assert alice_view.em_state == EM.NONE
    assert alice_view.current_status.pxa.state == CS_pxa.pxa


@pytest.mark.spec("CM-01-002")
def test_an_actors_rm_move_in_one_case_leaves_its_rm_in_another_case(
    shared_url: str,
) -> None:
    """Alice validates one case's report; in her other case she is RECEIVED.

    Each case gives Alice her own participant record, so she holds one RM
    state per case rather than one per actor.
    """
    dl_alice = SqliteDataLayer(shared_url, actor_id=ALICE)
    _seed_case(dl_alice, CASE_ID, [ALICE])
    _seed_case(dl_alice, OTHER_CASE_ID, [ALICE])

    _append_rm(dl_alice, ALICE, CASE_ID, RM.VALID)
    _append_rm(dl_alice, ALICE, CASE_ID, RM.ACCEPTED)

    assert _rm(dl_alice, CASE_ID, ALICE) == RM.ACCEPTED
    assert _rm(dl_alice, OTHER_CASE_ID, ALICE) == RM.RECEIVED
    assert (
        _case(dl_alice, CASE_ID).actor_participant_index[ALICE]
        != _case(dl_alice, OTHER_CASE_ID).actor_participant_index[ALICE]
    )


@pytest.mark.spec("CM-01-002")
def test_one_actors_rm_move_leaves_another_actors_rm_in_the_same_case(
    shared_url: str,
) -> None:
    """In one store, Alice's move does not count as Bob's progress."""
    dl_alice = SqliteDataLayer(shared_url, actor_id=ALICE)
    _seed_case(dl_alice, CASE_ID, [ALICE, BOB])

    _append_rm(dl_alice, ALICE, CASE_ID, RM.VALID)

    assert _rm(dl_alice, CASE_ID, ALICE) == RM.VALID
    assert _rm(dl_alice, CASE_ID, BOB) == RM.RECEIVED
