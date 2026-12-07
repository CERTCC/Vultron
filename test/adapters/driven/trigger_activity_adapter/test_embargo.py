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

"""Unit tests for TriggerActivityAdapter embargo-domain methods."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from test.support.embargo_register import activate
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from test.support.received import archive_received
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models._helpers import parse_published
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.errors import (
    VultronActivityConstructionError,
    VultronNotFoundError,
    VultronOwnRecordMissingError,
    VultronValidationError,
)
from vultron.wire.as2.factories import em_propose_embargo_activity
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

_ACTOR = "https://example.org/actors/coordinator"
#: The actor whose store the adapter writes to (SIG-05-004).
STORE_OWNER = _ACTOR
_PEER = "https://example.org/actors/vendor"
_PROPOSER = "https://example.org/actors/proposer"
_CASE_ID = "https://example.org/cases/case-001"


def _make_embargo(dl: SqliteDataLayer) -> as_EmbargoEvent:
    embargo = make(
        as_EmbargoEvent, context=_CASE_ID, end_time=days_from_now(45)
    )
    dl.create(embargo)
    return embargo


def _make_proposal(
    adapter: TriggerActivityAdapter, dl: SqliteDataLayer
) -> tuple[str, str]:
    """Return (proposal_id, embargo_id)."""
    embargo = _make_embargo(dl)
    proposal_id, _ = adapter.propose_embargo(
        embargo_id=embargo.id_,
        case_id=_CASE_ID,
        actor=_ACTOR,
        to=[_PEER],
        at=authored_at(),
    )
    return proposal_id, embargo.id_


class TestProposeEmbargo:
    def test_returns_id_and_dict(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        embargo = _make_embargo(dl)

        activity_id, activity_dict = adapter.propose_embargo(
            embargo_id=embargo.id_,
            case_id=_CASE_ID,
            actor=_ACTOR,
            at=authored_at(),
        )

        assert activity_id
        assert isinstance(activity_dict, str)
        assert "id" in json.loads(activity_dict)

    def test_persists_invite_activity(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        embargo = _make_embargo(dl)

        activity_id, _ = adapter.propose_embargo(
            embargo_id=embargo.id_,
            case_id=_CASE_ID,
            actor=_ACTOR,
            to=[_PEER],
            at=authored_at(),
        )

        assert dl.read(activity_id) is not None

    def test_relayed_proposal_carries_the_proposer_in_attributed_to(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """CM-24-002: a relayed Invite names the proposer, not the sender."""
        embargo = _make_embargo(dl)

        _, blob = adapter.propose_embargo(
            embargo_id=embargo.id_,
            case_id=_CASE_ID,
            actor=_ACTOR,
            to=[_PEER],
            attributed_to=_PROPOSER,
            at=authored_at(),
        )

        body = json.loads(blob)
        assert body["actor"] == _ACTOR
        assert body["attributedTo"] == _PROPOSER

    def test_a_participants_own_proposal_has_no_attribution(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        embargo = _make_embargo(dl)

        _, blob = adapter.propose_embargo(
            embargo_id=embargo.id_,
            case_id=_CASE_ID,
            actor=_ACTOR,
            at=authored_at(),
        )

        assert "attributedTo" not in json.loads(blob)

    def test_a_given_activity_id_is_the_invites_id(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """EP-04-011: the creation-time relay emits under the id it indexed."""
        embargo = _make_embargo(dl)
        given = "urn:uuid:pre-indexed-invite"

        activity_id, blob = adapter.propose_embargo(
            embargo_id=embargo.id_,
            case_id=_CASE_ID,
            actor=_ACTOR,
            activity_id=given,
            at=authored_at(),
        )

        assert activity_id == given
        assert json.loads(blob)["id"] == given
        assert dl.read(given) is not None

    @pytest.mark.spec("CM-28-012")
    def test_a_given_rsvp_deadline_is_the_invites_end_time(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """The relaying manager's stamp reaches the wire as ``endTime``."""
        embargo = _make_embargo(dl)
        published = datetime(2026, 10, 1, 12, 0, tzinfo=UTC)
        deadline = published + timedelta(days=7)

        _, blob = adapter.propose_embargo(
            embargo_id=embargo.id_,
            case_id=_CASE_ID,
            actor=_ACTOR,
            to=[_PEER],
            rsvp_deadline=deadline,
            at=published,
        )

        body = json.loads(blob)
        assert datetime.fromisoformat(body["endTime"]) == deadline
        assert datetime.fromisoformat(body["published"]) == published

    def test_a_deadline_inside_the_given_floor_is_refused(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """The forwarded floor is the one the factory validates (EP-07-002)."""
        embargo = _make_embargo(dl)
        published = datetime(2026, 10, 1, 12, 0, tzinfo=UTC)

        with pytest.raises(
            VultronActivityConstructionError, match="EP-07-002"
        ):
            adapter.propose_embargo(
                embargo_id=embargo.id_,
                case_id=_CASE_ID,
                actor=_ACTOR,
                to=[_PEER],
                rsvp_deadline=published + timedelta(days=2),
                at=published,
                min_rsvp_window=timedelta(days=3),
            )

    def test_no_deadline_given_means_no_end_time(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """A participant's own proposal carries no manager stamp."""
        embargo = _make_embargo(dl)

        _, blob = adapter.propose_embargo(
            embargo_id=embargo.id_,
            case_id=_CASE_ID,
            actor=_ACTOR,
            at=authored_at(),
        )

        assert "endTime" not in json.loads(blob)


@pytest.mark.parametrize("store_owner", [_PEER])
class TestAcceptEmbargo:
    def test_returns_id_and_dict(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        proposal_id, _ = _received_proposal(dl)

        activity_id, activity_dict = adapter.accept_embargo(
            proposal_id=proposal_id,
            case_id=_CASE_ID,
            actor=_PEER,
            at=authored_at(),
        )

        assert activity_id
        assert isinstance(activity_dict, str)

    def test_persists_accept_activity(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        proposal_id, _ = _received_proposal(dl)

        activity_id, _ = adapter.accept_embargo(
            proposal_id=proposal_id,
            case_id=_CASE_ID,
            actor=_PEER,
            to=[_ACTOR],
            at=authored_at(),
        )

        assert dl.read(activity_id) is not None

    def test_verbatim_reconstitution_preserves_proposal_as_inline_object(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """Accept(Invite) object_ must embed the original proposal inline.

        DL-06-004: the adapter reads the stored proposal activity and passes
        it verbatim as ``object_`` of the Accept.  The serialised dict MUST
        contain the proposal id as ``object.id``, not a bare URI string.
        """
        proposal_id, _ = _received_proposal(dl)

        _, activity_dict = adapter.accept_embargo(
            proposal_id=proposal_id,
            case_id=_CASE_ID,
            actor=_PEER,
            at=authored_at(),
        )

        obj = json.loads(activity_dict).get("object")
        assert isinstance(obj, dict), (
            "object_ must be an inline dict, not a URI"
        )
        assert obj.get("id") == proposal_id


def _received_proposal(dl: SqliteDataLayer) -> tuple[str, str]:
    """Archive an Invite another actor sent, as intake keeps it.

    Nothing is held under the Invite's own id (DL-06-006).  Returns
    ``(proposal_id, embargo_id)``.
    """
    embargo = _make_embargo(dl)
    invite = em_propose_embargo_activity(
        embargo,
        context=_CASE_ID,
        actor=_PROPOSER,
        to=[_PEER],
        at=authored_at(),
    )
    archive_received(dl, invite)
    assert dl.read(invite.id_) is None
    return invite.id_, embargo.id_


_ANSWER_METHODS = [
    pytest.param("accept_embargo", "Accept", id="accept"),
    pytest.param("reject_embargo", "Reject", id="reject"),
]


@pytest.mark.parametrize("store_owner", [_PEER])
class TestAnswerReceivedEmbargoInvite:
    """The answer reads a received Invite from its archive (DL-06-006)."""

    @pytest.mark.spec("DL-06-006")
    @pytest.mark.spec("DL-06-004")
    @pytest.mark.parametrize(("method", "verb"), _ANSWER_METHODS)
    def test_an_invite_held_only_as_received_is_answered(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        method: str,
        verb: str,
    ) -> None:
        proposal_id, embargo_id = _received_proposal(dl)

        _, blob = getattr(adapter, method)(
            proposal_id=proposal_id,
            case_id=_CASE_ID,
            actor=_PEER,
            at=authored_at(),
        )

        body = json.loads(blob)
        assert body["type"] == verb
        assert body["object"]["id"] == proposal_id
        assert body["object"]["actor"] == _PROPOSER
        assert body["object"]["object"]["id"] == embargo_id
        assert dl.read(proposal_id) is None

    @pytest.mark.parametrize(("method", "verb"), _ANSWER_METHODS)
    def test_an_invite_this_store_does_not_hold_is_not_found(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        method: str,
        verb: str,
    ) -> None:
        with pytest.raises(VultronNotFoundError):
            getattr(adapter, method)(
                proposal_id="urn:uuid:never-received",
                case_id=_CASE_ID,
                actor=_PEER,
                at=authored_at(),
            )


@pytest.mark.parametrize("store_owner", [_PEER])
class TestAutomaticAnswerId:
    """The automatic answer to one Invite is one activity (ID-04-004)."""

    @pytest.mark.spec("ID-04-004")
    def test_a_derived_accept_built_twice_is_one_activity(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """A second build returns the first one's id and sealed body."""
        proposal_id, _ = _received_proposal(dl)
        assert not adapter.answered_embargo_invite(_PEER, proposal_id)

        first = adapter.accept_embargo(
            proposal_id=proposal_id,
            case_id=_CASE_ID,
            actor=_PEER,
            derived_id=True,
            at=authored_at(),
        )
        second = adapter.accept_embargo(
            proposal_id=proposal_id,
            case_id=_CASE_ID,
            actor=_PEER,
            derived_id=True,
            at=authored_at(),
        )

        assert second == first
        assert adapter.answered_embargo_invite(_PEER, proposal_id)
        assert not adapter.answered_embargo_invite(_ACTOR, proposal_id)

    @pytest.mark.spec("CM-18-003")
    def test_a_deliberate_accept_is_a_new_activity(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """Without ``derived_id`` each Accept is its own activity.

        So an Accept after the actor's own Reject reaches the CASE_MANAGER
        as a changed answer, not as a redelivery of an earlier Accept.
        """
        proposal_id, _ = _received_proposal(dl)
        derived, _ = adapter.accept_embargo(
            proposal_id=proposal_id,
            case_id=_CASE_ID,
            actor=_PEER,
            derived_id=True,
            at=authored_at(),
        )

        ids = {
            adapter.accept_embargo(
                proposal_id=proposal_id,
                case_id=_CASE_ID,
                actor=_PEER,
                at=authored_at(),
            )[0]
            for _ in range(2)
        }

        assert len(ids) == 2
        assert derived not in ids

    @pytest.mark.spec("ID-04-004")
    def test_a_derived_reject_counts_as_an_answer(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """A derived-id Reject is recognised by ``answered_embargo_invite``.

        The automatic Reject (``derived_id=True``) uses the known id, so the
        idempotency guard can tell the Invite was already answered.
        """
        proposal_id, _ = _received_proposal(dl)

        adapter.reject_embargo(
            proposal_id=proposal_id,
            case_id=_CASE_ID,
            actor=_PEER,
            derived_id=True,
            at=authored_at(),
        )

        assert adapter.answered_embargo_invite(_PEER, proposal_id)

    @pytest.mark.spec("ID-04-004")
    def test_a_derived_reject_built_twice_is_one_activity(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """A second derived-id Reject returns the first one's id and body."""
        proposal_id, _ = _received_proposal(dl)

        first = adapter.reject_embargo(
            proposal_id=proposal_id,
            case_id=_CASE_ID,
            actor=_PEER,
            derived_id=True,
            at=authored_at(),
        )
        second = adapter.reject_embargo(
            proposal_id=proposal_id,
            case_id=_CASE_ID,
            actor=_PEER,
            derived_id=True,
            at=authored_at(),
        )

        assert second == first

    @pytest.mark.spec("CM-18-003")
    @pytest.mark.spec("IE-10-001")
    def test_a_deliberate_reject_is_a_new_activity(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """Without ``derived_id`` each Reject mints its own id.

        A second Reject of the same Invite is a changed answer, not a
        redelivery of the first one: the CASE_MANAGER commits it as a new
        consent row transition (CM-18-003) instead of dropping it as a
        duplicate (IE-10-001).
        """
        proposal_id, _ = _received_proposal(dl)
        derived_id, _ = adapter.reject_embargo(
            proposal_id=proposal_id,
            case_id=_CASE_ID,
            actor=_PEER,
            derived_id=True,
            at=authored_at(),
        )

        ids = {
            adapter.reject_embargo(
                proposal_id=proposal_id,
                case_id=_CASE_ID,
                actor=_PEER,
                at=authored_at(),
            )[0]
            for _ in range(2)
        }

        assert len(ids) == 2
        assert derived_id not in ids


@pytest.mark.parametrize("store_owner", [_PEER])
class TestRejectEmbargo:
    def test_returns_id_and_dict(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        proposal_id, _ = _received_proposal(dl)

        activity_id, activity_dict = adapter.reject_embargo(
            proposal_id=proposal_id,
            case_id=_CASE_ID,
            actor=_PEER,
            at=authored_at(),
        )

        assert activity_id
        assert isinstance(activity_dict, str)

    def test_persists_reject_activity(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        proposal_id, _ = _received_proposal(dl)

        activity_id, _ = adapter.reject_embargo(
            proposal_id=proposal_id,
            case_id=_CASE_ID,
            actor=_PEER,
            to=[_ACTOR],
            at=authored_at(),
        )

        assert dl.read(activity_id) is not None

    def test_verbatim_reconstitution_preserves_proposal_as_inline_object(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """Reject(Invite) object_ must embed the original proposal inline.

        DL-06-004: the adapter reads the stored proposal activity and passes
        it verbatim as ``object_`` of the Reject.  The serialised dict MUST
        contain the proposal id as ``object.id``, not a bare URI string.
        """
        proposal_id, _ = _received_proposal(dl)

        _, activity_dict = adapter.reject_embargo(
            proposal_id=proposal_id,
            case_id=_CASE_ID,
            actor=_PEER,
            at=authored_at(),
        )

        obj = json.loads(activity_dict).get("object")
        assert isinstance(obj, dict), (
            "object_ must be an inline dict, not a URI"
        )
        assert obj.get("id") == proposal_id


class TestUndoEmbargoInvite:
    """The CASE_MANAGER withdraws an Invite it sent (VAM-05-013, ADR-0152)."""

    @pytest.mark.spec("VAM-05-013")
    @pytest.mark.spec("DL-06-004")
    def test_embeds_the_sent_invite_and_persists_the_undo(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        invite_id, embargo_id = _make_proposal(adapter, dl)

        activity_id, blob = adapter.undo_embargo_invite(
            invite_id=invite_id,
            case_id=_CASE_ID,
            actor=_ACTOR,
            at=authored_at(),
        )

        body = json.loads(blob)
        assert body["type"] == "Undo"
        assert body["actor"] == _ACTOR
        assert body["object"]["id"] == invite_id
        assert body["object"]["object"]["id"] == embargo_id
        assert dl.read(activity_id) is not None

    @pytest.mark.spec("ID-04-004")
    def test_one_invite_is_withdrawn_under_one_id(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        invite_id, _ = _make_proposal(adapter, dl)

        first, _ = adapter.undo_embargo_invite(
            invite_id=invite_id,
            case_id=_CASE_ID,
            actor=_ACTOR,
            at=authored_at(),
        )
        second, _ = adapter.undo_embargo_invite(
            invite_id=invite_id,
            case_id=_CASE_ID,
            actor=_ACTOR,
            at=authored_at(),
        )

        assert first == second


def _make_embargo_in_force(
    dl: SqliteDataLayer, *, accepted_at: datetime | None = None
) -> as_EmbargoEvent:
    """An embargo the case's register holds in force, accepted at *accepted_at*.

    The stored record keeps the terms as proposed; the register's copy
    starts at *accepted_at* when given (VP-05-003).
    """
    embargo = _make_embargo(dl)
    case = make(VulnerabilityCase, id_=_CASE_ID, attributed_to=_ACTOR)
    activate(
        case,
        embargo
        if accepted_at is None
        else embargo.with_register_state(start_time=accepted_at),
    )
    dl.create(case)
    return embargo


class TestTerminateEmbargo:
    def test_returns_id_and_dict(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        embargo = _make_embargo_in_force(dl)

        activity_id, activity_dict = adapter.terminate_embargo(
            embargo_id=embargo.id_,
            case_id=_CASE_ID,
            actor=_ACTOR,
            termination=EmbargoTermination.other(),
            in_reply_to=None,
            at=authored_at(),
        )

        assert activity_id
        assert isinstance(activity_dict, str)

    def test_persists_the_termination_update(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """The end is an Update carrying the embargo terminated, its
        termination naming the Update itself (ADR-0203, EMB-13-010)."""
        embargo = _make_embargo_in_force(dl)

        activity_id, blob = adapter.terminate_embargo(
            embargo_id=embargo.id_,
            case_id=_CASE_ID,
            actor=_ACTOR,
            termination=EmbargoTermination.other(),
            to=[_PEER],
            in_reply_to=None,
            at=authored_at(),
        )

        assert dl.read(activity_id) is not None
        body = json.loads(blob)
        assert body["type"] == "Update"
        assert body["context"] == _CASE_ID
        assert body["object"]["status"] == "TERMINATED"
        assert "causedBy" not in body["object"]["termination"]
        assert "attributedTo" not in body

    @pytest.mark.spec("VP-05-003")
    @pytest.mark.spec("CM-31-042")
    def test_carries_the_embargo_as_the_register_holds_it(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """The Update states the start the activation set, not the proposal's.

        A paused replica adopting the embargo from this Update copies that
        start (#6985).
        """
        accepted_at = datetime(2026, 5, 6, 7, 8, 9, tzinfo=UTC)
        embargo = _make_embargo_in_force(dl, accepted_at=accepted_at)
        assert embargo.start_time != accepted_at

        _, blob = adapter.terminate_embargo(
            embargo_id=embargo.id_,
            case_id=_CASE_ID,
            actor=_ACTOR,
            termination=EmbargoTermination.other(),
            in_reply_to=None,
            at=authored_at(),
        )

        carried = json.loads(blob)["object"]
        assert parse_published(carried["startTime"]) == accepted_at
        assert parse_published(carried["endTime"]) == embargo.end_time

    def test_an_embargo_off_the_register_is_refused(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """Only the register's embargo can end: an unregistered one is not."""
        _make_embargo_in_force(dl)
        stray = _make_embargo(dl)

        with pytest.raises(VultronOwnRecordMissingError):
            adapter.terminate_embargo(
                embargo_id=stray.id_,
                case_id=_CASE_ID,
                actor=_ACTOR,
                termination=EmbargoTermination.other(),
                in_reply_to=None,
                at=authored_at(),
            )


@pytest.mark.parametrize(
    ("method", "status"),
    [("activate_embargo", "ACTIVE"), ("reject_embargo_proposal", "REJECTED")],
)
class TestOwnerEmbargoDecision:
    """The case owner's Update of the EmbargoEvent setting its status (ADR-0199)."""

    _PROPOSAL_ID = f"{_CASE_ID}/embargo_proposals/1"

    def _build(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        method: str,
        proposal_id: str | None = None,
    ) -> tuple[str, dict, str]:
        embargo = _make_embargo(dl)
        activity_id, blob = getattr(adapter, method)(
            embargo_id=embargo.id_,
            proposal_id=proposal_id or self._PROPOSAL_ID,
            case_id=_CASE_ID,
            actor=_ACTOR,
            to=[_PEER],
            at=authored_at(),
        )
        return activity_id, json.loads(blob), embargo.id_

    @pytest.mark.spec("VAM-05-008")
    @pytest.mark.spec("VAM-05-009")
    def test_object_is_the_inline_embargo_with_its_status_set(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        method: str,
        status: str,
    ) -> None:
        _, body, embargo_id = self._build(adapter, dl, method)
        assert body["type"] == "Update"
        # An embargo is sent with its AS2 supertype (ADR-0201).
        assert body["object"]["type"] == ["EmbargoEvent", "Event"]
        assert body["object"]["id"] == embargo_id
        assert body["object"]["status"] == status

    @pytest.mark.spec("VP-05-003")
    def test_only_the_activation_restarts_the_embargo_at_its_instant(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        method: str,
        status: str,
    ) -> None:
        """The activation carries the embargo starting at the owner's act.

        The embargo begins when it is accepted (#6985); a rejection keeps
        the start as proposed.
        """
        embargo = _make_embargo(dl)
        decided_at = datetime(2026, 7, 8, 9, 10, 11, tzinfo=UTC)

        _, blob = getattr(adapter, method)(
            embargo_id=embargo.id_,
            proposal_id=self._PROPOSAL_ID,
            case_id=_CASE_ID,
            actor=_ACTOR,
            to=[_PEER],
            at=decided_at,
        )

        carried = json.loads(blob)["object"]
        expected = decided_at if status == "ACTIVE" else embargo.start_time
        assert parse_published(carried["startTime"]) == expected

    def test_case_is_the_context(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        method: str,
        status: str,
    ) -> None:
        """``context`` lets the CASE_MANAGER commit it as an entry (VM-08-003)."""
        _, body, _ = self._build(adapter, dl, method)
        assert "target" not in body
        assert body["context"] == _CASE_ID
        assert body["to"] == [_PEER]

    @pytest.mark.spec("RF-08-001")
    def test_names_an_unheld_proposal_id_as_given(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        method: str,
        status: str,
    ) -> None:
        """An id the owner holds no Invite for names the proposal entry's Invite."""
        _, body, _ = self._build(adapter, dl, method)
        assert body["inReplyTo"] == self._PROPOSAL_ID

    @pytest.mark.spec("RF-08-001")
    def test_names_the_proposers_own_invite_not_the_managers_relay(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        method: str,
        status: str,
    ) -> None:
        """The relayed Invite the owner answers names the proposer's (#6626)."""
        proposers_invite = f"{_CASE_ID}/embargo_proposals/proposer"
        embargo = _make_embargo(dl)
        relay = em_propose_embargo_activity(
            embargo,
            context=_CASE_ID,
            actor=_PEER,
            to=[_ACTOR],
            attributed_to=_PROPOSER,
            in_reply_to=proposers_invite,
            at=authored_at(),
        )
        archive_received(dl, relay)

        _, body, _ = self._build(adapter, dl, method, proposal_id=relay.id_)

        assert body["inReplyTo"] == proposers_invite

    @pytest.mark.spec("CM-24-020")
    def test_a_relay_naming_no_request_is_refused(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        method: str,
        status: str,
    ) -> None:
        """A relay without ``inReplyTo`` cannot say which proposal it carries."""
        embargo = _make_embargo(dl)
        relay = em_propose_embargo_activity(
            embargo,
            context=_CASE_ID,
            actor=_PEER,
            to=[_ACTOR],
            attributed_to=_PROPOSER,
            at=authored_at(),
        )
        archive_received(dl, relay)

        with pytest.raises(VultronValidationError, match="CM-24-020"):
            self._build(adapter, dl, method, proposal_id=relay.id_)

    @pytest.mark.spec("RF-08-001")
    def test_names_a_held_invite_with_no_other_author_itself(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        method: str,
        status: str,
    ) -> None:
        """An Invite its own actor proposed is the proposer's own Invite."""
        proposal_id, _ = _received_proposal(dl)

        _, body, _ = self._build(adapter, dl, method, proposal_id=proposal_id)

        assert body["inReplyTo"] == proposal_id

    @pytest.mark.spec("RF-08-001")
    def test_a_held_invite_its_own_author_attributed_is_named_itself(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        method: str,
        status: str,
    ) -> None:
        """A held Invite its sender attributes to itself is no relay.

        It names another act in ``inReplyTo``, which a relay would read as
        the proposer's Invite; an Invite of its own author is the proposal
        itself, so its own id is named.
        """
        embargo = _make_embargo(dl)
        invite = em_propose_embargo_activity(
            embargo,
            context=_CASE_ID,
            actor=_PROPOSER,
            to=[_ACTOR],
            attributed_to=_PROPOSER,
            in_reply_to="https://example.org/activities/earlier-act",
            at=authored_at(),
        )
        archive_received(dl, invite)

        _, body, _ = self._build(adapter, dl, method, proposal_id=invite.id_)

        assert body["inReplyTo"] == invite.id_

    def test_persists_activity(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        method: str,
        status: str,
    ) -> None:
        activity_id, _, _ = self._build(adapter, dl, method)
        assert dl.read(activity_id) is not None
