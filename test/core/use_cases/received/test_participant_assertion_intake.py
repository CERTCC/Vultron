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
"""A participant's activity is an assertion until the CASE_MANAGER commits it.

Each actor has its own store (TB-06-007), joined only by delivered sealed
bodies (:class:`LedgerNetwork`).  The bystander engages the case; its one
``Join(VulnerabilityCase)`` body is delivered to the owner's replica and to
the CASE_MANAGER.  Only the CASE_MANAGER makes it part of the case's
history, as one ledger entry, and the replica reaches the same state only
from the ``Add(CaseLedgerEntry)`` that carries that entry (CLP-01, CLP-04-004,
CLP-07-001).
"""

import json
from typing import Any

import pytest

from test.support.ledger import ledger_entries
from test.support.objects import authored_at
from vultron.adapters.outbox_sealed_body import dump_outbound_body
from vultron.core.models._helpers.inbound import without_proofs
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.predicates.addressing import snapshot_actor_id
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.wire.as2.factories import rm_engage_case_activity

from ._ledger_network import BYSTANDER, MANAGER, OWNER, LedgerNetwork


def _engaging(case_id: str) -> tuple[LedgerNetwork, dict[str, Any]]:
    """A network with the bystander at VALID, and its stamped engage body.

    The body is addressed to the owner as well as the CASE_MANAGER, so the
    owner's replica passes its addressee door and reads the act itself.  It
    is stamped and signed once, so both receivers get the same bytes.
    """
    net = LedgerNetwork(case_id, em_state=EM.NONE)
    net.set_rm(BYSTANDER, RM.VALID)
    activity = rm_engage_case_activity(
        net.case(BYSTANDER),
        actor=BYSTANDER,
        to=[MANAGER, OWNER],
        at=authored_at(),
    )
    body = net.delivered_body(json.loads(dump_outbound_body(activity)))
    return net, body


def _entries(net: LedgerNetwork, actor_id: str) -> list[CaseLedgerEntry]:
    return ledger_entries(net.stores[actor_id], net.case_id)


@pytest.mark.spec("CLP-01-001")
def test_a_participants_act_waits_for_the_case_manager_to_process_it() -> None:
    """The bystander's act is a claim only the CASE_MANAGER can settle.

    Delivered to the owner's replica first, the engage is refused there,
    since the owner is not the case's CASE_MANAGER, and it moves nothing and
    adds no entry.  Only once the CASE_MANAGER has processed it into the
    ledger, and the replica has the resulting entry, does the replica record
    the bystander at ``ACCEPTED``.
    """
    net, body = _engaging("https://example.org/cases/assertion-awaits-cm")
    replica_entries = _entries(net, OWNER)

    at_replica = net.receive(OWNER, body)

    assert at_replica.disposition is HandlerDisposition.REFUSED
    assert "not the CASE_MANAGER" in (at_replica.reason or "")
    assert net.rm(OWNER, BYSTANDER) == RM.VALID
    assert _entries(net, OWNER) == replica_entries

    verdict = net.receive(MANAGER, body)
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    assert net.rm(MANAGER, BYSTANDER) == RM.ACCEPTED
    # Still unprojected at the replica until the entry reaches it.
    assert net.rm(OWNER, BYSTANDER) == RM.VALID

    assert "engage_case" in net.replay_ledger(OWNER)
    assert net.rm(OWNER, BYSTANDER) == RM.ACCEPTED


