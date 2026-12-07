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
"""A participant at RM Valid does not close the report directly (RMB-10-002).

Constraint C-03: from Valid a report closes only by way of Accepted or
Deferred.  A participant states its own RM step in a case by the
add-participant-status trigger, so a request for ``V → C`` is refused there,
with nothing stored or queued, while the same request from Accepted or
Deferred goes ahead.  The other two ways a participant closes are pinned
beside their own tests: a pre-case ``Reject`` of the report from Valid is
refused (``test_trigger_report_trees.py``), and a ``Leave`` from Valid is
recorded ``V → D → C`` (``test_close_case_role_semantics.py``).
"""

from dataclasses import dataclass

import pytest

from test.core.use_cases.triggers.case.test_add_participant_status import (
    _seed_copied_status,
    _status_snapshot,
)
from test.core.use_cases.triggers.conftest import ActorStore
from test.support.act_runner import run_in_act
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.states.rm import RM
from vultron.core.use_cases.triggers.case import SvcAddParticipantStatusUseCase
from vultron.core.use_cases.triggers.requests import (
    AddParticipantStatusTriggerRequest,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronValidationError
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

#: The RM states a participant's record holds on the way to *key*.
_PATH_TO = {
    RM.VALID: (RM.RECEIVED, RM.VALID),
    RM.ACCEPTED: (RM.RECEIVED, RM.VALID, RM.ACCEPTED),
    RM.DEFERRED: (RM.RECEIVED, RM.VALID, RM.DEFERRED),
}


@dataclass
class _VendorStore:
    dl: SqliteDataLayer
    vendor_id: str
    participant_id: str
    case_id: str


def _vendor_at(actor_store: ActorStore, rm_state: RM) -> _VendorStore:
    """The vendor's store, its own record at *rm_state* in the case."""
    vendor, dl = actor_store("Vendor")
    manager = make(as_Service, name="Case Manager")
    dl.create(manager)
    case = make(as_VulnerabilityCase, attributed_to=CASE_OWNER_ID, name="Case")
    participant = make(
        as_CaseParticipant,
        attributed_to=vendor.id_,
        context=case.id_,
        case_roles=[CVDRole.VENDOR],
    )
    manager_participant = make(
        as_CaseParticipant,
        attributed_to=manager.id_,
        context=case.id_,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    case.actor_participant_index[vendor.id_] = participant.id_
    case.actor_participant_index[manager.id_] = manager_participant.id_
    dl.create(case)
    dl.create(participant)
    dl.create(manager_participant)
    for step in _PATH_TO[rm_state]:
        _seed_copied_status(dl, participant.id_, rm=step)
    return _VendorStore(
        dl=dl,
        vendor_id=vendor.id_,
        participant_id=participant.id_,
        case_id=case.id_,
    )


def _request_closure(store: _VendorStore) -> None:
    run_in_act(
        SvcAddParticipantStatusUseCase(
            store.dl,
            AddParticipantStatusTriggerRequest(
                actor_id=store.vendor_id,
                case_id=store.case_id,
                rm_state=RM.CLOSED,
            ),
            trigger_activity=TriggerActivityAdapter(store.dl),
            clock=SystemClock(),
        )
    )


@pytest.mark.spec("RMB-10-002")
def test_a_participant_at_valid_cannot_step_straight_to_closed(
    actor_store: ActorStore,
) -> None:
    """``V → C`` is refused, naming the step, and nothing is stored or sent."""
    store = _vendor_at(actor_store, RM.VALID)
    before = _status_snapshot(store.dl, store.participant_id)

    with pytest.raises(VultronValidationError, match=r"VALID.*CLOSED"):
        _request_closure(store)

    assert _status_snapshot(store.dl, store.participant_id) == before
    assert store.dl.outbox_list() == []


@pytest.mark.spec("RMB-10-002")
@pytest.mark.parametrize(
    "via", [RM.ACCEPTED, RM.DEFERRED], ids=lambda s: s.name
)
def test_a_participant_closes_once_through_accepted_or_deferred(
    actor_store: ActorStore, via: RM
) -> None:
    """From Accepted or Deferred the same closure request is sent."""
    store = _vendor_at(actor_store, via)

    _request_closure(store)

    queued = [store.dl.read(i) for i in store.dl.outbox_list()]
    assert len(queued) == 1, queued
    (sent,) = queued
    # The one message sent is the vendor's own status, at RM Closed.
    assert getattr(sent, "type_", None) == "Add", sent
    assert getattr(sent, "actor", None) == store.vendor_id, sent
    status = getattr(sent, "object_", None)
    assert isinstance(status, ParticipantStatus), status
    assert status.rm.state is RM.CLOSED
