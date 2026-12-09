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

"""A participant delivers nothing straight to another participant (VP-18-002).

The outbox delivers an activity to the actors its ``to`` names, and only to
them (OX-08-001, ADR-0109).  So a participant that sends a case-scoped
message delivers it to another participant's inbox exactly when that
participant's id is among the addresses.  These tests run every trigger in
the trigger registry that a participant runs on a case, through the
production :class:`RegistryTriggerDispatcher`, on a case whose roster also
holds a reporter, a second vendor and the CASE_MANAGER.  Each activity a
trigger queues names the CASE_MANAGER alone in ``to``, ``cc``, ``bto`` and
``bcc``.  The one exception is the RK of RMB-08-003, which goes to the
reporter alone.

Every registry verb is either driven here (:data:`_REQUESTS`) or named in
:data:`_NOT_A_PARTICIPANT_SEND` with the reason it is not a participant's
case message, so a new trigger fails the classification test until it is
placed.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any, cast

import pytest

from test.support.addressing import addressees
from test.support.embargo_register import (
    activate,
    propose,
    write_consent_rows,
)
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from test.support.products import product
from test.support.received import archive_received, case_stub
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.datalayer_sqlite.engine import fresh_memory_url
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.core.models.activity import VultronActivity
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_reference import CaseReferenceLink
from vultron.core.models.dimensions import RmDimension, VfDimension
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.models.offer_record import VultronOfferRecord
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.report_case_link import VultronReportCaseLink
from vultron.core.models.vulnerability_item import VulnerabilityItem
from vultron.core.services.case_content import attach_case_content
from vultron.core.services.case_products import attach_product
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM
from vultron.core.trigger_dispatcher import RegistryTriggerDispatcher
from vultron.core.use_cases.triggers.requests import (
    AcceptCaseOwnershipTransferTriggerRequest,
    TriggerRequest,
)
from vultron.enums.roles import CVDRole
from vultron.trigger_registry import entries, lookup_entry
from vultron.wire.as2.factories import (
    em_propose_embargo_activity,
    offer_case_participant_activity,
    rm_invite_to_case_activity,
    rm_invite_to_full_case_activity,
    rm_submit_report_activity,
)
from vultron.wire.as2.factories.case import (
    offer_case_ownership_transfer_activity,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.objects.case_participant import (
    ReporterParticipant,
    as_CaseParticipant,
)
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

#: The participant whose triggers run, in its own store.
VENDOR = "https://vendor.example.org/actors/vendor"
#: The reporter: the one actor RMB-08-003's RK goes to.
FINDER = "https://finder.example.org/actors/finder"
#: A second vendor on the roster.
PEER = "https://peer.example.org/actors/peer-vendor"
MANAGER = "https://coordinator.example.org/actors/case-manager"
#: An actor that is not on the roster: the one a suggestion, an invitation
#: or a recommendation names.
NEWCOMER = "https://newcomer.example.org/actors/newcomer"


@dataclass
class _Roster:
    """The vendor's store holding a case with three other participants.

    The vendor is the Case Owner, at RM ``VALID``; the reporter, a peer
    vendor and the CASE_MANAGER are on the roster beside it.
    """

    dl: SqliteDataLayer
    case_id: str

    def case(self) -> VulnerabilityCase:
        return cast(VulnerabilityCase, self.dl.read(self.case_id))

    def record(self, actor_id: str) -> CaseParticipant:
        participant_id = self.case().actor_participant_index[actor_id]
        return cast(CaseParticipant, self.dl.read(participant_id))


@pytest.fixture
def roster() -> Iterator[_Roster]:
    dl = SqliteDataLayer(
        fresh_memory_url("no-direct-peer-delivery"), actor_id=VENDOR
    )
    for actor_id in (VENDOR, FINDER, PEER, MANAGER, NEWCOMER):
        dl.create(make(as_Service, id_=actor_id, name=actor_id))
    case = make(
        as_VulnerabilityCase,
        name="Roster Case",
        attributed_to=VENDOR,
        stub_summary="A flaw in a widget",
    )
    own = make(
        as_CaseParticipant,
        attributed_to=VENDOR,
        context=case.id_,
        case_roles=[CVDRole.VENDOR, CVDRole.CASE_OWNER],
    )
    for rm_state in (RM.RECEIVED, RM.VALID):
        own.add_participant_status(
            make(
                ParticipantStatus,
                context=case.id_,
                rm=RmDimension(state=rm_state),
            )
        )
    others = [
        make(ReporterParticipant, attributed_to=FINDER, context=case.id_),
        make(
            as_CaseParticipant,
            attributed_to=PEER,
            context=case.id_,
            case_roles=[CVDRole.VENDOR],
        ),
        make(
            as_CaseParticipant,
            attributed_to=MANAGER,
            context=case.id_,
            case_roles=[CVDRole.CASE_MANAGER],
        ),
    ]
    for participant in [own, *others]:
        case.add_participant(participant)
        dl.create(participant)
    dl.create(case)
    yield _Roster(dl=dl, case_id=case.id_)
    dl.clear_all()
    dl.close()


# -- Preconditions a trigger needs ------------------------------------------


def _set_roles(roster: _Roster, actor_id: str, roles: list[CVDRole]) -> None:
    roster.dl.save(
        roster.record(actor_id).model_copy(update={"case_roles": roles})
    )


def _peer_owns_the_case(roster: _Roster) -> None:
    """Make the peer the Case Owner, for a trigger the owner may not run."""
    case = roster.case()
    case.attributed_to = PEER
    roster.dl.save(case)
    _set_roles(roster, VENDOR, [CVDRole.VENDOR])
    _set_roles(roster, PEER, [CVDRole.VENDOR, CVDRole.CASE_OWNER])


def _add_status(roster: _Roster, actor_id: str, **fields: Any) -> None:
    record = roster.record(actor_id)
    record.add_participant_status(
        make(ParticipantStatus, context=roster.case_id, **fields)
    )
    roster.dl.save(record)


def _embargo_in_force(roster: _Roster) -> None:
    """An active embargo every participant has agreed to."""
    case = roster.case()
    embargo = make(
        as_EmbargoEvent, context=roster.case_id, end_time=days_from_now(45)
    )
    roster.dl.create(embargo)
    activate(case, embargo)
    roster.dl.save(case)
    write_consent_rows(roster.dl, case)
    for participant_id in case.actor_participant_index.values():
        record = cast(CaseParticipant, roster.dl.read(participant_id))
        roster.dl.save(
            record.model_copy(
                update={
                    "embargo_consents": [
                        EmbargoConsent(
                            embargo_id=embargo.id_,
                            state=EmbargoConsentState.AGREED,
                        )
                    ]
                }
            )
        )


def _relayed_proposal(roster: _Roster) -> str:
    """An open proposal the CASE_MANAGER relayed to the vendor; its id."""
    case = roster.case()
    embargo = make(
        as_EmbargoEvent, context=roster.case_id, end_time=days_from_now(45)
    )
    invite = em_propose_embargo_activity(
        embargo,
        context=roster.case_id,
        actor=MANAGER,
        invitee=VENDOR,
        to=[VENDOR],
        at=authored_at(),
    )
    roster.dl.create(embargo)
    archive_received(roster.dl, invite)
    propose(case, embargo)
    case.pending_embargo_proposal_index[embargo.id_] = invite.id_
    roster.dl.save(case)
    write_consent_rows(roster.dl, case)
    return invite.id_


def _reporters_offer(roster: _Roster) -> str:
    """The reporter's Offer of a report the case holds, received; its id."""
    report = make(
        as_VulnerabilityReport, name="R", content="c", attributed_to=FINDER
    )
    offer = rm_submit_report_activity(
        report, VENDOR, actor=FINDER, at=authored_at()
    )
    roster.dl.create(report)
    archive_received(roster.dl, offer)
    roster.dl.create(
        VultronOfferRecord(
            offer_id=offer.id_,
            report_id=report.id_,
            offer_actor_id=FINDER,
            offer_to=[VENDOR],
        )
    )
    roster.dl.create(
        VultronReportCaseLink(report_id=report.id_, rm_state=RM.RECEIVED)
    )
    case = roster.case()
    case.vulnerability_reports.append(report.id_)
    roster.dl.save(case)
    _embargo_in_force(roster)
    return offer.id_


