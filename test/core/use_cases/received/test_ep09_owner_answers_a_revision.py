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
"""The Case Owner's answer to a revision Invite is only its consent (EP-09-005).

The owner decides an open revision with its ``Update(EmbargoEvent)``; its
``Accept`` or ``Reject`` of the relayed revision Invite is its own consent
like any participant's (MSM-07-003, MSM-07-004).  Each test runs a
``LedgerNetwork`` with an embargo in force and a revision the proposer has
put to the CASE_MANAGER, delivers the revision Invite to the owner, and
delivers the owner's answer back to the CASE_MANAGER: its row for the
revision moves, and the register, EM and the embargo in force stay as they
were, with no decision committed.
"""

import json
from collections.abc import Callable

import pytest

from test.support.ledger import ledger_entries
from test.support.objects import authored_at
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)

from ._ledger_network import MANAGER, OWNER, LedgerNetwork
from .test_cm_embargo_acceptance import _propose_revision, _register

#: The CASE_MANAGER's entries that decide a proposal for the case: neither
#: may follow an answer to the Invite.
_DECISION_ENTRIES = {
    "activate_embargo_on_case",
    "reject_embargo_proposal_on_case",
}


@pytest.mark.spec("EP-09-005")
@pytest.mark.spec("MSM-07-003", "MSM-07-004")
@pytest.mark.parametrize(
    ("answer", "row_after", "entry"),
    [
        pytest.param(
            TriggerActivityAdapter.accept_embargo,
            EmbargoConsentState.AGREED,
            "accept_invite_to_embargo_on_case",
            id="accept",
        ),
        pytest.param(
            TriggerActivityAdapter.reject_embargo,
            EmbargoConsentState.DECLINED,
            "reject_invite_to_embargo_on_case",
            id="reject",
        ),
    ],
)
def test_the_owners_answer_to_a_revision_invite_is_only_its_consent(
    answer: Callable[..., tuple[str, str]],
    row_after: EmbargoConsentState,
    entry: str,
) -> None:
    net = LedgerNetwork(f"https://example.org/cases/ep09-owner-{entry}")
    revision_id = _propose_revision(net, "revision")
    net.deliver(MANAGER, to=OWNER, type_="Invite")
    (invite,) = net.queued(MANAGER, to=OWNER, type_="Invite")
    # Any default answer the owner's tree queued stays undelivered, so the
    # answer built here takes its number.
    net.withdraw_unsent_numbers(OWNER)
    register_before = _register(net, MANAGER)
    entries_before = len(ledger_entries(net.stores[MANAGER], net.case_id))
    assert net.case(MANAGER).em_state is EM.REVISE
    assert net.record(MANAGER, OWNER).consent_for(revision_id) != row_after

    _, sealed = answer(
        TriggerActivityAdapter(net.stores[OWNER]),
        proposal_id=invite.id_,
        case_id=net.case_id,
        actor=OWNER,
        to=[MANAGER],
        at=authored_at(),
    )
    verdict = net.receive(MANAGER, json.loads(sealed))

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    assert net.record(MANAGER, OWNER).consent_for(revision_id) == row_after
    case = net.case(MANAGER)
    assert _register(net, MANAGER) == register_before
    assert (
        case.embargo_register_status(revision_id)
        == EmbargoRegisterStatus.PROPOSED
    )
    assert case.em_state is EM.REVISE
    assert case.active_embargo_id == net.initial_embargo_id
    committed = [
        e.semantic_type
        for e in ledger_entries(net.stores[MANAGER], net.case_id)[
            entries_before:
        ]
    ]
    assert entry in committed
    assert _DECISION_ENTRIES.isdisjoint(committed), committed
