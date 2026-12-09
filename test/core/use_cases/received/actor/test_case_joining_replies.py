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
"""CASE_MANAGER handling of stub- and full-case-Invite replies.

Tests for the case-joining requirements of ADR-0213 and ADR-0121 (CONCERN-4006).
Every test starts where CM-11-006 leaves the
case: the invitee already holds an *inert* participant record at RM
``RECEIVED`` (VF ``v`` for a vendor), created when the stub Invite was sent.

- CM-11-007 — ``Reject`` of the stub Invite closes and keeps the record.
- CM-11-008 — ``Accept`` of the stub Invite seeds the case, then replays.
- CM-11-009 — any stub reply from a vendor sets VF ``V``.
- CM-11-010 — the CASE_MANAGER follows up with the full-case Invite.
- CM-11-003 — a stub-Invite reply resolves the case the stub names
  (passing: implemented by #4045).
- CM-11-011 — the three full-case replies are R → V, R → I and R → C.
- CM-11-012 — a full-case reply is checked against the Invite's floor.
- CM-11-022, CM-11-004 — ``Join``/``Ignore`` engage or defer; joining alone
  is not RM.ACCEPTED (passing markers: already true today).
- RMB-14-005 — ``Leave`` from RM.VALID is recorded as V → D → C
  (passing: implemented by #4044).

Replies are routed the way the inbox routes them — semantic extraction then
``use_case_map()`` — so a test keeps working when the implementation adds new
semantics for a message.  See ``notes/case-joining.md``.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import MagicMock

import pytest

from test.core.use_cases.received.actor.test_invite import (
    _seed_ledger_entry,
)
from test.core.use_cases.received.conftest import (
    seed_case_manager_participant,
)
from test.support.act_runner import run_in_act
from test.support.ledger_records import with_ledger_records
from test.support.objects import authored_at, make
from test.support.received import received_event, settle_as_the_inbox
from test.support.signatures import signature_of
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension, VfDimension
from vultron.core.models.events import MessageSemantics
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.models.participant_status import (
    ParticipantStatus,
    participant_status_rm_state,
    participant_status_vf_state,
)
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.states.cs import CS_vf
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.semantic_registry import (
    find_matching_semantics,
    use_case_map,
)
from vultron.wire.as2.errors import VultronParseValidationError
from vultron.wire.as2.factories import (
    rm_accept_full_case_invite_activity,
    rm_accept_invite_to_case_activity,
    rm_invite_to_case_activity,
    rm_invite_to_full_case_activity,
    rm_reject_full_case_invite_activity,
    rm_reject_invite_to_case_activity,
    rm_tentative_reject_full_case_invite_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Invite,
)
from vultron.wire.as2.vocab.base.objects.actors import (
    as_Organization,
    as_Service,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)


@dataclass
class _JoiningCase:
    """A CASE_MANAGER store holding a case and one inert, invited vendor."""

    dl: SqliteDataLayer
    case: as_VulnerabilityCase
    case_actor_id: str
    invitee_id: str
    stub_invite: as_Invite
    sync_port: MagicMock = field(default_factory=MagicMock)
    trigger_activity: MagicMock = field(default_factory=MagicMock)

    def participant(self) -> CaseParticipant:
        case = self.dl.read(self.case.id_)
        assert isinstance(case, as_VulnerabilityCase)
        participant_id = case.actor_participant_index.get(self.invitee_id)
        assert participant_id is not None, (
            "the invitee's participant record must be kept"
        )
        participant = self.dl.read(participant_id)
        assert isinstance(participant, CaseParticipant)
        return participant

    def join(self) -> None:
        """Mark the invitee joined, as accepting the stub Invite does (CM-11-006)."""
        participant = self.participant()
        participant.joined = True
        self.dl.save(participant)

    def route(self, activity: as_Activity) -> HandlerResult:
        """Dispatch *activity* to the CASE_MANAGER as the inbox would."""
        return route_received(
            self.dl,
            activity,
            receiving_actor_id=self.case_actor_id,
            sync_port=self.sync_port,
            trigger_activity=self.trigger_activity,
        )


#: ``route_received``'s default port: the real adapter over the store, as the
#: inbox wires it.  Pass ``None`` to route with no trigger-activity port.
REAL_PORT: object = object()


def route_received(
    dl: SqliteDataLayer,
    activity: as_Activity,
    *,
    receiving_actor_id: str,
    sync_port: object = None,
    trigger_activity: object = REAL_PORT,
    actor_config: object = None,
) -> HandlerResult:
    """Route *activity* as the inbox does: match semantics, run its use case.

    Looks the use case up by matched semantics through ``use_case_map()``, so a
    caller keeps working when the implementation adds a new message type.
    Ports a use case does not declare are not passed.
    """
    event = received_event(activity, at=dl).model_copy(
        update={"receiving_actor_id": receiving_actor_id}
    )
    use_case_class = use_case_map()[find_matching_semantics(activity)]
    # The CASE_MANAGER's own entries are built by the port (VM-08-003): a
    # mock port gets the real ledger-record methods, and the default is the
    # real adapter, as the inbox wires it.
    if isinstance(trigger_activity, MagicMock):
        trigger_activity = with_ledger_records(trigger_activity, dl)
    elif trigger_activity is REAL_PORT:
        trigger_activity = TriggerActivityAdapter(dl)
    ports: dict[str, Any] = {
        "sync_port": sync_port if sync_port is not None else MagicMock(),
        "trigger_activity": trigger_activity,
        "wire_render_port": As2WireRenderAdapter(),
        "actor_config": actor_config,
    }
    accepted = signature_of(use_case_class).parameters
    result = run_in_act(
        use_case_class(
            dl, event, **{k: v for k, v in ports.items() if k in accepted}
        )
    )
    assert isinstance(result, HandlerResult)
    # The inbox's outcome stage settles the record after the run, so a
    # second route of the same activity meets its seen-before door
    # (ADR-0154).
    settle_as_the_inbox(dl, event, result)
    return result


@pytest.fixture
def joining_case() -> Iterator[_JoiningCase]:
    """Seed the CASE_MANAGER's store as CM-11-006 leaves it.

    The case has a two-entry ledger, the CASE_MANAGER participant, and an
    inert VENDOR participant for the invitee at RM ``RECEIVED`` / VF ``v``,
    plus the stub Invite the CASE_MANAGER sent it.
    """
    case_actor_id = "https://example.org/actors/case-actor-join"
    invitee_id = "https://example.org/actors/vendor-join"
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=case_actor_id)
    case = make(
        as_VulnerabilityCase,
        id_="https://example.org/cases/case-join-1",
        name="CASE-JOINING",
        stub_summary="Case for joining test",
        attributed_to=case_actor_id,
    )
    invitee = make(as_Organization, id_=invitee_id)
    dl.create(invitee)
    dl.create(make(as_Service, id_=case_actor_id, context=case.id_))
    seed_case_manager_participant(dl, case, case_actor_id)

    inert = make(
        CaseParticipant,
        id_=f"{case.id_}/participants/vendor-join",
        attributed_to=invitee_id,
        context=case.id_,
        case_roles=[CVDRole.VENDOR],
        participant_statuses=[
            make(
                ParticipantStatus,
                context=case.id_,
                attributed_to=invitee_id,
                rm=RmDimension(state=RM.RECEIVED),
                vf=VfDimension(state=CS_vf.vf),
                cvd_role=[CVDRole.VENDOR],
            )
        ],
        joined=False,
    )
    dl.create(inert)
    case.case_participants.append(inert.id_)
    case.actor_participant_index[invitee_id] = inert.id_
    dl.create(case)

    stub_invite = rm_invite_to_case_activity(
        invitee,
        to=[invitee.id_],
        case=case,
        actor=case_actor_id,
        roles=[CVDRole.VENDOR],
        id_=f"{case.id_}/invitations/stub-1",
        at=authored_at(),
    )
    dl.create(stub_invite)
    for index, semantic_type in enumerate(
        ("submit_report", "add_participant_status")
    ):
        _seed_ledger_entry(
            dl,
            case_id=case.id_,
            object_id=f"{case.id_}/events/{index}",
            semantic_type=semantic_type,
            actor_id=case_actor_id,
            payload_snapshot={"index": index},
        )

    joining = _JoiningCase(
        dl=dl,
        case=case,
        case_actor_id=case_actor_id,
        invitee_id=invitee_id,
        stub_invite=stub_invite,
    )
    joining.trigger_activity.announce_vulnerability_case.return_value = (
        f"{case.id_}/announce/1"
    )
    joining.trigger_activity.invite_actor_to_full_case.side_effect = (
        TriggerActivityAdapter(dl).invite_actor_to_full_case
    )
    yield joining
    dl.close()


@pytest.mark.spec("CM-11-007")
def test_stub_invite_reject_closes_and_keeps_the_record(
    joining_case: _JoiningCase,
) -> None:
    """A hard no to joining is ``R → C`` on the record the Invite created.

    The record stays (it is the history that the actor was told and
    declined) and stays inert.  Today the Reject only commits a ledger entry
    and leaves the participant at ``RECEIVED``.
    """
    result = joining_case.route(
        rm_reject_invite_to_case_activity(
            joining_case.stub_invite,
            actor=joining_case.invitee_id,
            to=[joining_case.case_actor_id],
            at=authored_at(),
        )
    )

    assert result.disposition is HandlerDisposition.APPLIED
    latest = joining_case.participant().participant_statuses[-1]
    assert participant_status_rm_state(latest) == RM.CLOSED


@pytest.mark.spec("CM-23-018", "ID-05-003")
@pytest.mark.spec("CM-23-049")
def test_a_repeated_stub_reject_from_the_closed_invitee_is_skipped(
    joining_case: _JoiningCase,
) -> None:
    """The first Reject closed the invitee; a second one changes nothing.

    Sent under a new activity id, it is SKIPPED with no ledger entry and
    nothing sent (CM-23-018, ID-05-003).
    """
    first = joining_case.route(
        rm_reject_invite_to_case_activity(
            joining_case.stub_invite,
            actor=joining_case.invitee_id,
            to=[joining_case.case_actor_id],
            at=authored_at(),
        )
    )
    assert first.disposition is HandlerDisposition.APPLIED
    entries_before = len(_ledger_tail(joining_case))
    outbox_before = list(joining_case.dl.outbox_list())

    second = joining_case.route(
        rm_reject_invite_to_case_activity(
            joining_case.stub_invite,
            actor=joining_case.invitee_id,
            to=[joining_case.case_actor_id],
            id_="https://example.org/activities/reject-stub-again",
            at=authored_at(),
        )
    )

    assert second.disposition is HandlerDisposition.SKIPPED, second.reason
    assert (second.reason or "").startswith(
        "RejectInviteActorToCaseReceivedBT: "
    ), second.reason
    assert (second.reason or "").endswith(
        "— a repeat of a closing act, nothing to apply (ID-05-003)"
    ), second.reason
    assert len(_ledger_tail(joining_case)) == entries_before
    assert list(joining_case.dl.outbox_list()) == outbox_before


@pytest.mark.spec("CM-23-018", "CM-11-015")
def test_an_accept_from_the_closed_invitee_is_refused(
    joining_case: _JoiningCase,
) -> None:
    """The Reject closed the invitee; its later Accept does not join it.

    RM ``CLOSED`` is terminal and a closed sender may act on nothing
    further, so the Accept is REFUSED with no ledger entry, nothing sent,
    and the record left as the Reject made it (CM-23-018).
    """
    first = joining_case.route(
        rm_reject_invite_to_case_activity(
            joining_case.stub_invite,
            actor=joining_case.invitee_id,
            to=[joining_case.case_actor_id],
            at=authored_at(),
        )
    )
    assert first.disposition is HandlerDisposition.APPLIED
    entries_before = len(_ledger_tail(joining_case))
    outbox_before = list(joining_case.dl.outbox_list())
    statuses_before = list(joining_case.participant().participant_statuses)

    accept = joining_case.route(
        rm_accept_invite_to_case_activity(
            joining_case.stub_invite,
            actor=joining_case.invitee_id,
            to=[joining_case.case_actor_id],
            at=authored_at(),
        )
    )

    assert accept.disposition is HandlerDisposition.REFUSED, accept.reason
    assert "CM-23-018" in (accept.reason or "")
    assert (accept.reason or "").startswith("AcceptInviteActorToCaseBT: "), (
        accept.reason
    )
    assert (accept.reason or "").endswith("— it may act on nothing further"), (
        accept.reason
    )
    assert len(_ledger_tail(joining_case)) == entries_before
    assert list(joining_case.dl.outbox_list()) == outbox_before
    record = joining_case.participant()
    assert record.participant_statuses == statuses_before
    assert not record.joined


@pytest.mark.spec("CM-11-009")
@pytest.mark.parametrize("reply", ["accept", "reject"])
def test_stub_invite_reply_marks_vendor_aware(
    joining_case: _JoiningCase, reply: str
) -> None:
    """Replying to the stub Invite is evidence the vendor knows of the case."""
    build = {
        "accept": rm_accept_invite_to_case_activity,
        "reject": rm_reject_invite_to_case_activity,
    }[reply]
    joining_case.route(
        build(
            joining_case.stub_invite,
            actor=joining_case.invitee_id,
            to=[joining_case.case_actor_id],
            at=authored_at(),
        )
    )

    latest = joining_case.participant().participant_statuses[-1]
    assert participant_status_vf_state(latest) in {CS_vf.Vf, CS_vf.VF}


@pytest.mark.spec("CM-11-008")
def test_stub_invite_accept_seeds_case_then_replays_ledger(
    joining_case: _JoiningCase,
) -> None:
    """The Accept is the readiness signal: Announce the case, then replay.

    The invitee's record already exists (CM-11-006), so the Accept is what
    makes it active.  The CASE_MANAGER must send ``Announce(VulnerabilityCase)``
    exactly once and only then replay the whole ledger to it.  Today, with a
    pre-existing record, the commit fan-out reaches the still-inert invitee
    before (and instead of) the case seed.
    """
    manager = MagicMock()
    manager.attach_mock(joining_case.trigger_activity, "trigger")
    manager.attach_mock(joining_case.sync_port, "sync")

    joining_case.route(
        rm_accept_invite_to_case_activity(
            joining_case.stub_invite,
            actor=joining_case.invitee_id,
            to=[joining_case.case_actor_id],
            at=authored_at(),
        )
    )

    invitee_id = joining_case.invitee_id
    ordered = [
        name
        for name, _args, kwargs in manager.mock_calls
        if name == "trigger.announce_vulnerability_case"
        or (
            name == "sync.send_add_log_entry"
            and invitee_id in kwargs.get("to", [])
        )
    ]
    assert ordered, "nothing reached the invitee"
    assert ordered[0] == "trigger.announce_vulnerability_case", ordered
    assert ordered.count("trigger.announce_vulnerability_case") == 1
    replayed = [
        kwargs["entry"].log_index
        for _, kwargs in joining_case.sync_port.send_add_log_entry.call_args_list
        if invitee_id in kwargs.get("to", [])
    ]
    assert {0, 1} <= set(replayed), replayed


def _full_case_invites_to(joining: _JoiningCase) -> list[str]:
    """Every full-case Invite to the invitee the CASE_MANAGER produced.

    Looks in both places an outbound Invite can surface: the store (where
    the real trigger adapter persists it) and the trigger port (mocked here).
    """
    found: list[str] = []
    for obj in joining.dl.list_objects("Invite"):
        if (
            not isinstance(obj, as_Invite)
            or obj.id_ == joining.stub_invite.id_
        ):
            continue
        case = obj.object_
        case_type = getattr(case, "type_", None)
        invitee = getattr(obj.target, "id_", obj.target)
        if (
            invitee == joining.invitee_id
            and str(getattr(case_type, "value", case_type))
            == "VulnerabilityCase"
            and getattr(case, "preview", None) is None
            and getattr(case, "id_", case) == joining.case.id_
        ):
            found.append(obj.id_)
    for name, args, kwargs in joining.trigger_activity.mock_calls:
        if "invite" in name.lower() and joining.invitee_id in (
            list(args) + list(kwargs.values())
        ):
            found.append(f"trigger.{name}")
    return found


@pytest.mark.spec("CM-11-010")
def test_stub_invite_accept_is_followed_by_full_case_invite(
    joining_case: _JoiningCase,
) -> None:
    """The full-case Invite asks the question the stub Accept did not.

    Without it the participant is left at RM ``RECEIVED`` with nothing to
    reply to.
    """
    joining_case.route(
        rm_accept_invite_to_case_activity(
            joining_case.stub_invite,
            actor=joining_case.invitee_id,
            to=[joining_case.case_actor_id],
            at=authored_at(),
        )
    )

    assert _full_case_invites_to(joining_case), (
        "no full-case Invite was sent to the participant"
    )


@pytest.mark.spec("CM-11-012")
def test_full_case_invite_reply_without_position_is_refused_at_the_edge(
    joining_case: _JoiningCase,
) -> None:
    """A reply that carries no ledger position never reaches the CASE_MANAGER.

    The position is the reply's ``ledgerPosition`` (VAM-04-012, SYNC-18-001);
    a missing or non-parsing one is refused when the body is parsed or the
    event is extracted (ADR-0032, SYNC-18-015), with the reason named, and
    nothing moves.
    """
    tail = _ledger_tail(joining_case)[-1]
    full_invite = _full_case_invite_at(
        joining_case, log_index=tail.log_index, entry_hash=tail.entry_hash
    )
    reply = rm_accept_full_case_invite_activity(
        full_invite,
        _position(tail.log_index, tail.entry_hash),
        actor=joining_case.invitee_id,
        at=authored_at(),
    )
    body = {
        key: value
        for key, value in reply.model_dump(
            mode="json",
            by_alias=True,
            exclude_none=True,
            serialize_as_any=True,
        ).items()
        if key != "ledgerPosition"
    }

    for position in (None, {"logIndex": "x", "entryHash": "ab" * 32}):
        sent = (
            body if position is None else {**body, "ledgerPosition": position}
        )
        with pytest.raises(
            VultronParseValidationError, match="ledgerPosition"
        ):
            received_event(parse_activity(sent), as_sent=True)

    latest = joining_case.participant().participant_statuses[-1]
    assert participant_status_rm_state(latest) == RM.RECEIVED


def _ledger_tail(joining: _JoiningCase) -> list[CaseLedgerEntry]:
    """The CASE_MANAGER's ledger entries for the case, in ``log_index`` order."""
    return sorted(
        (
            entry
            for entry in joining.dl.list_objects("CaseLedgerEntry")
            if isinstance(entry, CaseLedgerEntry)
            and entry.context == joining.case.id_
        ),
        key=lambda entry: entry.log_index,
    )


