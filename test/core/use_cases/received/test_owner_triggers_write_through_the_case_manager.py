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
"""The rest of the Case Owner's case-changing triggers leave its copy alone.

``test_replica_writes_through_the_case_manager.py`` runs six of a Case
Owner's triggers.  This file runs the others a Case Owner that is not the
CASE_MANAGER can run on a case: propose, accept and reject an embargo,
invite an actor, reinstate a participant, add an object, offer a
participant role, and engage or defer the case (PCR-03-002).  Each runs in a
:class:`LedgerNetwork`, one store per actor, and must leave the Owner's
case file as it was and address everything it sends to the CASE_MANAGER
alone: the Owner's copy changes only from the CASE_MANAGER's ledger entry.
"""

import pytest

from test.support.act_runner import run_in_act
from test.support.addressing import addressees
from vultron.core.states.em import EM

from ._ledger_network import MANAGER, OWNER
from ._owner_triggers import (
    OwnerTrigger,
    Setup,
    accept_embargo,
    add_object,
    bystander_removed,
    case_file,
    case_has_a_summary,
    defer,
    engage,
    invite_actor,
    new_bodies,
    nothing,
    offer_participant_role,
    owner_network,
    owner_validated,
    propose_embargo,
    proposer_revises,
    reinstate_participant,
    reject_embargo,
)


@pytest.mark.spec("PCR-03-002")
@pytest.mark.parametrize(
    ("trigger", "em_state", "setup"),
    [
        pytest.param(propose_embargo, EM.NONE, nothing, id="propose-embargo"),
        pytest.param(
            accept_embargo, EM.ACTIVE, proposer_revises, id="accept-embargo"
        ),
        pytest.param(
            reject_embargo, EM.ACTIVE, proposer_revises, id="reject-embargo"
        ),
        pytest.param(
            invite_actor, EM.ACTIVE, case_has_a_summary, id="invite-actor"
        ),
        pytest.param(
            reinstate_participant,
            EM.ACTIVE,
            bystander_removed,
            id="reinstate-participant",
        ),
        pytest.param(add_object, EM.ACTIVE, nothing, id="add-object"),
        pytest.param(
            offer_participant_role,
            EM.ACTIVE,
            nothing,
            id="offer-participant-role",
        ),
        pytest.param(engage, EM.ACTIVE, owner_validated, id="engage"),
        pytest.param(defer, EM.ACTIVE, owner_validated, id="defer"),
    ],
)
def test_the_owners_other_triggers_ask_the_case_manager_and_leave_its_copy_alone(
    trigger: OwnerTrigger, em_state: EM, setup: Setup
) -> None:
    """The Owner's case file is unchanged, and what the trigger sent is
    addressed to the CASE_MANAGER alone, which is the only actor that
    records the change (PCR-03-002, PCR-08-001).

    An embargo answer, an engage or a defer changes the Owner's own
    participant record once it is recorded; until the CASE_MANAGER's ledger
    entry for it arrives, the Owner's copy still shows the state before it.
    """
    net = owner_network(
        f"https://example.org/cases/owner-other-triggers-{trigger.__name__}",
        em_state,
    )
    setup(net)
    dl = net.stores[OWNER]
    before = case_file(dl, net.case_id)
    queued_before = set(dl.outbox_list())

    run_in_act(trigger(dl, net.case_id))

    assert case_file(dl, net.case_id) == before
    sent = new_bodies(dl, queued_before)
    assert sent, "the trigger sent the CASE_MANAGER nothing to record"
    assert all(set(addressees(body)) == {MANAGER} for body in sent), [
        (body["type"], set(addressees(body))) for body in sent
    ]
