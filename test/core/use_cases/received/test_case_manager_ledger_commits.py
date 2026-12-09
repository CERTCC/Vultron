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
"""What the CASE_MANAGER's ledger records for the assertions it admits.

One store per actor, joined only by delivered sealed bodies (TB-06-007).
Each participant assertion is delivered to the CASE_MANAGER as its sender's
outbox would deliver it and runs the received use case end to end: an
admitted assertion is recorded (CLP-02-001), in the order it arrived
whatever time it claims (CLP-15-005), in the ledger of the one case it
names (CLP-14-004).
"""

import json
from datetime import datetime, timedelta

import pytest
from py_trees.common import Status

from test.support.act_runner import run_tree
from test.support.ledger import ledger_entries
from test.support.ledger_commit import seeded_commit_tree
from test.support.objects import authored_at
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.outbox_sealed_body import dump_outbound_body
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.wire.as2.factories import (
    rm_engage_case_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity

from ._ledger_network import (
    BYSTANDER,
    MANAGER,
    OWNER,
    LedgerNetwork,
    note_add,
)


def _note_add(
    net: LedgerNetwork, suffix: str, *, at: datetime | None = None
) -> as_Activity:
    """The bystander's ``Add(Note)`` to the case, for the CASE_MANAGER."""
    return note_add(net.case_id, suffix, actor=BYSTANDER, at=at)


def _entries(net: LedgerNetwork) -> list[CaseLedgerEntry]:
    return ledger_entries(net.stores[MANAGER], net.case_id)


# ---------------------------------------------------------------------------
# CLP-02-001: each admitted assertion is recorded
# ---------------------------------------------------------------------------


@pytest.mark.spec("CLP-02-001")
def test_each_admitted_assertion_appends_its_entry() -> None:
    """A note, a P report and an engagement, each from a participant, are
    delivered to the CASE_MANAGER and admitted.  Each one appends to the
    ledger an entry that commits that very act, after the entries already
    there, with no other act's entry in between."""
    net = LedgerNetwork(
        "https://example.org/cases/commits-each-assertion", em_state=EM.NONE
    )
    assertions: list[as_Activity] = [
        _note_add(net, "commits-each-assertion"),
        net.pxa_report(OWNER, CS_pxa.Pxa),
        rm_engage_case_activity(
            net.case(BYSTANDER),
            actor=BYSTANDER,
            to=[MANAGER],
            at=authored_at(),
        ),
    ]

    for activity in assertions:
        before = _entries(net)
        net.send(activity)
        after = _entries(net)

        assert after[: len(before)] == before
        added = after[len(before) :]
        assert added, f"no entry for the admitted {activity.type_}"
        assert added[0].log_index == len(before)
        assert added[0].committed_act_id() == activity.id_, [
            e.semantic_type for e in added
        ]


# ---------------------------------------------------------------------------
# CLP-15-005: the order observed, never reordered by claimed time
# ---------------------------------------------------------------------------


@pytest.mark.spec("CLP-15-005")
def test_an_earlier_claimed_time_takes_the_next_index() -> None:
    """The bystander's second note claims a time earlier than its first.
    The CASE_MANAGER records it at the next index, after the first, in the
    order the two arrived: a ledger sorted by claimed time would put it
    first."""
    net = LedgerNetwork(
        "https://example.org/cases/arrival-order", em_state=EM.NONE
    )
    claimed = authored_at()
    first = _note_add(net, "arrival-order-first", at=claimed)
    second = _note_add(
        net, "arrival-order-second", at=claimed - timedelta(seconds=1)
    )
    assert second.published is not None
    assert first.published is not None
    assert second.published < first.published

    net.send(first)
    net.send(second)

    entries = _entries(net)
    by_act = {e.committed_act_id(): e for e in entries}
    assert by_act[second.id_].log_index == by_act[first.id_].log_index + 1
    assert entries[-1].committed_act_id() == second.id_
    assert by_act[second.id_].prev_log_hash == by_act[first.id_].entry_hash


# ---------------------------------------------------------------------------
# CLP-14-004: one case per ledger
# ---------------------------------------------------------------------------


def _chain_from_genesis(
    entries: list[CaseLedgerEntry], genesis_hash: str
) -> list[CaseLedgerEntry]:
    """*entries* in ``log_index`` order, required to run 0..n-1 and to link
    each ``prev_log_hash`` back to *genesis_hash*."""
    chain = sorted(entries, key=lambda e: e.log_index)
    assert [e.log_index for e in chain] == list(range(len(chain)))
    previous = [genesis_hash, *(e.entry_hash for e in chain[:-1])]
    assert [e.prev_log_hash for e in chain] == previous
    return chain


@pytest.mark.spec("CLP-14-004")
def test_two_cases_in_one_store_keep_their_ledgers_apart() -> None:
    """One CASE_MANAGER store manages two cases, and assertions for both
    arrive interleaved.  Read from the store unfiltered and split by the
    case each names, each case's entries form one unbroken chain from that
    case's own genesis hash, so no entry of one case sits in the other's
    chain, and each chain commits only the acts sent for its case."""
    one = LedgerNetwork(
        "https://example.org/cases/ledger-one", em_state=EM.NONE
    )
    two = LedgerNetwork(
        "https://example.org/cases/ledger-two", em_state=EM.NONE
    )
    # An actor id is its store's name (DL-07-004): the CASE_MANAGER of both
    # cases has one store, which holds both.
    dl = one.stores[MANAGER]
    assert dl.read(two.case_id) is not None
    sent: dict[str, set[str]] = {one.case_id: set(), two.case_id: set()}
    for round_ in ("a", "b"):
        for net in (one, two):
            activity = _note_add(
                net, f"{net.case_id.rsplit('/', 1)[1]}-{round_}"
            )
            net.send(activity)
            sent[net.case_id].add(activity.id_)

    every_entry = [
        e
        for e in dl.list_objects("CaseLedgerEntry")
        if isinstance(e, CaseLedgerEntry)
    ]
    by_case = {
        net.case_id: [e for e in every_entry if e.context == net.case_id]
        for net in (one, two)
    }
    for net in (one, two):
        chain = _chain_from_genesis(
            by_case[net.case_id], net.case(MANAGER).genesis_hash
        )
        committed = {e.committed_act_id() for e in chain}
        other = (one if net is two else two).case_id
        assert sent[net.case_id] <= committed
        assert not sent[other] & committed


@pytest.mark.spec("CLP-14-004")
def test_a_commit_of_another_cases_act_into_this_ledger_is_refused() -> None:
    """The CASE_MANAGER's commit is handed, for case one, an act whose
    ``context`` names case two, which it also manages.  The commit fails,
    and neither case's ledger gains an entry."""
    one = LedgerNetwork(
        "https://example.org/cases/ledger-refuse-one", em_state=EM.NONE
    )
    two = LedgerNetwork(
        "https://example.org/cases/ledger-refuse-two", em_state=EM.NONE
    )
    dl = one.stores[MANAGER]
    two.send(_note_add(two, "ledger-refuse-seed"))
    held_one, held_two = _entries(one), _entries(two)
    foreign = _note_add(two, "ledger-refuse-foreign")

    result = run_tree(
        BTBridge(datalayer=dl),
        seeded_commit_tree(
            case_id=one.case_id,
            object_id=foreign.id_,
            semantic_type="add_note_to_case",
            payload_snapshot=json.loads(dump_outbound_body(foreign)),
        ),
        actor_id=MANAGER,
        sync_port=SyncActivityAdapter(dl),
    )

    assert result.status is Status.FAILURE
    assert "not the entry's case" in result.feedback_message
    assert _entries(one) == held_one
    assert _entries(two) == held_two
