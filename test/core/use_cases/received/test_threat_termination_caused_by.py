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

"""A threat-signal termination names the status update that caused it (#6897).

An automatic teardown is a cascade of CASE_MANAGER entries started by the
received status update whose P, X or A the case adopts.  The termination's
``causedBy`` names that status update (EMB-13-018), and a replica stores it
as the termination's ledger entry carries it (EMB-13-019, ADR-0226).

Every activity moves between stores only as the sealed body the sender's
outbox would deliver (:class:`LedgerNetwork`).
"""

import json
from typing import Any, cast

import py_trees
import pytest

from test.support.act_runner import run_tree
from test.support.ledger import ledger_entries
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import (
    dump_outbound_body,
    read_sealed_body_dict,
)
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.embargo.nodes import EMBARGO_TEARDOWN_SEMANTIC_TYPE
from vultron.core.behaviors.embargo.trigger_tree import terminate_embargo_bt
from vultron.core.models.activity import VultronActivity
from vultron.core.models.embargo_termination import (
    ThreatSignal,
    ThreatSignalCause,
    ThreatSignalTermination,
)
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM

from ._ledger_network import MANAGER, OWNER, REPLICAS, LedgerNetwork

_STATUS_SEMANTIC_TYPE = "add_participant_status_to_participant"


def _report_public(net: LedgerNetwork) -> str:
    """The owner reports ``P`` to the CASE_MANAGER; returns the report's id."""
    report = net.pxa_report(OWNER, CS_pxa.Pxa)
    verdict = net.receive(MANAGER, json.loads(dump_outbound_body(report)))
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    return report.id_


def _entry_id(net: LedgerNetwork, semantic_type: str) -> str:
    """The id the CASE_MANAGER's one entry of *semantic_type* records."""
    (entry,) = [
        e
        for e in ledger_entries(net.stores[MANAGER], net.case_id)
        if e.semantic_type == semantic_type
    ]
    return entry.log_object_id


def _sent_termination_bodies(net: LedgerNetwork) -> list[dict[str, Any]]:
    """The ``termination`` of each ``Update`` the CASE_MANAGER sent inline."""
    dl = net.stores[MANAGER]
    terminations = []
    for activity_id in dl.outbox_list():
        if cast(VultronActivity, dl.read(activity_id)).type_ != "Announce":
            continue
        body = read_sealed_body_dict(dl, activity_id) or {}
        update = body.get("object") or {}
        termination = (update.get("object") or {}).get("termination")
        if isinstance(termination, dict):
            terminations.append(termination)
    return terminations


@pytest.mark.spec("EMB-13-018")
@pytest.mark.spec("RSH-03-003")
def test_the_threat_termination_names_the_status_update_that_started_it() -> (
    None
):
    """AC-1: the received status update is ``causedBy``, not the
    termination ``Update``; it is the act the status entry records, and the
    ``Update`` the CASE_MANAGER announces carries it."""
    net = LedgerNetwork(
        "https://example.org/cases/caused-by-status", em_state=EM.ACTIVE
    )

    report_id = _report_public(net)

    assert net.case(MANAGER).em_state is EM.EXITED
    recorded = net.case(MANAGER).embargo_termination
    assert recorded is not None
    assert recorded.cause == ThreatSignalCause(signals=[ThreatSignal.P])
    assert recorded.caused_by == report_id
    assert recorded.caused_by == _entry_id(net, _STATUS_SEMANTIC_TYPE)
    assert recorded.caused_by != _entry_id(net, EMBARGO_TEARDOWN_SEMANTIC_TYPE)
    sent = _sent_termination_bodies(net)
    assert sent, "the CASE_MANAGER announced no termination Update"
    assert all(t["causedBy"] == report_id for t in sent)


@pytest.mark.spec("EMB-13-019")
@pytest.mark.spec("EMB-13-016")
@pytest.mark.spec("CLP-07-013")
def test_a_replica_stores_the_caused_by_its_entry_carries() -> None:
    """AC-2: each replica stores the status update as ``causedBy``, as the
    termination's ledger entry carries it, so its ``TERMINATED`` embargo
    equals the CASE_MANAGER's."""
    net = LedgerNetwork(
        "https://example.org/cases/caused-by-replica", em_state=EM.ACTIVE
    )
    report_id = _report_public(net)
    expected = net.case(MANAGER).embargo_termination
    assert expected is not None

    for replica in REPLICAS:
        delivered = net.replay_ledger(replica)

        assert EMBARGO_TEARDOWN_SEMANTIC_TYPE in delivered, replica
        copied = net.case(replica).embargo_termination
        assert copied == expected, replica
        assert copied is not None
        assert copied.caused_by == report_id, replica


def _bridge(net: LedgerNetwork) -> BTBridge:
    dl = net.stores[MANAGER]
    return BTBridge(
        datalayer=dl,
        trigger_activity=TriggerActivityAdapter(dl),
        wire_render_port=As2WireRenderAdapter(),
        sync_port=SyncActivityAdapter(dl),
    )


@pytest.mark.spec("EMB-13-018")
def test_a_teardown_no_status_update_started_names_its_update() -> None:
    """A threat teardown that no received status update started (a cascade
    run with no received activity) names its own ``Update``, as before."""
    net = LedgerNetwork(
        "https://example.org/cases/caused-by-update", em_state=EM.ACTIVE
    )

    result = run_tree(
        _bridge(net),
        terminate_embargo_bt(
            case_id=net.case_id,
            result_out={},
            termination=ThreatSignalTermination(signals=[ThreatSignal.P]),
        ),
        actor_id=MANAGER,
    )

    assert result.status == py_trees.common.Status.SUCCESS
    recorded = net.case(MANAGER).embargo_termination
    assert recorded is not None
    assert recorded.caused_by == _entry_id(net, EMBARGO_TEARDOWN_SEMANTIC_TYPE)


def test_a_status_started_teardown_with_no_received_activity_is_a_wiring_fault() -> (
    None
):
    """A teardown composed as started by a received status update, run
    with no received activity, is our fault, never a refusal: it raises and
    ends nothing."""
    net = LedgerNetwork(
        "https://example.org/cases/caused-by-wiring", em_state=EM.ACTIVE
    )

    result = run_tree(
        _bridge(net),
        terminate_embargo_bt(
            case_id=net.case_id,
            result_out={},
            termination=ThreatSignalTermination(
                signals=[ThreatSignal.P], caused_by_received_status=True
            ),
        ),
        actor_id=MANAGER,
    )

    assert result.status == py_trees.common.Status.FAILURE
    assert result.internal_error is True
    assert "VultronWiringError" in result.feedback_message
    assert "received status update" in result.feedback_message
    assert net.case(MANAGER).em_state is EM.ACTIVE