def _ownership_offer(roster: _Roster, *, from_manager: bool = True) -> str:
    """An ownership-transfer Offer of the case to the vendor, received; its id.

    The peer is made the Case Owner, the offerer.  By default the Offer is
    the one the CASE_MANAGER makes from the owner's proposal: its ``actor``
    is the CASE_MANAGER, ``attributedTo`` the owner and ``inReplyTo`` the
    owner's own Offer (ADR-0199).  *from_manager* ``False`` gives the owner's
    own Offer, its ``actor`` the owner, as a transferee would hold it had the
    owner sent it straight to it.
    """
    _peer_owns_the_case(roster)
    case = make(
        as_VulnerabilityCase,
        id_=roster.case_id,
        name="Roster Case",
        attributed_to=PEER,
    )
    owners_offer = offer_case_ownership_transfer_activity(
        case=case, target=VENDOR, actor=PEER, to=[MANAGER], at=authored_at()
    )
    offer = (
        offer_case_ownership_transfer_activity(
            case=case,
            target=VENDOR,
            actor=MANAGER,
            to=[VENDOR],
            attributed_to=PEER,
            in_reply_to=owners_offer.id_,
            at=authored_at(),
        )
        if from_manager
        else owners_offer
    )
    archive_received(roster.dl, offer)
    return offer.id_


