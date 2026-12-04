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

"""Tests for vultron.core.predicates.participants."""

import pytest

from test.support.objects import make
from vultron.core.models.case_participant import (
    CaseActorParticipant,
    CaseParticipant,
)
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.predicates.participants import (
    all_participants_rm_closed,
    vendor_vf_invariant_ok,
)
from vultron.core.states.cs import CS_vf
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole

_CONTEXT = "urn:uuid:case-context"
_ACTOR = "urn:uuid:actor-1"


def _make_participant(
    rm_state: RM,
    roles: list[CVDRole] | None = None,
    actor_id: str = _ACTOR,
) -> CaseParticipant:
    """Return a CaseParticipant with one ParticipantStatus at *rm_state*."""
    p = make(
        CaseParticipant,
        attributed_to=actor_id,
        context=_CONTEXT,
        case_roles=roles or [],
    )
    # Clear auto-seeded status and add one at the desired RM state.
    p.participant_statuses = [
        make(
            ParticipantStatus,
            context=_CONTEXT,
            attributed_to=actor_id,
            rm=RmDimension(state=rm_state),
        )
    ]
    return p


class TestAllParticipantsRmClosed:
    def test_empty_list_returns_true(self) -> None:
        assert all_participants_rm_closed([]) is True

    @pytest.mark.spec("CM-11-041")
    def test_inert_invitee_is_not_counted(self) -> None:
        """An invitee that never accepted its stub Invite is skipped."""
        closed = _make_participant(RM.CLOSED, actor_id="urn:uuid:a")
        silent = _make_participant(RM.RECEIVED, actor_id="urn:uuid:b")
        silent.joined = False
        assert all_participants_rm_closed([closed, silent]) is True

    @pytest.mark.spec("CM-11-041")
    def test_joined_participant_at_received_still_counts(self) -> None:
        closed = _make_participant(RM.CLOSED, actor_id="urn:uuid:a")
        joined = _make_participant(RM.RECEIVED, actor_id="urn:uuid:b")
        assert all_participants_rm_closed([closed, joined]) is False

    def test_single_closed_participant_returns_true(self) -> None:
        p = _make_participant(RM.CLOSED)
        assert all_participants_rm_closed([p]) is True

    def test_single_open_participant_returns_false(self) -> None:
        p = _make_participant(RM.ACCEPTED)
        assert all_participants_rm_closed([p]) is False

    def test_all_closed_returns_true(self) -> None:
        participants = [
            _make_participant(RM.CLOSED, actor_id="urn:uuid:actor-1"),
            _make_participant(RM.CLOSED, actor_id="urn:uuid:actor-2"),
        ]
        assert all_participants_rm_closed(participants) is True

    def test_one_not_closed_returns_false(self) -> None:
        participants = [
            _make_participant(RM.CLOSED, actor_id="urn:uuid:actor-1"),
            _make_participant(RM.ACCEPTED, actor_id="urn:uuid:actor-2"),
        ]
        assert all_participants_rm_closed(participants) is False

    def test_open_case_manager_returns_false(self) -> None:
        """A CASE_MANAGER still at RM.ACCEPTED blocks convergence.

        The CASE_MANAGER used to be skipped here as "a coordinator". It has a
        full RM lifecycle (ADR-0051, CM-23-005) and CM-23-010 defines
        ``RM.CLOSED`` on its record as "the Case Owner has left and the case is
        fully closed", so exempting it made this predicate report a closed case
        whose own authority was still open — the mask over ISSUE-2505.
        ``AllParticipantsRMClosedConditionNode`` dropped the same skip earlier;
        this was the surviving copy.
        """
        case_manager = _make_participant(
            RM.ACCEPTED, roles=[CVDRole.CASE_MANAGER]
        )
        regular = _make_participant(RM.CLOSED)
        assert all_participants_rm_closed([case_manager, regular]) is False

    def test_closed_case_manager_returns_true(self) -> None:
        """A CASE_MANAGER at RM.CLOSED converges like any other participant."""
        case_manager = _make_participant(
            RM.CLOSED, roles=[CVDRole.CASE_MANAGER]
        )
        regular = _make_participant(RM.CLOSED)
        assert all_participants_rm_closed([case_manager, regular]) is True

    def test_only_open_case_manager_returns_false(self) -> None:
        """A list of only an open CASE_MANAGER is not vacuously converged."""
        case_manager = _make_participant(
            RM.ACCEPTED, roles=[CVDRole.CASE_MANAGER]
        )
        assert all_participants_rm_closed([case_manager]) is False

    def test_participant_no_status_returns_false(self) -> None:
        """A participant with no status records is treated as not converged."""
        p = make(
            CaseParticipant,
            attributed_to=_ACTOR,
            context=_CONTEXT,
        )
        p.participant_statuses = []
        assert all_participants_rm_closed([p]) is False

    def test_rm_start_returns_false(self) -> None:
        p = _make_participant(RM.START)
        assert all_participants_rm_closed([p]) is False

    def test_rm_received_returns_false(self) -> None:
        p = _make_participant(RM.RECEIVED)
        assert all_participants_rm_closed([p]) is False

    def test_rm_valid_returns_false(self) -> None:
        p = _make_participant(RM.VALID)
        assert all_participants_rm_closed([p]) is False

    def test_rm_deferred_returns_false(self) -> None:
        p = _make_participant(RM.DEFERRED)
        assert all_participants_rm_closed([p]) is False

    def test_rm_invalid_returns_false(self) -> None:
        p = _make_participant(RM.INVALID)
        assert all_participants_rm_closed([p]) is False

    def test_case_actor_participant_is_checked(self) -> None:
        """CaseActorParticipant (COORDINATOR + CASE_MANAGER) is checked, not excluded.

        A freshly constructed one carries no ``RM.CLOSED`` status, so it fails
        convergence on the same no-status/not-closed grounds as anyone else.
        """
        ca = make(
            CaseActorParticipant,
            attributed_to="urn:uuid:case-actor",
            context=_CONTEXT,
        )
        regular = _make_participant(RM.CLOSED)
        assert all_participants_rm_closed([ca, regular]) is False

    def test_mixed_roles_including_case_manager_is_checked(self) -> None:
        """CASE_MANAGER among multiple roles earns no exemption either."""
        p = _make_participant(
            RM.ACCEPTED,
            roles=[CVDRole.COORDINATOR, CVDRole.CASE_MANAGER],
        )
        assert all_participants_rm_closed([p]) is False


