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

"""No new embargo is sought after an exit at P/X/A, or once attacks are seen.

EMB-13-002: a participant in EM Exited seeks no new embargo for the case
while it is public, exploit-public or attacked.  CSB-14-003: a participant
that enters CS Attacks Observed seeks no new embargo for the case.

Seeking an embargo is the propose trigger: the CASE_MANAGER's own proposal
opens a register entry, and any other participant's sends an
``Invite(EmbargoEvent)`` asking the CASE_MANAGER to open one.  Each test
runs it as the acting participant knows the case, and checks that nothing
is left behind: no embargo, no register entry and nothing queued.
"""

from typing import cast

import pytest
from py_trees.common import Status

from test.core.behaviors.status.test_add_participant_status_bt import (
    ACTOR_ID,
    CASE_ID,
    CASE_MANAGER_ID,
    CM_PARTICIPANT_ID,
    PARTICIPANT_ID,
    _pxa_report,
    _run_at_case_manager,
)
from test.core.use_cases.triggers.embargo.test_negotiation_refused_at_pxa import (
    _PXA_REFUSAL,
    _propose,
    _set_pxa,
)
from test.support.embargo_register import terminate
from test.support.objects import make
from test.support.received import received_event
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.actor import VultronService
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.events.status import (
    AddParticipantStatusToParticipantReceivedEvent,
)
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.enums.roles import CVDRole
from vultron.errors import VultronInvalidStateTransitionError
from vultron.wire.as2.vocab.base.objects.actors import as_Service

from .conftest import (
    _add_participant,
    _build_active_embargo_case,
    _build_exited_case,
    _build_unbound_case_with_case_manager,
    _persist_actor,
)

#: The three CS conditions EMB-13-002 names.  X is stored as ``PXa``: a
#: public exploit makes the vul public (CSB-17), so ``pXa`` does not last.
_PXA_STATES = pytest.mark.parametrize(
    "pxa", [CS_pxa.Pxa, CS_pxa.PXa, CS_pxa.pxA], ids=["P", "X", "A"]
)

_PARTICIPANT_SEEKS_AT_ATTACKS = (
    "CSB-14-003: a participant that is not the CASE_MANAGER sends its"
    " embargo Invite to the CASE_MANAGER without reading A on its own copy"
    " of the case, so it seeks a new embargo once attacks are observed."
    " Tracked by #6984."
)


def _case(dl: SqliteDataLayer, case_id: str) -> VulnerabilityCase:
    return cast(VulnerabilityCase, dl.read(case_id))


# ---------------------------------------------------------------------------
# EMB-13-002: EM Exited with P/X/A set
# ---------------------------------------------------------------------------


@pytest.mark.spec("EMB-13-002")
@_PXA_STATES
def test_the_case_manager_seeks_no_embargo_after_an_exit_at_pxa(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer], pxa: CS_pxa
) -> None:
    """The CASE_MANAGER's proposal at EM Exited is refused, and nothing is
    stored or sent."""
    owner, dl = owner_actor_and_dl
    case = _build_exited_case(dl, owner.id_)
    _set_pxa(dl, case.id_, pxa)
    register_before = _case(dl, case.id_).embargo_register
    embargoes_before = dl.list_objects("EmbargoEvent")

    with pytest.raises(VultronInvalidStateTransitionError):
        _propose(dl, owner.id_, case.id_)

    stored = _case(dl, case.id_)
    assert stored.em_state == EM.EXITED
    assert stored.embargo_register == register_before
    assert dl.list_objects("EmbargoEvent") == embargoes_before
    assert dl.outbox_list() == []


@pytest.mark.spec("EMB-13-002")
@_PXA_STATES
def test_a_participant_seeks_no_embargo_after_an_exit_at_pxa(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer], pxa: CS_pxa
) -> None:
    """A participant's proposal at EM Exited sends no Invite to the
    CASE_MANAGER."""
    finder, dl = finder_actor_and_dl
    owner = _persist_actor(dl, "Vendor Co")
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    held = _case(dl, case.id_)
    terminate(held)
    dl.save(held)
    _set_pxa(dl, case.id_, pxa)
    assert _case(dl, case.id_).em_state == EM.EXITED
    embargoes_before = dl.list_objects("EmbargoEvent")

    with pytest.raises(VultronInvalidStateTransitionError):
        _propose(dl, finder.id_, case.id_)

    assert _case(dl, case.id_).em_state == EM.EXITED
    assert dl.list_objects("EmbargoEvent") == embargoes_before
    assert dl.outbox_list() == []