def _own_ownership_offer(roster: _Roster) -> str:
    """The vendor's own Offer of the case to the peer, as sent; its id."""
    offer = offer_case_ownership_transfer_activity(
        case=make(
            as_VulnerabilityCase,
            id_=roster.case_id,
            name="Roster Case",
            attributed_to=VENDOR,
        ),
        target=PEER,
        actor=VENDOR,
        to=[MANAGER],
        at=authored_at(),
    )
    roster.dl.create(offer)
    return offer.id_


def _relayed_recommendation(roster: _Roster) -> str:
    """The CASE_MANAGER's ``Offer(CaseParticipant)`` to the owner; its id."""
    offer = offer_case_participant_activity(
        recommended=NEWCOMER,
        target=roster.case_id,
        actor=MANAGER,
        to=[VENDOR],
        at=authored_at(),
    )
    archive_received(roster.dl, offer)
    return offer.id_


def _stub_invite(roster: _Roster) -> str:
    invite = rm_invite_to_case_activity(
        cast(as_Service, roster.dl.read(VENDOR)),
        case=case_stub(roster.case_id),
        actor=MANAGER,
        to=[VENDOR],
        at=authored_at(),
    )
    archive_received(roster.dl, invite)
    return invite.id_


def _full_case_invite(roster: _Roster) -> str:
    floor = LedgerPosition(log_index=-1, entry_hash=roster.case().genesis_hash)
    invite = rm_invite_to_full_case_activity(
        cast(as_Service, roster.dl.read(VENDOR)),
        case_stub(roster.case_id),
        floor,
        actor=MANAGER,
        to=[VENDOR],
        at=authored_at(),
    )
    archive_received(roster.dl, invite)
    return invite.id_


def _held_item(roster: _Roster) -> str:
    item = make(VulnerabilityItem, name="Overflow", context=roster.case_id)
    attach_case_content(roster.dl, roster.case(), "vulnerability_items", item)
    return item.id_


def _held_product(roster: _Roster) -> str:
    held = product("https://vendor.example.org/products/widget-2.1")
    assert attach_product(
        roster.dl, roster.case(), roster.record(VENDOR).id_, held
    )
    return held.id_


def _held_note(roster: _Roster) -> str:
    note = make(
        as_Note,
        content="A workaround",
        attributed_to=VENDOR,
        context=roster.case_id,
    )
    roster.dl.save(note)
    return note.id_


