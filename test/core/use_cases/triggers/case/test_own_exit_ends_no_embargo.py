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

"""A participant's own closure or deferral ends no embargo (EMB-11-003, EMB-12-002).

A vendor closes (``Leave``) or defers (``Ignore``) its report while the
case's embargo is in force, EM Active (EMB-11-003) or Revise (EMB-12-002),
and the reporter stays engaged at RM Accepted.  The vendor's trigger sends
its one RM message to the CASE_MANAGER and nothing that ends or replaces the
embargo, and its copy of the case keeps the embargo as it was.  The
CASE_MANAGER's side of the same act is pinned in
``test/core/use_cases/received/case/test_closure_keeps_the_embargo.py``.
"""

from collections.abc import Callable, Iterator
from typing import Any, cast

import pytest

from test.core.use_cases.triggers.case.test_leave import (
    _make_actor_dl,
    _make_case_with_case_manager,
)
from test.support.act_runner import run_in_act
from test.support.objects import make
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    reset_datalayer,
)
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.core.use_cases.triggers.case import (
    DeferCaseTriggerRequest,
    LeaveCaseTriggerRequest,
    SvcDeferCaseUseCase,
    SvcLeaveCaseUseCase,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Service


def _leave(dl: SqliteDataLayer, actor_id: str, case_id: str) -> None:
    run_in_act(
        SvcLeaveCaseUseCase(
            dl,
            LeaveCaseTriggerRequest(actor_id=actor_id, case_id=case_id),
            trigger_activity=TriggerActivityAdapter(dl),
            clock=SystemClock(),
            **use_case_ports(dl),
        )
    )


def _defer(dl: SqliteDataLayer, actor_id: str, case_id: str) -> None:
    run_in_act(
        SvcDeferCaseUseCase(
            dl,
            DeferCaseTriggerRequest(actor_id=actor_id, case_id=case_id),
            trigger_activity=TriggerActivityAdapter(dl),
            clock=SystemClock(),
            **use_case_ports(dl),
        )
    )


_Exit = Callable[[SqliteDataLayer, str, str], None]

_EM_STATES = pytest.mark.parametrize(
    "em",
    [
        pytest.param(
            EM.ACTIVE, id="active", marks=pytest.mark.spec("EMB-11-003")
        ),
        pytest.param(
            EM.REVISE, id="revise", marks=pytest.mark.spec("EMB-12-002")
        ),
    ],
)


@pytest.fixture
def actors() -> Iterator[tuple[as_Service, as_Service, as_Service]]:
    vendor, _ = _make_actor_dl("Exiting Vendor")
    finder, _ = _make_actor_dl("Engaged Finder")
    manager, _ = _make_actor_dl("Case Actor")
    yield vendor, finder, manager
    for actor in (vendor, finder, manager):
        reset_datalayer(actor.id_)


def _vendors_store(
    vendor: as_Service, finder: as_Service, manager: as_Service, em: EM
) -> tuple[SqliteDataLayer, str]:
    """The vendor's own copy of an embargoed case the finder works on."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=vendor.id_)
    dl.clear_all()
    dl.create(vendor)
    case, _ = _make_case_with_case_manager(
        dl, vendor.id_, finder.id_, manager.id_, em_state=em
    )
    stored = cast(VulnerabilityCase, dl.read(case.id_))
    finder_record = cast(
        CaseParticipant, dl.read(stored.actor_participant_index[finder.id_])
    )
    finder_record.add_participant_status(
        make(
            ParticipantStatus,
            context=case.id_,
            attributed_to=finder.id_,
            rm=RmDimension(state=RM.ACCEPTED),
        )
    )
    dl.save(finder_record)
    return dl, case.id_


def _queued(dl: SqliteDataLayer) -> list[Any]:
    return [dl.read(i) for i in dl.outbox_list()]


@_EM_STATES
@pytest.mark.parametrize(
    ("exit_case", "message_type"),
    [(_leave, "Leave"), (_defer, "Ignore")],
    ids=["closure", "deferral"],
)
def test_a_participants_own_exit_sends_nothing_that_ends_the_embargo(
    actors: tuple[as_Service, as_Service, as_Service],
    em: EM,
    exit_case: _Exit,
    message_type: str,
) -> None:
    vendor, finder, manager = actors
    dl, case_id = _vendors_store(vendor, finder, manager, em)
    before = cast(VulnerabilityCase, dl.read(case_id))
    register_before = before.embargo_register
    in_force = before.active_embargo_id
    assert before.em_state is em
    assert in_force is not None

    exit_case(dl, vendor.id_, case_id)

    queued = _queued(dl)
    assert [str(getattr(a, "type_", None)) for a in queued] == [
        message_type
    ], queued
    # The one message names no embargo: it ends or replaces nothing.
    assert "EmbargoEvent" not in str(
        getattr(getattr(queued[0], "object_", None), "type_", "")
    )
    after = cast(VulnerabilityCase, dl.read(case_id))
    assert after.em_state is em
    assert after.active_embargo_id == in_force
    assert after.embargo_register == register_before
