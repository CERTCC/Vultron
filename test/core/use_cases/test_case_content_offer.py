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
"""A participant offers a case content; the CASE_MANAGER admits or declines it.

The participant's trigger sends ``Offer(Add(<record>)[target=<case>])`` to
the CASE_MANAGER (CM-34-001, CM-34-003).  The CASE_MANAGER records the
offer and holds it, declining at once an offer from a participant that may
not act on the case (CM-34-009); its triggers then admit or decline a held
offer (CM-34-004 to CM-34-006).  Each test runs for both kinds of content.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

import pytest

from test.core.use_cases.received.conftest import (
    queued_bodies,
    seed_case_manager_participant,
    seed_case_owner_participant,
    seed_case_participant,
    seed_inert_invitee,
)
from test.support.act_runner import run_in_act
from test.support.objects import authored_at, make
from test.support.received import received_event
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models._helpers import _as_id
from vultron.core.models.actor import VultronOrganization, VultronService
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_reference import CaseReference, CaseReferenceLink
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.models.vulnerability_item import (
    VulnerabilityItem,
    VulnerabilityItemId,
)
from vultron.core.use_cases.received.case import (
    AcceptVulnerabilityItemOfferReceivedUseCase,
    OfferCaseReferenceToCaseReceivedUseCase,
    OfferVulnerabilityItemToCaseReceivedUseCase,
    RejectCaseReferenceOfferReceivedUseCase,
)
from vultron.core.use_cases.triggers.case import (
    SvcAcceptCaseContentOfferUseCase,
    SvcOfferCaseReferenceToCaseUseCase,
    SvcOfferVulnerabilityItemToCaseUseCase,
    SvcRejectCaseContentOfferUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptCaseContentOfferTriggerRequest,
    OfferCaseReferenceToCaseTriggerRequest,
    OfferVulnerabilityItemToCaseTriggerRequest,
    RejectCaseContentOfferTriggerRequest,
)
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronNotFoundError,
    VultronValidationError,
)
from vultron.wire.as2.factories import (
    accept_case_content_offer_activity,
    offer_case_reference_to_case_activity,
    offer_vulnerability_item_to_case_activity,
    reject_case_content_offer_activity,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

_CASE_ID = "https://example.org/cases/content-offer"
_CASE_MANAGER_ID = "https://example.org/actors/case-actor"
_OWNER_ID = "https://example.org/actors/vendor"
_OFFERER_ID = "https://example.org/actors/finder"
_INVITEE_ID = "https://example.org/actors/coordinator"
_STRANGER_ID = "https://example.org/actors/stranger"


@dataclass(frozen=True)
class _Kind:
    """One kind of content offer, as a test drives it."""

    name: str
    record: Callable[[], VulnerabilityItem | CaseReference]
    build_offer: Callable[..., Any]
    use_case: type
    list_field: str
    offer_type: str
    change_type: str
    accept_type: str
    reject_type: str


def _item() -> VulnerabilityItem:
    return make(
        VulnerabilityItem,
        id_=f"{_CASE_ID}/items/offered",
        name="Use after free in the widget renderer",
        ids=[VulnerabilityItemId.cve("CVE-2026-0002")],
        context=_CASE_ID,
    )


def _reference() -> CaseReference:
    return make(
        CaseReference,
        id_=f"{_CASE_ID}/references/offered",
        url=CaseReferenceLink(href="https://example.org/patches/widget"),
        name="Vendor patch",
        context=_CASE_ID,
    )


_KINDS = [
    _Kind(
        name="item",
        record=_item,
        build_offer=offer_vulnerability_item_to_case_activity,
        use_case=OfferVulnerabilityItemToCaseReceivedUseCase,
        list_field="vulnerability_items",
        offer_type="offer_vulnerability_item_to_case",
        change_type="add_vulnerability_item_to_case",
        accept_type="accept_vulnerability_item_offer",
        reject_type="reject_vulnerability_item_offer",
    ),
    _Kind(
        name="reference",
        record=_reference,
        build_offer=offer_case_reference_to_case_activity,
        use_case=OfferCaseReferenceToCaseReceivedUseCase,
        list_field="case_references",
        offer_type="offer_case_reference_to_case",
        change_type="add_case_reference_to_case",
        accept_type="accept_case_reference_offer",
        reject_type="reject_case_reference_offer",
    ),
]

_kinds = pytest.mark.parametrize("kind", _KINDS, ids=lambda k: k.name)


def _store(actor_id: str) -> SqliteDataLayer:
    """A store for *actor_id*: the case, its CASE_MANAGER, its Case Owner,
    an active participant (the offerer) and an invitee that has not joined.
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
    case = make(
        as_VulnerabilityCase,
        id_=_CASE_ID,
        name="Content offer",
        attributed_to=_OWNER_ID,
    )
    seed_case_manager_participant(dl, case, _CASE_MANAGER_ID)
    seed_case_owner_participant(dl, case, _OWNER_ID)
    seed_case_participant(dl, case, _OFFERER_ID)
    seed_inert_invitee(dl, case, _INVITEE_ID)
    dl.create(case)
    dl.create(make(VultronService, id_=_CASE_MANAGER_ID, name="Case Actor"))
    dl.create(make(VultronOrganization, id_=_OFFERER_ID, name="Finder"))
    return dl