def _held_report(roster: _Roster) -> str:
    report = make(
        as_VulnerabilityReport,
        name="Second report",
        content="Another path to the flaw",
        attributed_to=VENDOR,
    )
    roster.dl.save(report)
    return report.id_


def _removed_peer(roster: _Roster) -> str:
    record = roster.record(PEER)
    record.record_removal(f"{roster.case_id}/removals/peer")
    roster.dl.save(record)
    return PEER


# -- One request per participant-side trigger --------------------------------


#: A trigger's request body, built after setting up what it needs.
type RequestBody = Callable[[_Roster], dict[str, Any]]


def _case(roster: _Roster) -> dict[str, Any]:
    return {"case_id": roster.case_id}


def _with_embargo(body: RequestBody) -> RequestBody:
    def _build(roster: _Roster) -> dict[str, Any]:
        _embargo_in_force(roster)
        return body(roster)

    return _build


def _as_non_owner(body: RequestBody) -> RequestBody:
    def _build(roster: _Roster) -> dict[str, Any]:
        _peer_owns_the_case(roster)
        return body(roster)

    return _build


def _fix_deployed(roster: _Roster) -> dict[str, Any]:
    """The vendor deploys a fix the peer vendor has ready (CSB-15-004)."""
    _set_roles(
        roster, VENDOR, [CVDRole.VENDOR, CVDRole.DEPLOYER, CVDRole.CASE_OWNER]
    )
    _add_status(roster, VENDOR, rm=RmDimension(state=RM.ACCEPTED))
    _add_status(
        roster,
        PEER,
        attributed_to=PEER,
        rm=RmDimension(state=RM.ACCEPTED),
        vf=VfDimension(state=CS_vf.VF),
    )
    return {"case_id": roster.case_id, "d_state": CS_d.D}


