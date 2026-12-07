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

"""Embargo messages carry no vul details (VP-16-001).

The case below holds its vul details where a case keeps them: its name,
summary and content, and the report it was opened from.  The CASE_MANAGER
then proposes a revision and ends the embargo, and every body it queues for
the other participant is read for those details.  Embargo scheduling and
notification name the case by id only.
"""

import json
from datetime import timedelta
from typing import cast

import pytest

from test.support.act_runner import run_in_act
from test.support.future_dates import days_from_now
from test.support.objects import make
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.report import VulnerabilityReport
from vultron.core.models.use_case_result import ActivityResult
from vultron.core.use_cases.triggers.embargo import (
    SvcProposeEmbargoUseCase,
    SvcTerminateEmbargoUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    ProposeEmbargoTriggerRequest,
    TerminateEmbargoTriggerRequest,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Service

from .conftest import _build_active_embargo_case, _persist_actor

#: Text that stands for the vul's details: no embargo message may carry it.
_VUL_DETAIL = "heap overflow in parse_header() via a 4097-byte Host line"


def _with_vul_details(dl: SqliteDataLayer, case: VulnerabilityCase) -> None:
    """Store *case* holding the vul details in its text and its report."""
    report = make(
        VulnerabilityReport,
        name=f"Report: {_VUL_DETAIL}",
        content=f"Steps to reproduce the {_VUL_DETAIL}.",
        attributed_to=case.attributed_to,
    )
    dl.create(report)
    held = cast(VulnerabilityCase, dl.read(case.id_))
    held.name = f"Case: {_VUL_DETAIL}"
    held.summary = f"Summary: {_VUL_DETAIL}"
    held.content = f"Details: {_VUL_DETAIL}"
    held.vulnerability_reports = [report.id_]
    dl.save(held)


@pytest.fixture
def embargoed_case(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> tuple[as_Service, SqliteDataLayer, VulnerabilityCase]:
    """The owner's store: an ``ACTIVE`` embargo, a finder, the vul details."""
    owner, dl = owner_actor_and_dl
    finder = _persist_actor(dl, "Finder Co")
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    _with_vul_details(dl, case)
    return owner, dl, case


def _queued_bodies(dl: SqliteDataLayer) -> list[str]:
    """Every outbound body *dl* queued, as the JSON text that is sent."""
    bodies = [read_sealed_body_dict(dl, i) for i in dl.outbox_list()]
    assert all(body is not None for body in bodies)
    return [json.dumps(body) for body in bodies]


@pytest.mark.spec("VP-16-001")
def test_an_embargo_proposal_carries_no_vul_details(
    embargoed_case: tuple[as_Service, SqliteDataLayer, VulnerabilityCase],
) -> None:
    """The revision ``Invite(EmbargoEvent)`` the finder is sent names the
    case by id and carries none of the case's or the report's vul details."""
    owner, dl, case = embargoed_case

    result = run_in_act(
        SvcProposeEmbargoUseCase(
            dl,
            ProposeEmbargoTriggerRequest(
                actor_id=owner.id_,
                case_id=case.id_,
                end_time=days_from_now(45) + timedelta(days=30),
            ),
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            clock=SystemClock(),
        )
    )

    assert isinstance(result, ActivityResult)
    bodies = _queued_bodies(dl)
    assert any('"Invite"' in body for body in bodies), bodies
    assert [body for body in bodies if _VUL_DETAIL in body] == []


@pytest.mark.spec("VP-16-001")
def test_an_embargo_termination_notice_carries_no_vul_details(
    embargoed_case: tuple[as_Service, SqliteDataLayer, VulnerabilityCase],
) -> None:
    """The termination ``Announce`` the finder is sent carries none of the
    case's or the report's vul details."""
    owner, dl, case = embargoed_case

    run_in_act(
        SvcTerminateEmbargoUseCase(
            dl,
            TerminateEmbargoTriggerRequest(
                actor_id=owner.id_, case_id=case.id_
            ),
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            clock=SystemClock(),
        )
    )

    bodies = _queued_bodies(dl)
    assert any('"Announce"' in body for body in bodies), bodies
    assert [body for body in bodies if _VUL_DETAIL in body] == []
