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
"""An Observer is a participant like any other (CM-25, ADR-0057).

Each test admits the Observer through the use cases the inbox dispatcher
runs (:class:`~test.core.use_cases.received.actor._admission.Admission`):
the CASE_MANAGER's stub Invite, then the Observer's ``Accept`` of it.  An
Observer and a Vendor admitted the same way are compared message for
message, so a reduced or extra delivery tier for the Observer shows up as
a difference.
"""

from dataclasses import dataclass

import pytest

from test.core.use_cases.received.actor._admission import (
    ADMISSION_PATHS,
    CASE_ID,
    EMBARGO_ID,
    MANAGER_ID,
    OWNER_ID,
    Admission,
    replica,
)
from test.core.use_cases.received.conftest import queued_bodies
from test.support.act_runner import run_in_act
from test.support.objects import authored_at, make
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.embargo_consent import EmbargoConsentState
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.participants.recipients import case_content_recipients
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.status import (
    AddParticipantStatusToParticipantReceivedUseCase,
)
from vultron.core.use_cases.triggers.actor import SvcInviteActorToCaseUseCase
from vultron.core.use_cases.triggers.requests import (
    InviteActorToCaseTriggerRequest,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronValidationError
from vultron.wire.as2.factories import add_status_to_participant_activity
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.case_status import as_ParticipantStatus
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

OBSERVER_ID = "https://example.org/actors/cm25-observer"
VENDOR_ID = "https://example.org/actors/cm25-vendor"


def _rm_history(admission: Admission, actor_id: str) -> list[RM]:
    record = admission.record(actor_id)
    return [s.rm.state for s in record.participant_statuses if s.rm]


def _send_rm(admission: Admission, actor_id: str, rm: RM) -> None:
    """*actor_id* reports its own RM state to the CASE_MANAGER.

    The status is admitted: recorded on its record.  A non-owner's
    case-level report waits for the Case Owner (RSH-01-002), which the use
    case reports as ``SKIPPED``; only ``REFUSED`` keeps nothing.
    """
    record = admission.record(actor_id)
    status = make(
        as_ParticipantStatus,
        context=CASE_ID,
        attributed_to=actor_id,
        rm=RmDimension(state=rm),
    )
    activity = add_status_to_participant_activity(
        status=status,
        participant=make(
            as_CaseParticipant,
            id_=record.id_,
            context=CASE_ID,
            attributed_to=actor_id,
        ),
        actor=actor_id,
        to=[MANAGER_ID],
        context=make(
            as_VulnerabilityCase,
            id_=CASE_ID,
            name="Admission",
            attributed_to=OWNER_ID,
        ),
        at=authored_at(),
    )
    result = admission.run(
        AddParticipantStatusToParticipantReceivedUseCase, activity
    )
    assert result.disposition in (
        HandlerDisposition.APPLIED,
        HandlerDisposition.SKIPPED,
    ), result


@pytest.mark.spec("CM-25-006")
@pytest.mark.parametrize("path", ADMISSION_PATHS)
def test_the_case_managers_invite_for_an_observer_names_observer_only(
    path: str,
) -> None:
    """The stub Invite the CASE_MANAGER sends an Observer carries
    ``OBSERVER`` and no other role, on either admission path."""
    admission = Admission()
    if path == "owner-invite":
        result = admission.owner_invites(OBSERVER_ID, ["observer"])
    else:
        admission.suggest(OBSERVER_ID, ["observer"])
        result = admission.owner_approves()
    assert result.disposition is HandlerDisposition.APPLIED, result

    invite = admission.stub_invite(OBSERVER_ID)

    assert invite.roles == [CVDRole.OBSERVER.value]


@pytest.mark.spec("CM-25-007")
@pytest.mark.parametrize("roles", [[], None], ids=["empty", "absent"])
def test_an_observer_invitation_with_no_role_is_never_sent(
    roles: list[str] | None,
) -> None:
    """Neither the Case Owner nor the CASE_MANAGER sends an invitation that
    names no role, so no participant record without a role is created.

    The Owner's trigger refuses it before it is queued; an Owner's Invite
    that arrives without one is refused by the CASE_MANAGER, which then
    sends no stub Invite and seats nobody (CM-11-019, CM-16-003).
    """
    owner_store = replica(OWNER_ID, [CVDRole.VENDOR])
    with pytest.raises(VultronValidationError, match="names no role"):
        run_in_act(
            SvcInviteActorToCaseUseCase(
                owner_store,
                InviteActorToCaseTriggerRequest(
                    actor_id=OWNER_ID,
                    case_id=CASE_ID,
                    invitee_id=OBSERVER_ID,
                    roles=None if roles is None else [],
                ),
                trigger_activity=TriggerActivityAdapter(owner_store),
                sync_port=SyncActivityAdapter(owner_store),
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
            )
        )
    assert owner_store.outbox_list() == []

    admission = Admission()
    result = admission.owner_invites(OBSERVER_ID, roles)

    assert result.disposition is HandlerDisposition.REFUSED, result
    assert OBSERVER_ID not in admission.case().actor_participant_index
    assert not [
        body
        for body in queued_bodies(admission.dl)
        if body["type"] == "Invite"
    ]


@pytest.mark.spec("CM-25-002")
@pytest.mark.parametrize("path", ADMISSION_PATHS)
def test_an_observer_joins_through_the_stub_invite_and_its_accept(
    path: str,
) -> None:
    """The stub Invite seats the Observer inert; its Accept activates it."""
    admission = Admission()
    if path == "owner-invite":
        admission.owner_invites(OBSERVER_ID, ["observer"])
    else:
        admission.suggest(OBSERVER_ID, ["observer"])
        admission.owner_approves()

    invited = admission.record(OBSERVER_ID)
    assert invited.case_roles == [CVDRole.OBSERVER]
    assert not invited.joined
    assert not admission.case().is_active_participant(invited)

    accepted = admission.invitee_accepts(OBSERVER_ID)

    assert accepted.disposition is HandlerDisposition.APPLIED, accepted
    joined = admission.record(OBSERVER_ID)
    assert joined.id_ == invited.id_, "the Accept made a second record"
    assert joined.joined
    assert admission.case().is_active_participant(joined)


@pytest.mark.spec("CM-25-001")
def test_an_observer_has_a_record_the_rm_lifecycle_and_the_consent_gate() -> (
    None
):
    """Under an active embargo the Observer is inert until its consent row
    is ``AGREED``; then it runs RM ``RECEIVED`` → ``VALID`` → ``ACCEPTED``
    on its own record, as any participant does (MV-10-005, CM-11-002)."""
    admission = Admission(embargoed=True)
    admission.owner_invites(OBSERVER_ID, ["observer"])

    invited = admission.record(OBSERVER_ID)
    assert invited.consent_for(EMBARGO_ID) is EmbargoConsentState.INVITED
    assert not admission.case().is_active_participant(invited)
    assert OBSERVER_ID not in case_content_recipients(
        admission.case(), admission.dl
    )
    assert _rm_history(admission, OBSERVER_ID) == [RM.RECEIVED]

    admission.invitee_accepts(OBSERVER_ID)

    joined = admission.record(OBSERVER_ID)
    assert joined.consent_for(EMBARGO_ID) is EmbargoConsentState.AGREED
    assert OBSERVER_ID in case_content_recipients(
        admission.case(), admission.dl
    )
    _send_rm(admission, OBSERVER_ID, RM.VALID)
    _send_rm(admission, OBSERVER_ID, RM.ACCEPTED)
    assert _rm_history(admission, OBSERVER_ID) == [
        RM.RECEIVED,
        RM.VALID,
        RM.ACCEPTED,
    ]


@dataclass(frozen=True)
class _Delivery:
    """What the CASE_MANAGER sent one invitee from its Accept on."""

    #: Each message's type and its object's type.
    kinds: frozenset[tuple[object, object]]
    #: The keys of the case the CASE_MANAGER announced to the invitee.
    announced_case_keys: frozenset[str]
    #: The ids of the ledger entries the invitee was sent.
    entries_sent: frozenset[str]
    #: The ids of every entry in the CASE_MANAGER's ledger.
    ledger: frozenset[str]


def _delivery_on_admission(invitee_id: str, role: str) -> _Delivery:
    """Admit *invitee_id* with *role* under an embargo; what it was sent."""
    admission = Admission(embargoed=True)
    admission.owner_invites(invitee_id, [role])
    before = list(admission.dl.outbox_list())
    accepted = admission.invitee_accepts(invitee_id)
    assert accepted.disposition is HandlerDisposition.APPLIED, accepted
    kinds: set[tuple[object, object]] = set()
    announced: set[str] = set()
    entries: set[str] = set()
    for body in admission.sent_to(invitee_id, since=before):
        obj = body.get("object")
        assert isinstance(obj, dict), body
        kinds.add((body["type"], obj.get("type")))
        if body["type"] == "Announce":
            announced.update(obj)
        if obj.get("type") == "CaseLedgerEntry":
            entries.add(obj["id"])
    return _Delivery(
        kinds=frozenset(kinds),
        announced_case_keys=frozenset(announced),
        entries_sent=frozenset(entries),
        ledger=frozenset(
            entry.id_ for entry in admission.dl.list_objects("CaseLedgerEntry")
        ),
    )


@pytest.mark.spec("CM-25-003")
def test_an_active_observer_is_sent_what_an_active_vendor_is_sent() -> None:
    """On admission the Observer is sent the full case, every entry of the
    case's ledger and the full-case Invite, the same kinds of content a
    Vendor admitted the same way is sent: no reduced and no extra tier.

    The two ledgers differ by what each admission records (a Vendor's seat
    records its fix status too), so each invitee is held to its own case's
    whole ledger rather than to the other's entries.
    """
    observer = _delivery_on_admission(OBSERVER_ID, "observer")
    vendor = _delivery_on_admission(VENDOR_ID, "vendor")

    assert observer.kinds == vendor.kinds
    assert {
        ("Announce", "VulnerabilityCase"),
        ("Add", "CaseLedgerEntry"),
        ("Invite", "VulnerabilityCase"),
    } <= observer.kinds
    assert observer.announced_case_keys == vendor.announced_case_keys
    assert "caseParticipants" in observer.announced_case_keys
    assert observer.entries_sent == observer.ledger
    assert vendor.entries_sent == vendor.ledger
