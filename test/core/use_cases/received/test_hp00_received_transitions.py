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
"""The receiver's RM, EM and CS state follow every asserted move (HP-00-002).

``test_hp00_received_assertions.py`` checks one activity for each machine.
This module drives, through the same ``LedgerNetwork`` harness, the other
inbound activities that assert a move in each machine, and checks the state
at the CASE_MANAGER, which receives the act, and at a replica, which
receives only the CASE_MANAGER's ledger broadcast (RSH-08-004):

- RM: a participant's ``Leave`` of the case, and its RV and RI
  (``Accept``/``TentativeReject`` of the report ``Offer``);
- EM: a participant's embargo proposal (NONE → PROPOSED), a revision of the
  embargo in force (ACTIVE → REVISE), the owner's rejection of the proposal
  (PROPOSED → NONE), its termination of the embargo (ACTIVE → EXITED), and
  its activation or rejection of the revision (REVISE → ACTIVE);
- CS: the owner's report of a published exploit (X) or an observed attack
  (A), and the vendor's report of its own V, F and D progress.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

import pytest

from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from test.support.owner_decision import (
    owner_decision_body,
    seeded_proposal_rejection,
)
from test.support.participant_status import advance_participant_rm
from vultron.adapters.outbox_sealed_body import dump_outbound_body
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.dimensions import DDimension, VfDimension
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import (
    add_status_to_participant_activity,
    em_propose_embargo_activity,
    rm_close_case_activity,
    rm_invalidate_report_activity,
    rm_submit_report_activity,
    rm_validate_report_activity,
    terminate_embargo_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.objects.case_participant import (
    as_CaseParticipant,
)
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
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
from .test_cm_embargo_acceptance import _propose_revision
from .test_hp00_received_assertions import _rm

_FINDER = "https://example.org/users/finder-hp00"


def _deliver(net: LedgerNetwork, activity: as_Activity) -> None:
    """Deliver *activity* to the CASE_MANAGER as its sender's outbox would;
    the CASE_MANAGER must apply it."""
    verdict = net.receive(MANAGER, json.loads(dump_outbound_body(activity)))
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason


def _seat(net: LedgerNetwork, member: str, *states: RM) -> None:
    """Record *member* through each RM state in *states*, in every store, as
    the ledger already had it, each step checked."""
    for holder, dl in net.stores.items():
        participant = net.record(holder, member)
        for state in states:
            assert advance_participant_rm(
                participant, state, member, net.case_id
            ), (holder, member, state)
        dl.save(participant)


# ---------------------------------------------------------------------------
# RM
# ---------------------------------------------------------------------------

_AT_RECEIVED = (RM.RECEIVED,)
_AT_VALID = (RM.RECEIVED, RM.VALID)


def _with_report(net: LedgerNetwork) -> as_VulnerabilityReport:
    """Put the finder's report on the case in every store, as the case held
    it before the scenario starts."""
    report = make(as_VulnerabilityReport, name="CVE-2026-0002", content="PoC")
    for dl in net.stores.values():
        dl.create(report)
        case = cast(VulnerabilityCase, dl.read(net.case_id))
        case.vulnerability_reports.append(report.id_)
        dl.save(case)
    return report


def _report_verdict(
    factory: Callable[..., as_Activity],
) -> Callable[[LedgerNetwork], as_Activity]:
    def build(net: LedgerNetwork) -> as_Activity:
        offer = rm_submit_report_activity(
            _with_report(net), to=BYSTANDER, actor=_FINDER, at=authored_at()
        )
        return factory(offer, actor=BYSTANDER, to=[MANAGER], at=authored_at())

    return build


def _leave(net: LedgerNetwork) -> as_Activity:
    return rm_close_case_activity(
        net.case(BYSTANDER), actor=BYSTANDER, to=[MANAGER], at=authored_at()
    )


_RM_MOVES = [
    pytest.param(_AT_VALID, _leave, RM.CLOSED, id="leave"),
    pytest.param(
        _AT_RECEIVED,
        _report_verdict(rm_validate_report_activity),
        RM.VALID,
        id="RV",
    ),
    pytest.param(
        _AT_RECEIVED,
        _report_verdict(rm_invalidate_report_activity),
        RM.INVALID,
        id="RI",
    ),
]


@pytest.mark.spec("HP-00-002")
@pytest.mark.parametrize(("seated", "activity", "asserted"), _RM_MOVES)
def test_the_receivers_rm_follows_every_asserted_move(
    seated: tuple[RM, ...],
    activity: Callable[[LedgerNetwork], as_Activity],
    asserted: RM,
) -> None:
    """The bystander's ``Leave``, RV or RI is recorded at the CASE_MANAGER,
    which received it, and at the owner's replica, which received only the
    ledger broadcast.  An embargo is in force, as the validated report's
    case requires."""
    net = LedgerNetwork(f"https://example.org/cases/hp00-rm-{asserted.name}")
    _seat(net, OWNER, *_AT_VALID)
    _seat(net, BYSTANDER, *seated)
    for holder in (MANAGER, OWNER):
        assert _rm(net, holder, BYSTANDER) is seated[-1], holder

    _deliver(net, activity(net))
    net.replay_ledger(OWNER)

    for holder in (MANAGER, OWNER):
        assert _rm(net, holder, BYSTANDER) is asserted, holder


# ---------------------------------------------------------------------------
# EM
# ---------------------------------------------------------------------------


def _embargo(net: LedgerNetwork) -> as_EmbargoEvent:
    embargo = net.stores[OWNER].read(net.initial_embargo_id)
    assert isinstance(embargo, as_EmbargoEvent)
    return embargo


def _proposal(net: LedgerNetwork) -> as_Activity:
    """PROPOSER's ``Invite`` of new terms, to the CASE_MANAGER only."""
    terms = make(
        as_EmbargoEvent,
        id_=f"{net.case_id}/embargo_events/proposed",
        context=net.case_id,
        end_time=days_from_now(60),
    )
    return em_propose_embargo_activity(
        terms,
        context=net.case_id,
        actor=PROPOSER,
        to=[MANAGER],
        at=authored_at(),
    )


