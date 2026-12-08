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
"""Co-located actors touch only their own stores (AKM-01-002).

Every actor of a :class:`LedgerNetwork` runs in this one process, each on
its own store opened from the same database URL: they are co-located.  Each
store access is recorded with the actor whose store it is.  While the Case
Owner sends a note, only the Owner's store is read or written; while the
CASE_MANAGER handles the delivered note, only the CASE_MANAGER's is.  The
CASE_MANAGER's case changes only after the delivery, so no shortcut between
the two carried the note.
"""

import inspect
import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import cast

import pytest

from test.support.act_runner import run_in_act
from test.support.objects import make
from test.support.received import received_event
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.core.models._helpers import _as_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.use_cases.triggers.note import SvcAddNoteToCaseUseCase
from vultron.core.use_cases.triggers.requests import (
    AddNoteToCaseTriggerRequest,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.actors import as_Service

from ._ledger_network import MANAGER, OWNER, LedgerNetwork

#: Store methods that open, close or configure a store rather than read or
#: write what it holds.
_NOT_ACCESS = frozenset(
    {"clone_for_actor", "close", "ping", "set_enqueue_callback"}
)


@contextmanager
def _store_access(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[set[str | None]]:
    """Record the actor of every store any code reads or writes.

    Every ``SqliteDataLayer`` instance is covered, including one a tree opens
    for another actor with ``clone_for_actor``.
    """
    touched: set[str | None] = set()
    with monkeypatch.context() as patch:
        for name, method in inspect.getmembers(SqliteDataLayer):
            if name.startswith("_") or name in _NOT_ACCESS:
                continue
            if not callable(method):
                continue
            patch.setattr(SqliteDataLayer, name, _recording(method, touched))
        yield touched


def _recording(
    method: Callable[..., object], touched: set[str | None]
) -> Callable[..., object]:
    def _record(
        self: SqliteDataLayer, *args: object, **kwargs: object
    ) -> object:
        touched.add(self.actor_id)
        return method(self, *args, **kwargs)

    return _record


def _notes(net: LedgerNetwork, actor_id: str) -> list[str]:
    case = cast(VulnerabilityCase, net.stores[actor_id].read(net.case_id))
    return [str(_as_id(note)) for note in case.notes]


@pytest.mark.spec("AKM-01-002")
def test_co_located_actors_exchange_a_note_only_through_the_inbox(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    net = LedgerNetwork("https://example.org/cases/co-located-actors")
    owner_dl = net.stores[OWNER]
    owner_dl.save(make(as_Service, id_=OWNER, name="Case Owner"))
    assert owner_dl.db_url == net.stores[MANAGER].db_url, (
        "the actors must share a process and a database URL to be co-located"
    )
    manager_notes_before = _notes(net, MANAGER)

    with _store_access(monkeypatch) as touched_by_sender:
        result = run_in_act(
            SvcAddNoteToCaseUseCase(
                owner_dl,
                AddNoteToCaseTriggerRequest(
                    actor_id=OWNER,
                    case_id=net.case_id,
                    note_name="Workaround",
                    note_content="Is a workaround available?",
                ),
                trigger_activity=TriggerActivityAdapter(owner_dl),
                **use_case_ports(owner_dl),
                clock=SystemClock(),
            )
        )

    assert touched_by_sender == {OWNER}
    assert result.note is not None
    note_id = str(result.note["id"])
    assert _notes(net, MANAGER) == manager_notes_before

    (activity_id,) = owner_dl.outbox_list()
    sealed = read_sealed_body_dict(owner_dl, activity_id)
    assert sealed is not None
    body = net.delivered_body(json.loads(json.dumps(sealed)), receiver=MANAGER)
    event = received_event(
        parse_activity(body), as_sent=True, receiving_actor_id=MANAGER
    )

    with _store_access(monkeypatch) as touched_by_receiver:
        verdict = net.receive_event(MANAGER, event)

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    assert touched_by_receiver == {MANAGER}
    assert note_id in _notes(net, MANAGER)