def _ports(dl: SqliteDataLayer) -> dict[str, Any]:
    return {
        "wire_render_port": As2WireRenderAdapter(),
        "sync_port": SyncActivityAdapter(dl),
        "trigger_activity": TriggerActivityAdapter(dl),
    }


def _offer(kind: _Kind, sender: str = _OFFERER_ID, offer_id: str = "") -> Any:
    return kind.build_offer(
        kind.record(),
        target=_CASE_ID,
        actor=sender,
        to=[_CASE_MANAGER_ID],
        id_=offer_id or f"{_CASE_ID}/offers/{kind.name}",
        at=authored_at(),
    )


def _deliver(dl: SqliteDataLayer, kind: _Kind, offer: Any) -> Any:
    return run_in_act(
        kind.use_case(
            dl,
            received_event(offer, receiving_actor_id=dl.actor_id, at=dl),
            **_ports(dl),
        )
    )


def _entries(dl: SqliteDataLayer) -> list[CaseLedgerEntry]:
    entries = [
        entry
        for entry in dl.list_objects("CaseLedgerEntry")
        if isinstance(entry, CaseLedgerEntry)
    ]
    return sorted(entries, key=lambda entry: entry.log_index)


def _is_fan_out(body: dict[str, Any]) -> bool:
    """Whether *body* is the ledger's ``Add`` of one of its entries."""
    carried = body.get("object")
    return (
        body["type"] == "Add"
        and isinstance(carried, dict)
        and carried.get("type") == "CaseLedgerEntry"
    )


def _answers(dl: SqliteDataLayer) -> list[dict[str, Any]]:
    """The queued bodies other than the ledger's fan-out of its entries."""
    return [
        body
        for body in cast(list[dict[str, Any]], queued_bodies(dl))
        if not _is_fan_out(body)
    ]


def _semantic_types(dl: SqliteDataLayer) -> list[str]:
    return [entry.semantic_type for entry in _entries(dl)]


def _listed(dl: SqliteDataLayer, kind: _Kind) -> list[str]:
    case = dl.read_case(_CASE_ID)
    assert case is not None
    return [_as_id(ref) or "" for ref in getattr(case, kind.list_field)]


def _decide(dl: SqliteDataLayer, offer_id: str, *, admit: bool) -> Any:
    if admit:
        return run_in_act(
            SvcAcceptCaseContentOfferUseCase(
                dl,
                AcceptCaseContentOfferTriggerRequest(
                    actor_id=_CASE_MANAGER_ID,
                    case_id=_CASE_ID,
                    offer_id=offer_id,
                ),
                **_ports(dl),
                clock=SystemClock(),
            )
        )
    return run_in_act(
        SvcRejectCaseContentOfferUseCase(
            dl,
            RejectCaseContentOfferTriggerRequest(
                actor_id=_CASE_MANAGER_ID,
                case_id=_CASE_ID,
                offer_id=offer_id,
                reason="Not about this case.",
            ),
            **_ports(dl),
            clock=SystemClock(),
        )
    )