def _rejection(net: LedgerNetwork) -> as_Activity:
    return seeded_proposal_rejection(
        _embargo(net), context=net.case_id, actor=OWNER, to=[MANAGER]
    )


def _termination(net: LedgerNetwork) -> as_Activity:
    return terminate_embargo_activity(
        _embargo(net),
        EmbargoTermination.other(),
        context=net.case_id,
        actor=OWNER,
        to=[MANAGER],
        at=authored_at(),
    )


@dataclass(frozen=True)
class _EmMove:
    start: EM
    activity: Callable[[LedgerNetwork], as_Activity]
    asserted: EM


_EM_MOVES = [
    pytest.param(_EmMove(EM.NONE, _proposal, EM.PROPOSED), id="proposal"),
    pytest.param(_EmMove(EM.ACTIVE, _proposal, EM.REVISE), id="revision"),
    pytest.param(_EmMove(EM.PROPOSED, _rejection, EM.NONE), id="rejection"),
    pytest.param(
        _EmMove(EM.ACTIVE, _termination, EM.EXITED), id="termination"
    ),
]


@pytest.mark.spec("HP-00-002")
@pytest.mark.parametrize("move", _EM_MOVES)
def test_the_receivers_em_follows_every_asserted_move(move: _EmMove) -> None:
    net = LedgerNetwork(
        f"https://example.org/cases/hp00-em-{move.asserted.name.lower()}"
        f"-from-{move.start.name.lower()}",
        em_state=move.start,
    )
    for holder in (MANAGER, BYSTANDER):
        assert net.case(holder).em_state is move.start, holder

    _deliver(net, move.activity(net))
    net.replay_ledger(BYSTANDER)

    for holder in (MANAGER, BYSTANDER):
        assert net.case(holder).em_state is move.asserted, holder


@pytest.mark.spec("HP-00-002")
@pytest.mark.parametrize(
    "accept",
    [pytest.param(True, id="activation"), pytest.param(False, id="rejection")],
)
def test_the_receivers_em_follows_the_owners_decision_on_a_revision(
    accept: bool,
) -> None:
    """The owner's ``Update`` of an open revision moves EM from REVISE back
    to ACTIVE at the CASE_MANAGER and at a replica, which replays the
    revision and the decision from the ledger broadcast: under the revision
    when the owner activates it, under the embargo it replaced when the
    owner rejects it."""
    net = LedgerNetwork(
        "https://example.org/cases/hp00-em-revision-"
        + ("activated" if accept else "rejected")
    )
    revision = _propose_revision(net, "revision")
    net.deliver(MANAGER, to=OWNER, type_="Invite")
    assert net.case(MANAGER).em_state is EM.REVISE
    assert net.case(BYSTANDER).em_state is EM.ACTIVE
    _, decision = owner_decision_body(
        net.stores[OWNER],
        net.case_id,
        revision,
        owner=OWNER,
        manager=MANAGER,
        accept=accept,
    )

    verdict = net.receive(MANAGER, decision)
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    replayed = net.replay_ledger(BYSTANDER)

    # The replica passed through REVISE and applied the decision itself.
    decided = (
        "activate_embargo_on_case"
        if accept
        else "reject_embargo_proposal_on_case"
    )
    assert replayed.index("invite_to_embargo_on_case") < replayed.index(
        decided
    ), replayed
    in_force = revision if accept else net.initial_embargo_id
    for holder in (MANAGER, BYSTANDER):
        case = net.case(holder)
        assert case.em_state is EM.ACTIVE, holder
        assert case.active_embargo_id == in_force, holder