@pytest.mark.spec("CLP-01-002")
def test_the_receivers_role_alone_reads_the_act_as_an_assertion() -> None:
    """One body, no mode marker: the receiver's role decides what it is.

    The same sealed bytes reach both receivers.  The CASE_MANAGER, which
    holds the role, admits them as an assertion and ledgers them; the owner's
    replica, which does not, records nothing from them.  Nothing in the body
    states that it is an assertion: no key the factory's own dump lacks is
    added on the way, and none names a mode.
    """
    net, body = _engaging("https://example.org/cases/assertion-by-role")
    plain = json.loads(
        dump_outbound_body(
            rm_engage_case_activity(
                net.case(BYSTANDER),
                actor=BYSTANDER,
                to=[MANAGER, OWNER],
                at=authored_at(),
            )
        )
    )
    # The stamps every case activity carries (SYNC-18, SYNC-21, SIG) are the
    # only keys added; none of them says how the body is to be read.
    assert set(body) - set(plain) <= {
        "ledgerPosition",
        "senderSequence",
        "proof",
    }
    assert not [key for key in body if "assert" in key.lower()]
    manager_before = len(_entries(net, MANAGER))

    at_replica = net.receive(OWNER, body)
    verdict = net.receive(MANAGER, body)

    assert at_replica.disposition is HandlerDisposition.REFUSED
    assert "not the CASE_MANAGER" in (at_replica.reason or "")
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    assert [
        entry.log_object_id
        for entry in _entries(net, MANAGER)[manager_before:]
        if entry.semantic_type == "engage_case"
    ] == [body["id"]]
    assert net.rm(OWNER, BYSTANDER) == RM.VALID


@pytest.mark.spec("CLP-07-001")
def test_one_admitted_assertion_is_one_ledger_entry() -> None:
    """The engage is one entry; each other new entry is the CASE_MANAGER's own.

    The CASE_MANAGER commits the act once, and writes the status change it
    makes as a separate entry whose asserter is itself (CLP-07-013).  A
    second delivery of the same act adds nothing, so no act is ledgered
    twice.
    """
    net, body = _engaging("https://example.org/cases/one-entry-per-act")
    before = len(_entries(net, MANAGER))

    verdict = net.receive(MANAGER, body)
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    added = _entries(net, MANAGER)[before:]

    of_the_act = [e for e in added if e.log_object_id == body["id"]]
    assert len(of_the_act) == 1
    assert snapshot_actor_id(of_the_act[0].payload_snapshot["actor"]) == (
        BYSTANDER
    )
    others = [e for e in added if e.log_object_id != body["id"]]
    assert others, "the CASE_MANAGER wrote no status entry of its own"
    for entry in others:
        assert (
            snapshot_actor_id(entry.payload_snapshot.get("actor")) == MANAGER
        ), entry.semantic_type
    # Every entry records one distinct act.
    assert len({e.log_object_id for e in added}) == len(added)

    net.receive(MANAGER, body)
    assert len(_entries(net, MANAGER)) == before + len(added)


@pytest.mark.spec("CLP-04-004")
def test_fan_out_carries_the_committed_entry_itself_in_an_add() -> None:
    """Each announcement is an ``Add`` whose object is the stored entry.

    The replica must check the hash over what the CASE_MANAGER committed,
    so the object is the entry as stored, field for field, not a rebuilt or
    summarised form.  The object travels signed by the CASE_MANAGER
    (SIG-01-005); read as unsigned, as the replica's inbox reads it once the
    proof verifies (SIG-03-006), it is the stored entry exactly.
    """
    net, body = _engaging("https://example.org/cases/fan-out-envelope")
    before = len(_entries(net, MANAGER))
    verdict = net.receive(MANAGER, body)
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    committed = {e.id_: e for e in _entries(net, MANAGER)[before:]}
    assert committed

    announced = [
        announcement
        for announcement in net.ledger_announcements(OWNER)
        if announcement["object"]["id"] in committed
    ]

    assert sorted(a["object"]["id"] for a in announced) == sorted(committed)
    for announcement in announced:
        assert announcement["type"] == "Add"
        stored = committed[announcement["object"]["id"]]
        carried = CaseLedgerEntry.model_validate(
            without_proofs(announcement["object"])
        )
        assert carried.model_dump(mode="json") == stored.model_dump(
            mode="json"
        )
        assert announcement["object"]["entryHash"] == stored.entry_hash