def _position(log_index: int, entry_hash: str) -> LedgerPosition:
    """A ledger position (CM-11-031, CM-11-034)."""
    return LedgerPosition(log_index=log_index, entry_hash=entry_hash)


def _full_case_invite_at(
    joining: _JoiningCase,
    *,
    log_index: int,
    entry_hash: str,
    joined: bool = True,
) -> as_Invite:
    """Store a full-case Invite whose ledger-position floor is the given entry.

    The CASE_MANAGER sends the Invite only after the invitee joined, so the
    invitee is marked joined unless *joined* is False (CM-11-010).
    """
    if joined:
        joining.join()
    invite = rm_invite_to_full_case_activity(
        make(as_Organization, id_=joining.invitee_id),
        joining.case,
        _position(log_index, entry_hash),
        id_=f"{joining.case.id_}/invitations/full-floor-{log_index}",
        actor=joining.case_actor_id,
        to=[joining.invitee_id],
        at=authored_at(),
    )
    joining.dl.create(invite)
    return invite


def _full_case_reply_at(
    kind: str,
    joining: _JoiningCase,
    invite: as_Invite,
    *,
    position: CaseLedgerEntry,
) -> as_Activity:
    """A reply to *invite* carrying the replier's ledger position (CM-11-034)."""
    build = {
        "accept": rm_accept_full_case_invite_activity,
        "tentative_reject": rm_tentative_reject_full_case_invite_activity,
        "reject": rm_reject_full_case_invite_activity,
    }[kind]
    return build(
        invite,
        _position(position.log_index, position.entry_hash),
        actor=joining.invitee_id,
        to=[joining.case_actor_id],
        at=authored_at(),
    )


