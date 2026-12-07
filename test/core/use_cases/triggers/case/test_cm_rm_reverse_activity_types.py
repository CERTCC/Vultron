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
"""A reverse RM move is sent as the forward move's activity (CM-03-007).

RM has reverse transitions: an actor that deferred a case can engage it
again (``DEFERRED → ACCEPTED``).  The protocol sends that move with the same
activity type as a first engagement (``VALID → ACCEPTED``), not with a new
type such as an ``Undo`` of the earlier deferral.  The tests run the engage
and defer triggers from each source state and compare the activity each one
queues.
"""

from collections.abc import Iterator

import pytest

from test.support.act_runner import run_in_act
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    fresh_memory_url,
)
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models.actor import VultronService
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.states.rm import RM
from vultron.core.use_cases.triggers.case import (
    DeferCaseTriggerRequest,
    EngageCaseTriggerRequest,
    SvcDeferCaseUseCase,
    SvcEngageCaseUseCase,
)
from vultron.enums.roles import CVDRole

ACTOR_ID = "https://example.org/actors/coordinator"
CASE_MANAGER_ID = "https://example.org/actors/case-manager"
CASE_ID = "https://example.org/cases/cm-03-007"
REPORT_ID = "https://example.org/reports/cm-03-007"

#: The RM history leading to each source state, oldest first.
_HISTORY: dict[RM, tuple[RM, ...]] = {
    RM.VALID: (RM.RECEIVED, RM.VALID),
    RM.ACCEPTED: (RM.RECEIVED, RM.VALID, RM.ACCEPTED),
    RM.DEFERRED: (RM.RECEIVED, RM.VALID, RM.DEFERRED),
}


@pytest.fixture
def dl() -> Iterator[SqliteDataLayer]:
    store = SqliteDataLayer(fresh_memory_url("cm-03-007"), actor_id=ACTOR_ID)
    yield store
    store.clear_all()
    store.close()


def _seed(dl: SqliteDataLayer, source: RM) -> None:
    """A case where the actor's RM state is *source*, with a CASE_MANAGER."""
    actor = make(
        CaseParticipant,
        id_=f"{CASE_ID}/participants/coordinator",
        context=CASE_ID,
        attributed_to=ACTOR_ID,
        case_roles=[CVDRole.COORDINATOR],
        participant_statuses=[
            make(
                ParticipantStatus,
                context=CASE_ID,
                cvd_role=[CVDRole.COORDINATOR],
                rm=RmDimension(state=rm),
            )
            for rm in _HISTORY[source]
        ],
    )
    manager = make(
        CaseParticipant,
        id_=f"{CASE_ID}/participants/case-manager",
        context=CASE_ID,
        attributed_to=CASE_MANAGER_ID,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    case = make(
        VulnerabilityCase,
        id_=CASE_ID,
        attributed_to=CASE_OWNER_ID,
        vulnerability_reports=[REPORT_ID],
        case_participants=[actor.id_, manager.id_],
        actor_participant_index={
            ACTOR_ID: actor.id_,
            CASE_MANAGER_ID: manager.id_,
        },
    )
    for obj in (
        make(VultronService, id_=ACTOR_ID, name="Coordinator"),
        actor,
        manager,
        case,
    ):
        dl.create(obj)


def _sent_type(
    dl: SqliteDataLayer, use_case_class: type, request: object
) -> str:
    """Run the trigger and return the type of the one activity it queued."""
    before = set(dl.outbox_list())
    run_in_act(
        use_case_class(
            dl,
            request,
            trigger_activity=TriggerActivityAdapter(dl),
            clock=SystemClock(),
            **use_case_ports(dl),
        )
    )
    sent = set(dl.outbox_list()) - before
    assert len(sent) == 1, sent
    activity = dl.read(next(iter(sent)))
    assert activity is not None
    return str(activity.type_)


def _engage_type(dl: SqliteDataLayer, source: RM) -> str:
    _seed(dl, source)
    return _sent_type(
        dl,
        SvcEngageCaseUseCase,
        EngageCaseTriggerRequest(actor_id=ACTOR_ID, case_id=CASE_ID),
    )


def _defer_type(dl: SqliteDataLayer, source: RM) -> str:
    _seed(dl, source)
    return _sent_type(
        dl,
        SvcDeferCaseUseCase,
        DeferCaseTriggerRequest(actor_id=ACTOR_ID, case_id=CASE_ID),
    )


@pytest.fixture
def forward_engage_type() -> Iterator[str]:
    """The activity type a first engagement (``VALID → ACCEPTED``) sends."""
    store = SqliteDataLayer(
        fresh_memory_url("cm-03-007-forward"), actor_id=ACTOR_ID
    )
    try:
        yield _engage_type(store, RM.VALID)
    finally:
        store.clear_all()
        store.close()


@pytest.mark.spec("CM-03-007")
def test_reengaging_a_deferred_case_sends_the_engage_activity(
    dl: SqliteDataLayer, forward_engage_type: str
) -> None:
    """``DEFERRED → ACCEPTED`` is sent as the same ``Join`` a first engage is."""
    reverse = _engage_type(dl, RM.DEFERRED)

    assert forward_engage_type == "Join"
    assert reverse == forward_engage_type


@pytest.mark.spec("CM-03-007")
def test_a_reverse_move_is_not_sent_as_an_undo(dl: SqliteDataLayer) -> None:
    """Re-engaging after a deferral does not ``Undo`` the deferral."""
    assert _engage_type(dl, RM.DEFERRED) != "Undo"


@pytest.mark.spec("CM-03-007")
def test_deferring_sends_one_activity_type_from_every_source() -> None:
    """A deferral is ``Ignore`` whether the actor had accepted or not."""
    types = set()
    for source in (RM.VALID, RM.ACCEPTED):
        store = SqliteDataLayer(
            fresh_memory_url(f"cm-03-007-defer-{source.name.lower()}"),
            actor_id=ACTOR_ID,
        )
        try:
            types.add(_defer_type(store, source))
        finally:
            store.clear_all()
            store.close()
    assert types == {"Ignore"}
