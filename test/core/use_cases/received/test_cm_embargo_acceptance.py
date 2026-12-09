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
"""Who an embargo acceptance moves, and whose clock stamps it (CM-04, CM-10).

Each actor has its own store, joined only by delivered sealed bodies
(``LedgerNetwork``, TB-06-007), so each test drives the received use cases
the inbox routes to:

- the Case Owner's activation of an embargo is applied by the CASE_MANAGER
  to the case's embargo register, and a replica that only follows the
  CASE_MANAGER's ledger reaches the same register (CM-04-003);
- a participant other than the Case Owner that accepts an embargo moves its
  own consent row for that embargo and nothing else (CM-04-008);
- the acceptance is stamped with the CASE_MANAGER's own time of receipt,
  not the time the participant's Accept claims (CM-10-002).
"""

import json
from datetime import datetime, timedelta
from typing import Any

import pytest

from test.support.act_runner import in_act
from test.support.future_dates import days_from_now
from test.support.ledger import ledger_entries
from test.support.objects import authored_at, make
from test.support.owner_decision import owner_decision_body
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.outbox_sealed_body import dump_outbound_body
from vultron.core.models._helpers import now_utc
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.wire.as2.factories import em_propose_embargo_activity
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

from ._ledger_network import (
    BROADCAST,
    BYSTANDER,
    MANAGER,
    OWNER,
    PROPOSER,
    LedgerNetwork,
)

_ACCEPT_ENTRY = "accept_invite_to_embargo_on_case"


def _propose_revision(net: LedgerNetwork, suffix: str) -> str:
    """PROPOSER sends the CASE_MANAGER a revision; returns its embargo id."""
    revision = make(
        as_EmbargoEvent,
        id_=f"{net.case_id}/embargo_events/{suffix}",
        content=f"Terms {suffix}",
        context=net.case_id,
        end_time=days_from_now(30),
    )
    proposal = em_propose_embargo_activity(
        revision,
        context=net.case_id,
        actor=PROPOSER,
        to=[MANAGER],
        id_=f"{net.case_id}/embargo_proposals/{suffix}",
        at=authored_at(),
    )
    verdict = net.receive(MANAGER, json.loads(dump_outbound_body(proposal)))
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    return revision.id_


def _bystander_accept_body(
    net: LedgerNetwork, *, claimed_at: datetime | None = None
) -> dict[str, Any]:
    """BYSTANDER's own Accept of the Invite the CASE_MANAGER relayed to it.

    The Invite is delivered first, so BYSTANDER's store holds what it
    answers; the default answer its tree queued is withdrawn unsent, so the
    Accept built here, authored at *claimed_at*, is the one delivered.
    """
    net.deliver(MANAGER, to=BYSTANDER, type_="Invite")
    (invite,) = net.queued(MANAGER, to=BYSTANDER, type_="Invite")
    net.withdraw_unsent_numbers(BYSTANDER)
    _, sealed = TriggerActivityAdapter(net.stores[BYSTANDER]).accept_embargo(
        proposal_id=invite.id_,
        case_id=net.case_id,
        actor=BYSTANDER,
        to=[MANAGER],
        at=claimed_at or authored_at(),
    )
    return json.loads(sealed)


def _rows(net: LedgerNetwork) -> dict[tuple[str, str], EmbargoConsentState]:
    """Every consent row the CASE_MANAGER holds, keyed (actor, embargo)."""
    case = net.case(MANAGER)
    rows: dict[tuple[str, str], EmbargoConsentState] = {}
    for actor_id, participant_id in case.actor_participant_index.items():
        record = net.stores[MANAGER].read(participant_id)
        assert isinstance(record, CaseParticipant)
        for row in record.embargo_consents:
            rows[(actor_id, row.embargo_id)] = row.state
    return rows


def _register(net: LedgerNetwork, actor_id: str) -> dict[str, str]:
    """*actor_id*'s embargo register, as each embargo's status."""
    return {
        embargo.id_: str(embargo.status)
        for embargo in net.case(actor_id).embargo_register
    }