_REQUESTS: dict[str, RequestBody] = {
    "engage-case": _case,
    "defer-case": _case,
    "leave-case": _case,
    "add-note-to-case": lambda r: {
        "case_id": r.case_id,
        "note_name": "Question",
        "note_content": "Is a workaround available?",
    },
    "notify-fix-ready": lambda r: {"case_id": r.case_id, "vf_state": CS_vf.Vf},
    "notify-fix-deployed": _fix_deployed,
    "notify-published": lambda r: {
        "case_id": r.case_id,
        "pxa_state": CS_pxa.Pxa,
    },
    "add-on-behalf-status": lambda r: {
        "case_id": r.case_id,
        "target_actor_id": PEER,
        "vf_state": CS_vf.Vf,
    },
    "propose-embargo": lambda r: {
        "case_id": r.case_id,
        "end_time": days_from_now(40),
    },
    "propose-embargo-revision": _with_embargo(
        lambda r: {"case_id": r.case_id, "end_time": days_from_now(80)}
    ),
    "terminate-embargo": _with_embargo(_case),
    "withdraw-embargo": _with_embargo(_as_non_owner(_case)),
    "accept-embargo": lambda r: {
        "case_id": r.case_id,
        "proposal_id": _relayed_proposal(r),
    },
    "reject-embargo": lambda r: {
        "case_id": r.case_id,
        "proposal_id": _relayed_proposal(r),
    },
    "suggest-actor-to-case": _as_non_owner(
        lambda r: {"case_id": r.case_id, "suggested_actor_id": NEWCOMER}
    ),
    "invite-actor-to-case": lambda r: {
        "case_id": r.case_id,
        "invitee_id": NEWCOMER,
        "roles": [CVDRole.VENDOR],
    },
    "accept-actor-recommendation": lambda r: {
        "cp_offer_id": _relayed_recommendation(r),
        "case_actor_id": MANAGER,
    },
    "reject-actor-recommendation": lambda r: {
        "cp_offer_id": _relayed_recommendation(r),
        "case_actor_id": MANAGER,
    },
    "accept-case-invite": lambda r: {"invite_id": _stub_invite(r)},
    "reject-case-invite": lambda r: {"invite_id": _stub_invite(r)},
    "accept-full-case-invite": lambda r: {"invite_id": _full_case_invite(r)},
    "tentative-reject-full-case-invite": lambda r: {
        "invite_id": _full_case_invite(r)
    },
    "reject-full-case-invite": lambda r: {"invite_id": _full_case_invite(r)},
    "offer-case-participant-role": lambda r: {
        "case_id": r.case_id,
        "target_actor_id": PEER,
        "role": CVDRole.COORDINATOR,
    },
    "offer-case-ownership-transfer": lambda r: {
        "case_id": r.case_id,
        "transferee_id": PEER,
    },
    "accept-case-ownership-transfer": lambda r: {
        "offer_id": _ownership_offer(r)
    },
    "reject-case-ownership-transfer": lambda r: {
        "offer_id": _ownership_offer(r)
    },
    "withdraw-case-ownership-transfer": lambda r: {
        "offer_id": _own_ownership_offer(r)
    },
    "remove-participant": lambda r: {
        "case_id": r.case_id,
        "participant_actor_id": PEER,
    },
    "reinstate-participant": lambda r: {
        "case_id": r.case_id,
        "participant_actor_id": _removed_peer(r),
    },
    "add-object-to-case": lambda r: {
        "case_id": r.case_id,
        "object_id": _held_note(r),
    },
    "add-report-to-case": lambda r: {
        "case_id": r.case_id,
        "report_id": _held_report(r),
    },
    "offer-vulnerability-item-to-case": lambda r: {
        "case_id": r.case_id,
        "name": "Overflow in the widget parser",
    },
    "offer-case-reference-to-case": lambda r: {
        "case_id": r.case_id,
        "url": CaseReferenceLink(href="https://advisories.example.org/a/1"),
        "visibility": "public_not_disclosing",
    },
    "offer-vulnerability-item-update": lambda r: {
        "case_id": r.case_id,
        "item_id": _held_item(r),
        "name": "Overflow, renamed",
    },
    "offer-product-to-participant": lambda r: {
        "case_id": r.case_id,
        "participant_id": r.record(VENDOR).id_,
        "name": "Widget",
    },
    "offer-product-update": lambda r: {
        "case_id": r.case_id,
        "product_id": _held_product(r),
        "name": "Widget 2.1.1",
    },
    "add-product-status": lambda r: {
        "case_id": r.case_id,
        "participant_id": r.record(VENDOR).id_,
        "product_id": _held_product(r),
        "vulnerability_item_id": _held_item(r),
        "product_status": ["known_affected"],
    },
    "validate-report": lambda r: {"offer_id": _reporters_offer(r)},
    "invalidate-report": lambda r: {"offer_id": _reporters_offer(r)},
    "ack-report": lambda r: {"offer_id": _reporters_offer(r)},
}

#: The verbs whose activities go somewhere other than the CASE_MANAGER: the
#: RK goes to the reporter alone, and VP-18-002 names it outside the rule
#: (RMB-08-003).
_EXPECTED_RECIPIENTS: dict[str, list[str]] = {"ack-report": [FINDER]}

#: The registry verbs that are not a participant's message on a case, each
#: with the reason.
_NOT_A_PARTICIPANT_SEND: dict[str, str] = {
    "submit-report": (
        "the reporter's Offer opens a report, before any case or roster"
        " exists (RMB-08)"
    ),
    "reject-report": (
        "refused once a case holds the report (CM-23-019), so it is only"
        " ever sent before a roster exists"
    ),
    "create-case": (
        "creates a new case, whose only participant is its creator; it"
        " sends only to the one actor the request names (OX-08-005)"
    ),
    "set-stub-summary": (
        "sends nothing (PCR-03-002 pins that it should ask the"
        " CASE_MANAGER, #7055)"
    ),
    "accept-case-content-offer": "the CASE_MANAGER's decision (CM-34-004)",
    "reject-case-content-offer": "the CASE_MANAGER's decision (CM-34-004)",
    "sync-log-entry": "the CASE_MANAGER's ledger fan-out (SYNC-02)",
}


