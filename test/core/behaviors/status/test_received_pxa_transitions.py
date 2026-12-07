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
"""Receiving CP, CX and CA moves the case's P, X and A bits (CSB-04 to CSB-06).

Each requirement here is about the CS state a received CP, CX or CA leaves,
for one EM state, and about the CASE_MANAGER's EM move when an open proposal
meets the threat.  P, X and A are participant-agnostic: they live in the
case's shared ``CaseStatus`` (SM-10-002), which the CASE_MANAGER writes and
every replica copies from the ledger without re-deciding it (CM-23-016).  So
"their local CS" is the case's current status in the CASE_MANAGER's store,
and the tests run the received ``Add(ParticipantStatus)`` tree there, as the
CSB-06-001 tests in ``test_add_participant_status_bt.py`` do.

The sender is the Case Owner, whose P, X or A report is adopted without a
call-out (RSH-07-006).  Its participant record is at RM ``START``, which is
not Closed, as every requirement here asks.
"""

from collections.abc import Callable
from typing import Any

import pytest
from py_trees.common import Status

from test.core.behaviors.status.test_add_participant_status_bt import (
    ACTOR_ID,
    CASE_ID,
    CASE_MANAGER_ID,
    CM_PARTICIPANT_ID,
    PARTICIPANT_ID,
    _case_status_entries,
    _cm_store_with_embargo,
    _pxa_report,
    _run_at_case_manager,
    _seed_case_pxa,
)
from test.support.embargo_register import terminate
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_status import CaseStatus
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant

#: A received CP, CX and CA, by shorthand: the ``pxa`` each one reports.
_CP = CS_pxa.Pxa
_CX = CS_pxa.pXa
_CA = CS_pxa.pxA


def _store_without_embargo() -> SqliteDataLayer:
    """The CASE_MANAGER's store: the vendor (Case Owner) and the
    CASE_MANAGER seated on a case that has never had an embargo (EM N)."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=CASE_MANAGER_ID)
    vendor = make(
        as_CaseParticipant,
        id_=PARTICIPANT_ID,
        context=CASE_ID,
        attributed_to=ACTOR_ID,
        case_roles=[CVDRole.CASE_OWNER],
    )
    manager = make(
        as_CaseParticipant,
        id_=CM_PARTICIPANT_ID,
        context=CASE_ID,
        attributed_to=CASE_MANAGER_ID,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    case = make(
        VulnerabilityCase,
        id_=CASE_ID,
        name="Received threat case",
        attributed_to=CASE_MANAGER_ID,
    )
    case.add_participant(vendor)
    case.add_participant(manager)
    dl.create(case)
    dl.create(vendor)
    dl.create(manager)
    return dl


def _store_at(em: EM) -> SqliteDataLayer:
    """The CASE_MANAGER's store with the case's EM state at *em*.

    EM ``EXITED`` is an embargo that was in force and was terminated early,
    so the case reached X through A, as the EM grammar allows.
    """
    if em is EM.NONE:
        dl = _store_without_embargo()
    elif em is EM.EXITED:
        dl = _cm_store_with_embargo(EM.ACTIVE)
        case = _case(dl)
        terminate(case)
        dl.save(case)
    elif em is EM.PROPOSED:
        dl = _cm_store_with_embargo(em)
        _index_the_proposals_invite(dl)
    else:
        dl = _cm_store_with_embargo(em)
    assert _case(dl).em_state is em
    return dl


def _index_the_proposals_invite(dl: SqliteDataLayer) -> None:
    """Hold the CASE_MANAGER's own Invite for each open proposal and index
    it, so the abandonment can withdraw it (MSM-02-006).

    The CASE_MANAGER sent the Invite: an Invite from the vendor would take
    the vendor's next sender sequence number, and the CASE_MANAGER would
    then hold the vendor's status report until that number arrived
    (SYNC-21-010).
    """
    case = _case(dl)
    for embargo_id in case.proposed_embargo_ids:
        invite_id, _blob = TriggerActivityAdapter(dl).propose_embargo(
            embargo_id=embargo_id,
            case_id=CASE_ID,
            actor=CASE_MANAGER_ID,
            at=authored_at(),
            # Ledgered, not sent, so it names the CASE_MANAGER (ADR-0205).
            invitee=CASE_MANAGER_ID,
        )
        case.pending_embargo_proposal_index[embargo_id] = invite_id
    dl.save(case)


def _case(dl: SqliteDataLayer) -> VulnerabilityCase:
    case = dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    return case


def _sender_rm(dl: SqliteDataLayer) -> RM:
    """The receiving side's precondition: the sender is not RM Closed."""
    vendor = dl.read(PARTICIPANT_ID)
    assert isinstance(vendor, CaseParticipant)
    statuses = vendor.participant_statuses
    return statuses[-1].rm.state if statuses else RM.START