@pytest.mark.spec("PRM-06-002")
class TestVendorVfInvariantOk:
    """vendor_vf_invariant_ok: VENDOR participant cannot hold CS_vf.vf (ADR-0121, PRM-06-002)."""

    def test_none_vf_state_always_ok(self) -> None:
        assert vendor_vf_invariant_ok([CVDRole.VENDOR], None) is True

    def test_vendor_with_vf_fails(self) -> None:
        assert vendor_vf_invariant_ok([CVDRole.VENDOR], CS_vf.vf) is False

    def test_vendor_with_Vf_ok(self) -> None:
        assert vendor_vf_invariant_ok([CVDRole.VENDOR], CS_vf.Vf) is True

    def test_vendor_with_VF_ok(self) -> None:
        assert vendor_vf_invariant_ok([CVDRole.VENDOR], CS_vf.VF) is True

    def test_non_vendor_with_vf_ok(self) -> None:
        assert vendor_vf_invariant_ok([CVDRole.COORDINATOR], CS_vf.vf) is True

    def test_non_vendor_with_Vf_ok(self) -> None:
        assert vendor_vf_invariant_ok([CVDRole.COORDINATOR], CS_vf.Vf) is True

    def test_empty_roles_with_vf_ok(self) -> None:
        assert vendor_vf_invariant_ok([], CS_vf.vf) is True

    def test_vendor_plus_coordinator_with_vf_fails(self) -> None:
        assert (
            vendor_vf_invariant_ok(
                [CVDRole.VENDOR, CVDRole.COORDINATOR], CS_vf.vf
            )
            is False
        )
