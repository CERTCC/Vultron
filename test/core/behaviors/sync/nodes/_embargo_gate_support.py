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
"""Shared scaffolding for the CM-10-005/006 embargo-gate node tests.

Imported by ``test_fanout_embargo_gate.py`` and ``test_embargo_backfill.py``,
which test the fan-out/replay gate and the admission backfill node.
"""

from unittest.mock import MagicMock

from py_trees.common import Status

from test.core.behaviors.bt_harness import BlackboardKeyProbe
from test.core.behaviors.sync.nodes.conftest import (
    CASE_ID,
    OWNER_ACTOR_ID,
    PARTICIPANT_ACTOR_ID,
    _make_entry,
)
from test.support.act_runner import run_tree
from test.support.embargo_register import activate
from test.support.future_dates import days_from_now
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.case_id_scope import with_case_id
from vultron.core.behaviors.sync.nodes import SendMissingEntriesNode
from vultron.core.behaviors.sync.nodes.embargo_pause import (
    embargo_paused_from_index,
)
from vultron.core.behaviors.sync.nodes.fanout import FanOutLogEntryNode
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
    PEC_Trigger,
)
from vultron.core.states.rm import RM
from vultron.core.sync_helpers import store_ledger_entry
from vultron.enums.roles import CVDRole

MANAGER_ID = OWNER_ACTOR_ID
SIGNATORY_ID = "https://example.org/actors/signatory"
NON_SIGNATORY_ID = PARTICIPANT_ACTOR_ID
EMBARGO_ID = f"{CASE_ID}/embargoes/fanout-gate"


def manager_datalayer() -> SqliteDataLayer:
    """The CASE_MANAGER's store: fan-out, replay and backfill run as the manager.

    Each test module wraps this in a ``datalayer`` fixture that shadows the
    package fixture, which is the participant's store.
    """
    return SqliteDataLayer("sqlite:///:memory:", actor_id=MANAGER_ID)


def seed_case(datalayer: SqliteDataLayer, *, embargo_active: bool) -> None:
    """A case in which one participant has not accepted the embargo.

    With *embargo_active* false the embargo exists but is not the case's
    active embargo, so the gate has nothing to withhold.
    """
    embargo = make(
        EmbargoEvent,
        id_=EMBARGO_ID,
        context=CASE_ID,
        end_time=days_from_now(45),
    )
    datalayer.create(embargo)
    case = make(VulnerabilityCase, id_=CASE_ID, attributed_to=MANAGER_ID)
    if embargo_active:
        activate(case, embargo)
    for actor_id, consent, roles in (
        (MANAGER_ID, EmbargoConsentState.AGREED, [CVDRole.CASE_MANAGER]),
        (SIGNATORY_ID, EmbargoConsentState.AGREED, []),
        (NON_SIGNATORY_ID, EmbargoConsentState.INVITED, []),
    ):
        participant = make(
            CaseParticipant,
            id_=f"{actor_id}/participant",
            attributed_to=actor_id,
            context=CASE_ID,
            case_roles=roles,
            embargo_consents=[
                EmbargoConsent(embargo_id=EMBARGO_ID, state=consent)
            ],
        )
        datalayer.create(participant)
        case.add_participant(participant)
    datalayer.save(case)


def collect_recipients_and_withheld(
    bridge: BTBridge, node_cls: type
) -> tuple[list[str], list[str]]:
    """Run *node_cls* and read the recipients and withheld ids it published.

    The bridge restores both keys when the run returns (BT-17-020), so
    probes in the same run read them.
    """
    tree, recipients = BlackboardKeyProbe.after(
        with_case_id(node_cls(), CASE_ID), "/fanout_recipients"
    )
    tree, withheld = BlackboardKeyProbe.after(tree, "/fanout_withheld")
    result = run_tree(
        bridge, tree=tree, actor_id=MANAGER_ID, log_entry=_make_entry(0)
    )
    assert result.status == Status.SUCCESS
    return list(recipients.value), list(withheld.value)