# ---------------------------------------------------------------------------
# CS
# ---------------------------------------------------------------------------


_PXA_REPORTS = [
    # A published exploit makes the public aware (pX -> PX).
    pytest.param(CS_pxa.PXa, id="exploit-published"),
    pytest.param(CS_pxa.pxA, id="attack-observed"),
]


@pytest.mark.spec("HP-00-002")
@pytest.mark.parametrize("reported", _PXA_REPORTS)
def test_the_receivers_cs_follows_every_asserted_public_state(
    reported: CS_pxa,
) -> None:
    net = LedgerNetwork(
        f"https://example.org/cases/hp00-cs-{reported.name}", em_state=EM.NONE
    )

    for holder in (MANAGER, BYSTANDER):
        assert net.case(holder).current_status.pxa.state is CS_pxa.pxa

    _deliver(net, net.pxa_report(OWNER, reported))
    net.replay_ledger(BYSTANDER)

    for holder in (MANAGER, BYSTANDER):
        assert net.case(holder).current_status.pxa.state is reported, holder


def _vendor_and_deployer_at_accepted(net: LedgerNetwork) -> None:
    """Give the owner the VENDOR and DEPLOYER roles and RM ACCEPTED in every
    store, as the ledger already had them: a participant reports V and F
    only as a vendor, D only as a deployer, and F or D only once it has
    engaged (RSH-09-008)."""
    _seat(net, OWNER, *_AT_VALID, RM.ACCEPTED)
    for holder, dl in net.stores.items():
        record = net.record(holder, OWNER)
        for role in (CVDRole.VENDOR, CVDRole.DEPLOYER):
            record.add_role(role)
        dl.save(record)


def _vfd_report(net: LedgerNetwork, vf: CS_vf, d: CS_d) -> as_Activity:
    """The owner's own ``Add(ParticipantStatus)`` at *vf* and *d*, its RM
    restated."""
    current = net.record(MANAGER, OWNER).participant_status
    assert current is not None
    status = make(
        ParticipantStatus,
        context=net.case_id,
        attributed_to=OWNER,
        rm=current.rm,
        vf=VfDimension(state=vf),
        d=DDimension(state=d),
        cvd_role=current.cvd_role,
    )
    return add_status_to_participant_activity(
        status,
        participant=make(
            as_CaseParticipant,
            id_=net.record(MANAGER, OWNER).id_,
            context=net.case_id,
            attributed_to=OWNER,
        ),
        actor=OWNER,
        to=[MANAGER],
        at=authored_at(),
    )


def _vfd(net: LedgerNetwork, holder: str) -> tuple[CS_vf | None, CS_d | None]:
    """The owner's VF and D states as *holder*'s copy of its record states
    them."""
    status = net.record(holder, OWNER).participant_status
    assert status is not None, holder
    return (
        status.vf.state if status.vf is not None else None,
        status.d.state if status.d is not None else None,
    )


_VFD_REPORTS = [
    pytest.param(CS_vf.Vf, CS_d.d, id="V"),
    pytest.param(CS_vf.VF, CS_d.d, id="F"),
    pytest.param(CS_vf.VF, CS_d.D, id="D"),
]


@pytest.mark.spec("HP-00-002")
@pytest.mark.parametrize(("vf", "d"), _VFD_REPORTS)
def test_the_receivers_cs_follows_every_asserted_vfd_move(
    vf: CS_vf, d: CS_d
) -> None:
    net = LedgerNetwork(
        f"https://example.org/cases/hp00-vfd-{vf}-{d}", em_state=EM.NONE
    )
    _vendor_and_deployer_at_accepted(net)
    for holder in (MANAGER, BYSTANDER):
        assert _vfd(net, holder) != (vf, d), holder

    _deliver(net, _vfd_report(net, vf, d))
    net.replay_ledger(BYSTANDER)

    for holder in (MANAGER, BYSTANDER):
        assert _vfd(net, holder) == (vf, d), holder
