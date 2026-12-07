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
"""EP-08: open embargo proposals resolve in earliest-expiration order.

``docs/topics/process_models/em/defaults.md`` is normative and says a
Participant SHOULD accept the earliest-expiring open proposal and treat the
rest as revisions.  Until ADR-0100 the rule existed nowhere in ``specs/``, so
nothing held the implementation to it and the implementation diverged:
``find_embargo_proposal_id`` selected by arrival order, and nothing pruned a
decided proposal from either record of open proposals.

#3470 made the code agree.  These tests drive the path EP-08 governs: a
*default* selection for EP-08-001/002 (no ``proposal_id`` on the request), and
an owner accept, an owner reject and a teardown that each decide a proposal
for EP-08-003.  A participant-consent accept against an already-ACTIVE embargo
decides nothing and is covered by ``test_accept.py``.

The comparator is ``earliest_ending`` in
``vultron/core/services/embargo_ordering.py`` — the same one EP-04-003 uses
at case creation (EP-08-001 requires one, not two).

Spec: EP-08-001, EP-08-002, EP-08-003.  ADR-0100.
"""

from datetime import timedelta
from typing import cast

import pytest

from test.support.act_runner import run_in_act
from test.support.embargo_register import (
    activate,
    propose,
    reject,
    write_consent_rows,
)
from test.support.objects import authored_at, make
from test.support.trigger_results import activity_of
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models._helpers import now_utc
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.services.embargo_answer_target import (
    find_embargo_proposal_id,
)
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.use_cases.triggers.embargo import (
    SvcAcceptEmbargoUseCase,
    SvcRejectEmbargoUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptEmbargoTriggerRequest,
    RejectEmbargoTriggerRequest,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronNotFoundError
from vultron.wire.as2.factories import em_propose_embargo_activity
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.case_participant import (
    ReporterParticipant,
    VendorParticipant,
)
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

from .conftest import _persist_actor


def _build_case_with_two_open_proposals(
    dl: SqliteDataLayer,
    owner_id: str,
    participant_id: str,
    *,
    with_embargo_in_force: bool = False,
) -> tuple[VulnerabilityCase, str, str]:
    """Build a PROPOSED case with two open proposals in reverse expiry order.

    The proposal recorded *first* expires *later*, which is the counter-proposal
    shape EMB-15-003 produces: countering emits a fresh EP while the EM state
    stays PROPOSED, so arrival order puts the superseded terms in front.

    With *with_embargo_in_force*, a 120-day embargo is activated first, so the
    two proposals are open revisions of it (EP-08-005).

    Returns the case plus the proposal IDs of the later- and earlier-expiring
    proposals, in that order.
    """
    case = make(
        VulnerabilityCase,
        name="Two open embargo proposals",
        attributed_to=owner_id,
    )

    # Durations are set at construction: ``as_EmbargoEvent`` is frozen
    # (ADR-0074), so assigning ``end_time`` afterwards raises and would make
    # these tests fail for a reason that has nothing to do with EP-08.
    start = now_utc()
    later = make(
        as_EmbargoEvent,
        context=case.id_,
        start_time=start,
        end_time=start + timedelta(days=90),
    )
    earlier = make(
        as_EmbargoEvent,
        context=case.id_,
        start_time=start,
        end_time=start + timedelta(days=30),
    )

    later_proposal = em_propose_embargo_activity(
        later,
        context=case.id_,
        actor=owner_id,
        invitee=owner_id,
        at=authored_at(),
    )
    earlier_proposal = em_propose_embargo_activity(
        earlier,
        context=case.id_,
        actor=owner_id,
        invitee=owner_id,
        at=authored_at(),
    )

    owner_participant = make(
        VendorParticipant,
        attributed_to=owner_id,
        context=case.id_,
    )
    owner_participant.add_role(CVDRole.CASE_MANAGER)
    participant = make(
        ReporterParticipant,
        attributed_to=participant_id,
        context=case.id_,
        embargo_consents=[
            EmbargoConsent(
                embargo_id=eid,
                state=EmbargoConsentState.INVITED,
            )
            for eid in (later.id_, earlier.id_)
        ],
    )

    case.case_participants = [owner_participant.id_, participant.id_]
    case.actor_participant_index = {
        owner_id: owner_participant.id_,
        participant_id: participant.id_,
    }
    in_force = make(
        as_EmbargoEvent,
        context=case.id_,
        start_time=start,
        end_time=start + timedelta(days=120),
    )
    if with_embargo_in_force:
        propose(case, in_force)
        activate(case, in_force)
    # Insertion order is load-bearing: the later-expiring proposal is recorded
    # first, so a resolver that returns the first entry returns the wrong one.
    propose(case, later.id_, earlier.id_)
    case.pending_embargo_proposal_index[later.id_] = later_proposal.id_
    case.pending_embargo_proposal_index[earlier.id_] = earlier_proposal.id_

    dl.create(case)
    if with_embargo_in_force:
        dl.create(in_force)
    for obj in (
        later,
        earlier,
        later_proposal,
        earlier_proposal,
        owner_participant,
        participant,
    ):
        dl.create(obj)

    return case, later_proposal.id_, earlier_proposal.id_


@pytest.mark.spec("EP-08-001")
@pytest.mark.spec("EP-08-002")
def test_default_selection_picks_the_earliest_expiring_proposal(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """An accept that names no proposal must resolve to the shortest embargo.

    Asserted through the Invite the use case's accept answers, because the
    trigger's tree finds it (BT-25-009) and the answer names it.
    """
    finder, finder_dl = finder_actor_and_dl
    owner = _persist_actor(finder_dl, "Vendor Co")
    case, later_proposal_id, earlier_proposal_id = (
        _build_case_with_two_open_proposals(finder_dl, owner.id_, finder.id_)
    )

    request = AcceptEmbargoTriggerRequest(
        actor_id=finder.id_,
        case_id=case.id_,
    )
    use_case = SvcAcceptEmbargoUseCase(
        finder_dl,
        request,
        trigger_activity=TriggerActivityAdapter(finder_dl),
        sync_port=SyncActivityAdapter(finder_dl),
        wire_render_port=As2WireRenderAdapter(),
        clock=SystemClock(),
    )
    resolved = activity_of(run_in_act(use_case))["object"]["id"]
    assert resolved != later_proposal_id, (
        "resolved the later-expiring proposal, which is the superseded one "
        "when a counter-proposal is open"
    )
    assert resolved == earlier_proposal_id


@pytest.mark.spec("EP-08-005")
def test_default_selection_takes_open_revisions_earliest_expiring_first(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """With an embargo in force, an accept naming no revision takes the
    earliest-expiring one."""
    finder, finder_dl = finder_actor_and_dl
    owner = _persist_actor(finder_dl, "Vendor Co")
    case, _, earlier_proposal_id = _build_case_with_two_open_proposals(
        finder_dl, owner.id_, finder.id_, with_embargo_in_force=True
    )
    assert case.current_status.em.state == EM.REVISE

    use_case = SvcAcceptEmbargoUseCase(
        finder_dl,
        AcceptEmbargoTriggerRequest(actor_id=finder.id_, case_id=case.id_),
        trigger_activity=TriggerActivityAdapter(finder_dl),
        sync_port=SyncActivityAdapter(finder_dl),
        wire_render_port=As2WireRenderAdapter(),
        clock=SystemClock(),
    )
    answered = activity_of(run_in_act(use_case))["object"]["id"]
    assert answered == earlier_proposal_id


def _build_case_with_one_open_proposal(
    dl: SqliteDataLayer, owner_id: str, participant_id: str
) -> tuple[VulnerabilityCase, str]:
    """Build a PROPOSED case with exactly one open proposal, owned by *owner_id*.

    EM must be PROPOSED and the accepting actor must be the case owner, or the
    accept takes the participant-consent branch
    (``SvcAcceptEmbargoUseCase._log_lifecycle_result`` else-arm) and decides
    nothing — which is the shape ``_build_active_embargo_case`` produces and
    ``test_accept.py`` already covers.  EP-08-003 is about the *decision* path.
    """
    case = make(
        VulnerabilityCase,
        name="One open embargo proposal",
        attributed_to=owner_id,
    )

    start = now_utc()
    embargo = make(
        as_EmbargoEvent,
        context=case.id_,
        start_time=start,
        end_time=start + timedelta(days=30),
    )
    proposal = em_propose_embargo_activity(
        embargo,
        context=case.id_,
        actor=owner_id,
        invitee=owner_id,
        at=authored_at(),
    )

    owner_participant = make(
        VendorParticipant,
        attributed_to=owner_id,
        context=case.id_,
    )
    owner_participant.add_role(CVDRole.CASE_MANAGER)
    participant = make(
        ReporterParticipant,
        attributed_to=participant_id,
        context=case.id_,
        embargo_consents=[
            EmbargoConsent(
                embargo_id=eid,
                state=EmbargoConsentState.INVITED,
            )
            for eid in (embargo.id_,)
        ],
    )

    case.case_participants = [owner_participant.id_, participant.id_]
    case.actor_participant_index = {
        owner_id: owner_participant.id_,
        participant_id: participant.id_,
    }
    propose(case, embargo)
    case.pending_embargo_proposal_index[embargo.id_] = proposal.id_

    dl.create(case)
    for obj in (embargo, proposal, owner_participant, participant):
        dl.create(obj)
    write_consent_rows(dl, case)

    return case, proposal.id_


@pytest.mark.spec("EP-08-003")
def test_accepting_a_proposal_removes_it_from_the_open_proposal_record(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """A decided proposal must not remain in the open-proposal record.

    EP-08-002 orders that record, so a retained decided entry is a candidate the
    resolver can still select.

    The owner accepts here, and the EM assertion below runs *first* on purpose:
    it proves the harness actually produced a decision (PROPOSED -> ACTIVE)
    before the record is checked, so this cannot pass or fail vacuously.  A
    participant-consent accept against an already-ACTIVE embargo decides nothing
    and would leave the entry stale for a reason EP-08-003 does not govern.
    """
    owner, owner_dl = owner_actor_and_dl
    finder = _persist_actor(owner_dl, "Finder Co")
    case, proposal_id = _build_case_with_one_open_proposal(
        owner_dl, owner.id_, finder.id_
    )
    assert proposal_id in case.pending_embargo_proposal_index.values()

    request = AcceptEmbargoTriggerRequest(
        actor_id=owner.id_,
        case_id=case.id_,
        proposal_id=proposal_id,
    )
    run_in_act(
        SvcAcceptEmbargoUseCase(
            owner_dl,
            request,
            trigger_activity=TriggerActivityAdapter(owner_dl),
            sync_port=SyncActivityAdapter(owner_dl),
            wire_render_port=As2WireRenderAdapter(),
            clock=SystemClock(),
        )
    )

    updated_case = cast(VulnerabilityCase, owner_dl.read(case.id_))
    assert updated_case.current_status.em.state == EM.ACTIVE, (
        "the owner's accept did not activate the embargo, so no proposal was "
        "decided and this test cannot speak to EP-08-003"
    )
    assert (
        proposal_id not in updated_case.pending_embargo_proposal_index.values()
    )
    assert updated_case.proposed_embargo_ids == []


@pytest.mark.spec("EP-08-001")
def test_three_open_proposals_resolve_to_the_earliest_expiring(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """EP-08-001's verification clause: three distinct end times, shortest wins.

    Recorded in an order (60, 15, 30 days) that neither the first nor the last
    entry is the answer, so an arrival-order or a last-writer resolver both
    fail here.
    """
    _finder, finder_dl = finder_actor_and_dl
    owner = _persist_actor(finder_dl, "Vendor Co")
    case = make(
        VulnerabilityCase, name="Three open proposals", attributed_to=owner.id_
    )
    start = now_utc()
    proposals: dict[int, str] = {}
    for days in (60, 15, 30):
        embargo = make(
            as_EmbargoEvent,
            context=case.id_,
            start_time=start,
            end_time=start + timedelta(days=days),
        )
        proposal = em_propose_embargo_activity(
            embargo,
            context=case.id_,
            actor=owner.id_,
            invitee=owner.id_,
            at=authored_at(),
        )
        propose(case, embargo)
        case.pending_embargo_proposal_index[embargo.id_] = proposal.id_
        finder_dl.create(embargo)
        finder_dl.create(proposal)
        proposals[days] = proposal.id_
    finder_dl.create(case)

    assert find_embargo_proposal_id(case, finder_dl) == proposals[15]


@pytest.mark.spec("EP-08-002")
def test_default_selection_refuses_an_unresolvable_candidate(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """A candidate with no readable end time neither wins nor vanishes.

    Silently skipping it would hand the default to whichever proposal happened
    to be readable — the arrival-order defect under a different name — and
    silently choosing it would accept terms nobody can inspect.  The resolver
    fails closed and names the record it could not order.
    """
    finder, finder_dl = finder_actor_and_dl
    owner = _persist_actor(finder_dl, "Vendor Co")
    case, _later, _earlier = _build_case_with_two_open_proposals(
        finder_dl, owner.id_, finder.id_
    )
    ghost_embargo_id = f"{case.id_}/embargo_events/never-stored"
    case.pending_embargo_proposal_index[ghost_embargo_id] = (
        f"{case.id_}/embargo_proposals/ghost"
    )
    finder_dl.save(case)

    with pytest.raises(VultronNotFoundError, match="never-stored"):
        find_embargo_proposal_id(case, finder_dl)


@pytest.mark.spec("EP-08-003")
def test_rejecting_a_proposal_removes_it_from_both_records(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """An owner's reject leaves the proposal open in neither record.

    Before #3470 ``reject_proposed_embargo_bt`` pruned nothing and teardown
    pruned only the open-proposal list; a rejected proposal survived in both
    records (EP-08-003's own note).  The register's REJECT step now closes the
    entry and prunes its index row (ADR-0122).
    """
    owner, owner_dl = owner_actor_and_dl
    finder = _persist_actor(owner_dl, "Finder Co")
    case, proposal_id = _build_case_with_one_open_proposal(
        owner_dl, owner.id_, finder.id_
    )
    (embargo_id,) = case.proposed_embargo_ids

    request = RejectEmbargoTriggerRequest(
        actor_id=owner.id_,
        case_id=case.id_,
        proposal_id=proposal_id,
    )
    run_in_act(
        SvcRejectEmbargoUseCase(
            owner_dl,
            request,
            trigger_activity=TriggerActivityAdapter(owner_dl),
            sync_port=SyncActivityAdapter(owner_dl),
            wire_render_port=As2WireRenderAdapter(),
            clock=SystemClock(),
        )
    )

    updated_case = cast(VulnerabilityCase, owner_dl.read(case.id_))
    assert updated_case.current_status.em.state == EM.NONE, (
        "the owner's reject did not decide the proposal, so this test cannot "
        "speak to EP-08-003"
    )
    assert embargo_id not in updated_case.proposed_embargo_ids
    assert embargo_id not in updated_case.pending_embargo_proposal_index
    assert (
        proposal_id not in updated_case.pending_embargo_proposal_index.values()
    )


@pytest.mark.spec("EP-08-003")
def test_default_selection_skips_an_index_record_for_a_decided_proposal(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """A relay record written after its proposal was decided is never chosen.

    A replica can index a relayed proposal after its register has already
    decided it (EP-09-007); the default selection reads only the proposals
    the register still holds open.
    """
    finder, finder_dl = finder_actor_and_dl
    owner = _persist_actor(finder_dl, "Vendor Co")
    case, later_proposal_id, earlier_proposal_id = (
        _build_case_with_two_open_proposals(finder_dl, owner.id_, finder.id_)
    )
    by_proposal = {
        proposal_id: embargo_id
        for embargo_id, proposal_id in case.pending_embargo_proposal_index.items()
    }
    earlier_embargo_id = by_proposal[earlier_proposal_id]
    reject(case, earlier_embargo_id)
    case.pending_embargo_proposal_index[earlier_embargo_id] = (
        earlier_proposal_id
    )

    assert find_embargo_proposal_id(case, finder_dl) == later_proposal_id