def collect_recipients(bridge: BTBridge, node_cls: type) -> list[str]:
    return collect_recipients_and_withheld(bridge, node_cls)[0]


def accept_embargo(datalayer: SqliteDataLayer, actor_id: str) -> None:
    """Record that *actor_id* accepted the active embargo (CM-10-006 admission).

    Marks the participant's row for the embargo ``AGREED``, which is what
    the active-participant check reads (CM-10-004).
    """
    participant = datalayer.read(f"{actor_id}/participant")
    assert isinstance(participant, CaseParticipant)
    participant.apply_pec_transition(
        EMBARGO_ID,
        PEC_Trigger.AGREE,
        entry_status=EmbargoRegisterStatus.ACTIVE,
    )
    datalayer.save(participant)


def seed_ledger(
    datalayer: SqliteDataLayer, count: int
) -> list[CaseLedgerEntry]:
    entries = [_make_entry(0)]
    for index in range(1, count):
        entries.append(_make_entry(index, entries[-1].entry_hash))
    for entry in entries:
        datalayer.save(entry)
    return entries


def seed_incorporated_ledger(
    datalayer: SqliteDataLayer, count: int
) -> list[CaseLedgerEntry]:
    """Seed *count* entries as a replica stores them, moving its case to each.

    :func:`seed_ledger` saves the rows alone, leaving the case at its empty
    ledger; a test of the position a participant states needs the case to
    have incorporated them (SYNC-16-005, SYNC-18-001).
    """
    entries = seed_ledger(datalayer, count)
    for entry in entries:
        store_ledger_entry(entry, datalayer)
    return entries


def close(datalayer: SqliteDataLayer, actor_id: str) -> None:
    """Move *actor_id*'s participant to RM.CLOSED."""
    participant = datalayer.read(f"{actor_id}/participant")
    assert isinstance(participant, CaseParticipant)
    participant.participant_statuses = [
        make(
            ParticipantStatus,
            context=CASE_ID,
            attributed_to=actor_id,
            rm=RmDimension(state=RM.CLOSED),
        )
    ]
    datalayer.save(participant)


def replay(
    bridge: BTBridge,
    entries: list[CaseLedgerEntry],
    *,
    peer_id: str,
    from_index: int,
    sync_port: MagicMock,
) -> BTExecutionResult:
    return run_tree(
        bridge,
        tree=SendMissingEntriesNode(name="SendMissingEntries"),
        actor_id=MANAGER_ID,
        sync_port=sync_port,
        case_actor_id=MANAGER_ID,
        replay_case_id=entries[-1].context,
        replay_peer_id=peer_id,
        replay_case_ledger_entries=entries,
        replay_from_index=from_index,
    )


def paused_from(
    datalayer: SqliteDataLayer, peer_id: str = NON_SIGNATORY_ID
) -> int | None:
    return embargo_paused_from_index(
        datalayer, case_id=CASE_ID, peer_id=peer_id
    )


def fan_out(
    bridge: BTBridge, entry: CaseLedgerEntry, sync_port: MagicMock
) -> None:
    result = run_tree(
        bridge,
        tree=with_case_id(FanOutLogEntryNode(), CASE_ID),
        actor_id=MANAGER_ID,
        log_entry=entry,
        # No CreateLogEntryNode runs before it, so the key is passed
        # (FanOutLogEntryNode announces only an entry newly recorded).
        log_entry_preexisting=False,
        sync_port=sync_port,
    )
    assert result.status == Status.SUCCESS


def sends(sync_port: MagicMock) -> list[tuple[int, list[str]]]:
    """``(log_index, recipients)`` per ``send_add_log_entry`` call, in order."""
    return [
        (call.kwargs["entry"].log_index, list(call.kwargs["to"]))
        for call in sync_port.send_add_log_entry.call_args_list
    ]
