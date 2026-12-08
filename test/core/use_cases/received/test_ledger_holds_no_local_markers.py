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

"""Tracking and duplicate markers stay out of the ledger (CLP-05-003).

A participant's pending-assertion marker and the CASE_MANAGER's record that
it has seen an activity before are one actor's working state.  Each test
drives the path that writes the marker and checks that the marker is held
where it belongs and that no ``CaseLedgerEntry`` stands for it.
"""

from collections.abc import Iterator
from typing import cast

import py_trees
import pytest

from test.core.use_cases.received.conftest import (
    seed_case_manager_participant,
    seed_case_participant,
)
from test.support.act_runner import run_in_act
from test.support.case_manager import make_case_with_case_manager
from test.support.ledger import ledger_entries
from test.support.objects import authored_at, make
from test.support.received import received_event
from test.support.trigger_results import activity_of
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    reset_datalayer,
)
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models._helpers import now_utc
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.events.note import AddNoteToCaseReceivedEvent
from vultron.core.models.pending_assertion import (
    get_pending_assertion_store,
    reset_pending_assertion_stores,
)
from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
)
from vultron.core.use_cases.received.note import AddNoteToCaseReceivedUseCase
from vultron.core.use_cases.triggers.case import SvcAddReportToCaseUseCase
from vultron.core.use_cases.triggers.requests import (
    AddReportToCaseTriggerRequest,
)
from vultron.wire.as2.factories import add_note_to_case_activity
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

MANAGER = "https://example.org/actors/marker-manager"
VENDOR = "https://example.org/actors/marker-vendor"
CASE_ID = "https://example.org/cases/marker-case"


def _ledger_size(dl: SqliteDataLayer) -> int:
    return sum(
        1
        for entry in dl.list_objects("CaseLedgerEntry")
        if isinstance(entry, CaseLedgerEntry)
    )


@pytest.fixture
def participant() -> Iterator[tuple[str, SqliteDataLayer]]:
    """A participant's store holding a case it asserts to."""
    actor = make(as_Service, name="Vendor Co")
    reset_datalayer(actor.id_)
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor.id_)
    dl.clear_all()
    dl.create(actor)
    yield actor.id_, dl
    dl.clear_all()
    reset_datalayer(actor.id_)
    reset_pending_assertion_stores()


@pytest.mark.spec("CLP-05-003")
def test_a_pending_assertion_marker_is_not_a_ledger_entry(
    participant: tuple[str, SqliteDataLayer],
) -> None:
    """The participant's marker for an assertion awaiting its commit is held
    in its pending-assertion store, and its store gains no entry for it."""
    actor_id, dl = participant
    case = make_case_with_case_manager(dl)
    report = make(as_VulnerabilityReport, name="Pending", content="c")
    dl.create(report)
    before = _ledger_size(dl)

    result = run_in_act(
        SvcAddReportToCaseUseCase(
            dl,
            AddReportToCaseTriggerRequest(
                actor_id=actor_id, case_id=case.id_, report_id=report.id_
            ),
            trigger_activity=TriggerActivityAdapter(dl),
            clock=SystemClock(),
            **use_case_ports(dl),
        )
    )

    assert get_pending_assertion_store(actor_id).is_suppressed(
        case.id_,
        MessageSemantics.ADD_REPORT_TO_CASE.value,
        activity_of(result)["id"],
        at=now_utc(),
    )
    assert _ledger_size(dl) == before


@pytest.mark.spec("CLP-05-003")
def test_a_duplicate_delivery_leaves_its_marker_outside_the_ledger() -> None:
    """The CASE_MANAGER records the act once.  What marks the second copy as
    seen before is its received-activity record, not a ledger entry."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=MANAGER)
    case = make(as_VulnerabilityCase, id_=CASE_ID, attributed_to=VENDOR)
    seed_case_manager_participant(dl, case, MANAGER)
    seed_case_participant(dl, case, VENDOR)
    dl.create(case)
    note = make(
        as_Note,
        id_="https://example.org/notes/marker-note",
        content="A note",
        context=CASE_ID,
    )
    activity = add_note_to_case_activity(
        note, target=case, actor=VENDOR, to=[MANAGER], at=authored_at()
    )
    event = cast(
        AddNoteToCaseReceivedEvent,
        received_event(activity, receiving_actor_id=MANAGER, at=dl),
    )

    for _ in range(2):
        py_trees.blackboard.Blackboard.storage.clear()
        run_in_act(
            AddNoteToCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

    entries = ledger_entries(dl, CASE_ID)
    assert [entry.log_object_id for entry in entries] == [event.activity_id]
    assert _ledger_size(dl) == len(entries)
    record = dl.read(ReceivedActivityRecord.build_id(event.activity_id))
    assert isinstance(record, ReceivedActivityRecord)
