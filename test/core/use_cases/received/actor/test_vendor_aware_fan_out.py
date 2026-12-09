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
"""A Vendor that joins announces its Vendor Aware state to the case (CSB-09-002).

The invited Vendor's reply to the stub Invite is the evidence that it knows
of the case, so the CASE_MANAGER moves the Vendor's VF state from ``vf`` to
``Vf`` (CM-11-009).  The Vendor does not message its peers itself: it
messages only the CASE_MANAGER (PCR-08-001), and the CASE_MANAGER's ledger
entry for the new status, fanned out as ``Add(CaseLedgerEntry)``, is the CV
the other participants receive.
"""

from typing import Any, cast

import pytest

from test.core.use_cases.received.actor.test_case_joining_replies import (  # noqa: F401
    _JoiningCase,
    joining_case,
)
from test.support.objects import authored_at, make
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.cs import CS_vf
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import rm_accept_invite_to_case_activity

#: A participant already active in the case when the Vendor joins.
_PEER = "https://example.org/actors/reporter-join"


def _seat_active_peer(joining: _JoiningCase) -> None:
    """Add an active Reporter to the case the Vendor is joining."""
    case = cast(VulnerabilityCase, joining.dl.read(joining.case.id_))
    peer = make(
        CaseParticipant,
        id_=f"{case.id_}/participants/reporter-join",
        attributed_to=_PEER,
        context=case.id_,
        case_roles=[CVDRole.REPORTER],
        joined=True,
    )
    joining.dl.create(peer)
    case.case_participants.append(peer.id_)
    case.actor_participant_index[_PEER] = peer.id_
    joining.dl.save(case)


def _status_entries_sent_to(
    joining: _JoiningCase, recipient: str
) -> list[dict[str, Any]]:
    """The ParticipantStatus of each status entry fanned out to *recipient*."""
    sent = []
    for call in joining.sync_port.send_add_log_entry.call_args_list:
        entry = call.kwargs["entry"]
        if (
            recipient in call.kwargs.get("to", [])
            and entry.semantic_type == "add_participant_status_to_participant"
        ):
            sent.append(entry.payload_snapshot["object"])
    return sent


@pytest.mark.spec("CSB-09-002")
def test_the_joining_vendors_vendor_aware_status_reaches_the_other_participants(
    joining_case: _JoiningCase,  # noqa: F811
) -> None:
    """The Vendor's ``Vf`` status entry is fanned out to the active peer.

    The peer never hears from the Vendor directly; the entry the
    CASE_MANAGER commits for the Vendor's new status is the CV it receives.
    """
    _seat_active_peer(joining_case)

    verdict = joining_case.route(
        rm_accept_invite_to_case_activity(
            joining_case.stub_invite,
            actor=joining_case.invitee_id,
            to=[joining_case.case_actor_id],
            at=authored_at(),
        )
    )

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    announced = _status_entries_sent_to(joining_case, _PEER)
    assert [(s["attributedTo"], s["vfState"]) for s in announced] == [
        (joining_case.invitee_id, CS_vf.Vf.value)
    ], announced
