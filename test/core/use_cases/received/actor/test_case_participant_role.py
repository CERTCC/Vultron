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
"""Tests for CaseParticipantRole received use cases (ADR-0039)."""

from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock

import pytest

from test.support.act_runner import run_in_act
from test.support.objects import authored_at, make
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.events.actor import (
    OfferCaseParticipantRoleReceivedEvent,
)
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.use_cases.received.actor.case_participant_role import (
    OfferCaseParticipantRoleReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronBTInternalError, VultronValidationError
from vultron.wire.as2.factories import (
    offer_case_participant_role_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Offer


def _archived_by_intake(dl: SqliteDataLayer, activity_id: str) -> bool:
    """True when intake archived *activity_id* under the receiver's key."""
    from vultron.core.models.received_activity_record import (
        ReceivedActivityRecord,
    )

    return isinstance(
        dl.read(ReceivedActivityRecord.build_id(activity_id)),
        ReceivedActivityRecord,
    )


class TestOfferCaseParticipantRoleReceivedUseCase:
    """Tests for the canonical role-delegation received use case (ADR-0039).

    Offer(CaseParticipantRole)[context=VulnerabilityCase].  The
    routing through the CASE_MANAGER (CM-33) is covered in
    ``test_role_offer_routing.py``; these tests cover intake, the receiver's
    identity, and the target's answer.
    """

    _VENDOR_URI = "https://example.org/actors/vendor"
    _CASE_ACTOR_URI = "https://example.org/actors/case-actor"
    _TARGET_URI = "https://example.org/actors/coordinator"
    _CASE_URI = "https://example.org/cases/urn:uuid:test-case-role"

    def _make_offer(self, role: CVDRole = CVDRole.COORDINATOR) -> as_Offer:
        """The Case Owner's Offer, addressed to the CASE_MANAGER."""
        from vultron.wire.as2.vocab.base.objects.actors import as_Actor

        return offer_case_participant_role_activity(
            role=role,
            target_actor=make(as_Actor, id_=self._TARGET_URI),
            case=self._CASE_URI,
            actor=self._VENDOR_URI,
            to=[self._CASE_ACTOR_URI],
            at=authored_at(),
        )

    def _make_forward(self) -> as_Offer:
        """The CASE_MANAGER's forward of the Offer to the target."""
        from vultron.wire.as2.vocab.base.objects.actors import as_Actor

        return offer_case_participant_role_activity(
            role=CVDRole.COORDINATOR,
            target_actor=make(as_Actor, id_=self._TARGET_URI),
            case=self._CASE_URI,
            actor=self._CASE_ACTOR_URI,
            attributed_to=self._VENDOR_URI,
            to=[self._TARGET_URI],
            in_reply_to="https://example.org/activities/the-recorded-offer",
            at=authored_at(),
        )

    def _store(self, actor_id: str) -> SqliteDataLayer:
        """*actor_id*'s store, holding the case and its three participants."""
        from test.core.use_cases.received.conftest import (
            seed_case_manager_participant,
            seed_case_owner_participant,
            seed_case_participant,
        )
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
        case = make(
            as_VulnerabilityCase,
            id_=self._CASE_URI,
            name="ROLE-TEST",
            attributed_to=self._VENDOR_URI,
        )
        seed_case_manager_participant(dl, case, self._CASE_ACTOR_URI)
        seed_case_owner_participant(dl, case, self._VENDOR_URI)
        seed_case_participant(dl, case, self._TARGET_URI)
        dl.create(case)
        return dl

    def _execute_at_case_manager(
        self, dl: SqliteDataLayer, event: OfferCaseParticipantRoleReceivedEvent
    ) -> HandlerResult:
        """Run the handler wired as production wires the CASE_MANAGER."""
        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )
        from vultron.adapters.driven.wire_render.as2 import (
            As2WireRenderAdapter,
        )

        return run_in_act(
            OfferCaseParticipantRoleReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=MagicMock(),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

    def test_offer_case_participant_role_persists_offer(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Intake archives the Offer the CASE_MANAGER receives (CLP-10-017)."""
        dl = self._store(self._CASE_ACTOR_URI)
        offer = self._make_offer()
        event = make_payload(
            offer, receiving_actor_id=self._CASE_ACTOR_URI, at=dl
        )

        self._execute_at_case_manager(dl, event)

        assert _archived_by_intake(dl, offer.id_)

    @pytest.mark.spec("CLP-10-018")
    def test_a_refused_offer_records_nothing(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A store that does not hold the case refuses at a door, so intake
        records nothing; the outcome stage leaves the receipt stub."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:", actor_id=self._CASE_ACTOR_URI
        )
        offer = self._make_offer()
        event = make_payload(
            offer, receiving_actor_id=self._CASE_ACTOR_URI, at=dl
        )

        result = run_in_act(
            OfferCaseParticipantRoleReceivedUseCase(
                dl,
                event,
                trigger_activity=MagicMock(),
                sync_port=MagicMock(),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        # The path stage, a door, refused it before intake (CLP-10-010).
        assert not _archived_by_intake(dl, offer.id_)

    @pytest.mark.spec("CLP-10-018")
    @pytest.mark.spec("HP-01-003")
    def test_an_offer_naming_no_case_is_refused_by_its_guard(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Intake records an Offer that names no case, and the tree's
        incomplete-activity guard refuses it; no handler reading decides
        it (ADR-0195)."""
        from vultron.core.behaviors.case.nodes.incomplete_activity import (
            ActivityIncompleteNode,
        )
        from vultron.core.behaviors.case.offer_case_participant_role_received_tree import (
            create_offer_case_participant_role_received_tree,
        )

        dl = self._store(self._CASE_ACTOR_URI)
        offer = self._make_offer()
        event = make_payload(
            offer, receiving_actor_id=self._CASE_ACTOR_URI, at=dl
        )
        event = event.model_copy(
            update={
                "activity": event.activity.model_copy(update={"context": None})
            }
        )

        result = self._execute_at_case_manager(dl, event)

        assert result.disposition is HandlerDisposition.REFUSED
        assert result.reason == "Offer(CaseParticipantRole) names no case"
        assert _archived_by_intake(dl, offer.id_)
        tree = create_offer_case_participant_role_received_tree(
            offer_id=offer.id_,
            case_id=None,
            offered_role=CVDRole.COORDINATOR,
            target_actor_id=self._TARGET_URI,
            sender_id=self._VENDOR_URI,
            sender_rule=OfferCaseParticipantRoleReceivedUseCase.sender_entitlement,
        )
        assert any(
            isinstance(n, ActivityIncompleteNode) for n in tree.iterate()
        )

    @pytest.mark.spec("HP-01-003")
    def test_an_offer_naming_no_case_that_intake_cannot_record_is_refused(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The incomplete-activity tree judges its delivery like every other
        user of it: a copy intake cannot record is refused for intake's
        reason, never read as a local fault (ADR-0195)."""
        dl = self._store(self._CASE_ACTOR_URI)
        offer = self._make_offer()
        event = make_payload(
            offer, receiving_actor_id=self._CASE_ACTOR_URI, at=dl
        )
        event = event.model_copy(
            update={
                "activity": event.activity.model_copy(
                    update={"context": None}
                ),
                "received_evidence": None,
            }
        )

        result = self._execute_at_case_manager(dl, event)

        assert result.disposition is HandlerDisposition.REFUSED
        assert result.reason == (
            f"OfferCaseParticipantRoleReceivedBT: activity '{offer.id_}'"
            " carries no received body to record (VM-08-002, ARCH-15-001)"
        )
        assert not _archived_by_intake(dl, offer.id_)

    @pytest.mark.spec("HP-01-005")
    def test_an_unaddressed_offer_naming_no_case_is_refused_at_the_door(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The addressee door runs ahead of the incomplete-activity guard: a
        copy not addressed to the receiver is refused there, and intake
        records nothing (HP-01-005, CLP-10-010)."""
        from vultron.wire.as2.vocab.base.objects.actors import as_Actor

        dl = self._store(self._CASE_ACTOR_URI)
        offer = offer_case_participant_role_activity(
            role=CVDRole.COORDINATOR,
            target_actor=make(as_Actor, id_=self._TARGET_URI),
            case=self._CASE_URI,
            actor=self._VENDOR_URI,
            to=[self._TARGET_URI],
            at=authored_at(),
        )
        event = make_payload(
            offer, receiving_actor_id=self._CASE_ACTOR_URI, at=dl
        )
        event = event.model_copy(
            update={
                "activity": event.activity.model_copy(update={"context": None})
            }
        )

        result = self._execute_at_case_manager(dl, event)

        assert result.disposition is HandlerDisposition.REFUSED
        assert result.reason is not None
        assert "is neither the sender nor a recipient of" in result.reason
        assert not _archived_by_intake(dl, offer.id_)

    def test_offer_case_participant_role_uses_store_owner_when_no_receiving_actor(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """When receiving_actor_id is absent the store owner processes the offer."""
        dl = self._store(self._CASE_ACTOR_URI)
        offer = self._make_offer()
        event = make_payload(offer, receiving_actor_id=None, at=dl)

        self._execute_at_case_manager(dl, event)

        # The BT runs under the store owner's identity, which is the Offer's
        # addressee, so intake archives it.
        assert _archived_by_intake(dl, offer.id_)

    @pytest.mark.spec("CM-33-004")
    def test_target_accepts_the_case_managers_forward(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The target answers the forward it received, as its own answer."""
        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )

        dl = self._store(self._TARGET_URI)
        forward = self._make_forward()
        event = make_payload(
            forward, receiving_actor_id=self._TARGET_URI, at=dl
        )
        trigger = MagicMock(wraps=TriggerActivityAdapter(dl))

        result = run_in_act(
            OfferCaseParticipantRoleReceivedUseCase(
                dl,
                event,
                trigger_activity=trigger,
                sync_port=MagicMock(),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        assert result.disposition is HandlerDisposition.APPLIED
        trigger.accept_case_participant_role.assert_called_once()
        call_kwargs = trigger.accept_case_participant_role.call_args.kwargs
        assert call_kwargs["offer_id"] == forward.id_
        assert call_kwargs["actor"] == self._TARGET_URI
        assert call_kwargs["to"] == [self._CASE_ACTOR_URI]
        (queued,) = dl.outbox_list()
        assert getattr(dl.read(queued), "type_", None) == "Accept"

    @pytest.mark.spec("CLP-07-005")
    @pytest.mark.spec("CLP-10-006")
    def test_offer_at_case_manager_is_ledgered_and_applied(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A role offer the CASE_MANAGER admits is ledgered (#3764).

        Before ``("Offer", "CaseParticipantRole")`` was a canonical signature,
        the guarded commit at the CASE_MANAGER failed and the handler reported
        ``REFUSED`` (#2255 surfaced the BT failure).  The CASE_MANAGER now
        commits the ``offer_case_participant_role`` entry and the receipt is
        ``APPLIED``.
        """
        from vultron.core.models.case_ledger_entry import CaseLedgerEntry

        dl = self._store(self._CASE_ACTOR_URI)
        offer = self._make_offer()
        event = make_payload(
            offer, receiving_actor_id=self._CASE_ACTOR_URI, at=dl
        )

        result = self._execute_at_case_manager(dl, event)

        assert result.disposition is HandlerDisposition.APPLIED
        offer_entries = [
            e
            for e in dl.list_objects("CaseLedgerEntry")
            if isinstance(e, CaseLedgerEntry)
            and e.semantic_type == "offer_case_participant_role"
        ]
        assert len(offer_entries) == 1
        assert (
            offer_entries[0].payload_snapshot.get("actor") == self._VENDOR_URI
        )
        assert offer_entries[0].log_object_id == offer.id_

    @pytest.mark.spec("OID-01-006")
    def test_a_slash_spelled_target_is_forwarded_to_canonically(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The Offer's ``target`` is extracted without its trailing slash, so
        the CASE_MANAGER finds the stored participant and forwards the Offer
        to it in the canonical spelling."""
        from vultron.wire.as2.vocab.base.objects.actors import as_Actor

        dl = self._store(self._CASE_ACTOR_URI)
        offer = offer_case_participant_role_activity(
            role=CVDRole.COORDINATOR,
            target_actor=make(as_Actor, id_=self._TARGET_URI + "/"),
            case=self._CASE_URI,
            actor=self._VENDOR_URI,
            to=[self._CASE_ACTOR_URI],
            at=authored_at(),
        )
        event = make_payload(
            offer, receiving_actor_id=self._CASE_ACTOR_URI, at=dl
        )

        result = self._execute_at_case_manager(dl, event)

        assert result.disposition is HandlerDisposition.APPLIED, result.reason
        forwards = [
            activity
            for activity in (dl.read(i) for i in dl.outbox_list())
            if getattr(activity, "type_", None) == "Offer"
        ]
        assert len(forwards) == 1
        recipients = [
            str(getattr(r, "id_", r))
            for r in (getattr(forwards[0], "to", None) or [])
        ]
        assert recipients == [self._TARGET_URI]

    def _answer_with(
        self, make_payload: Callable[..., Any], error: Exception
    ) -> tuple[SqliteDataLayer, OfferCaseParticipantRoleReceivedUseCase]:
        """Run the offer with a port whose Accept and Reject both raise."""
        dl = self._store(self._TARGET_URI)
        event = make_payload(
            self._make_forward(), receiving_actor_id=self._TARGET_URI, at=dl
        )

        trigger = MagicMock()
        trigger.accept_case_participant_role.side_effect = error
        trigger.reject_case_participant_role.side_effect = error

        return dl, OfferCaseParticipantRoleReceivedUseCase(
            dl, event, trigger_activity=trigger, **use_case_ports(dl)
        )

    @pytest.mark.spec("HP-01-003")
    def test_offer_case_participant_role_refused_when_neither_reply_sent(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """When the port refuses both Accept and Reject, the offer is refused."""
        dl, use_case = self._answer_with(
            make_payload, VultronValidationError("cannot answer")
        )

        result = run_in_act(use_case)

        assert result.disposition is HandlerDisposition.REFUSED
        assert result.reason
        assert dl.outbox_list() == []

    @pytest.mark.spec("HP-01-003")
    @pytest.mark.spec("BTND-09-004")
    def test_a_port_fault_answering_the_offer_raises(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A port that is down is the receiver's fault, never a refusal."""
        dl, use_case = self._answer_with(make_payload, RuntimeError("down"))

        with pytest.raises(VultronBTInternalError, match="down"):
            run_in_act(use_case)

        assert dl.outbox_list() == []
