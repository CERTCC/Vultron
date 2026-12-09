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
"""The case owner's decision on an embargo proposal, received (ADR-0122).

``Update(EmbargoEvent{status: ACTIVE})`` activates a proposal and
``Update(EmbargoEvent{status: REJECTED})`` rejects it.  The CASE_MANAGER applies
either only when it names an open proposal and nothing refuses it; a
refusal is decided before the commit, so nothing is ledgered for it
(CLP-10-009, SYNC-12-001).  The non-owner sender, door check and missing ids
are pinned in ``test_sender_entitlement.py``, ``test_embargo_door_check.py``
and ``test_embargo_disposition.py``.
"""

from collections.abc import Callable
from datetime import timedelta
from typing import Any, cast

import pytest

from test.core.use_cases.received.conftest import (
    assert_only_refusal_notice,
    queued_bodies,
    refusal_notices_since,
    seed_case_manager_participant,
    seed_case_owner_participant,
)
from test.support.act_runner import run_in_act
from test.support.embargo_register import activate, propose
from test.support.future_dates import days_from_now
from test.support.objects import make
from test.support.owner_decision import (
    index_seeded_proposals,
    seeded_activation,
    seeded_proposal_rejection,
)
from test.support.received import MakePayload
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
    PEC_Trigger,
)
from vultron.core.use_cases.received.embargo import (
    ActivateEmbargoOnCaseReceivedUseCase,
    RejectEmbargoProposalOnCaseReceivedUseCase,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

_CASE_ID = "https://example.org/cases/owner-decision"
_MANAGER = "https://example.org/users/coord"
_OWNER = "https://example.org/users/vendor"

_DECISIONS = [
    pytest.param(
        seeded_activation,
        ActivateEmbargoOnCaseReceivedUseCase,
        id="activate",
    ),
    pytest.param(
        seeded_proposal_rejection,
        RejectEmbargoProposalOnCaseReceivedUseCase,
        id="reject-proposal",
    ),
]


def _store(
    *, receiver: str = _MANAGER, proposed: bool = True, active: bool = False
) -> tuple[SqliteDataLayer, VulnerabilityCase, as_EmbargoEvent]:
    """*receiver*'s store of a case the vendor owns and the coordinator manages.

    *active* puts a prior embargo in force, so the proposal is a revision.
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=receiver)
    case = make(
        VulnerabilityCase,
        id_=_CASE_ID,
        name="Owner decision",
        attributed_to=_OWNER,
    )
    embargo = make(
        as_EmbargoEvent,
        id_=f"{_CASE_ID}/embargo_events/proposal",
        context=_CASE_ID,
        end_time=days_from_now(30),
    )
    if active:
        prior = make(
            as_EmbargoEvent,
            id_=f"{_CASE_ID}/embargo_events/prior",
            context=_CASE_ID,
            end_time=days_from_now(60),
        )
        dl.create(prior)
        activate(case, prior)
    if proposed:
        propose(case, embargo)
    seed_case_manager_participant(dl, case, _MANAGER)
    seed_case_owner_participant(dl, case, _OWNER)
    dl.create(case)
    dl.create(embargo)
    # The proposal's Invite the decision names (MSM-07-040).
    index_seeded_proposals(dl, _CASE_ID)
    return dl, case, embargo


def _receive(
    dl: SqliteDataLayer,
    make_payload: MakePayload,
    factory: Callable[..., as_Activity],
    use_case: Callable[..., Any],
    embargo: as_EmbargoEvent,
    *,
    receiver: str = _MANAGER,
) -> HandlerResult:
    activity = factory(embargo, context=_CASE_ID, actor=_OWNER, to=[receiver])
    # Both trees emit: the refusal notice (CLP-05-001), and after the
    # commit a termination or a re-issued stub Invite.
    ports: dict[str, Any] = {
        "sync_port": SyncActivityAdapter(dl),
        "wire_render_port": As2WireRenderAdapter(),
        "trigger_activity": TriggerActivityAdapter(dl),
    }
    event = make_payload(activity, receiving_actor_id=receiver, at=dl)
    return run_in_act(use_case(dl, event, **ports))


def _case(dl: SqliteDataLayer) -> VulnerabilityCase:
    return cast(VulnerabilityCase, dl.read(_CASE_ID))


def _owner(dl: SqliteDataLayer) -> CaseParticipant:
    participant = dl.read(_case(dl).actor_participant_index[_OWNER])
    assert isinstance(participant, CaseParticipant)
    return participant


def _ledger(dl: SqliteDataLayer) -> list[str]:
    return [
        str(entry.semantic_type)
        for entry in dl.list_objects("CaseLedgerEntry")
        if isinstance(entry, CaseLedgerEntry)
    ]


@pytest.mark.spec("EP-09-005")
@pytest.mark.spec("MSM-07-003")
@pytest.mark.parametrize("active", [False, True], ids=["first", "revision"])
def test_the_case_manager_applies_and_commits_the_owners_activation(
    make_payload: Callable[..., Any], active: bool
) -> None:
    dl, _case_obj, embargo = _store(active=active)

    result = _receive(
        dl,
        make_payload,
        seeded_activation,
        ActivateEmbargoOnCaseReceivedUseCase,
        embargo,
    )

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    case = _case(dl)
    assert case.active_embargo_id == embargo.id_
    assert case.em_state == EM.ACTIVE
    assert case.proposed_embargo_ids == []
    # The activation is the owner's agreement (ADR-0122).
    assert _owner(dl).consent_for(embargo.id_) == EmbargoConsentState.AGREED
    assert _ledger(dl) == ["activate_embargo_on_case"]


@pytest.mark.spec("MSM-07-008")
@pytest.mark.spec("MSM-07-009")
@pytest.mark.parametrize(("factory", "use_case"), _DECISIONS)
def test_the_owners_update_is_the_entry_and_the_manager_sends_no_act(
    make_payload: MakePayload,
    factory: Callable[..., as_Activity],
    use_case: Callable[..., Any],
) -> None:
    """The CASE_MANAGER admits the Owner's Update as the entry (ADR-0199).

    The entry's payload is the Owner's own act, and the CASE_MANAGER queues
    no ``Accept`` of it and no act of its own.
    """
    dl, _case_obj, embargo = _store()
    queued_before = queued_bodies(dl)

    result = _receive(dl, make_payload, factory, use_case, embargo)

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    entries = [
        e
        for e in dl.list_objects("CaseLedgerEntry")
        if isinstance(e, CaseLedgerEntry)
    ]
    assert len(entries) == 1
    payload = entries[0].payload_snapshot
    assert payload["type"] == "Update"
    assert payload["actor"] == _OWNER
    assert payload["object"]["id"] == embargo.id_
    assert payload["object"]["status"] == (
        "ACTIVE"
        if use_case is ActivateEmbargoOnCaseReceivedUseCase
        else "REJECTED"
    )
    # Only the entry's fan-out leaves the CASE_MANAGER: no Accept, and no
    # act of its own.
    sent = [b for b in queued_bodies(dl) if b not in queued_before]
    assert sent, "the entry's fan-out queued nothing"
    assert [(b["type"], b["object"]["type"]) for b in sent] == [  # type: ignore[index]
        ("Add", "CaseLedgerEntry")
    ] * len(sent)


#: An Update that changes a term of the proposal it decides (ADR-0199).
_CHANGED_TERMS = [
    pytest.param({"end_time": days_from_now(45)}, "end_time", id="end-time"),
    pytest.param({"name": "Other terms"}, "name", id="name"),
]


@pytest.mark.spec("VP-05-003")
def test_the_owners_activation_starts_the_embargo_when_the_owner_made_it(
    make_payload: MakePayload,
) -> None:
    """The embargo in force begins at the activation's ``published`` (#6985).

    The proposal was written earlier; the owner's ``Update`` carries the
    embargo starting at its own instant, and the CASE_MANAGER stores that.
    """
    dl, _case_obj, embargo = _store()
    activity = seeded_activation(
        embargo, context=_CASE_ID, actor=_OWNER, to=[_MANAGER]
    )
    assert activity.published is not None
    assert embargo.start_time != activity.published
    event = make_payload(activity, receiving_actor_id=_MANAGER, at=dl)

    result = run_in_act(
        ActivateEmbargoOnCaseReceivedUseCase(
            dl,
            event,
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(dl),
        )
    )

    assert result.disposition is HandlerDisposition.APPLIED
    active = _case(dl).active_embargo
    assert active is not None
    assert active.start_time == activity.published


def test_a_rejection_carrying_another_start_is_not_a_change_of_terms(
    make_payload: MakePayload,
) -> None:
    """The start is register state, so it is no term an ``Update`` changes."""
    dl, _case_obj, embargo = _store()
    assert embargo.start_time is not None
    restarted = embargo.with_register_state(
        start_time=embargo.start_time + timedelta(days=1)
    )

    result = _receive(
        dl,
        make_payload,
        seeded_proposal_rejection,
        RejectEmbargoProposalOnCaseReceivedUseCase,
        restarted,
    )

    assert result.disposition is HandlerDisposition.APPLIED


@pytest.mark.spec("CLP-10-009")
@pytest.mark.spec("VAM-05-010")
@pytest.mark.parametrize(("factory", "use_case"), _DECISIONS)
@pytest.mark.parametrize(("changes", "field"), _CHANGED_TERMS)
@pytest.mark.spec("MSM-07-009")
def test_an_update_that_changes_a_term_is_refused_uncommitted(
    make_payload: MakePayload,
    factory: Callable[..., as_Activity],
    use_case: Callable[..., Any],
    changes: dict[str, Any],
    field: str,
) -> None:
    """An Update of an embargo sets only its status; terms change by revision.

    The CASE_MANAGER refuses it with a refusal notice naming the changed
    field, and commits nothing (ADR-0199, AC-5).
    """
    dl, _case_obj, embargo = _store()
    changed = as_EmbargoEvent.model_validate(
        {**embargo.model_dump(), **changes}
    )
    before = _case(dl).embargo_register

    result = _receive(dl, make_payload, factory, use_case, changed)

    assert result.disposition is HandlerDisposition.REFUSED
    assert field in (result.reason or "")
    assert "revision proposal" in (result.reason or "")
    assert _case(dl).embargo_register == before
    assert _ledger(dl) == []
    assert len(refusal_notices_since(dl, [], _OWNER)) == 1


def _participant_states(dl: SqliteDataLayer) -> dict[str, list[tuple]]:
    """Each participant's RM and VFD status history, keyed by its actor."""
    states: dict[str, list[tuple]] = {}
    for actor_id, participant_id in _case(dl).actor_participant_index.items():
        participant = dl.read(participant_id)
        assert isinstance(participant, CaseParticipant)
        states[actor_id] = [
            (status.id_, status.rm.state, status.vf, status.d)
            for status in participant.participant_statuses
        ]
    return states


@pytest.mark.spec("CM-04-010")
def test_an_embargo_activation_changes_no_participant_state(
    make_payload: Callable[..., Any],
) -> None:
    """An EM transition is case-level: no participant's RM or VFD moves."""
    dl, _case_obj, embargo = _store()
    before = _participant_states(dl)
    assert any(before.values()), "the seeded participants carry statuses"

    result = _receive(
        dl,
        make_payload,
        seeded_activation,
        ActivateEmbargoOnCaseReceivedUseCase,
        embargo,
    )

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    assert _case(dl).em_state == EM.ACTIVE
    assert _participant_states(dl) == before


@pytest.mark.spec("EP-09-005")
@pytest.mark.spec("EP-08-001")
@pytest.mark.parametrize(
    ("active", "em_after"),
    [(False, EM.NONE), (True, EM.ACTIVE)],
    ids=["er", "ej"],
)
@pytest.mark.spec("MSM-07-031")
@pytest.mark.spec("MSM-07-009")
def test_the_case_manager_applies_and_commits_the_owners_rejection(
    make_payload: Callable[..., Any], active: bool, em_after: EM
) -> None:
    dl, _case_obj, embargo = _store(active=active)
    before = _owner(dl).embargo_consents
    prior = _case(dl).active_embargo
    assert (prior is not None) is active

    result = _receive(
        dl,
        make_payload,
        seeded_proposal_rejection,
        RejectEmbargoProposalOnCaseReceivedUseCase,
        embargo,
    )

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    case = _case(dl)
    assert case.em_state == em_after
    assert case.proposed_embargo_ids == []
    # A rejected revision keeps the prior terms in force, unchanged (EP-09-005).
    assert case.active_embargo == prior
    # The owner's decision writes no consent, its own included (ADR-0122).
    assert _owner(dl).embargo_consents == before
    assert _ledger(dl) == ["reject_embargo_proposal_on_case"]


@pytest.mark.spec("CLP-10-009")
@pytest.mark.spec("SYNC-12-001")
@pytest.mark.parametrize(("factory", "use_case"), _DECISIONS)
@pytest.mark.spec("MSM-07-029")
@pytest.mark.spec("MSM-07-033")
def test_a_decision_naming_no_open_proposal_is_refused_uncommitted(
    make_payload: Callable[..., Any],
    factory: Callable[..., Any],
    use_case: type[
        ActivateEmbargoOnCaseReceivedUseCase
        | RejectEmbargoProposalOnCaseReceivedUseCase
    ],
) -> None:
    """The embargo in force is not an open proposal: nothing to decide."""
    dl, _case_obj, _embargo = _store(proposed=False, active=True)
    in_force_id = _case(dl).active_embargo_id
    assert in_force_id is not None
    in_force = cast(as_EmbargoEvent, dl.read(in_force_id))

    result = _receive(dl, make_payload, factory, use_case, in_force)

    assert result.disposition is HandlerDisposition.REFUSED
    assert "not an open proposal" in (result.reason or "")
    assert _case(dl).active_embargo_id == in_force.id_
    assert _ledger(dl) == []


@pytest.mark.spec("EMB-02-002")
@pytest.mark.spec("CLP-10-009")
@pytest.mark.spec("MSM-07-029")
def test_an_activation_with_pxa_set_is_refused_uncommitted(
    make_payload: Callable[..., Any],
) -> None:
    dl, _case_obj, embargo = _store()
    case = _case(dl)
    case.current_status.pxa.state = CS_pxa.Pxa
    dl.save(case)

    result = _receive(
        dl,
        make_payload,
        seeded_activation,
        ActivateEmbargoOnCaseReceivedUseCase,
        embargo,
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "EMB-02-002" in (result.reason or "")
    assert _case(dl).em_state == EM.PROPOSED
    assert _ledger(dl) == []


@pytest.mark.spec("EMB-05-002")
@pytest.mark.spec("EMB-02-002")
@pytest.mark.parametrize(
    "pxa", [CS_pxa.Pxa, CS_pxa.pXa, CS_pxa.pxA], ids=["P", "X", "A"]
)
def test_an_accepted_revision_with_pxa_set_is_refused_without_et(
    make_payload: Callable[..., Any], pxa: CS_pxa
) -> None:
    """The owner's EC of a revision after P/X/A changes nothing.

    The CASE_MANAGER refuses the activation before committing it and emits
    no ET: the embargo in force and the open revision stay as they were,
    since the P/X/A teardown ends the embargo (RSH-03-001).
    """
    dl, _case_obj, embargo = _store(active=True)
    case = _case(dl)
    prior_id = case.active_embargo_id
    assert case.em_state == EM.REVISE
    case.current_status.pxa.state = pxa
    dl.save(case)
    outbox_before = list(dl.outbox_list())

    result = _receive(
        dl,
        make_payload,
        seeded_activation,
        ActivateEmbargoOnCaseReceivedUseCase,
        embargo,
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "EMB-02-002" in (result.reason or "")
    # Only the refusal notice is sent: no ET, and no announcement of an
    # activation (CLP-05-001).
    assert len(refusal_notices_since(dl, outbox_before, _OWNER)) == 1
    after = _case(dl)
    assert after.em_state == EM.REVISE
    assert after.active_embargo_id == prior_id
    assert after.proposed_embargo_ids == [embargo.id_]
    # No entry at all: neither the revision's activation nor a termination.
    assert _ledger(dl) == []


def _seed_owner_row(
    dl: SqliteDataLayer, embargo_id: str, triggers: list[PEC_Trigger]
) -> None:
    """Move the owner's row for *embargo_id* by *triggers*, in order."""
    owner = _owner(dl)
    entry_status = _case(dl).embargo_register_status(embargo_id)
    for trigger in triggers:
        owner.apply_pec_transition(
            embargo_id, trigger, entry_status=entry_status
        )
    dl.save(owner)


@pytest.mark.spec("MSM-07-037")
@pytest.mark.spec("CLP-05-001")
@pytest.mark.spec("CLP-10-009")
def test_an_activation_the_owner_declined_is_refused_uncommitted(
    make_payload: Callable[..., Any],
) -> None:
    """An owner that declined a proposal accepts its Invite before activating.

    The activation would otherwise be both the case's decision and a change
    of the owner's own answer, so it is refused before the commit: nothing is
    ledgered, the embargo stays proposed, the owner's row stays DECLINED, and
    the one thing sent is the refusal notice, whose reason tells the owner to
    accept the invitation first (MSM-07-037, ADR-0180).
    """
    dl, _case_obj, embargo = _store()
    _seed_owner_row(dl, embargo.id_, [PEC_Trigger.DECLINE])
    register_before = _case(dl).embargo_register

    result = _receive(
        dl,
        make_payload,
        seeded_activation,
        ActivateEmbargoOnCaseReceivedUseCase,
        embargo,
    )

    assert result.disposition is HandlerDisposition.REFUSED, result.reason
    assert "MSM-07-037" in (result.reason or "")
    assert _case(dl).em_state == EM.PROPOSED
    assert _case(dl).proposed_embargo_ids == [embargo.id_]
    assert _case(dl).embargo_register == register_before
    assert _owner(dl).consent_for(embargo.id_) == EmbargoConsentState.DECLINED
    assert _ledger(dl) == []
    (queued,) = queued_bodies(dl)
    refused = queued["object"]
    assert isinstance(refused, dict)
    notice = assert_only_refusal_notice(dl, refused["id"], _OWNER)
    assert "Accept the invitation to the embargo first" in str(
        notice["summary"]
    )


@pytest.mark.spec("MSM-07-028")
@pytest.mark.parametrize(
    "triggers",
    [
        [],
        [PEC_Trigger.INVITE],
        [PEC_Trigger.INVITE, PEC_Trigger.TIME_OUT],
        [PEC_Trigger.AGREE],
    ],
    ids=["uninvited", "invited", "timed-out", "agreed"],
)
def test_an_activation_from_an_owner_that_gave_no_decline_is_admitted(
    make_payload: Callable[..., Any], triggers: list[PEC_Trigger]
) -> None:
    """A row with no decline is admitted, and the owner's row ends AGREED.

    ``UNINVITED``, ``INVITED`` and ``TIMED_OUT`` hold no answer the owner
    gave, so the activation agrees for it; an ``AGREED`` row stays as it is
    (MSM-07-028).
    """
    dl, _case_obj, embargo = _store()
    _seed_owner_row(dl, embargo.id_, triggers)

    result = _receive(
        dl,
        make_payload,
        seeded_activation,
        ActivateEmbargoOnCaseReceivedUseCase,
        embargo,
    )

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    assert _case(dl).active_embargo_id == embargo.id_
    assert _owner(dl).consent_for(embargo.id_) == EmbargoConsentState.AGREED
    assert _ledger(dl) == ["activate_embargo_on_case"]


@pytest.mark.spec("BT-17-001")
@pytest.mark.spec("HP-01-005")
@pytest.mark.parametrize(("factory", "use_case"), _DECISIONS)
def test_a_non_manager_receiver_applies_nothing(
    make_payload: Callable[..., Any],
    factory: Callable[..., Any],
    use_case: type[
        ActivateEmbargoOnCaseReceivedUseCase
        | RejectEmbargoProposalOnCaseReceivedUseCase
    ],
) -> None:
    """Only the CASE_MANAGER applies the decision; a replica replays it."""
    bystander = "https://example.org/users/vendor-b"
    dl, _case_obj, embargo = _store(receiver=bystander)

    result = _receive(
        dl, make_payload, factory, use_case, embargo, receiver=bystander
    )

    assert result.disposition is HandlerDisposition.REFUSED
    case = _case(dl)
    assert case.em_state == EM.PROPOSED
    assert case.proposed_embargo_ids == [embargo.id_]
    assert _ledger(dl) == []