def _route_full_case_reply(
    joining: _JoiningCase, activity: as_Activity
) -> HandlerResult:
    """Route a full-case reply, failing first if no pattern recognises it.

    A reply no pattern matches is refused as unroutable, which would satisfy
    a "refused" assertion for the wrong reason: since #4045 the stub-Invite
    patterns no longer match a full-case reply, and no full-case pattern
    exists until #4050.
    """
    semantics = find_matching_semantics(activity)
    assert semantics.name not in {"UNKNOWN", "UNKNOWN_UNRESOLVABLE_OBJECT"}, (
        "the full-case Invite reply matches no pattern"
    )
    return joining.route(activity)


def _rm_history(joining: _JoiningCase) -> list[RM]:
    return [
        participant_status_rm_state(status)
        for status in joining.participant().participant_statuses
    ]


@pytest.mark.spec("CM-11-011")
@pytest.mark.spec("HP-00-002")
@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ("accept", RM.VALID),
        ("tentative_reject", RM.INVALID),
        ("reject", RM.CLOSED),
    ],
)
def test_full_case_invite_reply_moves_rm_from_received(
    joining_case: _JoiningCase, reply: str, expected: RM
) -> None:
    """Each full-case reply at the Invite's floor is one RM transition.

    The stub-Invite patterns recognise only a previewed case reference
    (ADR-0205), so each reply is told apart by the full-case patterns.
    """
    tail = _ledger_tail(joining_case)[-1]
    invite = _full_case_invite_at(
        joining_case, log_index=tail.log_index, entry_hash=tail.entry_hash
    )
    activity = _full_case_reply_at(reply, joining_case, invite, position=tail)
    semantics = find_matching_semantics(activity)
    assert semantics.name not in {"UNKNOWN", "UNKNOWN_UNRESOLVABLE_OBJECT"}, (
        f"{reply} of the full-case Invite matches no pattern"
    )

    result = joining_case.route(activity)

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    assert _rm_history(joining_case)[-2:] == [RM.RECEIVED, expected]