@pytest.mark.spec("CM-04-003")
@pytest.mark.spec("MSM-07-008")
def test_the_owners_activation_activates_the_embargo_in_the_register() -> None:
    """The CASE_MANAGER activates it; a ledger-only replica follows.

    The owner's ``Update(EmbargoEvent{status: ACTIVE})`` is how the Case
    Owner accepts an embargo (EA, ADR-0122).  The bystander never receives
    that Update: it reaches the same register from the CASE_MANAGER's
    ledger broadcast alone (RSH-08-003).
    """
    net = LedgerNetwork("https://example.org/cases/cm-04-003-owner-activation")
    revision_id = _propose_revision(net, "revision")
    assert net.case(MANAGER).em_state == EM.REVISE
    net.deliver(MANAGER, to=OWNER, type_="Invite")
    _, decision = owner_decision_body(
        net.stores[OWNER],
        net.case_id,
        revision_id,
        owner=OWNER,
        manager=MANAGER,
        accept=True,
    )

    verdict = net.receive(MANAGER, decision)

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    manager_case = net.case(MANAGER)
    assert (
        manager_case.embargo_register_status(revision_id)
        == EmbargoRegisterStatus.ACTIVE
    )
    assert (
        manager_case.embargo_register_status(net.initial_embargo_id)
        == EmbargoRegisterStatus.SUPERSEDED
    )
    assert manager_case.em_state == EM.ACTIVE
    assert manager_case.current_status.em.state == EM.ACTIVE
    assert "activate_embargo_on_case" in [
        e.semantic_type
        for e in ledger_entries(net.stores[MANAGER], net.case_id)
    ]

    # The bystander was sent no decision; the ledger broadcast is all it gets.
    assert net.queued(OWNER, to=BYSTANDER) == []
    assert _register(net, BYSTANDER) != _register(net, MANAGER)
    for type_, delivered in net.deliver(
        MANAGER, to=BYSTANDER, type_=BROADCAST
    ):
        assert delivered.disposition in (
            HandlerDisposition.APPLIED,
            HandlerDisposition.SKIPPED,
        ), (type_, delivered.reason)
    assert _register(net, BYSTANDER) == _register(net, MANAGER)
    assert (
        net.case(BYSTANDER).embargo_register_status(revision_id)
        == EmbargoRegisterStatus.ACTIVE
    )


@pytest.mark.spec("CM-04-008")
def test_a_non_owner_acceptance_moves_only_its_own_consent_row() -> None:
    """BYSTANDER's Accept writes its row for that embargo, nothing else.

    The owner, the proposer and the CASE_MANAGER each hold rows too, and
    BYSTANDER holds a row for the embargo in force, so a write that reached
    any other row, or the register, would show.
    """
    net = LedgerNetwork("https://example.org/cases/cm-04-008-own-row")
    revision_id = _propose_revision(net, "revision")
    accept = _bystander_accept_body(net)
    rows_before = _rows(net)
    register_before = _register(net, MANAGER)
    assert rows_before[(BYSTANDER, revision_id)] != EmbargoConsentState.AGREED
    # More than the one row, so "only that row" is not vacuous.
    assert len(rows_before) > 2

    verdict = net.receive(MANAGER, accept)

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    rows_after = _rows(net)
    assert rows_after[(BYSTANDER, revision_id)] == EmbargoConsentState.AGREED
    changed = {
        key
        for key in rows_before.keys() | rows_after.keys()
        if rows_before.get(key) != rows_after.get(key)
    }
    assert changed == {(BYSTANDER, revision_id)}
    # The case-level state is the Case Owner's to move (CM-04-003).
    assert _register(net, MANAGER) == register_before
    assert net.case(MANAGER).em_state == EM.REVISE


@pytest.mark.spec("CM-10-002")
def test_the_acceptance_is_stamped_with_the_case_managers_receipt_time() -> (
    None
):
    """The entry recording the Accept carries the CASE_MANAGER's own instant.

    The CASE_MANAGER receives the Accept half an hour after the
    ``published`` it claims, so a stamp copied from the claim shows.  The
    claim stays inside the clock-skew tolerances the CASE_MANAGER refuses
    beyond (CLP-14-007, CLP-14-013), and is kept as received inside the
    snapshot (ADR-0103).
    """
    net = LedgerNetwork("https://example.org/cases/cm-10-002-receipt-time")
    _propose_revision(net, "revision")
    claimed_at = now_utc()
    received_at = claimed_at + timedelta(minutes=30)
    accept = _bystander_accept_body(net, claimed_at=claimed_at)

    with in_act(received_at):
        verdict = net.receive(MANAGER, accept)

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    (entry,) = [
        e
        for e in ledger_entries(net.stores[MANAGER], net.case_id)
        if e.semantic_type == _ACCEPT_ENTRY
        and e.committed_act_id() == accept["id"]
    ]
    assert isinstance(entry, CaseLedgerEntry)
    assert entry.received_at == received_at
    assert entry.published == received_at
    assert entry.payload_snapshot["published"] != entry.received_at.isoformat()
    assert datetime.fromisoformat(entry.payload_snapshot["published"]) == (
        claimed_at
    )
