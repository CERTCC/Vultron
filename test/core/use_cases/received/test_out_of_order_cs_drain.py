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
"""Real CS and ET entries delivered out of order are judged at drain time
(CSB-19-001, CSB-19-003).

The owner reports P or X on a case under an active embargo.  The
CASE_MANAGER adopts it and ends the embargo in the same act (CSB-12-001,
CSB-13-002), committing the owner's status, the case status that carries
the new P/X/A, the termination (ET) and the case status after it, in that
causal order (CLP-14-001, CSB-12-004).  A bystander's replica receives those
``Add(CaseLedgerEntry)`` broadcasts last first.  Each one that arrives
before its predecessor is held and applies nothing (SYNC-14-001); when the
first entry arrives, the drain replays the held ones as deliveries of their
own (SYNC-14-009), and their CS guards run then, in ``log_index`` order.
"""

from typing import Any

import pytest

from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.protocols import PersistableModel
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM

from ._ledger_network import BYSTANDER, MANAGER, OWNER, LedgerNetwork
from .test_ledger_replay_convergence import _ledger, _owned

#: The entries the CASE_MANAGER commits for an adopted threat that ends an
#: active embargo, in their causal (``log_index``) order.
_THREAT_ENTRIES = [
    "add_participant_status_to_participant",
    "add_case_status_to_case",
    "terminate_embargo_on_case",
    "add_case_status_to_case",
]


def _apply_order(
    dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
) -> list[int]:
    """The ``log_index`` of each ledger entry *dl* stores, in write order."""
    order: list[int] = []
    save = dl.save

    def _recording_save(
        obj: PersistableModel, *args: Any, **kwargs: Any
    ) -> None:
        if isinstance(obj, CaseLedgerEntry):
            order.append(obj.log_index)
        save(obj, *args, **kwargs)

    monkeypatch.setattr(dl, "save", _recording_save)
    return order


def _statuses(case: VulnerabilityCase) -> list[tuple[str, CS_pxa, EM]]:
    """Each case status *case* holds, as (id, P/X/A, EM), in order."""
    held = []
    for status in case.case_statuses:
        if not isinstance(status, CaseStatus):
            raise TypeError(f"case status {status!r} is held by id only")
        held.append((status.id_, status.pxa.state, status.em.state))
    return held


def _threat_network(case_slug: str, pxa: CS_pxa) -> LedgerNetwork:
    """The owner's *pxa* report, adopted at the CASE_MANAGER, which ends the
    active embargo; no replica has heard of it yet."""
    net = _owned(LedgerNetwork(f"https://example.org/cases/{case_slug}"))
    assert net.case(MANAGER).em_state is EM.ACTIVE
    net.send(net.pxa_report(OWNER, pxa))
    assert net.case(MANAGER).em_state is EM.EXITED
    assert _ledger(net, MANAGER) == _THREAT_ENTRIES
    return net


@pytest.mark.spec("CSB-19-001")
@pytest.mark.spec("CSB-19-003")
@pytest.mark.parametrize(
    ("pxa", "adopted"),
    [(CS_pxa.Pxa, CS_pxa.Pxa), (CS_pxa.pXa, CS_pxa.PXa)],
    ids=["P", "X"],
)
def test_held_threat_and_termination_entries_are_judged_at_drain_time(
    monkeypatch: pytest.MonkeyPatch, pxa: CS_pxa, adopted: CS_pxa
) -> None:
    """Delivered last first, every entry is held and nothing moves; the
    drain then applies the P (or X) entry before the ET entry, and the
    replica ends where the CASE_MANAGER is.

    The X report is the ephemeral ``pX`` case: the CASE_MANAGER commits it
    as ``PX`` (CSB-13-001), and the replica judged at drain time holds no
    ``pX`` status either.
    """
    net = _threat_network(f"drain-{pxa.name}", pxa)
    bodies = net.ledger_announcements(BYSTANDER)
    assert [b["object"]["semanticType"] for b in bodies] == _THREAT_ENTRIES
    replica_dl = net.stores[BYSTANDER]
    statuses_before = list(net.case(BYSTANDER).case_statuses)
    ledger_before = _ledger(net, BYSTANDER)
    applied = _apply_order(replica_dl, monkeypatch)

    held = [net.receive(BYSTANDER, b) for b in reversed(bodies[1:])]

    # At receipt: held, not judged, and nothing applied (CSB-19-002).
    assert [v.disposition for v in held] == [HandlerDisposition.DEFERRED] * 3
    assert applied == []
    # Read back from the store, so a write by another method shows too.
    assert _ledger(net, BYSTANDER) == ledger_before
    replica = net.case(BYSTANDER)
    assert replica.em_state is EM.ACTIVE
    assert list(replica.case_statuses) == statuses_before

    first = net.receive(BYSTANDER, bodies[0])

    assert first.disposition is HandlerDisposition.APPLIED, first.reason
    # The drain applied every held entry, in causal order: P before ET.
    assert applied == [0, 1, 2, 3]
    assert _ledger(net, BYSTANDER) == _THREAT_ENTRIES
    replica, manager = net.case(BYSTANDER), net.case(MANAGER)
    assert replica.current_status.pxa.state is adopted
    assert replica.em_state is EM.EXITED
    assert replica.active_embargo_id is None
    assert _statuses(replica) == _statuses(manager)
    assert not {pxa for _, pxa, _ in _statuses(replica)} & {
        CS_pxa.pXa,
        CS_pxa.pXA,
    }, "the replica holds an ephemeral pX status"