def test_every_registry_verb_is_driven_or_named_with_a_reason() -> None:
    """A new trigger fails here until it is driven or excluded with a reason."""
    verbs = {row.verb for row in entries()}
    driven = set(_REQUESTS)
    excluded = set(_NOT_A_PARTICIPANT_SEND)

    assert driven.isdisjoint(excluded), driven & excluded
    assert verbs - driven - excluded == set(), "unclassified trigger verbs"
    assert (driven | excluded) - verbs == set(), "verbs not in the registry"


def _queued_since(
    dl: SqliteDataLayer, before: set[str]
) -> list[VultronActivity]:
    return [
        cast(VultronActivity, dl.read(activity_id))
        for activity_id in set(dl.outbox_list()) - before
    ]


def _dispatcher(dl: SqliteDataLayer) -> RegistryTriggerDispatcher:
    return RegistryTriggerDispatcher(
        entries(),
        trigger_activity=TriggerActivityAdapter(dl),
        wire_render_port=As2WireRenderAdapter(),
        sync_port=SyncActivityAdapter(dl),
        clock=SystemClock(),
    )


@pytest.mark.spec("VP-18-002")
@pytest.mark.parametrize("verb", sorted(_REQUESTS))
def test_a_participants_case_message_reaches_no_other_participant(
    roster: _Roster, verb: str
) -> None:
    """Every queued activity names the CASE_MANAGER alone, and no peer.

    The outbox delivers to ``to`` only (OX-08-001), so ``to`` being the
    CASE_MANAGER alone means no other participant's inbox receives it; no
    peer appears in ``cc``, ``bto`` or ``bcc`` either.  The RK is the one
    activity addressed elsewhere, to the reporter alone (RMB-08-003).
    """
    row = lookup_entry(verb)
    body = _REQUESTS[verb](roster)
    request = cast(
        TriggerRequest[Any], row.request_model(actor_id=VENDOR, **body)
    )
    before = set(roster.dl.outbox_list())

    _dispatcher(roster.dl).trigger(request, roster.dl)

    queued = _queued_since(roster.dl, before)
    assert queued, f"{verb} queued nothing to check"
    expected = _EXPECTED_RECIPIENTS.get(verb, [MANAGER])
    for activity in queued:
        # The outbox reads its recipients from the sealed body (OX-07-001),
        # so the body as sealed is checked beside the stored copy.
        sealed = read_sealed_body_dict(roster.dl, activity.id_)
        assert sealed is not None, f"{activity.id_} was never sealed"
        for sent in (activity, sealed):
            assert addressees(sent) == expected, (
                activity.type_,
                addressees(sent),
            )


@pytest.mark.spec("CM-21-006")
@pytest.mark.parametrize(
    "from_manager",
    [
        pytest.param(True, id="offer-made-by-the-case-manager"),
        pytest.param(False, id="offer-sent-by-the-owner"),
    ],
)
def test_ownership_accept_names_the_case_manager_not_the_offerer(
    roster: _Roster, from_manager: bool
) -> None:
    """The transferee's ``Accept(Offer(VulnerabilityCase))`` is addressed to
    the CASE_MANAGER alone, built by the real factory and read as queued and
    as sealed for delivery, so the offering owner is in none of ``to``,
    ``cc``, ``bto`` and ``bcc`` (CM-21-006, PCR-08-001).

    Both shapes of the held Offer name the owner: the CASE_MANAGER's Offer
    in ``attributedTo``, the owner's own Offer in ``actor``.  A trigger that
    answered either the Offer's actor or its author would address the owner.
    """
    request = AcceptCaseOwnershipTransferTriggerRequest(
        actor_id=VENDOR,
        offer_id=_ownership_offer(roster, from_manager=from_manager),
    )
    before = set(roster.dl.outbox_list())

    _dispatcher(roster.dl).trigger(request, roster.dl)

    (accept,) = _queued_since(roster.dl, before)
    sealed = read_sealed_body_dict(roster.dl, accept.id_)
    assert sealed is not None, "the Accept was never sealed for delivery"
    assert sealed["type"] == "Accept"
    assert sealed["object"]["type"] == "Offer"
    assert sealed["object"]["object"]["type"] == "VulnerabilityCase"
    for sent in (accept, sealed):
        assert addressees(sent) == [MANAGER]