# ---------------------------------------------------------------------------
# The participant's offer triggers (CM-34-001, CM-34-003)
# ---------------------------------------------------------------------------


def _run_offer_trigger(dl: SqliteDataLayer, kind: _Kind, actor_id: str) -> Any:
    if kind.name == "item":
        use_case: Any = SvcOfferVulnerabilityItemToCaseUseCase(
            dl,
            OfferVulnerabilityItemToCaseTriggerRequest(
                actor_id=actor_id,
                case_id=_CASE_ID,
                name="Use after free in the widget renderer",
                ids=[VulnerabilityItemId.cve("CVE-2026-0002")],
            ),
            **_ports(dl),
            clock=SystemClock(),
        )
    else:
        use_case = SvcOfferCaseReferenceToCaseUseCase(
            dl,
            OfferCaseReferenceToCaseTriggerRequest(
                actor_id=actor_id,
                case_id=_CASE_ID,
                url=CaseReferenceLink(href="https://example.org/patches/w"),
                name="Vendor patch",
            ),
            **_ports(dl),
            clock=SystemClock(),
        )
    return run_in_act(use_case)


@pytest.mark.spec("CM-34-001")
@pytest.mark.spec("CM-34-003")
@_kinds
def test_the_offer_trigger_sends_the_add_to_the_case_manager(kind: _Kind):
    """One queued Offer of the Add, to the CASE_MANAGER, targeting the case."""
    dl = _store(_OFFERER_ID)

    _run_offer_trigger(dl, kind, _OFFERER_ID)

    (offer,) = queued_bodies(dl)
    assert offer["type"] == "Offer"
    assert offer["actor"] == _OFFERER_ID
    assert offer["to"] == [_CASE_MANAGER_ID]
    add = offer["object"]
    assert isinstance(add, dict)
    assert add["type"] == "Add"
    assert add["target"] == _CASE_ID
    record = add["object"]
    assert isinstance(record, dict) and record["id"]
    if kind.name == "reference":
        # The reference object, with its id and its url Link (CM-34-003).
        assert record["type"] == "CaseReference"
        assert record["url"]["href"] == "https://example.org/patches/w"
    else:
        assert record["type"] == "VulnerabilityItem"
        assert record["ids"] == [
            {"systemName": "CVE", "text": "CVE-2026-0002"}
        ]
    # The sender changes nothing on its own replica (CM-34-005).
    assert _listed(dl, kind) == []


@pytest.mark.spec("CM-34-009")
@_kinds
def test_an_actor_that_may_not_act_on_the_case_cannot_offer(kind: _Kind):
    """The trigger refuses an invitee that has not joined; nothing is queued."""
    dl = _store(_INVITEE_ID)
    dl.create(make(VultronOrganization, id_=_INVITEE_ID, name="Coordinator"))

    with pytest.raises(VultronValidationError, match="CM-34-009"):
        _run_offer_trigger(dl, kind, _INVITEE_ID)

    assert dl.outbox_list() == []


def test_an_item_offer_must_name_or_identify_its_vulnerability():
    with pytest.raises(ValueError, match="name or at least one"):
        OfferVulnerabilityItemToCaseTriggerRequest(
            actor_id=_OFFERER_ID, case_id=_CASE_ID
        )


# ---------------------------------------------------------------------------
# The CASE_MANAGER's receipt of an offer
# ---------------------------------------------------------------------------


@_kinds
def test_a_fresh_offer_is_recorded_and_held_unanswered(kind: _Kind):
    """The offer is ledgered and waits for the decision (CM-34-010 default)."""
    dl = _store(_CASE_MANAGER_ID)

    result = _deliver(dl, kind, _offer(kind))

    assert result.disposition is HandlerDisposition.APPLIED
    assert _semantic_types(dl) == [kind.offer_type]
    assert _entries(dl)[0].log_object_id == f"{_CASE_ID}/offers/{kind.name}"
    assert _answers(dl) == []
    assert _listed(dl, kind) == []


