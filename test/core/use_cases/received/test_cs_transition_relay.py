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
"""A participant's CS move reaches the other participants (CSB-09 to CSB-12).

A Participant entering Vendor Aware, Fix Ready, Fix Deployed or Public Aware
announces it to the other participants.  It does so through the
CASE_MANAGER: the participant sends its ``Add(ParticipantStatus)`` to the
CASE_MANAGER alone (PCR-08-001), the CASE_MANAGER commits it, and the
commit, fanned out as ``Add(CaseLedgerEntry)``, is what each other
participant receives.  Each test runs the participant's add-participant-status
trigger in its own store, the request the demo's ``notify-*`` routes build,
delivers what it queued to the CASE_MANAGER as sealed, and then hands a
bystander's replica only the CASE_MANAGER's ledger broadcast (TB-06-007).
"""

from typing import Any, cast

import pytest

from test.support.act_runner import run_in_act
from test.support.embargo_ack import assert_nothing_queued
from test.support.objects import make
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models._helpers import _as_id
from vultron.core.models.activity import VultronActivity
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.core.use_cases.triggers.case import SvcAddParticipantStatusUseCase
from vultron.core.use_cases.triggers.requests import (
    AddParticipantStatusTriggerRequest,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.vocab.base.objects.actors import as_Service

from ._ledger_network import (
    BYSTANDER,
    MANAGER,
    OWNER,
    PROPOSER,
    LedgerNetwork,
)
from .test_ledger_replay_convergence import _owned

#: Each other participant: the bystander has a replica store, the proposer
#: only a roster record, so the fan-out to it is read from the outbox.
_OTHERS = (BYSTANDER, PROPOSER)


def _vendor_network(case_slug: str) -> LedgerNetwork:
    """A case at EM None whose owner is an engaged Vendor and Deployer.

    VF is a Vendor's dimension (CM-11-006), D a Deployer's (CSB-15-002),
    and fix readiness needs RM Accepted (CSB-18), so the owner is all three
    in every store.
    """
    net = _owned(
        LedgerNetwork(
            f"https://example.org/cases/{case_slug}", em_state=EM.NONE
        )
    )
    for dl in net.stores.values():
        case = cast(VulnerabilityCase, dl.read(net.case_id))
        record = cast(
            CaseParticipant, dl.read(case.actor_participant_index[OWNER])
        )
        record.add_role(CVDRole.VENDOR)
        record.add_role(CVDRole.DEPLOYER)
        dl.save(record)
    net.set_rm(OWNER, RM.ACCEPTED)
    net.stores[OWNER].create(make(as_Service, id_=OWNER, name="Vendor A"))
    return net


def _report(
    net: LedgerNetwork, steps: list[dict[str, Any]]
) -> list[VultronActivity]:
    """Run the owner's add-participant-status trigger once per step.

    Each step follows the one before it, as the demo's notify-fix-ready
    route chains them.  Returns what the owner queued, in order.
    """
    dl = net.stores[OWNER]
    before = set(dl.outbox_list())
    follows: str | None = None
    for step in steps:
        result = run_in_act(
            SvcAddParticipantStatusUseCase(
                dl,
                AddParticipantStatusTriggerRequest(
                    actor_id=OWNER,
                    case_id=net.case_id,
                    follows_status_id=follows,
                    **step,
                ),
                trigger_activity=TriggerActivityAdapter(dl),
                clock=SystemClock(),
                **use_case_ports(dl),
            )
        )
        follows = result.status_id
    return [
        cast(VultronActivity, dl.read(i))
        for i in dl.outbox_list()
        if i not in before
    ]


def _relay(net: LedgerNetwork) -> None:
    """Deliver everything the owner queued to the CASE_MANAGER."""
    verdicts = net.deliver(OWNER, to=MANAGER)
    assert verdicts, "the owner queued nothing for the CASE_MANAGER"
    assert all(
        v.disposition is HandlerDisposition.APPLIED for _, v in verdicts
    ), verdicts


def _fanned_out(
    net: LedgerNetwork, recipient: str, semantic_type: str
) -> list[dict[str, Any]]:
    """The object of each *semantic_type* entry the CASE_MANAGER queued for
    *recipient*'s ``Add(CaseLedgerEntry)``."""
    return [
        body["object"]["payloadSnapshot"]["object"]
        for body in net.ledger_announcements(recipient)
        if body["object"]["semanticType"] == semantic_type
    ]


def _assert_sent_to_the_case_manager_only(
    sent: list[VultronActivity], *, count: int = 1
) -> ParticipantStatus:
    """The trigger queued *count* activities, one per status step, each an
    ``Add(ParticipantStatus)`` to the CASE_MANAGER alone; returns the last
    one's status."""
    assert len(sent) == count, [a.type_ for a in sent]
    for activity in sent:
        assert activity.type_ == "Add", activity.type_
        assert isinstance(activity.object_, ParticipantStatus), activity
        assert [_as_id(r) for r in activity.to or []] == [MANAGER]
        assert not activity.cc
    last = sent[-1].object_
    assert isinstance(last, ParticipantStatus)
    return last


def _owner_status_at(net: LedgerNetwork, holder: str) -> ParticipantStatus:
    status = net.record(holder, OWNER).participant_status
    assert status is not None
    return status


_VF_STEPS = [{"vf_state": CS_vf.Vf}, {"vf_state": CS_vf.VF}]


@pytest.mark.spec("CSB-09-002")
def test_a_vendor_entering_vendor_aware_announces_it_to_the_other_participants() -> (
    None
):
    """CV: the owner's ``Vf`` status reaches every other participant."""
    net = _vendor_network("relay-cv")

    status = _assert_sent_to_the_case_manager_only(
        _report(net, [{"vf_state": CS_vf.Vf}])
    )
    _relay(net)

    assert (status.vf.state if status.vf else None) is CS_vf.Vf
    for other in _OTHERS:
        sent = _fanned_out(net, other, "add_participant_status_to_participant")
        assert [s["vfState"] for s in sent] == [CS_vf.Vf.value], other
    net.replay_ledger(BYSTANDER)
    replica = _owner_status_at(net, BYSTANDER)
    assert (replica.vf.state if replica.vf else None) is CS_vf.Vf


@pytest.mark.spec("CSB-10-002")
def test_a_vendor_entering_fix_ready_announces_it_to_the_other_participants() -> (
    None
):
    """CF: the owner's ``VF`` status, an ``Add(ParticipantStatus)``, reaches
    every other participant."""
    net = _vendor_network("relay-cf")

    status = _assert_sent_to_the_case_manager_only(
        _report(net, _VF_STEPS), count=len(_VF_STEPS)
    )
    _relay(net)

    assert (status.vf.state if status.vf else None) is CS_vf.VF
    for other in _OTHERS:
        sent = _fanned_out(net, other, "add_participant_status_to_participant")
        assert [s["vfState"] for s in sent] == [
            CS_vf.Vf.value,
            CS_vf.VF.value,
        ], other
    net.replay_ledger(BYSTANDER)
    replica = _owner_status_at(net, BYSTANDER)
    assert (replica.vf.state if replica.vf else None) is CS_vf.VF


@pytest.mark.spec("CSB-11-002")
def test_a_vendor_entering_fix_deployed_announces_it_to_the_other_participants() -> (
    None
):
    """CD: the owner's ``D`` status reaches every other participant.

    A fix is deployed only once a Vendor's fix is ready (CSB-15-004), so the
    owner's replica first copies its own ``VF`` from the ledger.
    """
    net = _vendor_network("relay-cd")
    _report(net, _VF_STEPS)
    _relay(net)
    net.replay_ledger(OWNER)

    status = _assert_sent_to_the_case_manager_only(
        _report(net, [{"d_state": CS_d.D}])
    )
    _relay(net)

    assert (status.d.state if status.d else None) is CS_d.D
    for other in _OTHERS:
        sent = _fanned_out(net, other, "add_participant_status_to_participant")
        assert [s.get("dState") for s in sent][-1:] == [CS_d.D.value], other
    net.replay_ledger(BYSTANDER)
    replica = _owner_status_at(net, BYSTANDER)
    assert (replica.d.state if replica.d else None) is CS_d.D


@pytest.mark.spec("CSB-12-003")
def test_a_locally_entered_public_aware_is_announced_and_a_received_one_is_not() -> (
    None
):
    """CP, both halves of the condition.

    The owner enters P by its own trigger, so its CP reaches every other
    participant.  The bystander enters P from the CP it received (the
    CASE_MANAGER's ledger entry), so CP was its triggering event and it
    sends no CP of its own.
    """
    net = _vendor_network("relay-cp")

    status = _assert_sent_to_the_case_manager_only(
        _report(net, [{"pxa_state": CS_pxa.Pxa}])
    )
    _relay(net)

    assert status.case_status is not None
    assert status.case_status.pxa.state is CS_pxa.Pxa
    for other in _OTHERS:
        sent = _fanned_out(net, other, "add_case_status_to_case")
        assert [s["pxaState"] for s in sent] == [CS_pxa.Pxa.name], other
    bystander = net.stores[BYSTANDER]
    queued_before = list(bystander.outbox_list())
    net.replay_ledger(BYSTANDER)
    assert net.case(BYSTANDER).current_status.pxa.state is CS_pxa.Pxa
    # A replica that entered P from a received CP sends no CP of its own.
    assert_nothing_queued(bystander, queued_before)