# ---------------------------------------------------------------------------
# CSB-14-003: entering CS Attacks Observed
# ---------------------------------------------------------------------------


def _cm_store_without_embargo() -> SqliteDataLayer:
    """The CASE_MANAGER's store: the vendor (Case Owner) and the
    CASE_MANAGER seated on a case with no embargo (EM None)."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=CASE_MANAGER_ID)
    dl.create(make(VultronService, id_=CASE_MANAGER_ID))
    vendor = make(
        CaseParticipant,
        id_=PARTICIPANT_ID,
        context=CASE_ID,
        attributed_to=ACTOR_ID,
        case_roles=[CVDRole.CASE_OWNER, CVDRole.VENDOR],
    )
    manager = make(
        CaseParticipant,
        id_=CM_PARTICIPANT_ID,
        context=CASE_ID,
        attributed_to=CASE_MANAGER_ID,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    case = make(
        VulnerabilityCase,
        id_=CASE_ID,
        name="Attacks case",
        attributed_to=CASE_MANAGER_ID,
    )
    case.add_participant(vendor)
    case.add_participant(manager)
    dl.create(case)
    dl.create(vendor)
    dl.create(manager)
    assert case.em_state == EM.NONE
    return dl


@pytest.mark.spec("CSB-14-003")
def test_the_case_manager_entering_attacks_observed_seeks_no_embargo() -> None:
    """The CASE_MANAGER adopts the Case Owner's A report.

    Entering A opens no proposal and sends no embargo Invite, and the
    CASE_MANAGER's own proposal afterwards is refused for the A it holds.
    """
    dl = _cm_store_without_embargo()

    result = _run_at_case_manager(
        dl,
        cast(
            AddParticipantStatusToParticipantReceivedEvent,
            received_event(_pxa_report(CS_pxa.pxA)),
        ),
    )

    assert result.status == Status.SUCCESS, result.feedback_message
    entered = _case(dl, CASE_ID)
    assert entered.current_status.pxa.state == CS_pxa.pxA
    assert entered.embargo_register == []
    assert dl.list_objects("EmbargoEvent") == []
    queued = [dl.read(i) for i in dl.outbox_list()]
    assert not [
        a
        for a in queued
        if getattr(a, "type_", None) == "Invite"
        and getattr(getattr(a, "object_", None), "type_", None)
        == "EmbargoEvent"
    ], queued
    outbox_before = set(dl.outbox_list())

    with pytest.raises(VultronInvalidStateTransitionError, match=_PXA_REFUSAL):
        _propose(dl, CASE_MANAGER_ID, CASE_ID)

    assert _case(dl, CASE_ID).embargo_register == []
    assert dl.list_objects("EmbargoEvent") == []
    assert set(dl.outbox_list()) == outbox_before


@pytest.mark.spec("CSB-14-003")
@pytest.mark.xfail(
    strict=True,
    raises=pytest.fail.Exception,
    reason=_PARTICIPANT_SEEKS_AT_ATTACKS,
)
def test_a_participant_that_has_seen_attacks_seeks_no_embargo(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """A participant whose copy of an unembargoed case shows A sends no
    embargo Invite to the CASE_MANAGER."""
    finder, dl = finder_actor_and_dl
    owner = _persist_actor(dl, "Vendor Co")
    case = _build_unbound_case_with_case_manager(dl, owner.id_)
    _add_participant(dl, case.id_, finder.id_)
    _set_pxa(dl, case.id_, CS_pxa.pxA)

    with pytest.raises(VultronInvalidStateTransitionError, match=_PXA_REFUSAL):
        _propose(dl, finder.id_, case.id_)

    assert _case(dl, case.id_).embargo_register == []
    assert dl.outbox_list() == []