@pytest.mark.spec("CM-11-035")
@pytest.mark.spec("CM-11-012")
@pytest.mark.parametrize(
    ("floor", "reply_at", "forge_hash", "refused"),
    [
        (1, 0, False, True),
        (1, 1, True, True),
        (0, 1, False, False),
    ],
    ids=["behind-the-floor", "unknown-entry", "beyond-the-floor"],
)
def test_full_case_invite_reply_position_is_checked_against_the_floor(
    joining_case: _JoiningCase,
    floor: int,
    reply_at: int,
    forge_hash: bool,
    refused: bool,
) -> None:
    """The Invite's position is a floor, not a pin (ADR-0121).

    A reply behind it is refused, as is one naming a hash the CASE_MANAGER's
    ledger does not hold at that index; a reply beyond it is better informed
    and accepted (RM ``RECEIVED → VALID``).
    """
    entries = _ledger_tail(joining_case)
    assert [e.log_index for e in entries][:2] == [0, 1]
    invite = _full_case_invite_at(
        joining_case,
        log_index=entries[floor].log_index,
        entry_hash=entries[floor].entry_hash,
    )
    position = entries[reply_at]
    if forge_hash:
        position = position.model_copy(update={"entry_hash": "0" * 64})

    result = _route_full_case_reply(
        joining_case,
        _full_case_reply_at("accept", joining_case, invite, position=position),
    )

    if refused:
        assert result.disposition is HandlerDisposition.REFUSED
        assert _rm_history(joining_case)[-1] == RM.RECEIVED
    else:
        assert result.disposition is HandlerDisposition.APPLIED, result.reason
        assert _rm_history(joining_case)[-1] == RM.VALID


