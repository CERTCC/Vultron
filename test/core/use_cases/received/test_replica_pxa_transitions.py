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
"""A non-manager participant's local CS follows a received CP, CX or CA.

CSB-04 to CSB-06 and CSB-13-001 say "A Participant ... MUST transition their
local CS".  ``test/core/behaviors/status/test_received_pxa_transitions.py``
covers the CASE_MANAGER's store.  This file covers a participant that is not
the CASE_MANAGER.  Such a participant receives the CP, CX or CA as the
CASE_MANAGER's commit of it, fanned out as ``Add(CaseLedgerEntry)``: a
participant messages only the CASE_MANAGER (PCR-08-001), and that commit is
what discharges "Emit CK" (MSM-03-008, MSM-05-002).

Each test uses one store per actor (TB-06-007).  The Case Owner reports P, X
or A to the CASE_MANAGER.  The bystander, a participant that is neither the
owner nor the CASE_MANAGER, is handed only the CASE_MANAGER's ledger
broadcast.  The test then reads the bystander's own copy of the case.  The
starting EM state (no embargo, a proposal, or an embargo in force) is seeded
into every store when ``LedgerNetwork`` builds the case.  The P/X/A and EM
``EXITED`` states a test starts from are reached through earlier ledger
entries.  An open revision (EM ``REVISE``) or a second open proposal is
written into every store directly, as ``test_ledger_replay_convergence.py``
seeds one.
"""

from typing import cast

import pytest

from test.support.embargo_ack import assert_nothing_queued
from test.support.objects import authored_at
from test.support.proposal_invites import index_open_proposal_invites
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.rm import RM
from vultron.wire.as2.factories import terminate_embargo_activity
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

from ._ledger_network import BYSTANDER, MANAGER, OWNER, LedgerNetwork
from .test_ledger_replay_convergence import (
    _owned,
    _propose_revision_everywhere,
)

#: A received CP, CX and CA, by shorthand: the ``pxa`` each one reports.
_CP = CS_pxa.Pxa
_CX = CS_pxa.pXa
_CA = CS_pxa.pxA


def _replica(net: LedgerNetwork) -> VulnerabilityCase:
    """The bystander's own copy of the case."""
    return net.case(BYSTANDER)


def _sync(net: LedgerNetwork) -> None:
    """Hand the bystander every ledger entry it has not applied yet."""
    applied = {e.log_index for e in _ledger_of(net, BYSTANDER)}
    for body in net.ledger_announcements(BYSTANDER):
        if body["object"]["logIndex"] not in applied:
            verdict = net.receive(BYSTANDER, body)
            assert verdict.disposition is HandlerDisposition.APPLIED, (
                body["object"]["semanticType"],
                verdict.reason,
            )


def _ledger_of(net: LedgerNetwork, actor_id: str) -> list[CaseLedgerEntry]:
    return [
        cast(CaseLedgerEntry, e)
        for e in net.stores[actor_id].list_objects("CaseLedgerEntry")
        if getattr(e, "context", None) == net.case_id
    ]


def _terminate(net: LedgerNetwork) -> None:
    """The Case Owner ends the embargo in force: EM ACTIVE → EXITED."""
    embargo = net.stores[OWNER].read(net.initial_embargo_id)
    assert isinstance(embargo, as_EmbargoEvent)
    net.send(
        terminate_embargo_activity(
            embargo,
            EmbargoTermination.other(),
            context=net.case_id,
            actor=OWNER,
            to=[MANAGER],
            at=authored_at(),
        )
    )


def _network_at(em: EM, slug: str) -> LedgerNetwork:
    """A network whose bystander holds the case at EM *em* and CS ``pxa``.

    EM ``EXITED`` is an embargo in force that the Case Owner ended, and
    ``REVISE`` an embargo in force with a revision proposed, so each is a
    state the EM grammar reaches.
    """
    start = EM.ACTIVE if em in (EM.EXITED, EM.REVISE) else em
    net = _owned(
        LedgerNetwork(
            f"https://example.org/cases/replica-pxa-{slug}", em_state=start
        )
    )
    if em is EM.EXITED:
        _terminate(net)
    elif em is EM.REVISE:
        _propose_revision_everywhere(net, days=30)
    index_open_proposal_invites(net.stores[MANAGER], net.case_id, MANAGER)
    _sync(net)
    replica = _replica(net)
    assert replica.em_state is em
    assert replica.current_status.pxa.state is CS_pxa.pxa
    return net


def _with_known(signal: CS_pxa, known: CS_pxa) -> CS_pxa:
    """*signal*'s bits added to the *known* ones.

    A report moves its sender's own status forward only (RSH-09-008), so a
    CX from an owner that already reported P states ``PX``: the X bit is
    what is new.
    """
    name = "".join(
        k if k.isupper() else s
        for s, k in zip(signal.name, known.name, strict=True)
    )
    return CS_pxa[name]


