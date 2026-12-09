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
"""A replica changes its case only from the ledger, never from a message.

VP-17-002: a participant does not update its local case replica by direct
mutation from an inbound protocol message.  Each test hands a bystander's
replica, in a :class:`LedgerNetwork`, one message that changes the case at
the CASE_MANAGER, sent by a peer participant or by the CASE_MANAGER itself,
routed as the inbox routes it.  The replica's case file, its ledger and its
consent rows are unchanged afterwards: the change can reach it only as the
CASE_MANAGER's ``Add(CaseLedgerEntry)`` (RSH-08-004), which
``test_a_peer_learns_of_the_owners_note_only_from_the_ledger_broadcast``
shows for a note.

Two messages a replica does act on are in the set too.  The CASE_MANAGER's
relayed embargo ``Invite`` is applied: the replica answers it, and records
which ``Invite`` asked in its local ``pending_embargo_proposal_index``, a
correlation index the ledger never carries (ADR-0035,
``notes/sync-ledger-replication.md``), so the register and every consent
row stay as they were.  A peer's ``Announce(VulnerabilityCase)`` is refused;
the CASE_MANAGER's own case copy is the replication channel, not a message
about a change, and is tested in ``test_case_copy_replacement.py``.
"""

import json
from collections.abc import Callable
from typing import Any, cast

import pytest

from test.support.future_dates import days_from_now
from test.support.ledger import ledger_entries
from test.support.objects import authored_at, make
from vultron.adapters.outbox_sealed_body import dump_outbound_body
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.rm import RM
from vultron.wire.as2.factories import (
    add_note_to_case_activity,
    add_report_to_case_activity,
    add_status_to_participant_activity,
    announce_vulnerability_case_activity,
    em_propose_embargo_activity,
    remove_participant_activity,
    rm_close_case_activity,
    rm_engage_case_activity,
    terminate_embargo_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.objects.case_status import as_ParticipantStatus
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

from ._ledger_network import (
    BYSTANDER,
    MANAGER,
    OWNER,
    PROPOSER,
    LedgerNetwork,
)
from ._owner_triggers import case_file

#: Builds a message *sender* sends the bystander about the network's case.
type Message = Callable[[LedgerNetwork, str], as_Activity]

#: The replica-local correlation index a relayed ``Invite`` writes: which
#: ``Invite`` proposed which embargo, so the replica can answer it.  It is
#: not case state the ledger carries (the projection profiles omit it).
_LOCAL_INDEX = "pending_embargo_proposal_index"


def _addressed(sender: str) -> dict[str, Any]:
    return {"actor": sender, "to": [BYSTANDER], "at": authored_at()}


def _add_note(net: LedgerNetwork, sender: str) -> as_Activity:
    note = make(as_Note, content="A workaround", context=net.case_id)
    return add_note_to_case_activity(
        note, net.case_id, context=net.case_id, **_addressed(sender)
    )


def _add_status(net: LedgerNetwork, sender: str) -> as_Activity:
    status = make(
        as_ParticipantStatus,
        context=net.case_id,
        attributed_to=OWNER,
        rm=RmDimension(state=RM.ACCEPTED),
    )
    participant = net.case(BYSTANDER).actor_participant_index[OWNER]
    return add_status_to_participant_activity(
        status, participant, context=net.case_id, **_addressed(sender)
    )


def _propose_embargo(net: LedgerNetwork, sender: str) -> as_Activity:
    embargo = make(
        as_EmbargoEvent, context=net.case_id, end_time=days_from_now(60)
    )
    return em_propose_embargo_activity(
        embargo, net.case_id, invitee=BYSTANDER, **_addressed(sender)
    )


def _terminate_embargo(net: LedgerNetwork, sender: str) -> as_Activity:
    embargo = net.stores[BYSTANDER].read(net.initial_embargo_id)
    assert embargo is not None
    return terminate_embargo_activity(
        cast(as_EmbargoEvent, embargo),
        EmbargoTermination.other(),
        net.case_id,
        **_addressed(sender),
    )


def _remove_participant(net: LedgerNetwork, sender: str) -> as_Activity:
    return remove_participant_activity(
        PROPOSER, net.case_id, context=net.case_id, **_addressed(sender)
    )


def _add_report(net: LedgerNetwork, sender: str) -> as_Activity:
    report = make(
        as_VulnerabilityReport,
        name="Second report",
        content="Another path to the flaw",
        attributed_to=sender,
    )
    return add_report_to_case_activity(
        report, net.case_id, context=net.case_id, **_addressed(sender)
    )


def _leave(net: LedgerNetwork, sender: str) -> as_Activity:
    return rm_close_case_activity(
        net.case_id, context=net.case_id, **_addressed(sender)
    )


def _engage(net: LedgerNetwork, sender: str) -> as_Activity:
    return rm_engage_case_activity(
        net.case_id, context=net.case_id, **_addressed(sender)
    )


def _announce_case(net: LedgerNetwork, sender: str) -> as_Activity:
    rewritten = make(
        as_VulnerabilityCase,
        id_=net.case_id,
        name="A case rewritten by a peer",
        attributed_to=sender,
    )
    return announce_vulnerability_case_activity(
        rewritten, context=net.case_id, **_addressed(sender)
    )


#: Each message that changes the case at the CASE_MANAGER, by sender.
_CASE_CHANGES: dict[str, Message] = {
    "add-note": _add_note,
    "add-participant-status": _add_status,
    "invite-to-embargo": _propose_embargo,
    "terminate-embargo": _terminate_embargo,
    "remove-participant": _remove_participant,
    "add-report": _add_report,
    "leave-case": _leave,
    "engage-case": _engage,
}

_PARAMS = [
    *(
        pytest.param(message, sender, id=f"{name}-from-{who}")
        for name, message in _CASE_CHANGES.items()
        for sender, who in ((OWNER, "peer"), (MANAGER, "case-manager"))
    ),
    pytest.param(_announce_case, OWNER, id="announce-case-from-peer"),
]


def _replica_state(net: LedgerNetwork) -> dict[str, Any]:
    """The bystander's case file and ledger, without its local index."""
    dl = net.stores[BYSTANDER]
    records = case_file(dl, net.case_id)
    records[net.case_id] = {
        key: value
        for key, value in records[net.case_id].items()
        if key != _LOCAL_INDEX
    }
    return {
        "case file": records,
        "ledger": [
            entry.model_dump(mode="json")
            for entry in ledger_entries(dl, net.case_id)
        ],
    }


@pytest.mark.spec("VP-17-002")
@pytest.mark.parametrize(("message", "sender"), _PARAMS)
def test_a_replica_does_not_write_its_case_from_a_message(
    message: Message, sender: str
) -> None:
    """The bystander's replica is unchanged by a direct case-change message.

    The disposition is ``REFUSED`` for every message but the CASE_MANAGER's
    relayed ``Invite``, which the replica answers without touching the
    register or any consent row.
    """
    sender_name = sender.rsplit("/", 1)[-1]
    net = LedgerNetwork(
        "https://example.org/cases/no-direct-write"
        f"/{message.__name__}/{sender_name}"
    )
    before = _replica_state(net)
    activity = message(net, sender)

    verdict = net.receive(BYSTANDER, json.loads(dump_outbound_body(activity)))

    relayed_invite = message is _propose_embargo and sender == MANAGER
    expected = (
        HandlerDisposition.APPLIED
        if relayed_invite
        else HandlerDisposition.REFUSED
    )
    assert verdict.disposition is expected, verdict.reason
    assert _replica_state(net) == before