@pytest.mark.spec("CM-11-003")
def test_stub_invite_reply_resolves_case_from_the_case_the_stub_names(
    joining_case: _JoiningCase,
) -> None:
    """The case is the one the nested Invite's ``object`` names.

    The reply's top-level ``target`` is unset; the nested Invite names the
    case by its typed reference's own ``id`` and carries the case's preview,
    and names the invitee in its ``target`` (ADR-0205), so the case cannot
    be read from the invitee's slot.
    """
    accept = rm_accept_invite_to_case_activity(
        joining_case.stub_invite,
        actor=joining_case.invitee_id,
        to=[joining_case.case_actor_id],
        at=authored_at(),
    )
    reference = joining_case.stub_invite.object_
    assert accept.target is None
    assert getattr(reference, "preview", None) is not None
    assert getattr(reference, "id_", None) == joining_case.case.id_

    event = received_event(accept)
    assert getattr(event, "case_id", None) == joining_case.case.id_
    assert getattr(event, "invitee_id", None) == joining_case.invitee_id
    result = joining_case.route(accept)
    assert result.disposition is HandlerDisposition.APPLIED, result.reason


@pytest.mark.spec("CM-17-004")
@pytest.mark.spec("CM-11-010")
@pytest.mark.spec("CM-11-011")
def test_the_join_flow_runs_end_to_end_with_the_as2_invite_forms(
    joining_case: _JoiningCase,
) -> None:
    """Stub Invite, its Accept, the full-case Invite and the RV reply.

    The stub Invite names the case's previewed reference in ``object`` and
    the invitee in ``target`` (ADR-0205); the CASE_MANAGER holding the case
    reads the invitee's Accept of it as the stub answer, seeds and replays,
    and sends the full-case Invite carrying the whole case; the invitee's
    ``Accept`` of that Invite moves it to RM ``VALID``.
    """
    stub_invite = joining_case.stub_invite
    assert getattr(stub_invite.object_, "preview", None) is not None
    assert getattr(stub_invite.target, "id_", None) == joining_case.invitee_id

    accept = rm_accept_invite_to_case_activity(
        stub_invite,
        actor=joining_case.invitee_id,
        to=[joining_case.case_actor_id],
        at=authored_at(),
    )
    assert (
        find_matching_semantics(accept)
        is MessageSemantics.ACCEPT_INVITE_ACTOR_TO_CASE
    )
    joined = joining_case.route(accept)
    assert joined.disposition is HandlerDisposition.APPLIED, joined.reason
    joining_case.trigger_activity.announce_vulnerability_case.assert_called_once()

    (full_invite_id,) = [
        found
        for found in _full_case_invites_to(joining_case)
        if not found.startswith("trigger.")
    ]
    full_invite = joining_case.dl.read(full_invite_id)
    assert isinstance(full_invite, as_Invite)
    assert isinstance(full_invite.object_, as_VulnerabilityCase)
    assert full_invite.object_.id_ == joining_case.case.id_
    assert (
        find_matching_semantics(full_invite)
        is MessageSemantics.INVITE_ACTOR_TO_FULL_CASE
    )

    tail = _ledger_tail(joining_case)[-1]
    reply = _full_case_reply_at(
        "accept", joining_case, full_invite, position=tail
    )
    assert (
        find_matching_semantics(reply)
        is MessageSemantics.ACCEPT_INVITE_ACTOR_TO_FULL_CASE
    )
    judged = joining_case.route(reply)
    assert judged.disposition is HandlerDisposition.APPLIED, judged.reason
    assert _rm_history(joining_case)[-2:] == [RM.RECEIVED, RM.VALID]