def _receive(net: LedgerNetwork, signal: CS_pxa) -> VulnerabilityCase:
    """The Case Owner reports *signal*; the bystander gets only the ledger.

    The bystander is not RM Closed, as every rule here asks, and it queues
    nothing in answer: the CASE_MANAGER's commit is the CK, so no
    participant emits one.
    """
    assert net.rm(BYSTANDER, BYSTANDER) is not RM.CLOSED
    queued_before = list(net.stores[BYSTANDER].outbox_list())
    announced_before = len(net.ledger_announcements(BYSTANDER))
    known = net.case(MANAGER).current_status.pxa.state
    net.send(net.pxa_report(OWNER, _with_known(signal, known)))
    fanned_out = [
        b["object"]["semanticType"]
        for b in net.ledger_announcements(BYSTANDER)[announced_before:]
    ]
    # The commit of the received report, fanned out, is the CK.
    assert "add_participant_status_to_participant" in fanned_out, fanned_out
    _sync(net)
    # The bystander emits no CK.
    assert_nothing_queued(net.stores[BYSTANDER], queued_before)
    replica = _replica(net)
    assert replica.current_status.id_ == net.case(MANAGER).current_status.id_
    return replica


def _held_pxa(case: VulnerabilityCase) -> list[CS_pxa]:
    """Each P/X/A state the case's status history holds, oldest first.

    The history holds the statuses inline; a bare id would mean the replica
    lost one, so it fails the check.
    """
    held = []
    for status in case.case_statuses:
        assert isinstance(status, CaseStatus), status
        held.append(status.pxa.state)
    return held


# ---------------------------------------------------------------------------
# CSB-04: receive CP
# ---------------------------------------------------------------------------


class TestReplicaReceivesCP:
    @pytest.mark.spec("CSB-04-001")
    @pytest.mark.parametrize("em", [EM.NONE, EM.EXITED])
    def test_cp_with_no_embargo_in_force_sets_p_at_the_replica(
        self, em: EM
    ) -> None:
        net = _network_at(em, f"cp-{em.name}")

        replica = _receive(net, _CP)

        assert replica.current_status.pxa.state is CS_pxa.Pxa
        assert replica.em_state is em

    @pytest.mark.spec("CSB-04-002")
    def test_cp_under_a_proposal_sets_p_at_the_replica(self) -> None:
        net = _network_at(EM.PROPOSED, "cp-proposed")

        replica = _receive(net, _CP)

        assert replica.current_status.pxa.state is CS_pxa.Pxa

    @pytest.mark.spec("CSB-04-003")
    @pytest.mark.parametrize("em", [EM.ACTIVE, EM.REVISE])
    def test_cp_under_an_embargo_in_force_sets_p_at_the_replica(
        self, em: EM
    ) -> None:
        net = _network_at(em, f"cp-{em.name}")

        replica = _receive(net, _CP)

        assert replica.current_status.pxa.state is CS_pxa.Pxa

    @pytest.mark.spec("CSB-04-004")
    @pytest.mark.parametrize("em", [EM.NONE, EM.EXITED])
    def test_a_duplicate_cp_moves_neither_cs_nor_em_at_the_replica(
        self, em: EM
    ) -> None:
        net = _network_at(em, f"cp-dup-{em.name}")
        _receive(net, _CP)
        held = _held_pxa(_replica(net))

        replica = _receive(net, _CP)

        assert replica.current_status.pxa.state is CS_pxa.Pxa
        assert replica.current_status.em.state is em
        assert replica.em_state is em
        # Any status the duplicate added restates P: no CS transition.
        assert set(_held_pxa(replica)[len(held) :]) <= {CS_pxa.Pxa}


# ---------------------------------------------------------------------------
# CSB-05: receive CX
# ---------------------------------------------------------------------------


