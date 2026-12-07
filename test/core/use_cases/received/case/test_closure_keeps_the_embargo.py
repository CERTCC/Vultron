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

"""One participant's closure or deferral leaves the embargo in force (VP-13-009).

Under EM ``ACTIVE`` this is EMB-11-003, and under ``REVISE`` EMB-12-002.

The CASE_MANAGER holds a case under an embargo that remains active, EM
``ACTIVE`` or ``REVISE`` (a revision open beside the embargo in force),
with two engaged participants: the Case Owner and a vendor, both at RM
``ACCEPTED`` and both signatories.  The vendor closes (``Leave``, RM →
``CLOSED``) or defers (``Ignore``, RM → ``DEFERRED``) its report.  Its own
RM state moves, and the embargo does not: EM stays where it was under the
same embargo, the register is as it was, nothing ends the embargo, and the
Case Owner is still bound by it.
"""

from collections.abc import Callable, Iterator
from datetime import datetime
from typing import Any, cast

import pytest

from test.core.use_cases.received.actor.test_case_joining_replies import (
    route_received,
)
from test.support.embargo_register import (
    activate,
    propose,
    write_consent_rows,
)
from test.support.future_dates import days_from_now
from test.support.ledger import committed_semantic_types
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.actor import VultronService
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.events import MessageSemantics
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import (
    rm_close_case_activity,
    rm_defer_case_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

_MANAGER = "https://example.org/actors/case-manager-vp13"
_OWNER = "https://example.org/actors/owner-vp13"
_VENDOR = "https://example.org/actors/vendor-vp13"
_CASE_ID = "https://example.org/cases/case-vp13-009"
_EMBARGO_ID = f"{_CASE_ID}/embargoes/1"
_REVISION_ID = f"{_CASE_ID}/embargoes/2"

#: The semantic types that would end or replace the embargo in force.
_ENDING_TYPES = {
    MessageSemantics.TERMINATE_EMBARGO_ON_CASE.value,
    MessageSemantics.ANNOUNCE_EMBARGO_TERMINATION.value,
    MessageSemantics.ACTIVATE_EMBARGO_ON_CASE.value,
}


def _engaged(actor_id: str, roles: list[CVDRole]) -> CaseParticipant:
    """A participant at RM ``ACCEPTED``: engaged in the case."""
    return make(
        CaseParticipant,
        id_=f"{_CASE_ID}/participants/{actor_id.rsplit('/', 1)[-1]}",
        attributed_to=actor_id,
        context=_CASE_ID,
        case_roles=roles,
        participant_statuses=[
            make(
                ParticipantStatus,
                attributed_to=actor_id,
                context=_CASE_ID,
                rm=RmDimension(state=state),
            )
            for state in (RM.RECEIVED, RM.VALID, RM.ACCEPTED)
        ],
    )


@pytest.fixture
def embargoed_case(em: EM) -> Iterator[SqliteDataLayer]:
    """The CASE_MANAGER's store: an embargo in force that every party signed,
    with a revision open beside it when *em* is ``REVISE``."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_MANAGER)
    dl.create(make(VultronService, id_=_MANAGER, context=_CASE_ID))
    case = make(
        VulnerabilityCase,
        id_=_CASE_ID,
        name="VP-13-009 case",
        attributed_to=_OWNER,
    )
    parties = [
        make(
            CaseParticipant,
            attributed_to=_MANAGER,
            context=_CASE_ID,
            case_roles=[CVDRole.CASE_MANAGER],
        ),
        _engaged(_OWNER, [CVDRole.CASE_OWNER, CVDRole.VENDOR]),
        _engaged(_VENDOR, [CVDRole.VENDOR]),
    ]
    for party in parties:
        case.add_participant(party)
        dl.create(party)
    activate(
        case,
        make(
            as_EmbargoEvent,
            id_=_EMBARGO_ID,
            context=_CASE_ID,
            end_time=days_from_now(45),
        ),
    )
    if em is EM.REVISE:
        revision = make(
            as_EmbargoEvent,
            id_=_REVISION_ID,
            context=_CASE_ID,
            end_time=days_from_now(60),
        )
        dl.create(revision)
        propose(case, revision)
    assert case.em_state is em
    dl.create(case)
    write_consent_rows(dl, case)
    for party in parties:
        record = cast(CaseParticipant, dl.read(party.id_))
        record.sign_embargo(_EMBARGO_ID)
        dl.save(record)
    yield dl
    dl.close()


def _case(dl: SqliteDataLayer) -> VulnerabilityCase:
    return cast(VulnerabilityCase, dl.read(_CASE_ID))


def _participant(dl: SqliteDataLayer, actor_id: str) -> CaseParticipant:
    return cast(
        CaseParticipant, dl.read(_case(dl).actor_participant_index[actor_id])
    )


_Build = Callable[..., as_Activity]


@pytest.mark.spec("VP-13-009")
@pytest.mark.parametrize(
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
@pytest.mark.parametrize(
    ("build", "rm_after"),
    [
        (rm_close_case_activity, RM.CLOSED),
        (rm_defer_case_activity, RM.DEFERRED),
    ],
    ids=["closure", "deferral"],
)
def test_one_participants_exit_leaves_the_embargo_in_force(
    embargoed_case: SqliteDataLayer, em: EM, build: _Build, rm_after: RM
) -> None:
    """The vendor's closure or deferral moves its own RM state and leaves
    the EM state, the register, and the Case Owner's signature as they were,
    with nothing committed that ends the embargo."""
    dl = embargoed_case
    em_before = _case(dl).em_state
    assert em_before is em
    register_before = _case(dl).embargo_register
    committed_before = committed_semantic_types(dl, _CASE_ID)
    at: datetime = authored_at()
    kwargs: dict[str, Any] = {"actor": _VENDOR, "to": [_MANAGER], "at": at}

    result = route_received(
        dl, build(_CASE_ID, **kwargs), receiving_actor_id=_MANAGER
    )

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    vendor = _participant(dl, _VENDOR)
    assert vendor.participant_statuses[-1].rm.state == rm_after
    case = _case(dl)
    assert case.em_state == em_before
    assert case.active_embargo_id == _EMBARGO_ID
    assert case.embargo_register == register_before
    assert _participant(dl, _OWNER).is_signatory(_EMBARGO_ID)
    committed = committed_semantic_types(dl, _CASE_ID)[len(committed_before) :]
    assert committed
    assert not set(committed) & _ENDING_TYPES, committed