@pytest.mark.spec("CM-34-009")
@pytest.mark.spec("CM-34-006")
@_kinds
def test_an_offer_from_an_inactive_participant_is_declined(kind: _Kind):
    """A Reject goes to the sender at once, and the case is unchanged."""
    dl = _store(_CASE_MANAGER_ID)
    offer = _offer(kind, sender=_INVITEE_ID)

    _deliver(dl, kind, offer)

    (reject,) = _answers(dl)
    assert reject["type"] == "Reject"
    assert reject["to"] == [_INVITEE_ID]
    assert reject["inReplyTo"] == offer.id_
    assert "CM-34-009" in str(reject["summary"])
    assert _semantic_types(dl) == [kind.offer_type, kind.reject_type]
    assert _listed(dl, kind) == []
    assert dl.read(kind.record().id_) is None


@pytest.mark.spec("CM-34-009")
@_kinds
def test_an_offer_from_a_stranger_is_refused_unrecorded(kind: _Kind):
    """A sender the case does not list is refused by the sender guard."""
    dl = _store(_CASE_MANAGER_ID)

    result = _deliver(dl, kind, _offer(kind, sender=_STRANGER_ID))

    assert result.disposition is HandlerDisposition.REFUSED
    assert _semantic_types(dl) == []
    assert _answers(dl) == []
    assert _listed(dl, kind) == []


@_kinds
def test_an_offer_of_a_record_the_case_lists_is_skipped(kind: _Kind):
    """A second offer of an admitted record changes and records nothing."""
    dl = _store(_CASE_MANAGER_ID)
    first = _offer(kind)
    _deliver(dl, kind, first)
    _decide(dl, first.id_, admit=True)
    recorded = _semantic_types(dl)

    result = _deliver(
        dl, kind, _offer(kind, offer_id=f"{_CASE_ID}/offers/again")
    )

    assert result.disposition is HandlerDisposition.SKIPPED
    assert _semantic_types(dl) == recorded


# ---------------------------------------------------------------------------
# The CASE_MANAGER's decision (CM-34-004, CM-34-005, CM-34-006)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CM-34-004")
@pytest.mark.spec("CM-34-005")
@_kinds
def test_an_admitted_offer_is_accepted_applied_and_ledgered(kind: _Kind):
    """Accept to the sender; the change is its own entry after the offer's."""
    dl = _store(_CASE_MANAGER_ID)
    offer = _offer(kind)
    _deliver(dl, kind, offer)

    _decide(dl, offer.id_, admit=True)

    (accept,) = _answers(dl)
    assert accept["type"] == "Accept"
    assert accept["to"] == [_OFFERER_ID]
    assert accept["inReplyTo"] == offer.id_
    assert accept["object"]["id"] == offer.id_
    assert _semantic_types(dl) == [
        kind.offer_type,
        kind.accept_type,
        kind.change_type,
    ]
    change = _entries(dl)[-1].payload_snapshot
    assert change["type"] == "Add"
    assert change["actor"] == _CASE_MANAGER_ID
    assert change["target"] == _CASE_ID
    assert change["object"]["id"] == kind.record().id_
    assert _listed(dl, kind) == [kind.record().id_]
    stored = dl.read(kind.record().id_)
    assert stored is not None and stored.type_ == kind.record().type_


@pytest.mark.spec("CM-34-004")
@pytest.mark.spec("CM-34-006")
@_kinds
def test_a_declined_offer_is_rejected_and_changes_nothing(kind: _Kind):
    """Reject to the sender with the reason; no change entry follows."""
    dl = _store(_CASE_MANAGER_ID)
    offer = _offer(kind)
    _deliver(dl, kind, offer)

    _decide(dl, offer.id_, admit=False)

    (reject,) = _answers(dl)
    assert reject["type"] == "Reject"
    assert reject["to"] == [_OFFERER_ID]
    assert reject["inReplyTo"] == offer.id_
    assert reject["summary"] == "Not about this case."
    assert _semantic_types(dl) == [kind.offer_type, kind.reject_type]
    assert _listed(dl, kind) == []
    assert dl.read(kind.record().id_) is None