def _advance_invitee_to(joining: _JoiningCase, state: RM) -> None:
    """Record *state* on the invitee's participant, as a full-case reply would."""
    participant = joining.participant()
    participant.participant_statuses.append(
        make(
            ParticipantStatus,
            context=joining.case.id_,
            attributed_to=joining.invitee_id,
            rm=RmDimension(state=state),
            vf=VfDimension(state=CS_vf.Vf),
            cvd_role=[CVDRole.VENDOR],
        )
    )
    joining.dl.save(participant)


@pytest.mark.spec("CM-11-004", "PCR-08-012", "PCR-08-020")
def test_joined_participant_is_not_accepted_until_it_sends_join(
    joining_case: _JoiningCase,
) -> None:
    """Joining is not committing: only ``Join(VulnerabilityCase)`` is RM.ACCEPTED.

    The stub Accept leaves the record at ``RECEIVED``; once the participant
    has judged the case valid, its ``Join`` moves it to ``ACCEPTED``.
    """
    from vultron.wire.as2.factories import rm_engage_case_activity

    joining_case.route(
        rm_accept_invite_to_case_activity(
            joining_case.stub_invite,
            actor=joining_case.invitee_id,
            to=[joining_case.case_actor_id],
            at=authored_at(),
        )
    )
    assert RM.ACCEPTED not in _rm_history(joining_case)

    _advance_invitee_to(joining_case, RM.VALID)
    result = joining_case.route(
        rm_engage_case_activity(
            joining_case.case,
            actor=joining_case.invitee_id,
            to=[joining_case.case_actor_id],
            at=authored_at(),
        )
    )

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    assert _rm_history(joining_case)[-1] == RM.ACCEPTED


