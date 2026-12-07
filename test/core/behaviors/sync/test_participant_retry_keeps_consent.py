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

"""Re-processing a participant add keeps every consent row it has (EP-06-001).

A consent row that has left ``UNINVITED`` records an invitation or an
answer.  Adding the participant again, by a retry or a replay, must not
remove such a row or move it back.  Two places add a participant record:

- ``VulnerabilityCase.add_participant``, which every seating path calls and
  which writes a row for each register entry the record lacks;
- a replica's copy of the CASE_MANAGER's ``add_case_participant_to_case``
  entry, delivered again after the participant has answered.
"""

from unittest.mock import MagicMock

import pytest
from py_trees.common import Status

from test.core.behaviors.sync.test_add_log_entry_tree import (
    ACTIVE_EMBARGO_ID,
    CASE_ID,
    INVITEE_ACTOR_ID,
    OWNER_ACTOR_ID,
    PARTICIPANT_ACTOR_ID,
    _accept_entry,
    _add_participant_entry,
    _invitee_record,
    _make_event,
)
from test.support.act_runner import run_tree
from test.support.embargo_register import activate, propose
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.sync.add_log_entry_tree import (
    create_add_log_entry_tree,
)
from vultron.core.models.actor import VultronService
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.ports.sync_activity import SyncActivityPort
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState as ECS,
)
from vultron.core.use_cases.received.sync import AddLedgerEntryReceivedUseCase

#: One register entry per row state that has left ``UNINVITED``.
_MOVED_ROWS = {
    f"{CASE_ID}/embargo_events/agreed": ECS.AGREED,
    f"{CASE_ID}/embargo_events/invited": ECS.INVITED,
    f"{CASE_ID}/embargo_events/declined": ECS.DECLINED,
    f"{CASE_ID}/embargo_events/timed-out": ECS.TIMED_OUT,
}


def _rows(record: CaseParticipant) -> dict[str, ECS]:
    return {row.embargo_id: row.state for row in record.embargo_consents}


@pytest.mark.spec("EP-06-001")
def test_adding_a_seated_participant_again_keeps_its_rows() -> None:
    """The record is seated, its rows move on, and the add runs again on a
    fresh read of the stored record, as a retry does: it writes no row,
    changes none, and the stored record keeps every row."""
    datalayer = SqliteDataLayer("sqlite:///:memory:", actor_id=OWNER_ACTOR_ID)
    case = make(VulnerabilityCase, id_=CASE_ID, attributed_to=OWNER_ACTOR_ID)
    agreed, *open_ids = _MOVED_ROWS
    activate(case, agreed)
    propose(case, *open_ids)
    seated = make(
        CaseParticipant,
        attributed_to=INVITEE_ACTOR_ID,
        context=CASE_ID,
    )
    assert case.add_participant(seated) is True
    datalayer.create(case)
    # The rows have since left UNINVITED: the participant was invited to,
    # answered, or let lapse each embargo.
    datalayer.create(
        make(
            CaseParticipant,
            id_=seated.id_,
            attributed_to=INVITEE_ACTOR_ID,
            context=CASE_ID,
            embargo_consents=[
                EmbargoConsent(embargo_id=embargo_id, state=state)
                for embargo_id, state in _MOVED_ROWS.items()
            ],
        )
    )

    retried = datalayer.read(seated.id_)
    assert isinstance(retried, CaseParticipant)
    wrote = case.add_participant(retried)
    datalayer.save(case)
    datalayer.save(retried)

    assert wrote is False
    stored = datalayer.read(seated.id_)
    assert isinstance(stored, CaseParticipant)
    assert _rows(stored) == _MOVED_ROWS
    assert case.actor_participant_index == {INVITEE_ACTOR_ID: seated.id_}


def _replica() -> tuple[SqliteDataLayer, BTBridge, VultronService]:
    """The participant's replica of an embargoed case, and its CASE_MANAGER."""
    datalayer = SqliteDataLayer(
        "sqlite:///:memory:", actor_id=PARTICIPANT_ACTOR_ID
    )
    case_actor = make(
        VultronService,
        name="Case Actor",
        attributed_to=OWNER_ACTOR_ID,
        context=CASE_ID,
    )
    datalayer.create(case_actor)
    case = make(VulnerabilityCase, id_=CASE_ID, attributed_to=OWNER_ACTOR_ID)
    activate(case, ACTIVE_EMBARGO_ID)
    datalayer.save(case)
    return datalayer, BTBridge(datalayer=datalayer), case_actor


def _deliver(
    bridge: BTBridge, case_actor: VultronService, entry: CaseLedgerEntry
) -> Status:
    return run_tree(
        bridge,
        tree=create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        ),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=_make_event(entry, actor_id=case_actor.id_),
        sync_port=MagicMock(spec=SyncActivityPort),
    ).status


def _held(datalayer: SqliteDataLayer) -> CaseParticipant:
    case = datalayer.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    record = datalayer.read(case.actor_participant_index[INVITEE_ACTOR_ID])
    assert isinstance(record, CaseParticipant)
    return record


@pytest.mark.spec("EP-06-001")
def test_a_redelivered_add_entry_keeps_the_answer_given_since() -> None:
    """The add entry carries the record ``INVITED``; the invitee's Accept
    entry since made it ``AGREED``.  The add delivered again leaves it
    ``AGREED``."""
    datalayer, bridge, case_actor = _replica()
    add = _add_participant_entry(
        _invitee_record(),
        0,
        datalayer.read(CASE_ID).genesis_hash,  # type: ignore[union-attr]
    )
    assert add.payload_snapshot["object"]["embargoConsents"][0]["state"] == (
        ECS.INVITED.value
    )
    assert _deliver(bridge, case_actor, add) == Status.SUCCESS
    accept = _accept_entry(1, add.entry_hash)
    assert _deliver(bridge, case_actor, accept) == Status.SUCCESS
    assert _held(datalayer).consent_for(ACTIVE_EMBARGO_ID) is ECS.AGREED

    _deliver(bridge, case_actor, add)

    held = _held(datalayer)
    assert held.consent_for(ACTIVE_EMBARGO_ID) is ECS.AGREED
    assert held.joined is True
    assert len(held.embargo_consents) == 1
