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
"""Whose state a received message moves (SM-10-001, SM-10-002).

RM, VF and D are participant-specific: a message moves them for the
participant its occasion names.  A participant-status message names its
sender, so the CASE_MANAGER records the status on the sender's own record
and on no other; a report's receipt names its receiver, whose own RM is
``RECEIVED`` from then on, while the reporter that sent it is not moved
(SM-10-001, ADR-0162).

EM and PXA are participant-agnostic: their transitions land on the one
shared ``CaseStatus`` of the case, which every participant reads, and no
participant's own record keeps a copy (SM-10-002).
"""

from collections.abc import Callable, Iterator
from typing import Any, cast

import pytest

from test.core.behaviors.case.test_case_proposal_received_tree import (
    _REPORTER_URI,
    _VENDOR_URI,
    _run_full_bt,
    _seeded_store,
)
from test.core.use_cases.received.actor.test_case_joining_replies import (
    route_received,
)
from test.core.use_cases.received.conftest import (
    grant_case_owner_role,
    make_embargo_case_with_actor,
)
from test.support.act_runner import run_in_act
from test.support.embargo_register import propose, write_consent_rows
from test.support.objects import authored_at, make
from test.support.owner_decision import seeded_activation
from test.support.received import received_event
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.actor import VultronOrganization, VultronService
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.dimensions import (
    PxaDimension,
    RmDimension,
    VfDimension,
)
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.report_case_link import VultronReportCaseLink
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.cs import CS_pxa, CS_vf
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.embargo import (
    ActivateEmbargoOnCaseReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import (
    add_status_to_participant_activity,
    rm_submit_report_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Add
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.case_status import (
    as_CaseStatus,
    as_ParticipantStatus,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

_MANAGER = "https://example.org/actors/case-manager-sm10"
_OWNER = "https://example.org/actors/owner-sm10"
_VENDOR = "https://example.org/actors/vendor-sm10"
_REPORTER = "https://example.org/actors/reporter-sm10"
_CASE_ID = "https://example.org/cases/case-sm10"
_CASE_ACTOR_SERVICE_URL = "http://case-actor:7999/api/v2"


def _participant_id(actor_id: str) -> str:
    return f"{_CASE_ID}/participants/{actor_id.rsplit('/', 1)[-1]}"


def _seated(
    actor_id: str, roles: list[CVDRole], path: tuple[RM, ...]
) -> CaseParticipant:
    """A participant whose record went through the RM states in *path*."""
    return make(
        CaseParticipant,
        id_=_participant_id(actor_id),
        attributed_to=actor_id,
        context=_CASE_ID,
        case_roles=roles,
        participant_statuses=[
            make(
                ParticipantStatus,
                attributed_to=actor_id,
                context=_CASE_ID,
                rm=RmDimension(state=state),
            )
            for state in path
        ],
    )


@pytest.fixture
def manager_store() -> Iterator[SqliteDataLayer]:
    """The CASE_MANAGER's store: the Case Owner at RM Accepted, a vendor at
    RM Received, and the CASE_MANAGER, seated on one case with no embargo."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_MANAGER)
    dl.create(make(VultronService, id_=_MANAGER, context=_CASE_ID))
    case = make(
        VulnerabilityCase,
        id_=_CASE_ID,
        name="SM-10 case",
        attributed_to=_OWNER,
    )
    for party in (
        _seated(
            _MANAGER,
            [CVDRole.CASE_MANAGER],
            (RM.RECEIVED, RM.VALID, RM.ACCEPTED),
        ),
        _seated(
            _OWNER,
            [CVDRole.CASE_OWNER, CVDRole.VENDOR],
            (RM.RECEIVED, RM.VALID, RM.ACCEPTED),
        ),
        _seated(_VENDOR, [CVDRole.VENDOR], (RM.RECEIVED,)),
    ):
        case.add_participant(party)
        dl.create(party)
    dl.create(case)
    yield dl
    dl.close()


def _case(dl: SqliteDataLayer) -> VulnerabilityCase:
    return cast(VulnerabilityCase, dl.read(_CASE_ID))


def _record(dl: SqliteDataLayer, actor_id: str) -> CaseParticipant:
    return cast(
        CaseParticipant, dl.read(_case(dl).actor_participant_index[actor_id])
    )


def _rm_states(dl: SqliteDataLayer, actor_id: str) -> list[RM]:
    return [s.rm.state for s in _record(dl, actor_id).participant_statuses]


def _status_report(
    sender: str,
    *,
    rm: RM | None = None,
    vf: CS_vf | None = None,
    pxa: CS_pxa | None = None,
) -> as_Add:
    """The ``Add(ParticipantStatus)`` *sender* sends the CASE_MANAGER."""
    participant_id = _participant_id(sender)
    return add_status_to_participant_activity(
        status=make(
            as_ParticipantStatus,
            id_=f"{participant_id}/statuses/sm10",
            context=_CASE_ID,
            attributed_to=sender,
            rm=RmDimension(state=rm) if rm is not None else None,
            vf=VfDimension(state=vf) if vf is not None else None,
            case_status=(
                make(
                    as_CaseStatus,
                    context=_CASE_ID,
                    pxa=PxaDimension(state=pxa),
                )
                if pxa is not None
                else None
            ),
        ),
        participant=make(
            as_CaseParticipant,
            id_=participant_id,
            context=_CASE_ID,
            attributed_to=sender,
        ),
        actor=sender,
        to=[_MANAGER],
        context=make(
            as_VulnerabilityCase,
            attributed_to=_OWNER,
            id_=_CASE_ID,
            name="SM-10 case",
        ),
        at=authored_at(),
    )


# ---------------------------------------------------------------------------
# SM-10-001: RM, VF and D move for the participant the occasion names
# ---------------------------------------------------------------------------


@pytest.mark.spec("SM-10-001")
def test_a_status_message_moves_its_senders_rm_and_vf_and_no_one_elses(
    manager_store: SqliteDataLayer,
) -> None:
    """The vendor's ``RM VALID``, ``VF Vf`` lands on the vendor's record
    before the handler exits; the Case Owner's and the CASE_MANAGER's
    records are unchanged."""
    dl = manager_store
    others_before = {
        a: _record(dl, a).participant_statuses for a in (_OWNER, _MANAGER)
    }

    result = route_received(
        dl,
        _status_report(_VENDOR, rm=RM.VALID, vf=CS_vf.Vf),
        receiving_actor_id=_MANAGER,
    )

    # A non-owner's status is recorded on its record and waits for the Case
    # Owner's approval before the case adopts it (RSH-01-002), so the
    # disposition is SKIPPED, not REFUSED: the record is what SM-10 is about.
    assert result.disposition is not HandlerDisposition.REFUSED, result.reason
    assert _rm_states(dl, _VENDOR) == [RM.RECEIVED, RM.VALID]
    latest = _record(dl, _VENDOR).participant_statuses[-1]
    assert latest.vf is not None
    assert latest.vf.state == CS_vf.Vf
    assert {
        a: _record(dl, a).participant_statuses for a in others_before
    } == others_before


@pytest.fixture
def case_actor_url(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Name a Case Actor service, so the receiver can propose its case."""
    from vultron.config.app import reload_config

    monkeypatch.setenv(
        "VULTRON_ACTOR__CASE_ACTOR_SERVICE_URL", _CASE_ACTOR_SERVICE_URL
    )
    reload_config()
    yield
    # Undo before reloading, so the URL is not cached for later tests (#2086).
    monkeypatch.undo()
    reload_config()


@pytest.mark.spec("SM-10-001")
@pytest.mark.usefixtures("case_actor_url")
def test_a_report_receipt_records_the_receiver_at_rm_received() -> None:
    """The receiver of a report ``Offer`` holds the report at RM Received in
    its own store; the Reporter that sent it is not the one recorded."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_VENDOR)
    dl.create(make(VultronOrganization, id_=_VENDOR, name="Vendor"))
    report = make(as_VulnerabilityReport, name="Report", content="Details")
    offer = rm_submit_report_activity(
        report, _VENDOR, actor=_REPORTER, at=authored_at()
    )

    result = route_received(dl, offer, receiving_actor_id=_VENDOR)

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    link = dl.read(VultronReportCaseLink.build_id(report.id_))
    assert isinstance(link, VultronReportCaseLink)
    assert link.rm_state == RM.RECEIVED
    dl.close()


@pytest.mark.spec("SM-10-001")
def test_the_case_for_a_received_report_seats_its_receiver_at_rm_received() -> (
    None
):
    """In the case the CASE_MANAGER creates for the report, the receiver
    (the Vendor, Case Owner) starts at RM Received; the Reporter that sent
    the report is not moved to Received by it."""
    dl = _seeded_store()
    result = _run_full_bt(
        received_event, dl, proposer_case_roles=[CVDRole.VENDOR]
    )
    assert result.disposition is HandlerDisposition.APPLIED, result

    (case,) = [
        c
        for c in dl.list_objects("VulnerabilityCase")
        if isinstance(c, VulnerabilityCase)
    ]

    def statuses(actor_id: str) -> list[RM]:
        record = cast(
            CaseParticipant, dl.read(case.actor_participant_index[actor_id])
        )
        return [s.rm.state for s in record.participant_statuses]

    assert statuses(_VENDOR_URI) == [RM.RECEIVED]
    assert RM.RECEIVED not in statuses(_REPORTER_URI)


# ---------------------------------------------------------------------------
# SM-10-002: EM and PXA land on the case's one shared CaseStatus
# ---------------------------------------------------------------------------


@pytest.mark.spec("SM-10-002")
def test_participant_records_hold_no_em_or_pxa_of_their_own() -> None:
    """EM and PXA have one home, the case's ``CaseStatus``; a participant's
    status keeps only a reported copy of a case status, never a field of
    its own for either axis."""
    assert {"em", "pxa"} <= set(CaseStatus.model_fields)
    assert not {"em", "pxa"} & set(ParticipantStatus.model_fields)
    assert not {"em", "pxa"} & set(CaseParticipant.model_fields)


@pytest.mark.spec("SM-10-002")
def test_an_adopted_pxa_transition_updates_the_shared_case_status(
    manager_store: SqliteDataLayer,
) -> None:
    """The Case Owner's ``CP`` moves the case's ``CaseStatus`` to ``Pxa``
    before the handler exits, so every participant reads it."""
    dl = manager_store
    before = len(_case(dl).case_statuses)

    result = route_received(
        dl,
        _status_report(_OWNER, rm=RM.ACCEPTED, pxa=CS_pxa.Pxa),
        receiving_actor_id=_MANAGER,
    )

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    case = _case(dl)
    assert len(case.case_statuses) > before
    assert case.current_status.pxa.state == CS_pxa.Pxa


@pytest.mark.spec("SM-10-002")
def test_an_em_transition_updates_the_shared_case_status(
    make_payload: Callable[..., Any],
) -> None:
    """The Case Owner's activation of a proposed embargo moves the case's
    ``CaseStatus`` from ``PROPOSED`` to ``ACTIVE`` before the handler
    exits."""
    author_id = "https://example.org/users/coord-sm10"
    case_id = "https://example.org/cases/em-sm10"
    dl, _case_actor, case, embargo = make_embargo_case_with_actor(
        case_id, author_id, case_manager_actor_id=author_id
    )
    grant_case_owner_role(dl, case_id, author_id)
    held = cast(VulnerabilityCase, dl.read(case.id_))
    propose(held, embargo)
    dl.save(held)
    write_consent_rows(dl, held)
    assert held.current_status.em.state == EM.PROPOSED

    activity = seeded_activation(
        embargo,
        context=make(
            as_VulnerabilityCase, attributed_to=author_id, id_=case_id
        ),
        actor=author_id,
    )
    run_in_act(
        ActivateEmbargoOnCaseReceivedUseCase(
            dl,
            make_payload(activity, receiving_actor_id=author_id, at=dl),
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
        )
    )

    after = cast(VulnerabilityCase, dl.read(case_id))
    assert after.current_status.em.state == EM.ACTIVE
    assert after.active_embargo_id == embargo.id_
