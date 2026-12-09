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
"""The CASE_MANAGER assumes no knowledge its recipient was never sent.

AKM-02-001: an actor does not assume a recipient knows an object no prior
activity sent to it included.  Each test runs one flow in a
:class:`LedgerNetwork`, one store per actor joined only by delivered sealed
bodies, and reads every body the CASE_MANAGER queued for one recipient
before any of it is delivered.  Each body carries its ``object`` inline
unless the recipient's store already holds it; a ledger entry carries the
act it records inline, and that act carries its own ``object`` the same
way.  The recipient then applies every body, so nothing it needed was left
for it to fetch.

The flows: an embargo proposal fanned out to a bystander, a participant's
status fanned out to a bystander, and a newcomer's whole joining, from the
stub ``Invite`` with its case preview through the ``Announce`` of the case
to the full-case ``Invite``, sent to an actor that held nothing of the case.
``test_the_case_manager_carries_inline_what_a_peer_was_never_sent`` in
``test_replica_writes_through_the_case_manager.py`` covers a relayed note.
"""

from typing import Any, cast

import pytest

from test.support.act_runner import run_in_act
from test.support.addressing import addressees
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.datalayer_sqlite.engine import fresh_memory_url
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.em import EM
from vultron.core.use_cases.triggers.actor import (
    SvcAcceptCaseInviteUseCase,
    SvcInviteActorToCaseUseCase,
)
from vultron.core.use_cases.triggers.full_case_invite import (
    SvcAcceptFullCaseInviteUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptCaseInviteTriggerRequest,
    AcceptFullCaseInviteTriggerRequest,
    InviteActorToCaseTriggerRequest,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import em_propose_embargo_activity
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

from ._ledger_network import (
    BYSTANDER,
    MANAGER,
    OWNER,
    PROPOSER,
    LedgerNetwork,
    outbound_body,
)
from ._owner_triggers import (
    add_status,
    new_bodies,
    owner_network,
    trigger_ports,
)

#: An actor that holds nothing of the case until it is invited to it.
NEWCOMER = "https://example.org/users/newcomer"


#: Keys that name an object without describing it: an inline dict that
#: carries only these is a reference in disguise, not the object.
_NAMING_KEYS = frozenset({"@context", "id", "type"})


def _held_or_inline(value: object, holder: SqliteDataLayer) -> bool:
    """Whether *value* is an inline object, or an id *holder* already holds.

    An inline object carries its id, its type and at least one field that
    describes it; ``{"id": ..., "type": ...}`` alone tells the recipient
    nothing it could act on.  An absent object is a gap too: every body
    these flows send acts on an object.
    """
    if isinstance(value, dict):
        carried = cast(dict[str, Any], value)
        described = set(carried) - _NAMING_KEYS
        return (
            bool(carried.get("id"))
            and bool(carried.get("type"))
            and bool(described)
        )
    if isinstance(value, str):
        return holder.read(value) is not None
    return False


def _knowledge_gaps(
    bodies: list[dict[str, Any]], holder: SqliteDataLayer
) -> list[str]:
    """Each object a body names that *holder* was neither sent nor holds.

    A ``CaseLedgerEntry`` is checked one level down too: it must carry the
    act it records inline, and that act its own ``object``.
    """
    gaps = []
    for body in bodies:
        carried = body.get("object")
        if not _held_or_inline(carried, holder):
            gaps.append(f"{body['type']} names {carried!r}")
        if (
            isinstance(carried, dict)
            and cast(dict[str, Any], carried).get("type") == "CaseLedgerEntry"
        ):
            snapshot = cast(dict[str, Any], carried).get("payloadSnapshot")
            if not isinstance(snapshot, dict) or not _held_or_inline(
                snapshot, holder
            ):
                gaps.append(f"entry {carried['id']} carries no act inline")
                continue
            act = cast(dict[str, Any], snapshot)
            if not _held_or_inline(act.get("object"), holder):
                gaps.append(
                    f"entry {carried['id']}: {act['type']} names"
                    f" {act.get('object')!r}"
                )
    return gaps


def _sent_to(
    net: LedgerNetwork, recipient: str, before: set[str]
) -> list[dict[str, Any]]:
    """The bodies the CASE_MANAGER queued for *recipient* since *before*."""
    return [
        body
        for body in new_bodies(net.stores[MANAGER], before)
        if recipient in addressees(body)
    ]


def _deliver_all(net: LedgerNetwork, sender: str, to: str) -> list[str]:
    """Deliver what *sender* queued for *to*; each must be applied."""
    delivered = []
    for activity_type, verdict in net.deliver(sender, to=to):
        assert verdict.disposition is HandlerDisposition.APPLIED, (
            activity_type,
            verdict.reason,
        )
        delivered.append(str(activity_type))
    return delivered


@pytest.mark.spec("AKM-02-001")
def test_a_proposal_fan_out_carries_the_embargo_to_a_bystander() -> None:
    """A participant's embargo proposal reaches the bystander, which never
    saw it, as ledger entries and a relayed ``Invite`` that each carry what
    they introduce; the bystander then holds the proposed embargo."""
    net = LedgerNetwork(
        "https://example.org/cases/akm-proposal-fan-out", em_state=EM.NONE
    )
    bystander_dl = net.stores[BYSTANDER]
    embargo = make(
        as_EmbargoEvent, context=net.case_id, end_time=days_from_now(60)
    )
    proposal = em_propose_embargo_activity(
        embargo, net.case_id, actor=PROPOSER, to=[MANAGER], at=authored_at()
    )
    before = set(net.stores[MANAGER].outbox_list())

    verdict = net.receive(MANAGER, outbound_body(proposal))

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    sent = _sent_to(net, BYSTANDER, before)
    assert "Invite" in [body["type"] for body in sent]
    assert bystander_dl.read(embargo.id_) is None
    assert _knowledge_gaps(sent, bystander_dl) == []

    _deliver_all(net, MANAGER, BYSTANDER)

    assert isinstance(bystander_dl.read(embargo.id_), EmbargoEvent)


@pytest.mark.spec("AKM-02-001")
def test_a_status_fan_out_carries_the_status_to_a_bystander() -> None:
    """The Case Owner's status reaches the bystander only from the
    CASE_MANAGER, inline, and the bystander's replica then records it."""
    net = owner_network("https://example.org/cases/akm-status-fan-out")
    bystander_dl = net.stores[BYSTANDER]
    owner_dl = net.stores[OWNER]
    run_in_act(add_status(owner_dl, net.case_id))
    before = set(net.stores[MANAGER].outbox_list())

    _deliver_all(net, OWNER, MANAGER)

    sent = _sent_to(net, BYSTANDER, before)
    assert sent, "the CASE_MANAGER sent the bystander nothing"
    assert _knowledge_gaps(sent, bystander_dl) == []
    owner_record = net.record(BYSTANDER, OWNER)
    statuses_before = len(owner_record.participant_statuses)

    _deliver_all(net, MANAGER, BYSTANDER)

    statuses = net.record(BYSTANDER, OWNER).participant_statuses
    assert len(statuses) == statuses_before + 1
    assert isinstance(statuses[-1], ParticipantStatus)


def _newcomer_network(case_id: str) -> tuple[LedgerNetwork, SqliteDataLayer]:
    """A network with a store for an actor that holds only its own record.

    The case carries the summary its invitation preview shows (MV-10-001).
    """
    net = owner_network(case_id)
    newcomer = make(as_Service, id_=NEWCOMER, name="Newcomer")
    for actor_id in (OWNER, MANAGER):
        dl = net.stores[actor_id]
        case = cast(VulnerabilityCase, dl.read(case_id))
        case.stub_summary = "A flaw in a widget"
        dl.save(case)
        dl.save(newcomer)
    newcomer_dl = SqliteDataLayer(
        fresh_memory_url("akm-newcomer"), actor_id=NEWCOMER
    )
    newcomer_dl.save(newcomer)
    net.stores[NEWCOMER] = newcomer_dl
    return net, newcomer_dl


@pytest.mark.spec("AKM-02-001")
def test_a_newcomer_is_sent_everything_it_needs_to_join() -> None:
    """Every body the CASE_MANAGER sends a newcomer, from the stub Invite to
    the full-case Invite, carries what it introduces, though the newcomer
    held nothing of the case; the newcomer applies each one and holds the
    case at the end without a fetch."""
    net, newcomer_dl = _newcomer_network(
        "https://example.org/cases/akm-newcomer-joins"
    )
    manager_dl = net.stores[MANAGER]
    owner_dl = net.stores[OWNER]
    assert newcomer_dl.read(net.case_id) is None

    # The Owner's Invite; the CASE_MANAGER sends the newcomer the stub.
    run_in_act(
        SvcInviteActorToCaseUseCase(
            owner_dl,
            InviteActorToCaseTriggerRequest(
                actor_id=OWNER,
                case_id=net.case_id,
                invitee_id=NEWCOMER,
                roles=[CVDRole.VENDOR],
            ),
            **trigger_ports(owner_dl),
        )
    )
    before = set(manager_dl.outbox_list())
    _deliver_all(net, OWNER, MANAGER)
    (stub,) = _sent_to(net, NEWCOMER, before)
    assert stub["type"] == "Invite"
    # The case travels as its preview, the newcomer's only view of it.
    assert isinstance(stub["object"].get("preview"), dict)
    assert _knowledge_gaps([stub], newcomer_dl) == []
    _deliver_all(net, MANAGER, NEWCOMER)

    # The newcomer accepts; the CASE_MANAGER announces the case to it.
    run_in_act(
        SvcAcceptCaseInviteUseCase(
            newcomer_dl,
            AcceptCaseInviteTriggerRequest(
                actor_id=NEWCOMER, invite_id=stub["id"]
            ),
            **trigger_ports(newcomer_dl),
        )
    )
    before = set(manager_dl.outbox_list())
    _deliver_all(net, NEWCOMER, MANAGER)
    joined = _sent_to(net, NEWCOMER, before)
    kinds = [
        (body["type"], (body.get("object") or {}).get("type"))
        for body in joined
    ]
    assert ("Announce", "VulnerabilityCase") in kinds, kinds
    assert ("Invite", "VulnerabilityCase") in kinds, kinds
    assert newcomer_dl.read(net.case_id) is None
    assert _knowledge_gaps(joined, newcomer_dl) == []
    _deliver_all(net, MANAGER, NEWCOMER)
    assert isinstance(newcomer_dl.read(net.case_id), VulnerabilityCase)

    # The newcomer accepts the full-case Invite.
    (full_invite,) = [
        body
        for body in joined
        if body["type"] == "Invite"
        and (body.get("object") or {}).get("type") == "VulnerabilityCase"
    ]
    run_in_act(
        SvcAcceptFullCaseInviteUseCase(
            newcomer_dl,
            AcceptFullCaseInviteTriggerRequest(
                actor_id=NEWCOMER, invite_id=full_invite["id"]
            ),
            **trigger_ports(newcomer_dl),
        )
    )
    before = set(manager_dl.outbox_list())
    _deliver_all(net, NEWCOMER, MANAGER)
    answered = _sent_to(net, NEWCOMER, before)
    assert answered, "the CASE_MANAGER recorded the full-case Accept silently"
    assert _knowledge_gaps(answered, newcomer_dl) == []
    _deliver_all(net, MANAGER, NEWCOMER)
