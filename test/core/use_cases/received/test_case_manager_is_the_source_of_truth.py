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
"""A replica takes canonical case state from the CASE_MANAGER only (CM-02-002).

A participant's replica learns case state from the case ledger, which the
CASE_MANAGER announces as ``Add(CaseLedgerEntry)`` (SYNC-13-006).  Each test
runs the real ``AddLedgerEntryReceivedUseCase`` in the replica holder's own
store.  The case lists the CASE_MANAGER, the replica holder, a vendor and the
Case Owner.  The same entry, announced by a peer, is refused and leaves the
replica's ledger as it was; announced by the CASE_MANAGER, it is applied.
"""

import pytest

from test.core.use_cases.received.conftest import seed_case_participant
from test.support.act_clock import ACT_AT
from test.support.act_runner import run_in_act
from test.support.case_manager import add_case_manager_participant
from test.support.inbox_replay import ledger_announce_event
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    fresh_memory_url,
)
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.use_cases.received.sync import AddLedgerEntryReceivedUseCase
from vultron.enums.roles import CVDRole

_CASE = "https://example.org/cases/source-of-truth"
_MANAGER = "https://example.org/actors/source-of-truth-manager"
_REPLICA = "https://example.org/actors/source-of-truth-reporter"
_VENDOR = "https://example.org/actors/source-of-truth-vendor"
_OWNER = "https://example.org/actors/source-of-truth-owner"


def _replica() -> tuple[SqliteDataLayer, CaseLedgerEntry]:
    """The replica holder's store, and the entry that extends its ledger.

    The replica holds the case and no ledger entry yet, so the genesis
    entry is the one that extends its chain.
    """
    dl = SqliteDataLayer(
        fresh_memory_url("source-of-truth"), actor_id=_REPLICA
    )
    case = make(VulnerabilityCase, id_=_CASE, attributed_to=_OWNER)
    seed_case_participant(dl, case, _REPLICA, [CVDRole.REPORTER])
    seed_case_participant(dl, case, _VENDOR, [CVDRole.VENDOR])
    seed_case_participant(dl, case, _OWNER, [CVDRole.CASE_OWNER])
    add_case_manager_participant(dl, case, _MANAGER)
    entry = HashChainLedgerRecord(
        case_id=_CASE,
        log_index=0,
        object_id="https://example.org/activities/source-of-truth-act",
        semantic_type="test_event",
        payload_snapshot={
            "id": "https://example.org/activities/source-of-truth-act",
            "key": "value",
        },
        prev_log_hash=case.genesis_hash,
        received_at=ACT_AT,
    ).to_ledger_entry()
    return dl, entry


def _announce(
    dl: SqliteDataLayer, entry: CaseLedgerEntry, sender: str
) -> HandlerResult:
    """Deliver *sender*'s ``Add`` of *entry* to the replica."""
    return run_in_act(
        AddLedgerEntryReceivedUseCase(
            dl,
            ledger_announce_event(entry, actor=sender, to=_REPLICA),
            sync_port=SyncActivityAdapter(dl),
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
        )
    )


def _ledger(dl: SqliteDataLayer) -> list[str]:
    return [
        entry.id_
        for entry in dl.list_objects("CaseLedgerEntry")
        if isinstance(entry, CaseLedgerEntry) and entry.context == _CASE
    ]


@pytest.mark.spec("CM-02-002")
@pytest.mark.parametrize("peer", [_VENDOR, _OWNER], ids=["vendor", "owner"])
def test_a_peers_ledger_entry_is_refused_and_the_managers_applied(
    peer: str,
) -> None:
    """A participant that is not the CASE_MANAGER is no source of state.

    The Case Owner is refused too: owning the case does not make it the
    case's source of truth.
    """
    dl, entry = _replica()

    refused = _announce(dl, entry, peer)

    assert refused.disposition is HandlerDisposition.REFUSED, refused.reason
    assert "is not the CASE_MANAGER" in (refused.reason or "")
    assert _ledger(dl) == []

    applied = _announce(dl, entry, _MANAGER)

    assert applied.disposition is HandlerDisposition.APPLIED, applied.reason
    assert _ledger(dl) == [entry.id_]