def _receive(
    dl: SqliteDataLayer, make_payload: Callable[..., Any], pxa: CS_pxa
) -> VulnerabilityCase:
    """Deliver the Case Owner's *pxa* report to the CASE_MANAGER."""
    assert _sender_rm(dl) is not RM.CLOSED
    result = _run_at_case_manager(dl, make_payload(_pxa_report(pxa)))
    assert result.status == Status.SUCCESS, result.feedback_message
    return _case(dl)


def _open_proposal_ids(case: VulnerabilityCase) -> list[str]:
    return list(case.proposed_embargo_ids)


def _assert_committed_unchanged(
    dl: SqliteDataLayer, before: CaseStatus
) -> None:
    """Any case status the CASE_MANAGER commits for a duplicate restates the
    P/X/A and EM it already held, so no replica moves either."""
    for entry in _case_status_entries(dl):
        committed = entry.payload_snapshot["object"]
        assert committed["pxaState"] == before.pxa.state.name, committed
        assert committed["emState"] == before.em.state.value, committed


# ---------------------------------------------------------------------------
# CSB-04: receive CP
# ---------------------------------------------------------------------------


class TestReceiveCP:
    """A received CP sets P in every EM state (CSB-04-001 to CSB-04-003)."""

    @pytest.mark.spec("CSB-04-001")
    @pytest.mark.parametrize("em", [EM.NONE, EM.EXITED])
    def test_cp_with_no_embargo_in_force_sets_p(
        self, make_payload: Callable[..., Any], em: EM
    ) -> None:
        dl = _store_at(em)

        case = _receive(dl, make_payload, _CP)

        assert case.current_status.pxa.state is CS_pxa.Pxa
        # Nothing to tear down: EM stays where it was.
        assert case.em_state is em

    @pytest.mark.spec("CSB-04-002")
    @pytest.mark.spec("CSB-04-005")
    def test_cp_under_a_proposal_sets_p_and_abandons_the_proposal(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """P is set, and the CASE_MANAGER abandons every open proposal, so
        EM goes back to None (EMB-16-001)."""
        dl = _store_at(EM.PROPOSED)
        assert _open_proposal_ids(_case(dl))

        case = _receive(dl, make_payload, _CP)

        assert case.current_status.pxa.state is CS_pxa.Pxa
        assert _open_proposal_ids(case) == []
        assert case.em_state is EM.NONE
        assert case.current_status.em.state is EM.NONE

    @pytest.mark.spec("CSB-04-003")
    @pytest.mark.parametrize("em", [EM.ACTIVE, EM.REVISE])
    def test_cp_under_an_embargo_in_force_sets_p(
        self, make_payload: Callable[..., Any], em: EM
    ) -> None:
        dl = _store_at(em)

        case = _receive(dl, make_payload, _CP)

        assert case.current_status.pxa.state is CS_pxa.Pxa

    @pytest.mark.spec("CSB-04-004")
    @pytest.mark.parametrize("em", [EM.NONE, EM.EXITED])
    def test_a_duplicate_cp_moves_neither_cs_nor_em(
        self, make_payload: Callable[..., Any], em: EM
    ) -> None:
        dl = _store_at(em)
        _seed_case_pxa(dl, CS_pxa.Pxa)
        before = _case(dl).current_status

        case = _receive(dl, make_payload, _CP)

        assert case.current_status.pxa.state is before.pxa.state
        assert case.em_state is em
        assert case.current_status.em.state is before.em.state
        _assert_committed_unchanged(dl, before)


# ---------------------------------------------------------------------------
# CSB-05: receive CX
# ---------------------------------------------------------------------------


class TestReceiveCX:
    """A received CX sets X, and P with it when P was unset (CSB-05-001 to
    CSB-05-005)."""

    @pytest.mark.spec("CSB-05-001")
    @pytest.mark.parametrize("em", [EM.NONE, EM.EXITED])
    def test_cx_with_no_embargo_in_force_sets_p_and_x(
        self, make_payload: Callable[..., Any], em: EM
    ) -> None:
        dl = _store_at(em)

        case = _receive(dl, make_payload, _CX)

        assert case.current_status.pxa.state is CS_pxa.PXa
        assert case.em_state is em

    @pytest.mark.spec("CSB-05-002")
    @pytest.mark.spec("CSB-05-006")
    def test_cx_under_a_proposal_sets_p_and_x_and_abandons_the_proposal(
        self, make_payload: Callable[..., Any]
    ) -> None:
        dl = _store_at(EM.PROPOSED)
        assert _open_proposal_ids(_case(dl))

        case = _receive(dl, make_payload, _CX)

        assert case.current_status.pxa.state is CS_pxa.PXa
        assert _open_proposal_ids(case) == []
        assert case.em_state is EM.NONE
        assert case.current_status.em.state is EM.NONE

    @pytest.mark.spec("CSB-05-003")
    @pytest.mark.parametrize("em", [EM.ACTIVE, EM.REVISE])
    def test_cx_under_an_embargo_in_force_sets_p_and_x(
        self, make_payload: Callable[..., Any], em: EM
    ) -> None:
        dl = _store_at(em)

        case = _receive(dl, make_payload, _CX)

        assert case.current_status.pxa.state is CS_pxa.PXa

    @pytest.mark.spec("CSB-05-004")
    def test_cx_on_a_public_case_sets_x(
        self, make_payload: Callable[..., Any]
    ) -> None:
        dl = _store_at(EM.NONE)
        _seed_case_pxa(dl, CS_pxa.Pxa)

        case = _receive(dl, make_payload, _CX)

        assert case.current_status.pxa.state is CS_pxa.PXa

    @pytest.mark.spec("CSB-05-005")
    @pytest.mark.parametrize("em", [EM.NONE, EM.EXITED])
    def test_a_duplicate_cx_moves_neither_cs_nor_em(
        self, make_payload: Callable[..., Any], em: EM
    ) -> None:
        dl = _store_at(em)
        _seed_case_pxa(dl, CS_pxa.PXa)
        before = _case(dl).current_status

        case = _receive(dl, make_payload, _CX)

        assert case.current_status.pxa.state is CS_pxa.PXa
        assert case.em_state is em
        assert case.current_status.em.state is before.em.state
        _assert_committed_unchanged(dl, before)


# ---------------------------------------------------------------------------
# CSB-06: receive CA
# ---------------------------------------------------------------------------


class TestReceiveCA:
    """A received CA sets A (CSB-06-004) and, at the CASE_MANAGER, abandons
    an open proposal (CSB-06-006)."""

    @pytest.mark.spec("CSB-06-004")
    @pytest.mark.parametrize(
        ("public", "attacked"),
        [(CS_pxa.Pxa, CS_pxa.PxA), (CS_pxa.PXa, CS_pxa.PXA)],
        ids=["Px", "PX"],
    )
    def test_ca_on_a_public_case_sets_a(
        self,
        make_payload: Callable[..., Any],
        public: CS_pxa,
        attacked: CS_pxa,
    ) -> None:
        dl = _store_at(EM.NONE)
        _seed_case_pxa(dl, public)

        case = _receive(dl, make_payload, _CA)

        assert case.current_status.pxa.state is attacked

    @pytest.mark.spec("CSB-06-006")
    def test_ca_under_a_proposal_abandons_the_proposal(
        self, make_payload: Callable[..., Any]
    ) -> None:
        dl = _store_at(EM.PROPOSED)
        assert _open_proposal_ids(_case(dl))

        case = _receive(dl, make_payload, _CA)

        assert case.current_status.pxa.state is CS_pxa.pxA
        assert _open_proposal_ids(case) == []
        assert case.em_state is EM.NONE
        assert case.current_status.em.state is EM.NONE


# ---------------------------------------------------------------------------
# CSB-13-001: X without P also sets P
# ---------------------------------------------------------------------------


class TestExploitPublicSetsPublic:
    """Setting X on a case whose P is unset sets P in the same transition
    (the pX → PX invariant, CSB-13-001)."""

    @pytest.mark.spec("CSB-13-001")
    @pytest.mark.parametrize(
        ("before", "after"),
        [(CS_pxa.pxa, CS_pxa.PXa), (CS_pxa.pxA, CS_pxa.PXA)],
        ids=["pxa", "pxA"],
    )
    def test_x_on_a_non_public_case_is_committed_with_p(
        self,
        make_payload: Callable[..., Any],
        before: CS_pxa,
        after: CS_pxa,
    ) -> None:
        """The one case status committed for the X carries P too: no
        committed status, and so no replica, ever holds ``pX``."""
        dl = _store_at(EM.NONE)
        if before is not CS_pxa.pxa:
            _seed_case_pxa(dl, before)

        case = _receive(dl, make_payload, _CX)

        assert case.current_status.pxa.state is after
        committed = [
            e.payload_snapshot["object"]["pxaState"]
            for e in _case_status_entries(dl)
        ]
        assert committed == [after.name], committed
