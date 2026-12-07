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
"""An activity about a case the receiver does not hold is kept, not applied.

Each test delivers a case-scoped activity whose ``context`` names a case the
receiving participant holds no replica of, through the inbox pipeline that
serves the receiver's own store.  The activity is kept for its replay, body
and all (PCR-06-001), and nothing else in the store changes: no handler
runs, and no record the activity names is written (PCR-06-003).
"""

import json
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from test.support.case_owner import CASE_OWNER_ID
from test.support.future_dates import days_from_now
from test.support.inbox_replay import hold_activity
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.datalayer_sqlite.engine import fresh_memory_url
from vultron.adapters.driving.fastapi.inbox_pipeline import (
    InboxPipeline,
    build_test_pipeline,
)
from vultron.core.models.pending_case_inbox import VultronPendingCaseInbox
from vultron.core.models.received_activity_record import ReceivedActivityRecord
from vultron.core.services.received_holding import records_awaiting_case
from vultron.core.use_cases.received.embargo import (
    InviteToEmbargoOnCaseReceivedUseCase,
)
from vultron.core.use_cases.received.note import AddNoteToCaseReceivedUseCase
from vultron.core.use_cases.received.status import (
    AddCaseStatusToCaseReceivedUseCase,
)
from vultron.wire.as2.factories import (
    add_note_to_case_activity,
    add_status_to_case_activity,
    em_propose_embargo_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.objects.case_status import as_CaseStatus
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

SENDER_ID = "https://example.org/actors/case-manager"
RECEIVER_ID = "https://example.org/actors/participant"
UNKNOWN_CASE_ID = "https://example.org/cases/not-held-here"
HELD_CASE_ID = "https://example.org/cases/held-here"

#: The records the inbox keeps an activity in while its case is unknown.
_HOLDING_TYPES = frozenset(
    {
        ReceivedActivityRecord.__name__,
        VultronPendingCaseInbox.model_fields["type_"].default,
    }
)


def _note() -> as_Activity:
    return add_note_to_case_activity(
        make(
            as_Note,
            id_="https://example.org/notes/before-its-case",
            content="A note that outran its case",
        ),
        target=UNKNOWN_CASE_ID,
        context=UNKNOWN_CASE_ID,
        actor=SENDER_ID,
        to=[RECEIVER_ID],
        at=authored_at(),
    )


def _case_status() -> as_Activity:
    return add_status_to_case_activity(
        make(
            as_CaseStatus,
            id_="https://example.org/status/before-its-case",
            context=UNKNOWN_CASE_ID,
        ),
        case=UNKNOWN_CASE_ID,
        context=UNKNOWN_CASE_ID,
        actor=SENDER_ID,
        to=[RECEIVER_ID],
        at=authored_at(),
    )


def _embargo_proposal() -> as_Activity:
    return em_propose_embargo_activity(
        make(
            as_EmbargoEvent,
            id_="https://example.org/embargoes/before-its-case",
            context=UNKNOWN_CASE_ID,
            end_time=days_from_now(45),
        ),
        context=UNKNOWN_CASE_ID,
        actor=SENDER_ID,
        to=[RECEIVER_ID],
        at=authored_at(),
    )


#: Each activity, with the use case that would apply it to a held case.
_ACTIVITIES = [
    pytest.param(_note, AddNoteToCaseReceivedUseCase, id="add-note"),
    pytest.param(
        _case_status, AddCaseStatusToCaseReceivedUseCase, id="add-case-status"
    ),
    pytest.param(
        _embargo_proposal,
        InviteToEmbargoOnCaseReceivedUseCase,
        id="embargo-proposal",
    ),
]


@pytest.fixture
def receiver() -> Iterator[tuple[InboxPipeline, SqliteDataLayer]]:
    """The receiver's own empty store, holding one other case, and its inbox."""
    with SqliteDataLayer(
        fresh_memory_url("unknown-case-context"), actor_id=RECEIVER_ID
    ) as dl:
        dl.save(
            make(
                as_VulnerabilityCase,
                id_=HELD_CASE_ID,
                name="A case the receiver holds",
                attributed_to=CASE_OWNER_ID,
            )
        )
        yield build_test_pipeline(dl), dl


def _records_for(
    dl: SqliteDataLayer, activity_id: str
) -> list[ReceivedActivityRecord]:
    """The inbox's records of *activity_id* in *dl*."""
    return [
        record
        for record in dl.list_objects(ReceivedActivityRecord.__name__)
        if isinstance(record, ReceivedActivityRecord)
        and record.activity_id == activity_id
    ]


def _store(dl: SqliteDataLayer) -> dict[str, dict[str, Any]]:
    """Every record in *dl* outside the inbox's holding records, by type."""
    return {
        type_: dl.by_type(type_)
        for type_ in dl.count_all()
        if type_ not in _HOLDING_TYPES
    }


@pytest.mark.spec("PCR-06-001")
@pytest.mark.parametrize(("build", "_use_case"), _ACTIVITIES)
def test_an_activity_for_an_unknown_case_is_kept_with_its_body(
    receiver: tuple[InboxPipeline, SqliteDataLayer],
    build: Callable[[], as_Activity],
    _use_case: type,
) -> None:
    """The activity waits on its case, as received, so a replay can run it."""
    pipeline, dl = receiver
    activity = build()
    assert hold_activity(dl, activity)
    (held,) = _records_for(dl, activity.id_)
    received_body = held.received_body

    result = pipeline.process(activity.id_)

    assert result is None, "the activity was dispatched, not kept"
    (kept,) = records_awaiting_case(dl, UNKNOWN_CASE_ID)
    assert kept.activity_id == activity.id_
    assert kept.replay_owed is True
    assert kept.received_body is not None
    assert json.loads(kept.received_body) == json.loads(str(received_body)), (
        "the body kept for the replay is not the one received"
    )
    assert isinstance(
        dl.read(VultronPendingCaseInbox.build_id(UNKNOWN_CASE_ID)),
        VultronPendingCaseInbox,
    )


@pytest.mark.spec("PCR-06-003")
@pytest.mark.parametrize(("build", "use_case"), _ACTIVITIES)
def test_an_activity_for_an_unknown_case_changes_no_local_state(
    receiver: tuple[InboxPipeline, SqliteDataLayer],
    monkeypatch: pytest.MonkeyPatch,
    build: Callable[[], as_Activity],
    use_case: type,
) -> None:
    """No handler runs, and outside the holding records the store is as it
    was, field for field: no case, object or state the activity names."""
    pipeline, dl = receiver
    ran: list[str] = []
    monkeypatch.setattr(
        use_case, "execute", lambda self: ran.append(type(self).__name__)
    )
    activity = build()
    before = _store(dl)
    assert hold_activity(dl, activity)

    result = pipeline.process(activity.id_)

    assert result is None
    assert ran == []
    assert _store(dl) == before
    assert dl.read(UNKNOWN_CASE_ID) is None
    assert dl.outbox_list() == []
    assert [
        r.activity_id for r in records_awaiting_case(dl, UNKNOWN_CASE_ID)
    ] == [activity.id_], (
        "the store is unchanged only because the activity was lost"
    )