class TestReplicaReceivesCX:
    @pytest.mark.spec("CSB-05-001")
    @pytest.mark.parametrize("em", [EM.NONE, EM.EXITED])
    def test_cx_with_no_embargo_in_force_sets_p_and_x_at_the_replica(
        self, em: EM
    ) -> None:
        net = _network_at(em, f"cx-{em.name}")

        replica = _receive(net, _CX)

        assert replica.current_status.pxa.state is CS_pxa.PXa
        assert replica.em_state is em

    @pytest.mark.spec("CSB-05-002")
    def test_cx_under_a_proposal_sets_p_and_x_at_the_replica(self) -> None:
        net = _network_at(EM.PROPOSED, "cx-proposed")

        replica = _receive(net, _CX)

        assert replica.current_status.pxa.state is CS_pxa.PXa

    @pytest.mark.spec("CSB-05-003")
    @pytest.mark.parametrize("em", [EM.ACTIVE, EM.REVISE])
    def test_cx_under_an_embargo_in_force_sets_p_and_x_at_the_replica(
        self, em: EM
    ) -> None:
        net = _network_at(em, f"cx-{em.name}")

        replica = _receive(net, _CX)

        assert replica.current_status.pxa.state is CS_pxa.PXa

    @pytest.mark.spec("CSB-05-004")
    def test_cx_on_a_public_case_sets_x_at_the_replica(self) -> None:
        net = _network_at(EM.NONE, "cx-public")
        _receive(net, _CP)

        replica = _receive(net, _CX)

        assert replica.current_status.pxa.state is CS_pxa.PXa

    @pytest.mark.spec("CSB-05-005")
    @pytest.mark.parametrize("em", [EM.NONE, EM.EXITED])
    def test_a_duplicate_cx_moves_neither_cs_nor_em_at_the_replica(
        self, em: EM
    ) -> None:
        net = _network_at(em, f"cx-dup-{em.name}")
        _receive(net, _CX)
        held = _held_pxa(_replica(net))

        replica = _receive(net, _CX)

        assert replica.current_status.pxa.state is CS_pxa.PXa
        assert replica.current_status.em.state is em
        assert replica.em_state is em
        assert set(_held_pxa(replica)[len(held) :]) <= {CS_pxa.PXa}


# ---------------------------------------------------------------------------
# CSB-06-004: receive CA on a public case
# ---------------------------------------------------------------------------


class TestReplicaReceivesCA:
    @pytest.mark.spec("CSB-06-004")
    @pytest.mark.parametrize(
        ("public", "attacked"),
        [(CS_pxa.Pxa, CS_pxa.PxA), (CS_pxa.PXa, CS_pxa.PXA)],
        ids=["Px", "PX"],
    )
    def test_ca_on_a_public_case_sets_a_at_the_replica(
        self, public: CS_pxa, attacked: CS_pxa
    ) -> None:
        net = _network_at(EM.NONE, f"ca-{public.name}")
        _receive(net, _CP if public is CS_pxa.Pxa else _CX)
        assert _replica(net).current_status.pxa.state is public

        replica = _receive(net, _CA)

        assert replica.current_status.pxa.state is attacked


# ---------------------------------------------------------------------------
# CSB-13-001: X without P also sets P
# ---------------------------------------------------------------------------


class TestReplicaNeverHoldsExploitWithoutPublic:
    @pytest.mark.spec("CSB-13-001")
    @pytest.mark.parametrize(
        ("prior", "after"),
        [(None, CS_pxa.PXa), (_CA, CS_pxa.PXA)],
        ids=["pxa", "pxA"],
    )
    def test_x_on_a_non_public_case_reaches_the_replica_with_p(
        self, prior: CS_pxa | None, after: CS_pxa
    ) -> None:
        """The replica sets P with X: no status it ever holds is ``pX``."""
        net = _network_at(EM.NONE, f"x-sets-p-{after.name}")
        if prior is not None:
            _receive(net, prior)

        replica = _receive(net, _CX)

        assert replica.current_status.pxa.state is after
        held = _held_pxa(replica)
        assert not [s for s in held if s.name[:2] == "pX"], held


# ---------------------------------------------------------------------------
# CSB-04-005, CSB-05-006, CSB-06-006: the CASE_MANAGER abandons each proposal
# ---------------------------------------------------------------------------


class TestThreatAbandonsEachOpenProposal:
    """With two proposals open, a received CP, CX or CA abandons both.

    The CASE_MANAGER-store tests in ``test_received_pxa_transitions.py``
    open one proposal, so they cannot tell "each open proposal" from "the
    first one".  Here a counter-proposal is open beside the first, and the
    replica must follow the CASE_MANAGER to EM None.
    """

    @pytest.mark.spec("CSB-04-005")
    @pytest.mark.spec("CSB-05-006")
    @pytest.mark.spec("CSB-06-006")
    @pytest.mark.parametrize("signal", [_CP, _CX, _CA], ids=["CP", "CX", "CA"])
    def test_a_threat_abandons_every_open_proposal(
        self, signal: CS_pxa
    ) -> None:
        net = _network_at(EM.PROPOSED, f"abandon-{signal.name}")
        counter = _propose_revision_everywhere(net, days=30)
        index_open_proposal_invites(net.stores[MANAGER], net.case_id, MANAGER)
        _sync(net)
        opened = {net.initial_embargo_id, counter.id_}
        assert set(net.case(MANAGER).proposed_embargo_ids) == opened

        _receive(net, signal)

        for actor_id in (MANAGER, BYSTANDER):
            case = net.case(actor_id)
            assert list(case.proposed_embargo_ids) == [], actor_id
            assert case.em_state is EM.NONE, actor_id
            assert case.current_status.em.state is EM.NONE, actor_id
            abandoned = {
                entry.id_: entry.status
                for entry in case.embargo_register
                if entry.id_ in opened
            }
            assert set(abandoned) == opened, (actor_id, abandoned)
            assert EmbargoRegisterStatus.PROPOSED not in abandoned.values()