@pytest.mark.spec("CM-11-022")
@pytest.mark.spec("CM-11-002")
@pytest.mark.parametrize(
    ("decision", "expected"),
    [("join", RM.ACCEPTED), ("ignore", RM.DEFERRED)],
)
def test_valid_participant_engages_or_defers_with_join_or_ignore(
    joining_case: _JoiningCase, decision: str, expected: RM
) -> None:
    """After judging the case valid, ``Join`` engages and ``Ignore`` defers."""
    from vultron.wire.as2.factories import (
        rm_defer_case_activity,
        rm_engage_case_activity,
    )

    build = {"join": rm_engage_case_activity, "ignore": rm_defer_case_activity}
    # Only an active participant may act on the case (CM-10-004, CM-23-018):
    # the invitee joins by accepting the stub before it engages or defers.
    joining_case.route(
        rm_accept_invite_to_case_activity(
            joining_case.stub_invite,
            actor=joining_case.invitee_id,
            to=[joining_case.case_actor_id],
            at=authored_at(),
        )
    )
    _advance_invitee_to(joining_case, RM.VALID)

    result = joining_case.route(
        build[decision](
            joining_case.case,
            actor=joining_case.invitee_id,
            to=[joining_case.case_actor_id],
            at=authored_at(),
        )
    )

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    assert _rm_history(joining_case)[-2:] == [RM.VALID, expected]


