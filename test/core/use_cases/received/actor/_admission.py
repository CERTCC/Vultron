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
"""An actor's admission to a case, run at the CASE_MANAGER's inbox.

The two ways a case admits a new participant both end in the CASE_MANAGER's
stub Invite and the invitee's ``Accept`` of it (CM-17, CM-11):

- the Case Owner's own ``Invite`` (CM-17-007), and
- a participant's suggestion, ``Offer(Actor)[target=VulnerabilityCase]``,
  forwarded to the Case Owner and approved by its ``Accept`` (CM-16).

:class:`Admission` runs each message through the use case the inbox
dispatcher runs, on one CASE_MANAGER store, so a test reads the stub Invite,
the record it seats and everything queued to the invitee as production
leaves them.
"""

from dataclasses import dataclass, field
from typing import Any, cast

from test.core.use_cases.received.conftest import (
    queued_bodies,
    seed_case_manager_participant,
    seed_case_owner_participant,
    seed_case_participant,
)
from test.support.act_runner import run_in_act
from test.support.embargo_register import (
    activate,
    agree_to_active_embargo,
    write_consent_rows,
)
from test.support.future_dates import FAR_FUTURE
from test.support.objects import authored_at, make
from test.support.received import received_event
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    fresh_memory_url,
)
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.use_cases.received.actor.invite import (
    AcceptInviteActorToCaseReceivedUseCase,
    InviteActorToCaseReceivedUseCase,
)
from vultron.core.use_cases.received.actor.offer_case_participant import (
    AcceptOfferCaseParticipantReceivedUseCase,
)
from vultron.core.use_cases.received.actor.suggest import (
    OfferActorToCaseReceivedUseCase,
)
from vultron.core.use_cases.received.status import (
    AddParticipantStatusToParticipantReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import (
    accept_case_participant_offer_activity,
    recommend_actor_activity,
    rm_accept_invite_to_case_activity,
    rm_invite_to_case_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Invite,
    as_Offer,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Actor, as_Service
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

MANAGER_ID = "https://example.org/actors/admission-case-actor"
OWNER_ID = "https://example.org/actors/admission-owner"
#: A participant already seated, which may suggest an actor (CM-16-001).
MEMBER_ID = "https://example.org/actors/admission-member"
CASE_ID = "https://example.org/cases/admission"
EMBARGO_ID = f"{CASE_ID}/embargo/e1"


def _case_ref() -> as_VulnerabilityCase:
    """The case inline, as the inbox rehydrates a bare ``target`` id."""
    return make(
        as_VulnerabilityCase,
        id_=CASE_ID,
        name="Admission",
        attributed_to=OWNER_ID,
    )


@dataclass
class Admission:
    """The CASE_MANAGER's store for one case, and the messages it receives.

    The case seats the CASE_MANAGER, the Case Owner and one member with
    *member_roles*.  With *embargoed*, an embargo is in force that all
    three agreed to, so each is an active participant (CM-10-004).
    """

    member_roles: list[CVDRole] = field(
        default_factory=lambda: [CVDRole.VENDOR]
    )
    embargoed: bool = False
    dl: SqliteDataLayer = field(init=False)

    def __post_init__(self) -> None:
        # A fresh store each, so two admissions in one test do not share
        # the CASE_MANAGER's one in-memory store (DL-07-004).
        self.dl = SqliteDataLayer(
            fresh_memory_url("admission"), actor_id=MANAGER_ID
        )
        case = make(
            as_VulnerabilityCase,
            id_=CASE_ID,
            name="Admission",
            attributed_to=OWNER_ID,
            stub_summary="Security issue — details shared after acceptance",
        )
        seed_case_manager_participant(self.dl, case, MANAGER_ID)
        seed_case_owner_participant(self.dl, case, OWNER_ID)
        seed_case_participant(self.dl, case, MEMBER_ID, self.member_roles)
        if self.embargoed:
            embargo = make(
                as_EmbargoEvent,
                id_=EMBARGO_ID,
                content="Active embargo",
                end_time=FAR_FUTURE,
                context=CASE_ID,
            )
            self.dl.create(embargo)
            activate(case, embargo)
        self.dl.create(case)
        write_consent_rows(self.dl, case)
        if self.embargoed:
            agree_to_active_embargo(
                self.dl, case, MANAGER_ID, OWNER_ID, MEMBER_ID
            )

    def run(
        self,
        use_case: type[
            InviteActorToCaseReceivedUseCase
            | OfferActorToCaseReceivedUseCase
            | AcceptOfferCaseParticipantReceivedUseCase
            | AcceptInviteActorToCaseReceivedUseCase
            | AddParticipantStatusToParticipantReceivedUseCase
        ],
        activity: as_Activity,
    ) -> HandlerResult:
        """Deliver *activity* to the CASE_MANAGER's inbox as *use_case*."""
        # The event's type follows *use_case*, a union of use cases.
        event: Any = received_event(
            activity, receiving_actor_id=MANAGER_ID, at=self.dl
        )
        return run_in_act(
            use_case(
                self.dl,
                event,
                trigger_activity=TriggerActivityAdapter(self.dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(self.dl),
            )
        )

    def case(self) -> VulnerabilityCase:
        case = self.dl.read_case(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        return case

    def record(self, actor_id: str) -> CaseParticipant:
        """*actor_id*'s participant record in the CASE_MANAGER's store."""
        record = self.dl.read(self.case().actor_participant_index[actor_id])
        assert isinstance(record, CaseParticipant)
        return record

    def owner_invites(
        self, invitee_id: str, roles: list[str] | None
    ) -> HandlerResult:
        """The Case Owner's own Invite of *invitee_id* (CM-17-007)."""
        case = self.case()
        invite = rm_invite_to_case_activity(
            make(as_Actor, id_=invitee_id),
            case=case,
            roles=roles,
            embargo_obj=(
                self.dl.read(case.active_embargo_id)
                if case.active_embargo_id
                else None
            ),
            actor=OWNER_ID,
            to=[MANAGER_ID],
            at=authored_at(),
        )
        return self.run(InviteActorToCaseReceivedUseCase, invite)

    def seat(self, actor_id: str, roles: list[CVDRole]) -> None:
        """Seat *actor_id* as a joined participant, agreeing to any embargo."""
        case = self.case()
        seed_case_participant(self.dl, case, actor_id, roles)
        self.dl.save(case)
        write_consent_rows(self.dl, case)
        if self.embargoed:
            agree_to_active_embargo(self.dl, case, actor_id)

    @staticmethod
    def recommendation(
        suggested_id: str, roles: list[str], recommender: str = MEMBER_ID
    ) -> as_Offer:
        """*recommender*'s ``Offer(Actor)`` of *suggested_id*, as it sends it."""
        return recommend_actor_activity(
            make(as_Actor, id_=suggested_id),
            target=_case_ref(),
            actor=recommender,
            to=[MANAGER_ID],
            roles=roles,
            at=authored_at(),
        )

    def suggest(
        self, suggested_id: str, roles: list[str], recommender: str = MEMBER_ID
    ) -> as_Offer:
        """*recommender*'s ``Offer(Actor)`` arrives; return it as sent.

        Asserts the CASE_MANAGER applied it.
        """
        recommendation = self.recommendation(suggested_id, roles, recommender)
        result = self.run(OfferActorToCaseReceivedUseCase, recommendation)
        assert result.disposition is HandlerDisposition.APPLIED, result
        return recommendation

    def forwarded_offer(self) -> as_Offer:
        """The one ``Offer(CaseParticipant)`` forwarded to the Case Owner."""
        offers = [
            offer
            for item in self.dl.outbox_list()
            if isinstance(offer := self.dl.read(item), as_Offer)
            and offer.to == [OWNER_ID]
        ]
        assert len(offers) == 1, offers
        return offers[0]

    def owner_approves(self) -> HandlerResult:
        """The Case Owner's ``Accept`` of the forwarded Offer arrives."""
        accept = accept_case_participant_offer_activity(
            self.forwarded_offer(),
            target=_case_ref(),
            actor=OWNER_ID,
            to=[MANAGER_ID],
            at=authored_at(),
        )
        return self.run(AcceptOfferCaseParticipantReceivedUseCase, accept)

    def stub_invite(self, invitee_id: str) -> as_Invite:
        """The one stub Invite the CASE_MANAGER queued to *invitee_id*."""
        invites = [
            invite
            for item in self.dl.outbox_list()
            if isinstance(invite := self.dl.read(item), as_Invite)
            and invite.to == [invitee_id]
            and str(invite.actor) == MANAGER_ID
        ]
        assert len(invites) == 1, invites
        return invites[0]

    def invitee_accepts(self, invitee_id: str) -> HandlerResult:
        """*invitee_id*'s ``Accept`` of its stub Invite arrives."""
        accept = rm_accept_invite_to_case_activity(
            self.stub_invite(invitee_id),
            actor=invitee_id,
            to=[MANAGER_ID],
            at=authored_at(),
        )
        return self.run(AcceptInviteActorToCaseReceivedUseCase, accept)

    def admit(self, invitee_id: str, roles: list[str], path: str) -> None:
        """Admit *invitee_id* with *roles* by *path*, to its Accept.

        *path* is ``"owner-invite"`` (the Case Owner's own Invite) or
        ``"approved-suggestion"`` (the member's suggestion, approved by the
        Case Owner).
        """
        if path == "owner-invite":
            result = self.owner_invites(invitee_id, roles)
        else:
            self.suggest(invitee_id, roles)
            result = self.owner_approves()
        assert result.disposition is HandlerDisposition.APPLIED, result
        accepted = self.invitee_accepts(invitee_id)
        assert accepted.disposition is HandlerDisposition.APPLIED, accepted

    def sent_to(
        self, actor_id: str, since: list[str] | None = None
    ) -> list[dict[str, object]]:
        """The sealed bodies queued to *actor_id*, after *since* if given."""
        before = set(since or [])
        return [
            body
            for body in queued_bodies(self.dl)
            if body["id"] not in before
            and cast(list[str], body.get("to") or []) == [actor_id]
        ]


#: The two admission paths an :class:`Admission` runs.
ADMISSION_PATHS = ("owner-invite", "approved-suggestion")


def replica(actor_id: str, member_roles: list[CVDRole]) -> SqliteDataLayer:
    """*actor_id*'s own store, holding its replica of the case.

    The replica seats the CASE_MANAGER, the Case Owner and the member with
    *member_roles*, as :class:`Admission` does; *actor_id* is one of them.
    A trigger run on it is that actor's send (PCR-08-001).
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
    for known in (MANAGER_ID, OWNER_ID, MEMBER_ID):
        dl.create(make(as_Service, id_=known, name=known))
    case = make(
        as_VulnerabilityCase,
        id_=CASE_ID,
        name="Admission",
        attributed_to=OWNER_ID,
        stub_summary="Security issue — details shared after acceptance",
    )
    for seated, roles in (
        (MANAGER_ID, [CVDRole.CASE_MANAGER]),
        (OWNER_ID, [CVDRole.CASE_OWNER]),
        (MEMBER_ID, member_roles),
    ):
        participant = make(
            as_CaseParticipant,
            id_=f"{CASE_ID}/participants/{seated.rsplit('/', 1)[-1]}",
            attributed_to=seated,
            context=CASE_ID,
            case_roles=roles,
        )
        case.add_participant(participant)
        dl.create(participant)
    dl.create(case)
    return dl
