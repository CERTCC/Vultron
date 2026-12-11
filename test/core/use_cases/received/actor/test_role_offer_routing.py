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
"""A role Offer and its answer travel through the CASE_MANAGER (CM-33).

The Case Owner sends ``Offer(CaseParticipantRole)`` to the CASE_MANAGER, which
records it and forwards it to the target; the target answers the CASE_MANAGER,
which commits the answer and, on an Accept, grants the role.
"""

import json
from collections.abc import Callable
from typing import Any, Never
from unittest.mock import MagicMock

import pytest

from test.core.use_cases.received._archived_redelivery import (
    archived_redelivery_as,
)
from test.core.use_cases.received.conftest import (
    assert_only_refusal_notice,
    seed_case_manager_participant,
    seed_case_owner_participant,
    seed_case_participant,
)
from test.support.act_runner import run_in_act, run_tree
from test.support.objects import authored_at, make
from test.support.signing import resigned
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.core.behaviors.sender_entitlement import (
    SenderEntitlementKind,
)
from vultron.core.models._helpers import _as_id
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.events.actor import (
    AcceptCaseParticipantRoleReceivedEvent,
    OfferCaseParticipantRoleReceivedEvent,
)
from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
)
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.participants.role_offer import role_offer_forward_id
from vultron.core.services.received_activity import held_received_body
from vultron.core.use_cases.received.actor.accept_reject_case_participant_role import (
    AcceptCaseParticipantRoleReceivedUseCase,
    RejectCaseParticipantRoleReceivedUseCase,
)
from vultron.core.use_cases.received.actor.case_participant_role import (
    OfferCaseParticipantRoleReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronBTInternalError
from vultron.wire.as2.factories import (
    accept_case_participant_role_activity,
    offer_case_participant_role_activity,
    reject_case_participant_role_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Offer
from vultron.wire.as2.vocab.base.objects.actors import as_Actor
from vultron.wire.as2.vocab.objects.case_participant_role import (
    as_CaseParticipantRole,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

_CASE_ID = "https://example.org/cases/role-offer-routing"
_CASE_MANAGER_ID = "https://example.org/actors/case-actor"
_OWNER_ID = "https://example.org/users/vendor"
_TARGET_ID = "https://example.org/users/finder"
_BYSTANDER_ID = "https://example.org/users/coordinator"
_OFFER_ID = "https://example.org/activities/role-offer"
_FORWARD_ID = "https://example.org/activities/role-offer/forward"


def _store(actor_id: str) -> SqliteDataLayer:
    """A store for *actor_id* holding the case and its four participants.

    The roster is the CASE_MANAGER, the vendor as Case Owner, the finder the
    role is offered to, and a coordinator that is neither.
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
    case = make(
        as_VulnerabilityCase,
        id_=_CASE_ID,
        name="Role offer routing",
        attributed_to=_OWNER_ID,
    )
    seed_case_manager_participant(dl, case, _CASE_MANAGER_ID)
    seed_case_owner_participant(dl, case, _OWNER_ID)
    seed_case_participant(dl, case, _TARGET_ID)
    seed_case_participant(dl, case, _BYSTANDER_ID)
    dl.create(case)
    return dl


def _offer(
    role: CVDRole = CVDRole.VENDOR,
    sender: str = _OWNER_ID,
    target: str = _TARGET_ID,
    to: str = _CASE_MANAGER_ID,
    offer_id: str = _OFFER_ID,
) -> as_Offer:
    return offer_case_participant_role_activity(
        role=role,
        target_actor=make(as_Actor, id_=target),
        case=_CASE_ID,
        actor=sender,
        to=[to],
        id_=offer_id,
        at=authored_at(),
    )


def _forward() -> as_Offer:
    """The CASE_MANAGER's forward of the Case Owner's Offer to the target."""
    return offer_case_participant_role_activity(
        role=CVDRole.VENDOR,
        target_actor=make(as_Actor, id_=_TARGET_ID),
        case=_CASE_ID,
        actor=_CASE_MANAGER_ID,
        attributed_to=_OWNER_ID,
        to=[_TARGET_ID],
        in_reply_to=_OFFER_ID,
        id_=_FORWARD_ID,
        at=authored_at(),
    )


def _ports(dl: SqliteDataLayer) -> dict[str, Any]:
    return {
        "wire_render_port": As2WireRenderAdapter(),
        "sync_port": SyncActivityAdapter(dl),
        # Builds the CASE_MANAGER's refusal notice (CLP-05-001).
        "trigger_activity": TriggerActivityAdapter(dl),
    }


def _deliver_offer(
    dl: SqliteDataLayer,
    make_payload: Callable[..., Any],
    offer: as_Offer,
    *,
    drop_role: bool = False,
) -> HandlerResult:
    """Deliver *offer*; with *drop_role* its ``CaseParticipantRole`` has no role.

    Neither the factory nor the wire parser admits a role-less Offer (the
    parser refuses one as malformed), so the role object is rebuilt without
    its ``role`` after extraction to reach the use case's defensive guard,
    and the received body loses its ``role`` with it.
    """
    request = make_payload(offer, receiving_actor_id=dl.actor_id, at=dl)
    if drop_role:
        role_obj = request.activity.object_
        # The edit changes the signed body, so its author signs it again.
        body = resigned(
            request.received_body(),
            alter=lambda copy: copy["object"].pop("role"),
        )
        request = request.model_copy(
            update={
                "activity": request.activity.model_copy(
                    update={
                        "object_": as_CaseParticipantRole.model_construct(
                            id_=role_obj.id_
                        )
                    }
                ),
                "received_evidence": json.dumps(body),
            }
        )
    return run_in_act(
        OfferCaseParticipantRoleReceivedUseCase(
            dl,
            request,
            **_ports(dl),
        )
    )


def _deliver_answer(
    dl: SqliteDataLayer,
    make_payload: Callable[..., Any],
    offer: as_Offer,
    *,
    accept: bool,
    sender: str,
    answer_id: str | None = None,
) -> HandlerResult:
    build = (
        accept_case_participant_role_activity
        if accept
        else reject_case_participant_role_activity
    )
    use_case = (
        AcceptCaseParticipantRoleReceivedUseCase
        if accept
        else RejectCaseParticipantRoleReceivedUseCase
    )
    extra = {} if answer_id is None else {"id_": answer_id}
    answer = build(
        offer=offer,
        actor=sender,
        to=[_CASE_MANAGER_ID],
        **extra,
        at=authored_at(),
    )
    return run_in_act(
        use_case(
            dl,
            make_payload(answer, receiving_actor_id=dl.actor_id, at=dl),
            **_ports(dl),
        )
    )


def _semantic_types(dl: SqliteDataLayer) -> list[str]:
    return [
        entry.semantic_type
        for entry in dl.list_objects("CaseLedgerEntry")
        if isinstance(entry, CaseLedgerEntry)
    ]


def _queued(dl: SqliteDataLayer) -> list[Any]:
    return [dl.read(i) for i in dl.outbox_list()]


def _type_of(activity: object) -> str | None:
    return getattr(getattr(activity, "type_", None), "value", None)


def _notices_to(dl: SqliteDataLayer, before: list[str], to: str) -> list[Any]:
    """Refusal notices queued to *to* since *before* (CLP-05-001)."""
    return [
        item
        for item in _queued(dl)
        if item.id_ not in before
        and _type_of(item) == "Refuse"
        and getattr(item, "to", None) == [to]
    ]


def _forwards(dl: SqliteDataLayer) -> list[Any]:
    """Queued Offers to the target that reply to the Case Owner's Offer."""
    return [
        item
        for item in _queued(dl)
        if _type_of(item) == "Offer"
        and getattr(item, "to", None) == [_TARGET_ID]
        and _as_id(getattr(item, "in_reply_to", None)) == _OFFER_ID
    ]


def _target_holds(dl: SqliteDataLayer, role: CVDRole) -> bool:
    case = dl.read_case(_CASE_ID)
    assert case is not None
    participant = dl.read(case.actor_participant_index[_TARGET_ID])
    assert isinstance(participant, CaseParticipant)
    return participant.has_role(role)


def _forward_id() -> str:
    """The id the CASE_MANAGER derives for its forward of the Offer."""
    return role_offer_forward_id(_CASE_MANAGER_ID, _CASE_ID, _OFFER_ID)


def _redeliver_archived_offer(
    dl: SqliteDataLayer, offer: as_Offer
) -> HandlerResult:
    """Redeliver *offer* as the inbox routes it: the copy intake archived.

    A failed act keeps only intake's archive (CLP-07-015), and the inbox
    routes a later delivery of the same id as that archived copy
    (IE-10-001), so the redelivery cannot pass on the resent body's own
    evidence.
    """
    return run_in_act(
        OfferCaseParticipantRoleReceivedUseCase(
            dl,
            archived_redelivery_as(
                dl,
                offer.id_,
                OfferCaseParticipantRoleReceivedEvent,
                receiving_actor_id=dl.actor_id,
            ),
            **_ports(dl),
        )
    )


def _assert_recorded_and_forwarded_once(dl: SqliteDataLayer) -> None:
    """One entry records the Offer and one forward is queued under its id."""
    assert _semantic_types(dl) == ["offer_case_participant_role"]
    (forward,) = _forwards(dl)
    assert forward.id_ == _forward_id()
    assert dl.outbox_list().count(_forward_id()) == 1


@pytest.mark.spec("CM-33-007")
@pytest.mark.spec("CM-33-008")
@pytest.mark.spec("CM-33-009")
def test_case_manager_records_and_forwards_the_offer(
    make_payload: Callable[..., Any],
) -> None:
    """The Offer is ledgered and forwarded; nothing is granted until Accept."""
    dl = _store(_CASE_MANAGER_ID)

    _deliver_offer(dl, make_payload, _offer())

    forwards = _forwards(dl)
    assert len(forwards) == 1
    # Delegated authorship (CM-24-005): the CASE_MANAGER forwards, on the
    # Case Owner's behalf.
    assert _as_id(getattr(forwards[0], "actor", None)) == _CASE_MANAGER_ID
    assert _as_id(getattr(forwards[0], "attributed_to", None)) == _OWNER_ID
    assert "offer_case_participant_role" in _semantic_types(dl)
    assert not _target_holds(dl, CVDRole.VENDOR)


@pytest.mark.spec("CM-33-008")
def test_case_manager_forwards_to_the_target_only_and_answers_nothing(
    make_payload: Callable[..., Any],
) -> None:
    """The forward names the recorded Offer; the CM does not answer for it."""
    dl = _store(_CASE_MANAGER_ID)

    result = _deliver_offer(dl, make_payload, _offer())

    assert result.disposition is HandlerDisposition.APPLIED
    (forward,) = _queued_offers(dl)
    assert forward.to == [_TARGET_ID]
    assert _as_id(forward.in_reply_to) == _OFFER_ID
    assert not [
        item
        for item in _queued(dl)
        if _type_of(item) in ("Accept", "Reject", "Refuse")
    ]


@pytest.mark.spec("HP-01-003")
@pytest.mark.spec("OX-06-002")
@pytest.mark.spec("CM-24-019")
def test_redelivered_offer_is_skipped_with_no_second_entry_or_forward(
    make_payload: Callable[..., Any],
) -> None:
    """Each delivery is built afresh, as a peer's retry would be.  While the
    forward is pending, a redelivery adds no second outbox entry."""
    dl = _store(_CASE_MANAGER_ID)
    _deliver_offer(dl, make_payload, _offer())
    _assert_recorded_and_forwarded_once(dl)
    queued = dl.outbox_list()

    result = _deliver_offer(dl, make_payload, _offer())

    assert result.disposition is HandlerDisposition.SKIPPED
    _assert_recorded_and_forwarded_once(dl)
    assert dl.outbox_list() == queued


@pytest.mark.spec("HP-01-003")
@pytest.mark.spec("CM-24-019")
def test_a_redelivery_after_the_forward_was_sent_sends_nothing(
    make_payload: Callable[..., Any],
) -> None:
    """Delivery drained the outbox; the forward is not sent again."""
    dl = _store(_CASE_MANAGER_ID)
    _deliver_offer(dl, make_payload, _offer())
    while dl.outbox_pop() is not None:
        pass
    entries = _semantic_types(dl)

    result = _deliver_offer(dl, make_payload, _offer())

    assert result.disposition is HandlerDisposition.SKIPPED
    assert _semantic_types(dl) == entries
    assert dl.outbox_list() == []


@pytest.mark.spec("ID-02-001")
@pytest.mark.spec("CM-33-003")
@pytest.mark.parametrize(
    "changed",
    [
        pytest.param({"role": CVDRole.COORDINATOR}, id="another-role"),
        pytest.param({"target": _BYSTANDER_ID}, id="another-target"),
        pytest.param({"target": _CASE_MANAGER_ID}, id="the-case-manager"),
    ],
)
def test_an_offer_reusing_a_recorded_id_for_another_offer_is_refused(
    make_payload: Callable[..., Any],
    changed: dict[str, Any],
) -> None:
    """Only the same role and target make it a redelivery.

    Ingress refuses a reused id before routing it (IE-10-002); this drives
    the handler directly, after a first delivery a run left in holding, so
    the guard is what tells the other Offer from a redelivery.  It refuses
    and commits nothing; the seen-before door tells this re-run, so the
    refusal effects are skipped and nothing is sent (CLP-10-044).
    """
    dl = _store(_CASE_MANAGER_ID)
    _deliver_offer(dl, make_payload, _offer())
    entries = _semantic_types(dl)
    queued = dl.outbox_list()

    result = _deliver_offer(dl, make_payload, _offer(**changed))

    assert result.disposition is HandlerDisposition.REFUSED
    assert _semantic_types(dl) == entries
    assert dl.outbox_list() == queued


@pytest.mark.spec("CM-24-007")
@pytest.mark.spec("CLP-07-015")
@pytest.mark.spec("CLP-10-006")
@pytest.mark.spec("CM-24-016")
@pytest.mark.spec("CM-24-017")
@pytest.mark.spec("CM-24-018")
def test_a_forward_that_fails_keeps_nothing_and_redelivery_runs_afresh(
    make_payload: Callable[..., Any],
) -> None:
    """The fault is ours, not a refusal.  The Offer's entry and its forward
    are one act, so the fault keeps neither.  The redelivery is routed as
    the inbox routes it, the copy intake archived (IE-10-001), and is a new
    Offer that is recorded and forwarded once, under the forward's derived
    id (CLP-07-015, OX-06-002)."""
    dl = _store(_CASE_MANAGER_ID)
    offer = _offer()
    broken = MagicMock(wraps=TriggerActivityAdapter(dl))
    broken.offer_case_participant_role.side_effect = RuntimeError("down")

    with pytest.raises(VultronBTInternalError):
        run_in_act(
            OfferCaseParticipantRoleReceivedUseCase(
                dl,
                make_payload(offer, receiving_actor_id=dl.actor_id, at=dl),
                **{**_ports(dl), "trigger_activity": broken},
            )
        )
    assert _semantic_types(dl) == []
    assert _forwards(dl) == []

    result = _redeliver_archived_offer(dl, offer)

    assert result.disposition is HandlerDisposition.APPLIED
    _assert_recorded_and_forwarded_once(dl)


@pytest.mark.spec("CLP-07-015")
@pytest.mark.spec("OX-06-002")
@pytest.mark.spec("CM-24-016")
@pytest.mark.spec("CM-24-018")
def test_a_forward_stored_but_not_queued_is_queued_on_redelivery(
    make_payload: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The forward is built and stored, then queuing it fails.  A stored
    copy is not proof it was sent: the act keeps neither the entry nor the
    stored forward, and the redelivery queues the forward."""
    dl = _store(_CASE_MANAGER_ID)
    offer = _offer()
    attempted: list[str] = []
    queue: Callable[[str], bool] = dl.outbox_append

    def _queue_down(activity_id: str) -> bool:
        if activity_id != _forward_id():
            return queue(activity_id)  # the commit's own sends are queued
        assert dl.read(activity_id) is not None, "the forward was stored"
        attempted.append(activity_id)
        raise RuntimeError("outbox down")

    monkeypatch.setattr(dl, "outbox_append", _queue_down)
    with pytest.raises(VultronBTInternalError):
        _deliver_offer(dl, make_payload, offer)
    monkeypatch.undo()

    assert attempted == [_forward_id()], "the act failed queuing its forward"
    assert _semantic_types(dl) == []
    assert dl.read(_forward_id()) is None, "the stored forward is not kept"
    assert dl.outbox_list() == []

    result = _redeliver_archived_offer(dl, offer)

    assert result.disposition is HandlerDisposition.APPLIED
    _assert_recorded_and_forwarded_once(dl)


@pytest.mark.spec("CM-24-007")
@pytest.mark.spec("OX-06-002")
def test_a_repeated_forward_is_answered_under_the_same_id_at_the_target(
    make_payload: Callable[..., Any],
) -> None:
    """The CASE_MANAGER's forward carries one id on every attempt, so the
    target rebuilds its answer to a repeat under its first answer's id:
    queued once while it is pending, and only that answer again once it was
    sent, which the CASE_MANAGER takes as the redelivery of the answer that
    closed the Offer."""
    dl = _store(_TARGET_ID)
    _deliver_offer(dl, make_payload, _forward())
    (answer_id,) = dl.outbox_list()

    _deliver_offer(dl, make_payload, _forward())

    assert dl.outbox_list() == [answer_id], "no second answer while pending"
    while dl.outbox_pop() is not None:
        pass

    _deliver_offer(dl, make_payload, _forward())

    assert dl.outbox_list() == [answer_id], "only the same answer again"


@pytest.mark.spec("HP-01-017")
@pytest.mark.spec("HP-01-005")
def test_a_copy_not_addressed_to_the_receiver_is_refused(
    make_payload: Callable[..., Any],
) -> None:
    """The CASE_MANAGER holds a copy of an Offer sent to someone else."""
    dl = _store(_CASE_MANAGER_ID)

    result = _deliver_offer(dl, make_payload, _offer(to=_TARGET_ID))

    assert result.disposition is HandlerDisposition.REFUSED
    assert _semantic_types(dl) == []
    assert _queued(dl) == []
    assert dl.read(_OFFER_ID) is None


@pytest.mark.spec("BT-17-016")
@pytest.mark.spec("CM-33-003")
@pytest.mark.spec("BT-17-008")
@pytest.mark.spec("CLP-02-005")
def test_offer_naming_the_case_manager_as_target_is_refused(
    make_payload: Callable[..., Any],
) -> None:
    """The CASE_MANAGER would forward the Offer to itself; it answers instead."""
    dl = _store(_CASE_MANAGER_ID)

    result = _deliver_offer(
        dl, make_payload, _offer(role=CVDRole.VENDOR, target=_CASE_MANAGER_ID)
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert _semantic_types(dl) == []
    assert_only_refusal_notice(dl, _OFFER_ID, _OWNER_ID)


@pytest.mark.spec("CM-33-004")
def test_an_addressee_that_is_not_the_target_does_not_answer(
    make_payload: Callable[..., Any],
) -> None:
    """A CASE_MANAGER-sent Offer naming another target is not answered."""
    dl = _store(_BYSTANDER_ID)
    offer = offer_case_participant_role_activity(
        role=CVDRole.VENDOR,
        target_actor=make(as_Actor, id_=_TARGET_ID),
        case=_CASE_ID,
        actor=_CASE_MANAGER_ID,
        attributed_to=_OWNER_ID,
        to=[_BYSTANDER_ID],
        in_reply_to=_OFFER_ID,
        id_=_FORWARD_ID,
        at=authored_at(),
    )

    result = _deliver_offer(dl, make_payload, offer)

    assert result.disposition is HandlerDisposition.REFUSED
    assert _queued(dl) == []


@pytest.mark.spec("CM-33-003")
@pytest.mark.spec("CM-33-012")
@pytest.mark.spec("CM-33-013")
@pytest.mark.spec("CLP-02-005")
@pytest.mark.parametrize(
    ("dropped", "answered"),
    [
        # No case, so no case whose CASE_MANAGER answers.
        pytest.param("context", False, id="no-case"),
        pytest.param("target", True, id="no-target"),
    ],
)
def test_offer_naming_no_case_or_no_target_is_refused(
    make_payload: Callable[..., Any], dropped: str, answered: bool
) -> None:
    """Only intake's archive keeps it: no entry, no forward (CLP-10-018).

    The guard's refusal of an Offer naming its case is answered with the
    refusal notice (CLP-05-001).
    """
    dl = _store(_CASE_MANAGER_ID)
    request = make_payload(_offer(), receiving_actor_id=dl.actor_id, at=dl)
    request = request.model_copy(
        update={
            "activity": request.activity.model_copy(update={dropped: None})
        }
    )

    result = run_in_act(
        OfferCaseParticipantRoleReceivedUseCase(
            dl,
            request,
            **_ports(dl),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert _semantic_types(dl) == []
    if answered:
        assert_only_refusal_notice(dl, _OFFER_ID, _OWNER_ID)
    else:
        assert _queued(dl) == []


def _queued_offers(dl: SqliteDataLayer) -> list[Any]:
    return [item for item in _queued(dl) if _type_of(item) == "Offer"]


@pytest.mark.spec("CM-33-010")
@pytest.mark.spec("CM-33-011")
def test_the_case_manager_originated_offer_path_is_omitted() -> None:
    """CM-33-010 permits a CASE_MANAGER-originated role Offer; CM-33-011 lets
    an implementation omit it, and this one does: at the CASE_MANAGER only
    the Case Owner is entitled to send a role Offer."""
    rule = OfferCaseParticipantRoleReceivedUseCase.sender_entitlement

    assert rule.at_case_manager == frozenset(
        {SenderEntitlementKind.CASE_OWNER}
    )


@pytest.mark.spec("CM-33-002")
@pytest.mark.spec("CM-02-005")
def test_offer_from_a_participant_that_is_not_the_owner_is_refused(
    make_payload: Callable[..., Any],
) -> None:
    """Only the Case Owner hands out roles; a participant that is not is
    told why, and nothing else is sent (CLP-05-010)."""
    dl = _store(_CASE_MANAGER_ID)

    result = _deliver_offer(dl, make_payload, _offer(sender=_BYSTANDER_ID))

    assert result.disposition is HandlerDisposition.REFUSED
    assert _semantic_types(dl) == []
    (notice,) = _queued(dl)
    assert _notices_to(dl, [], _BYSTANDER_ID) == [notice]


@pytest.mark.spec("CM-33-003")
@pytest.mark.spec("CM-33-012")
@pytest.mark.spec("CM-33-013")
@pytest.mark.spec("CM-33-014")
@pytest.mark.parametrize(
    ("role", "target"),
    [
        pytest.param(None, _TARGET_ID, id="missing-role"),
        pytest.param(CVDRole.CASE_MANAGER, _TARGET_ID, id="case-manager"),
        pytest.param(CVDRole.CASE_OWNER, _TARGET_ID, id="case-owner"),
        pytest.param(CVDRole.REPORTER, _TARGET_ID, id="role-already-held"),
        pytest.param(
            CVDRole.VENDOR,
            "https://example.org/users/stranger",
            id="target-not-a-participant",
        ),
    ],
)
def test_offer_the_case_manager_must_refuse(
    make_payload: Callable[..., Any], role: CVDRole | None, target: str
) -> None:
    """Each refused shape leaves no entry and is answered by the notice.

    A missing role must not be read as any default role, as the received use
    case once read it as CASE_MANAGER.  A role-less Offer never reaches the
    guard from the inbox, whose parser refuses it as malformed; built past
    the parser, it cannot be carried inline in the notice either, so the
    guard's refusal stands with nothing queued.
    """
    dl = _store(_CASE_MANAGER_ID)

    result = _deliver_offer(
        dl,
        make_payload,
        _offer(role=role or CVDRole.VENDOR, target=target),
        drop_role=role is None,
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert _semantic_types(dl) == []
    if role is None:
        assert _queued(dl) == []
    else:
        assert_only_refusal_notice(dl, _OFFER_ID, _OWNER_ID)


@pytest.mark.spec("CM-33-004")
def test_target_refuses_an_offer_not_sent_by_the_case_manager(
    make_payload: Callable[..., Any],
) -> None:
    """The Case Owner's Offer reaches the target only as the CM's forward."""
    dl = _store(_TARGET_ID)

    result = _deliver_offer(dl, make_payload, _offer(to=_TARGET_ID))

    assert result.disposition is HandlerDisposition.REFUSED
    assert _queued(dl) == []


@pytest.mark.spec("CM-33-004")
@pytest.mark.spec("CM-33-015")
def test_target_answers_the_forward_to_the_case_manager_only(
    make_payload: Callable[..., Any],
) -> None:
    """The CASE_MANAGER's forward is acted on, and answered to it alone."""
    dl = _store(_TARGET_ID)

    result = _deliver_offer(dl, make_payload, _forward())

    assert result.disposition is HandlerDisposition.APPLIED
    answers = [
        item for item in _queued(dl) if _type_of(item) in ("Accept", "Reject")
    ]
    assert len(answers) == 1
    assert getattr(answers[0], "to", None) == [_CASE_MANAGER_ID]


@pytest.mark.spec("DL-06-004")
@pytest.mark.spec("AKM-02-006")
def test_target_answer_embeds_the_forward_as_received(
    make_payload: Callable[..., Any],
) -> None:
    """The answer's Offer is the body intake held, ``published`` included."""
    dl = _store(_TARGET_ID)

    _deliver_offer(dl, make_payload, _forward())

    held = held_received_body(dl, _FORWARD_ID)
    (answer_id,) = [
        item.id_
        for item in _queued(dl)
        if _type_of(item) in ("Accept", "Reject")
    ]
    sealed = read_sealed_body_dict(dl, answer_id)
    assert sealed is not None
    assert sealed["object"] == held
    assert sealed["object"]["published"] == held["published"]


@pytest.mark.spec("CM-33-005")
@pytest.mark.spec("CM-33-016")
def test_accept_from_a_participant_that_is_not_the_target_is_refused(
    make_payload: Callable[..., Any],
) -> None:
    """Only the actor offered the role may accept it."""
    dl = _store(_CASE_MANAGER_ID)
    offer = _offer()
    _deliver_offer(dl, make_payload, offer)
    entries_before = _semantic_types(dl)
    queued_before = dl.outbox_list()
    # The refusal must come from the sender check, not from a missing Offer.
    assert "offer_case_participant_role" in entries_before

    result = _deliver_answer(
        dl, make_payload, offer, accept=True, sender=_BYSTANDER_ID
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "is not the target" in (result.reason or "")
    assert _semantic_types(dl) == entries_before
    assert not _target_holds(dl, CVDRole.VENDOR)
    # A participant with no standing is told why, and nothing else is sent
    # (CLP-05-010).
    assert len(_notices_to(dl, queued_before, _BYSTANDER_ID)) == 1
    assert len(dl.outbox_list()) == len(queued_before) + 1


@pytest.mark.spec("CM-33-005")
@pytest.mark.spec("CM-33-016")
@pytest.mark.spec("CLP-05-001")
def test_answer_to_an_offer_that_is_not_open_is_refused(
    make_payload: Callable[..., Any],
) -> None:
    """A Reject after the target's Accept closed the Offer changes nothing."""
    dl = _store(_CASE_MANAGER_ID)
    offer = _offer()
    _deliver_offer(dl, make_payload, offer)
    _deliver_answer(dl, make_payload, offer, accept=True, sender=_TARGET_ID)
    entries_before = _semantic_types(dl)
    queued_before = dl.outbox_list()
    assert _target_holds(dl, CVDRole.VENDOR)

    result = _deliver_answer(
        dl, make_payload, offer, accept=False, sender=_TARGET_ID
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "already closed" in (result.reason or "")
    assert _semantic_types(dl) == entries_before
    assert _target_holds(dl, CVDRole.VENDOR)
    # The target is answered with the refusal notice, carrying the reason
    # (CLP-05-001, CLP-02-005).
    notices = _notices_to(dl, queued_before, _TARGET_ID)
    assert len(notices) == 1
    assert "already closed" in (getattr(notices[0], "summary", None) or "")


@pytest.mark.spec("CM-33-018")
@pytest.mark.spec("HP-01-003")
def test_redelivered_closing_answer_is_skipped(
    make_payload: Callable[..., Any],
) -> None:
    """The answer that closed the Offer, delivered again, is a duplicate."""
    dl = _store(_CASE_MANAGER_ID)
    offer = _offer()
    _deliver_offer(dl, make_payload, offer)
    accepts_before = _semantic_types(dl).count("accept_case_participant_role")
    answer_id = "https://example.org/activities/role-offer/accept"
    _deliver_answer(
        dl,
        make_payload,
        offer,
        accept=True,
        sender=_TARGET_ID,
        answer_id=answer_id,
    )
    entries_after_first = _semantic_types(dl)
    assert (
        entries_after_first.count("accept_case_participant_role")
        == accepts_before + 1
    )

    result = _deliver_answer(
        dl,
        make_payload,
        offer,
        accept=True,
        sender=_TARGET_ID,
        answer_id=answer_id,
    )

    assert result.disposition is HandlerDisposition.SKIPPED
    assert _semantic_types(dl) == entries_after_first


@pytest.mark.spec("CM-33-017")
def test_answer_naming_the_forward_resolves_to_the_recorded_offer(
    make_payload: Callable[..., Any],
) -> None:
    """The target answers the forward it received; it closes the Offer."""
    dl = _store(_CASE_MANAGER_ID)
    _deliver_offer(dl, make_payload, _offer())
    forwards = _forwards(dl)
    assert len(forwards) == 1
    entries_before = _semantic_types(dl)

    result = _deliver_answer(
        dl, make_payload, forwards[0], accept=True, sender=_TARGET_ID
    )

    assert result.disposition is HandlerDisposition.APPLIED
    assert (
        _semantic_types(dl).count("accept_case_participant_role")
        == entries_before.count("accept_case_participant_role") + 1
    )
    assert _target_holds(dl, CVDRole.VENDOR)


class TestAdmittedAnswerIsLedgered:
    """CM-33-006, CM-33-019: the CASE_MANAGER commits and announces the answer."""

    @pytest.mark.spec("CM-33-006")
    @pytest.mark.spec("CM-33-019")
    @pytest.mark.spec("CM-02-016")
    @pytest.mark.spec("CLP-02-016")
    def test_accept_is_committed_granted_and_announced(
        self, make_payload: Callable[..., Any]
    ) -> None:
        dl = _store(_CASE_MANAGER_ID)
        offer = _offer()
        _deliver_offer(dl, make_payload, offer)
        queued_before = dl.outbox_list()
        # The Offer step grants nothing and records no Accept: the change
        # below must come from the answer.
        assert "accept_case_participant_role" not in _semantic_types(dl)
        assert not _target_holds(dl, CVDRole.VENDOR)

        _deliver_answer(
            dl, make_payload, offer, accept=True, sender=_TARGET_ID
        )

        assert "accept_case_participant_role" in _semantic_types(dl)
        assert _target_holds(dl, CVDRole.VENDOR)
        assert any(
            _type_of(dl.read(i)) == "Add"
            for i in dl.outbox_list()
            if i not in queued_before
        )

    @pytest.mark.spec("CM-33-006")
    @pytest.mark.spec("CM-33-019")
    @pytest.mark.spec("CM-33-021")
    @pytest.mark.spec("CLP-02-016")
    def test_reject_is_committed_and_announced_with_no_grant(
        self, make_payload: Callable[..., Any]
    ) -> None:
        dl = _store(_CASE_MANAGER_ID)
        offer = _offer()
        _deliver_offer(dl, make_payload, offer)
        queued_before = dl.outbox_list()

        _deliver_answer(
            dl, make_payload, offer, accept=False, sender=_TARGET_ID
        )

        assert "reject_case_participant_role" in _semantic_types(dl)
        assert not _target_holds(dl, CVDRole.VENDOR)
        assert any(
            _type_of(dl.read(i)) == "Add"
            for i in dl.outbox_list()
            if i not in queued_before
        )


def _holds(dl: SqliteDataLayer, actor_id: str, role: CVDRole) -> bool:
    case = dl.read_case(_CASE_ID)
    assert case is not None
    participant = dl.read(case.actor_participant_index[actor_id])
    assert isinstance(participant, CaseParticipant)
    return participant.has_role(role)


def _entries(dl: SqliteDataLayer, semantic_type: str) -> list[CaseLedgerEntry]:
    return [
        entry
        for entry in dl.list_objects("CaseLedgerEntry")
        if isinstance(entry, CaseLedgerEntry)
        and entry.semantic_type == semantic_type
    ]


@pytest.mark.spec("CM-33-005")
@pytest.mark.parametrize("accept", [True, False], ids=["accept", "reject"])
def test_answer_to_an_offer_never_recorded_is_refused(
    make_payload: Callable[..., Any], accept: bool
) -> None:
    """No recorded Offer, so the sender has no standing to answer."""
    dl = _store(_CASE_MANAGER_ID)

    result = _deliver_answer(
        dl, make_payload, _offer(), accept=accept, sender=_TARGET_ID
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "CM-33-005" in (result.reason or "")
    assert _semantic_types(dl) == []
    assert not _target_holds(dl, CVDRole.VENDOR)


@pytest.mark.spec("CM-33-005")
def test_reject_from_a_participant_that_is_not_the_target_is_refused(
    make_payload: Callable[..., Any],
) -> None:
    """The Reject takes the Accept's sender rule."""
    dl = _store(_CASE_MANAGER_ID)
    offer = _offer()
    _deliver_offer(dl, make_payload, offer)
    entries_before = _semantic_types(dl)

    result = _deliver_answer(
        dl, make_payload, offer, accept=False, sender=_BYSTANDER_ID
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert _semantic_types(dl) == entries_before


@pytest.mark.spec("CM-33-005")
def test_accept_after_the_target_rejected_is_refused(
    make_payload: Callable[..., Any],
) -> None:
    """The Reject closed the Offer, so a later Accept grants nothing."""
    dl = _store(_CASE_MANAGER_ID)
    offer = _offer()
    _deliver_offer(dl, make_payload, offer)
    _deliver_answer(dl, make_payload, offer, accept=False, sender=_TARGET_ID)
    entries_before = _semantic_types(dl)

    result = _deliver_answer(
        dl, make_payload, offer, accept=True, sender=_TARGET_ID
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert _semantic_types(dl) == entries_before
    assert not _target_holds(dl, CVDRole.VENDOR)


@pytest.mark.spec("CM-33-018")
@pytest.mark.spec("HP-01-003")
def test_redelivered_closing_reject_is_skipped(
    make_payload: Callable[..., Any],
) -> None:
    dl = _store(_CASE_MANAGER_ID)
    offer = _offer()
    _deliver_offer(dl, make_payload, offer)
    answer_id = "https://example.org/activities/role-offer/reject"
    _deliver_answer(
        dl,
        make_payload,
        offer,
        accept=False,
        sender=_TARGET_ID,
        answer_id=answer_id,
    )
    entries_after_first = _semantic_types(dl)
    queued_after_first = dl.outbox_list()

    result = _deliver_answer(
        dl,
        make_payload,
        offer,
        accept=False,
        sender=_TARGET_ID,
        answer_id=answer_id,
    )

    assert result.disposition is HandlerDisposition.SKIPPED
    assert _semantic_types(dl) == entries_after_first
    assert dl.outbox_list() == queued_after_first


@pytest.mark.spec("CM-33-005")
def test_an_answer_closes_only_the_offer_it_answers(
    make_payload: Callable[..., Any],
) -> None:
    """Two role Offers are open at once; one answer leaves the other open."""
    dl = _store(_CASE_MANAGER_ID)
    first = _offer()
    second = _offer(
        role=CVDRole.COORDINATOR,
        target=_BYSTANDER_ID,
        offer_id="https://example.org/activities/role-offer-2",
    )
    _deliver_offer(dl, make_payload, first)
    _deliver_offer(dl, make_payload, second)
    _deliver_answer(dl, make_payload, first, accept=True, sender=_TARGET_ID)

    result = _deliver_answer(
        dl, make_payload, second, accept=True, sender=_BYSTANDER_ID
    )

    assert result.disposition is HandlerDisposition.APPLIED
    assert _holds(dl, _TARGET_ID, CVDRole.VENDOR)
    assert _holds(dl, _BYSTANDER_ID, CVDRole.COORDINATOR)
    assert len(_entries(dl, "accept_case_participant_role")) == 2


@pytest.mark.spec("CM-33-005")
@pytest.mark.spec("CM-02-016")
def test_answer_carrying_an_offer_for_another_role_is_refused(
    make_payload: Callable[..., Any],
) -> None:
    """The entry is what replicas grant from, so its copy must match."""
    dl = _store(_CASE_MANAGER_ID)
    _deliver_offer(dl, make_payload, _offer())
    entries_before = _semantic_types(dl)
    # Names the recorded Offer's id, but carries a role it never offered.
    forged = _offer(role=CVDRole.COORDINATOR)

    result = _deliver_answer(
        dl, make_payload, forged, accept=True, sender=_TARGET_ID
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "carries an Offer naming role" in (result.reason or "")
    assert _semantic_types(dl) == entries_before
    assert not _target_holds(dl, CVDRole.COORDINATOR)


@pytest.mark.spec("CM-33-005")
@pytest.mark.spec("CM-33-017")
def test_answer_naming_an_offer_no_forward_links_is_refused(
    make_payload: Callable[..., Any],
) -> None:
    """An Offer the target made up, linking itself to the recorded one,
    stands for nothing: only the CASE_MANAGER's stored forward resolves."""
    dl = _store(_CASE_MANAGER_ID)
    _deliver_offer(dl, make_payload, _offer())
    entries_before = _semantic_types(dl)
    made_up = offer_case_participant_role_activity(
        role=CVDRole.VENDOR,
        target_actor=make(as_Actor, id_=_TARGET_ID),
        case=_CASE_ID,
        actor=_CASE_MANAGER_ID,
        to=[_TARGET_ID],
        in_reply_to=_OFFER_ID,
        id_="https://example.org/activities/role-offer/made-up",
        at=authored_at(),
    )

    result = _deliver_answer(
        dl, make_payload, made_up, accept=True, sender=_TARGET_ID
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "never recorded" in (result.reason or "")
    assert _semantic_types(dl) == entries_before
    assert not _target_holds(dl, CVDRole.VENDOR)


@pytest.mark.spec("CM-33-004")
@pytest.mark.spec("CM-02-021")
@pytest.mark.parametrize("accept", [True, False], ids=["accept", "reject"])
def test_a_participant_refuses_an_answer_sent_to_it(
    make_payload: Callable[..., Any], accept: bool
) -> None:
    """The answer goes to the CASE_MANAGER only; no other store acts on it."""
    dl = _store(_OWNER_ID)
    answer = (
        accept_case_participant_role_activity
        if accept
        else reject_case_participant_role_activity
    )(offer=_forward(), actor=_TARGET_ID, to=[_OWNER_ID], at=authored_at())
    use_case = (
        AcceptCaseParticipantRoleReceivedUseCase
        if accept
        else RejectCaseParticipantRoleReceivedUseCase
    )

    result = run_in_act(
        use_case(
            dl,
            make_payload(answer, receiving_actor_id=dl.actor_id, at=dl),
            **_ports(dl),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    # The answer's type declares the manager path alone, so the path stage
    # refuses this replica before the sender guard runs (HP-01-038).
    assert "not the CASE_MANAGER of case" in (result.reason or "")
    assert _semantic_types(dl) == []
    assert not _target_holds(dl, CVDRole.VENDOR)


@pytest.mark.parametrize("accept", [True, False], ids=["accept", "reject"])
def test_answer_naming_no_case_is_refused(
    make_payload: Callable[..., Any], accept: bool
) -> None:
    """Only intake's archive keeps it (CLP-10-018)."""
    dl = _store(_CASE_MANAGER_ID)
    answer = (
        accept_case_participant_role_activity
        if accept
        else reject_case_participant_role_activity
    )(
        offer=_offer(),
        actor=_TARGET_ID,
        to=[_CASE_MANAGER_ID],
        at=authored_at(),
    )
    request = make_payload(answer, receiving_actor_id=dl.actor_id, at=dl)
    request = request.model_copy(
        update={
            "activity": request.activity.model_copy(update={"context": None})
        }
    )
    use_case = (
        AcceptCaseParticipantRoleReceivedUseCase
        if accept
        else RejectCaseParticipantRoleReceivedUseCase
    )

    result = run_in_act(use_case(dl, request, **_ports(dl)))

    assert result.disposition is HandlerDisposition.REFUSED
    assert "names no case" in (result.reason or "")
    assert _semantic_types(dl) == []
    assert isinstance(
        dl.read(ReceivedActivityRecord.build_id(answer.id_)),
        ReceivedActivityRecord,
    )


@pytest.mark.spec("CM-23-018")
@pytest.mark.spec("CM-33-005")
def test_a_target_that_left_the_case_cannot_answer(
    make_payload: Callable[..., Any],
) -> None:
    """A target at RM CLOSED may answer nothing further."""
    from vultron.core.models.dimensions import RmDimension
    from vultron.core.models.participant_status import ParticipantStatus
    from vultron.core.states.rm import RM

    dl = _store(_CASE_MANAGER_ID)
    offer = _offer()
    _deliver_offer(dl, make_payload, offer)
    case = dl.read_case(_CASE_ID)
    assert case is not None
    record = dl.read(case.actor_participant_index[_TARGET_ID])
    assert isinstance(record, CaseParticipant)
    record.participant_statuses.append(
        make(
            ParticipantStatus,
            context=_CASE_ID,
            attributed_to=_TARGET_ID,
            rm=RmDimension(state=RM.CLOSED),
        )
    )
    dl.save(record)
    entries_before = _semantic_types(dl)

    result = _deliver_answer(
        dl, make_payload, offer, accept=True, sender=_TARGET_ID
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "CM-23-018" in (result.reason or "")
    assert _semantic_types(dl) == entries_before
    assert not _target_holds(dl, CVDRole.VENDOR)


@pytest.mark.spec("CM-02-016")
@pytest.mark.spec("CM-02-020")
@pytest.mark.spec("CM-33-006")
def test_the_committed_accept_carries_the_grant_replicas_apply(
    make_payload: Callable[..., Any],
) -> None:
    """Replicas grant from the entry: it names the recorded role and target."""
    from vultron.core.behaviors.sync.nodes.role_grant_effect import (
        role_and_target_from_accept_snapshot,
    )

    dl = _store(_CASE_MANAGER_ID)
    _deliver_offer(dl, make_payload, _offer())
    (forward,) = _forwards(dl)

    _deliver_answer(dl, make_payload, forward, accept=True, sender=_TARGET_ID)

    (entry,) = _entries(dl, "accept_case_participant_role")
    assert role_and_target_from_accept_snapshot(entry.payload_snapshot) == (
        CVDRole.VENDOR,
        _TARGET_ID,
    )


@pytest.mark.spec("CM-33-005")
def test_open_offer_guard_flags_a_vanished_offer_as_internal(
    make_payload: Callable[..., Any],
) -> None:
    """The sender check found the Offer, so its absence is a local fault."""
    from vultron.core.behaviors.bridge import BTBridge
    from vultron.core.behaviors.case.nodes.role_offer_guard import (
        RoleOfferOpenNode,
    )

    dl = _store(_CASE_MANAGER_ID)
    node = RoleOfferOpenNode(
        case_id=_CASE_ID,
        offer_id=_OFFER_ID,
        reply_id="https://example.org/activities/role-offer/accept",
        carried_role=CVDRole.VENDOR,
        carried_target_id=_TARGET_ID,
    )

    result = run_tree(
        BTBridge(datalayer=dl), tree=node, actor_id=_CASE_MANAGER_ID
    )

    assert result.internal_error
    assert "the role Offer the sender check found is gone" in (
        result.feedback_message + " ".join(result.errors or [])
    )


@pytest.mark.spec("CLP-07-015")
@pytest.mark.spec("CM-02-016")
def test_a_grant_that_fails_keeps_nothing_and_redelivery_runs_afresh(
    make_payload: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The fault is ours.  The Accept's entry and its grant are one act, so
    the fault keeps neither, and the redelivered Accept, routed as the copy
    intake archived (IE-10-001), is a new answer (CLP-07-015)."""
    from vultron.core.behaviors.case.nodes import delegation

    dl = _store(_CASE_MANAGER_ID)
    offer = _offer()
    _deliver_offer(dl, make_payload, offer)
    answer_id = "https://example.org/activities/role-offer/accept"

    def _down(*_args: object, **_kwargs: object) -> Never:
        raise RuntimeError("down")

    monkeypatch.setattr(delegation, "grant_role_to_target", _down)
    with pytest.raises(VultronBTInternalError):
        _deliver_answer(
            dl,
            make_payload,
            offer,
            accept=True,
            sender=_TARGET_ID,
            answer_id=answer_id,
        )
    monkeypatch.undo()
    entries = _semantic_types(dl)
    assert "accept_case_participant_role" not in entries
    assert not _target_holds(dl, CVDRole.VENDOR)

    result = run_in_act(
        AcceptCaseParticipantRoleReceivedUseCase(
            dl,
            archived_redelivery_as(
                dl,
                answer_id,
                AcceptCaseParticipantRoleReceivedEvent,
                receiving_actor_id=dl.actor_id,
            ),
            **_ports(dl),
        )
    )

    assert result.disposition is HandlerDisposition.APPLIED
    assert _semantic_types(dl) == [*entries, "accept_case_participant_role"]
    assert _target_holds(dl, CVDRole.VENDOR)


@pytest.mark.spec("OID-01-006")
@pytest.mark.spec("CM-02-016")
def test_accept_carrying_the_target_in_another_spelling_is_granted(
    make_payload: Callable[..., Any],
) -> None:
    """The CASE_MANAGER grants the role as every replica does, whatever the
    spelling of the target the carried Offer names."""
    dl = _store(_CASE_MANAGER_ID)
    _deliver_offer(dl, make_payload, _offer())
    # The recorded Offer's id and role, its target with a trailing slash.
    respelled = _offer(target=f"{_TARGET_ID}/")

    result = _deliver_answer(
        dl, make_payload, respelled, accept=True, sender=_TARGET_ID
    )

    assert result.disposition is HandlerDisposition.APPLIED
    assert "accept_case_participant_role" in _semantic_types(dl)
    assert _target_holds(dl, CVDRole.VENDOR)


def _deliver_altered_answer(
    dl: SqliteDataLayer,
    make_payload: Callable[..., Any],
    *,
    update: dict[str, Any],
) -> HandlerResult:
    """Deliver the target's Accept of the Offer with *update* applied to it.

    The update is applied to the received event and its activity alike.
    """
    answer = accept_case_participant_role_activity(
        offer=_offer(),
        actor=_TARGET_ID,
        to=[_CASE_MANAGER_ID],
        at=authored_at(),
    )
    request = make_payload(answer, receiving_actor_id=dl.actor_id, at=dl)
    request = request.model_copy(
        update={
            **{
                k: v
                for k, v in update.items()
                if k in type(request).model_fields
            },
            "activity": request.activity.model_copy(update=update),
        }
    )
    return run_in_act(
        AcceptCaseParticipantRoleReceivedUseCase(dl, request, **_ports(dl))
    )


@pytest.mark.spec("CM-33-005")
@pytest.mark.spec("CLP-05-001")
@pytest.mark.parametrize(
    ("update", "reason", "notices"),
    [
        (
            # This store is no CASE_MANAGER of a case it does not hold, so
            # the path stage refuses it on the no-case path (HP-01-039),
            # a door that answers nothing (CLP-05-006).
            {"context": "https://example.org/cases/not-held"},
            "holds no replica of case",
            0,
        ),
        # The sender guard refuses it, and the sender is a participant of
        # the case, so it is told why (CLP-05-010).
        ({"object_": None}, "names no role Offer", 1),
    ],
    ids=["unheld-case", "no-offer"],
)
def test_answer_with_no_standing_is_refused(
    make_payload: Callable[..., Any],
    update: dict[str, None] | dict[str, str],
    reason: str,
    notices: int,
) -> None:
    """An answer naming a case this store does not hold, or no Offer, has
    nothing to establish the sender's standing against."""
    dl = _store(_CASE_MANAGER_ID)
    _deliver_offer(dl, make_payload, _offer())
    entries_before = _semantic_types(dl)
    queued_before = dl.outbox_list()

    result = _deliver_altered_answer(dl, make_payload, update=update)

    assert result.disposition is HandlerDisposition.REFUSED
    assert reason in (result.reason or "")
    assert _semantic_types(dl) == entries_before
    assert not _target_holds(dl, CVDRole.VENDOR)
    assert len(_notices_to(dl, queued_before, _TARGET_ID)) == notices


@pytest.mark.spec("CM-33-005")
def test_answer_carrying_an_offer_with_no_readable_role_is_refused(
    make_payload: Callable[..., Any],
) -> None:
    """A carried copy with no role names no grant, so it never matches."""
    dl = _store(_CASE_MANAGER_ID)
    _deliver_offer(dl, make_payload, _offer())
    entries_before = _semantic_types(dl)
    answer = accept_case_participant_role_activity(
        offer=_offer(),
        actor=_TARGET_ID,
        to=[_CASE_MANAGER_ID],
        at=authored_at(),
    )
    request = make_payload(answer, receiving_actor_id=dl.actor_id, at=dl)
    carried = request.activity.object_
    role_obj = carried.object_
    request = request.model_copy(
        update={
            "activity": request.activity.model_copy(
                update={
                    "object_": carried.model_copy(
                        update={
                            "object_": as_CaseParticipantRole.model_construct(
                                id_=role_obj.id_
                            )
                        }
                    )
                }
            )
        }
    )

    result = run_in_act(
        AcceptCaseParticipantRoleReceivedUseCase(dl, request, **_ports(dl))
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "carries an Offer naming role None" in (result.reason or "")
    assert _semantic_types(dl) == entries_before
    assert not _target_holds(dl, CVDRole.VENDOR)