@pytest.mark.spec("RMB-14-005")
@pytest.mark.spec("RMB-14-009")
def test_leave_from_valid_is_recorded_through_deferred(
    joining_case: _JoiningCase,
) -> None:
    """``V → C`` is not in the RM table, so Leave from VALID passes through D."""
    from vultron.wire.as2.factories import rm_close_case_activity

    _advance_invitee_to(joining_case, RM.VALID)

    result = joining_case.route(
        rm_close_case_activity(
            joining_case.case,
            actor=joining_case.invitee_id,
            to=[joining_case.case_actor_id],
            at=authored_at(),
        )
    )

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    assert _rm_history(joining_case)[-3:] == [
        RM.VALID,
        RM.DEFERRED,
        RM.CLOSED,
    ]


# ---------------------------------------------------------------------------
# CSB-09-002: the joining Vendor's CV reaches the other participants
# ---------------------------------------------------------------------------
#
# The invited Vendor's reply to the stub Invite is the evidence that it knows
# of the case, so the CASE_MANAGER moves the Vendor's VF state from ``vf`` to
# ``Vf`` (CM-11-009).  The Vendor messages only the CASE_MANAGER
# (PCR-08-001), and the CASE_MANAGER's ledger entry for the new status,
# fanned out as ``Add(CaseLedgerEntry)``, is the CV the other participants
# receive.

#: A participant already active in the case when the Vendor joins.
_PEER = "https://example.org/actors/reporter-join"


def _seat_active_peer(joining: _JoiningCase) -> None:
    """Add an active Reporter to the case the Vendor is joining."""
    case = joining.dl.read(joining.case.id_)
    assert isinstance(case, as_VulnerabilityCase)
    peer = make(
        CaseParticipant,
        id_=f"{case.id_}/participants/reporter-join",
        attributed_to=_PEER,
        context=case.id_,
        case_roles=[CVDRole.REPORTER],
        joined=True,
    )
    joining.dl.create(peer)
    case.case_participants.append(peer.id_)
    case.actor_participant_index[_PEER] = peer.id_
    joining.dl.save(case)


def _status_entries_sent_to(
    joining: _JoiningCase, recipient: str
) -> list[dict[str, Any]]:
    """The ParticipantStatus of each status entry fanned out to *recipient*."""
    sent = []
    for call in joining.sync_port.send_add_log_entry.call_args_list:
        entry = call.kwargs["entry"]
        if (
            recipient in call.kwargs.get("to", [])
            and entry.semantic_type == "add_participant_status_to_participant"
        ):
            sent.append(entry.payload_snapshot["object"])
    return sent


@pytest.mark.spec("CSB-09-002")
def test_the_joining_vendors_vendor_aware_status_reaches_the_other_participants(
    joining_case: _JoiningCase,
) -> None:
    """The Vendor's ``Vf`` status entry is fanned out to the active peer.

    The peer never hears from the Vendor directly; the entry the
    CASE_MANAGER commits for the Vendor's new status is the CV it receives.
    """
    _seat_active_peer(joining_case)

    verdict = joining_case.route(
        rm_accept_invite_to_case_activity(
            joining_case.stub_invite,
            actor=joining_case.invitee_id,
            to=[joining_case.case_actor_id],
            at=authored_at(),
        )
    )

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    announced = _status_entries_sent_to(joining_case, _PEER)
    assert [(s["attributedTo"], s["vfState"]) for s in announced] == [
        (joining_case.invitee_id, CS_vf.Vf.value)
    ], announced