@pytest.mark.parametrize("first_admit", [True, False])
@pytest.mark.parametrize("then_admit", [True, False])
@_kinds
def test_an_answered_offer_is_not_decided_again(
    kind: _Kind, first_admit: bool, then_admit: bool
):
    dl = _store(_CASE_MANAGER_ID)
    offer = _offer(kind)
    _deliver(dl, kind, offer)
    _decide(dl, offer.id_, admit=first_admit)
    recorded = _semantic_types(dl)
    queued = _answers(dl)

    with pytest.raises(VultronInvalidStateTransitionError, match="once"):
        _decide(dl, offer.id_, admit=then_admit)

    assert _semantic_types(dl) == recorded
    assert _answers(dl) == queued


@_kinds
def test_an_auto_declined_offer_is_not_decided_again(kind: _Kind):
    dl = _store(_CASE_MANAGER_ID)
    offer = _offer(kind, sender=_INVITEE_ID)
    _deliver(dl, kind, offer)

    with pytest.raises(VultronInvalidStateTransitionError):
        _decide(dl, offer.id_, admit=True)

    assert _listed(dl, kind) == []


@pytest.mark.parametrize("admit", [True, False])
def test_an_offer_the_ledger_does_not_hold_cannot_be_decided(admit: bool):
    dl = _store(_CASE_MANAGER_ID)

    with pytest.raises(VultronNotFoundError):
        _decide(dl, f"{_CASE_ID}/offers/never", admit=admit)


@pytest.mark.parametrize("admit", [True, False])
@_kinds
def test_only_the_case_manager_decides_an_offer(kind: _Kind, admit: bool):
    dl = _store(_OFFERER_ID)
    use_case_class = (
        SvcAcceptCaseContentOfferUseCase
        if admit
        else SvcRejectCaseContentOfferUseCase
    )
    request_class = (
        AcceptCaseContentOfferTriggerRequest
        if admit
        else RejectCaseContentOfferTriggerRequest
    )

    with pytest.raises(VultronValidationError, match="CASE_MANAGER"):
        run_in_act(
            use_case_class(
                dl,
                request_class(
                    actor_id=_OFFERER_ID,
                    case_id=_CASE_ID,
                    offer_id=f"{_CASE_ID}/offers/{kind.name}",
                ),
                **_ports(dl),
                clock=SystemClock(),
            )
        )


# ---------------------------------------------------------------------------
# The offerer's receipt of the answer (CM-34-004)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "build", "use_case"),
    [
        (
            _KINDS[0],
            accept_case_content_offer_activity,
            AcceptVulnerabilityItemOfferReceivedUseCase,
        ),
        (
            _KINDS[1],
            reject_case_content_offer_activity,
            RejectCaseReferenceOfferReceivedUseCase,
        ),
    ],
    ids=["accept-item", "reject-reference"],
)
@pytest.mark.parametrize("sender", [_CASE_MANAGER_ID, _OWNER_ID])
def test_the_offerer_archives_the_case_managers_answer_only(
    kind: _Kind, build: Callable[..., Any], use_case: type, sender: str
):
    """Only the CASE_MANAGER answers; the answer changes nothing itself."""
    dl = _store(_OFFERER_ID)
    extra = (
        {"summary": "No."}
        if build is reject_case_content_offer_activity
        else {}
    )
    answer = build(
        _offer(kind),
        context=_CASE_ID,
        actor=sender,
        to=[_OFFERER_ID],
        at=authored_at(),
        **extra,
    )

    result = run_in_act(
        use_case(
            dl,
            received_event(answer, receiving_actor_id=_OFFERER_ID, at=dl),
            **_ports(dl),
        )
    )

    expected = (
        HandlerDisposition.APPLIED
        if sender == _CASE_MANAGER_ID
        else HandlerDisposition.REFUSED
    )
    assert result.disposition is expected
    assert _semantic_types(dl) == []
    assert _listed(dl, kind) == []
