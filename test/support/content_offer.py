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
"""Shared set-up for the content-offer tests (CM-34).

A store holding a case with its CASE_MANAGER, its Case Owner, an active
participant (the offerer) and an invitee that has not joined, and the steps
the tests drive: a participant's offer trigger, the offer's delivery to the
CASE_MANAGER, and the CASE_MANAGER's decision.  Every kind of new content
runs through the same steps (:data:`KINDS`); an item update
(:data:`ITEM_UPDATE`) runs through them too, against an item the case holds
(:func:`seed_held_item`).
"""

import json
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
from test.support.signing import resigned
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.call_out.bundles.case_content_offer import (
    CaseContentOfferCallOutBundle,
)
from vultron.core.models._helpers import _as_id
from vultron.core.models.actor import VultronOrganization, VultronService
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_reference import (
    CaseReference,
    CaseReferenceLink,
    CaseReferenceVisibility,
)
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.dimensions import PxaDimension
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.use_case_result import ActivityResult, HandlerResult
from vultron.core.models.vulnerability_item import (
    NoteCategory,
    VulnerabilityItem,
    VulnerabilityItemId,
    VulnerabilityItemNote,
)
from vultron.core.services.case_content import attach_case_content
from vultron.core.states.cs import CS_pxa
from vultron.core.use_cases.received.case import (
    OfferCaseReferenceToCaseReceivedUseCase,
    OfferVulnerabilityItemToCaseReceivedUseCase,
    OfferVulnerabilityItemUpdateReceivedUseCase,
)
from vultron.core.use_cases.triggers._base.activity import (
    SvcActivityTriggerBase,
)
from vultron.core.use_cases.triggers.case import (
    SvcAcceptCaseContentOfferUseCase,
    SvcOfferCaseReferenceToCaseUseCase,
    SvcOfferVulnerabilityItemToCaseUseCase,
    SvcOfferVulnerabilityItemUpdateUseCase,
    SvcRejectCaseContentOfferUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptCaseContentOfferTriggerRequest,
    OfferCaseReferenceToCaseTriggerRequest,
    OfferVulnerabilityItemToCaseTriggerRequest,
    OfferVulnerabilityItemUpdateTriggerRequest,
    RejectCaseContentOfferTriggerRequest,
)
from vultron.wire.as2.factories import (
    offer_case_reference_to_case_activity,
    offer_vulnerability_item_to_case_activity,
    offer_vulnerability_item_update_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Offer
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

CASE_ID = "https://example.org/cases/content-offer"
CASE_MANAGER_ID = "https://example.org/actors/case-actor"
OWNER_ID = "https://example.org/actors/vendor"
OFFERER_ID = "https://example.org/actors/finder"
INVITEE_ID = "https://example.org/actors/coordinator"
STRANGER_ID = "https://example.org/actors/stranger"


@dataclass(frozen=True)
class OfferKind:
    """One kind of content offer, as a test drives it."""

    name: str
    record: Callable[[], VulnerabilityItem | CaseReference]
    build_offer: Callable[..., as_Offer]
    use_case: type
    list_field: str
    offer_type: str
    change_type: str
    accept_type: str
    reject_type: str


def _item() -> VulnerabilityItem:
    return make(
        VulnerabilityItem,
        id_=f"{CASE_ID}/items/offered",
        name="Use after free in the widget renderer",
        ids=[VulnerabilityItemId.cve("CVE-2026-0002")],
        context=CASE_ID,
    )


def _reference() -> CaseReference:
    return make(
        CaseReference,
        id_=f"{CASE_ID}/references/offered",
        url=CaseReferenceLink(href="https://example.org/patches/widget"),
        name="Vendor patch",
        visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
        context=CASE_ID,
    )


KINDS = [
    OfferKind(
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
    OfferKind(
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

each_kind = pytest.mark.parametrize("kind", KINDS, ids=lambda k: k.name)

#: The id of the item :func:`seed_held_item` gives the case.
HELD_ITEM_ID = f"{CASE_ID}/items/held"

#: The held item's one identifier and one note.
HELD_ID = VulnerabilityItemId(system_name="VINCE", identifier="VU#100001")
HELD_NOTE = VulnerabilityItemNote(
    category=NoteCategory.DESCRIPTION, content="The parser overflows."
)

#: Identifiers an update adds.
CVE_ID = VulnerabilityItemId.cve("CVE-2026-0002")
ADVISORY_ID = VulnerabilityItemId(
    system_name="GHSA", identifier="GHSA-w1dg-7x2p-q9rv"
)


def held_item() -> VulnerabilityItem:
    """The item the case holds: a name, one identifier and one note."""
    return make(
        VulnerabilityItem,
        id_=HELD_ITEM_ID,
        name="Overflow in the widget parser",
        ids=[HELD_ID],
        vul_notes=[HELD_NOTE],
        context=CASE_ID,
    )


def seed_held_item(dl: SqliteDataLayer) -> VulnerabilityItem:
    """Store :func:`held_item` and list it on the case."""
    case = dl.read_case(CASE_ID)
    assert case is not None
    item = held_item()
    attach_case_content(dl, case, "vulnerability_items", item)
    return item


def seed_inline_item(dl: SqliteDataLayer) -> VulnerabilityItem:
    """List :func:`held_item` inline on the case, with no record of its own.

    The shape of a replica seeded from an ``Announce``, which keeps the
    case's items inside the case.
    """
    case = dl.read_case(CASE_ID)
    assert case is not None
    item = held_item()
    case.vulnerability_items = [item]
    dl.save(case)
    return item


def listed_items(dl: SqliteDataLayer) -> list[Any]:
    """The case's item list as stored: ids, or inline items."""
    case = dl.read_case(CASE_ID)
    assert case is not None
    return list(case.vulnerability_items)


def item_update(
    item_id: str = HELD_ITEM_ID, **fields: Any
) -> VulnerabilityItem:
    """An update of *item_id*: its id and only *fields* (CM-34-007)."""
    at = authored_at()
    return VulnerabilityItem.model_validate(
        {"id_": item_id, "published": at, "updated": at, **fields}
    )


def _default_update() -> VulnerabilityItem:
    return item_update(
        name="Use after free in the widget parser", ids=[CVE_ID]
    )


#: An update of the item the case holds (CM-34-002).  ``record`` is the
#: update the offer carries; ``list_field`` names the list that holds it.
ITEM_UPDATE = OfferKind(
    name="item-update",
    record=_default_update,
    build_offer=offer_vulnerability_item_update_activity,
    use_case=OfferVulnerabilityItemUpdateReceivedUseCase,
    list_field="vulnerability_items",
    offer_type="offer_vulnerability_item_update",
    change_type="update_vulnerability_item",
    accept_type="accept_vulnerability_item_update_offer",
    reject_type="reject_vulnerability_item_update_offer",
)

#: Every kind of offer, new content and an item update.
ALL_KINDS = [*KINDS, ITEM_UPDATE]


def update_offer_of(
    update: VulnerabilityItem | None = None,
    *,
    sender: str = OFFERER_ID,
    offer_id: str = "",
) -> as_Offer:
    """An offer of *update* (default: a new name and a CVE ID)."""
    return offer_vulnerability_item_update_activity(
        update if update is not None else _default_update(),
        target=CASE_ID,
        actor=sender,
        to=[CASE_MANAGER_ID],
        id_=offer_id or f"{CASE_ID}/offers/{ITEM_UPDATE.name}",
        at=authored_at(),
    )


def stored_item(
    dl: SqliteDataLayer, item_id: str = HELD_ITEM_ID
) -> VulnerabilityItem:
    """The item *dl* holds under *item_id*."""
    item = dl.read(item_id)
    assert isinstance(item, VulnerabilityItem)
    return item


def store(actor_id: str) -> SqliteDataLayer:
    """A store for *actor_id*: the case, its CASE_MANAGER, its Case Owner,
    an active participant (the offerer) and an invitee that has not joined.
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
    case = make(
        as_VulnerabilityCase,
        id_=CASE_ID,
        name="Content offer",
        attributed_to=OWNER_ID,
    )
    seed_case_manager_participant(dl, case, CASE_MANAGER_ID)
    seed_case_owner_participant(dl, case, OWNER_ID)
    seed_case_participant(dl, case, OFFERER_ID)
    seed_inert_invitee(dl, case, INVITEE_ID)
    dl.create(case)
    dl.create(make(VultronService, id_=CASE_MANAGER_ID, name="Case Actor"))
    dl.create(make(VultronOrganization, id_=OFFERER_ID, name="Finder"))
    return dl


def record_reported_pxa(
    dl: SqliteDataLayer, pxa: CS_pxa, actor_id: str = OFFERER_ID
) -> None:
    """Record, in *dl*, a status of *actor_id* that reports *pxa*.

    The status is appended to the participant record the case lists for
    *actor_id*, as an admitted status would be, so a reference *actor_id*
    offers is judged against it (CM-34-016, CM-34-017).
    """
    case = dl.read_case(CASE_ID)
    assert case is not None
    record = dl.read(case.actor_participant_index[actor_id])
    assert isinstance(record, CaseParticipant)
    record.add_participant_status(
        make(
            ParticipantStatus,
            id_=f"{record.id_}/statuses/{pxa.name}",
            context=CASE_ID,
            attributed_to=actor_id,
            case_status=make(
                CaseStatus, context=CASE_ID, pxa=PxaDimension(state=pxa)
            ),
        )
    )
    dl.save(record)


def ports(dl: SqliteDataLayer) -> dict[str, Any]:
    return {
        "wire_render_port": As2WireRenderAdapter(),
        "sync_port": SyncActivityAdapter(dl),
        "trigger_activity": TriggerActivityAdapter(dl),
    }


def offer_of(
    kind: OfferKind,
    sender: str = OFFERER_ID,
    offer_id: str = "",
    *,
    record: VulnerabilityItem | CaseReference | None = None,
) -> as_Offer:
    """An offer of *record* (default: the kind's own record)."""
    if kind is ITEM_UPDATE:
        return update_offer_of(sender=sender, offer_id=offer_id)
    return kind.build_offer(
        record if record is not None else kind.record(),
        target=CASE_ID,
        actor=sender,
        to=[CASE_MANAGER_ID],
        id_=offer_id or f"{CASE_ID}/offers/{kind.name}",
        at=authored_at(),
    )


def deliver(
    dl: SqliteDataLayer,
    kind: OfferKind,
    offer: as_Offer,
    *,
    alter_record: Callable[[dict[str, Any]], None] | None = None,
    call_out: CaseContentOfferCallOutBundle | None = None,
) -> HandlerResult:
    """Deliver *offer* to *dl*'s inbox; *alter_record* edits its record.

    The edit changes the body the offer arrived as, so its author signs it
    again, as a sender's own body would be.  *call_out*, when given, is the
    CASE_MANAGER's admission policy (CM-34-010).
    """
    event = received_event(offer, receiving_actor_id=dl.actor_id, at=dl)
    if alter_record is not None:
        body = resigned(
            event.received_body(),
            alter=lambda copy: alter_record(copy["object"]["object"]),
        )
        event = event.model_copy(
            update={"received_evidence": json.dumps(body)}
        )
    policy = {} if call_out is None else {"call_out": call_out}
    return run_in_act(kind.use_case(dl, event, **ports(dl), **policy))


def entries(dl: SqliteDataLayer) -> list[CaseLedgerEntry]:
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


def answers(dl: SqliteDataLayer) -> list[dict[str, Any]]:
    """The queued bodies other than the ledger's fan-out of its entries."""
    return [
        body
        for body in cast(list[dict[str, Any]], queued_bodies(dl))
        if not _is_fan_out(body)
    ]


def semantic_types(dl: SqliteDataLayer) -> list[str]:
    return [entry.semantic_type for entry in entries(dl)]


def listed(dl: SqliteDataLayer, kind: OfferKind) -> list[str]:
    case = dl.read_case(CASE_ID)
    assert case is not None
    return [_as_id(ref) or "" for ref in getattr(case, kind.list_field)]


def decide(
    dl: SqliteDataLayer,
    offer_id: str,
    *,
    admit: bool,
    reason: str | None = "Not about this case.",
) -> ActivityResult:
    if admit:
        return run_in_act(
            SvcAcceptCaseContentOfferUseCase(
                dl,
                AcceptCaseContentOfferTriggerRequest(
                    actor_id=CASE_MANAGER_ID,
                    case_id=CASE_ID,
                    offer_id=offer_id,
                ),
                **ports(dl),
                clock=SystemClock(),
            )
        )
    return run_in_act(
        SvcRejectCaseContentOfferUseCase(
            dl,
            RejectCaseContentOfferTriggerRequest(
                actor_id=CASE_MANAGER_ID,
                case_id=CASE_ID,
                offer_id=offer_id,
                reason=reason,
            ),
            **ports(dl),
            clock=SystemClock(),
        )
    )


def run_offer_trigger(
    dl: SqliteDataLayer, kind: OfferKind, actor_id: str, **reference: Any
) -> ActivityResult:
    """Run *kind*'s offer trigger as *actor_id*; *reference* overrides a
    reference offer's request fields, such as its visibility."""
    if kind is ITEM_UPDATE:
        use_case: SvcActivityTriggerBase = (
            SvcOfferVulnerabilityItemUpdateUseCase(
                dl,
                OfferVulnerabilityItemUpdateTriggerRequest(
                    actor_id=actor_id,
                    case_id=CASE_ID,
                    item_id=HELD_ITEM_ID,
                    ids=[CVE_ID],
                ),
                **ports(dl),
                clock=SystemClock(),
            )
        )
    elif kind.name == "item":
        use_case = SvcOfferVulnerabilityItemToCaseUseCase(
            dl,
            OfferVulnerabilityItemToCaseTriggerRequest(
                actor_id=actor_id,
                case_id=CASE_ID,
                name="Use after free in the widget renderer",
                ids=[VulnerabilityItemId.cve("CVE-2026-0002")],
            ),
            **ports(dl),
            clock=SystemClock(),
        )
    else:
        use_case = SvcOfferCaseReferenceToCaseUseCase(
            dl,
            OfferCaseReferenceToCaseTriggerRequest.model_validate(
                {
                    "actor_id": actor_id,
                    "case_id": CASE_ID,
                    "url": CaseReferenceLink(
                        href="https://example.org/patches/w"
                    ),
                    "name": "Vendor patch",
                    "visibility": "public_not_disclosing",
                    **reference,
                }
            ),
            **ports(dl),
            clock=SystemClock(),
        )
    return run_in_act(use_case)


__all__ = [
    "ADVISORY_ID",
    "ALL_KINDS",
    "CASE_ID",
    "CVE_ID",
    "HELD_ID",
    "HELD_ITEM_ID",
    "HELD_NOTE",
    "ITEM_UPDATE",
    "CASE_MANAGER_ID",
    "INVITEE_ID",
    "KINDS",
    "OFFERER_ID",
    "OWNER_ID",
    "OfferKind",
    "STRANGER_ID",
    "answers",
    "decide",
    "deliver",
    "each_kind",
    "entries",
    "held_item",
    "item_update",
    "listed",
    "offer_of",
    "ports",
    "record_reported_pxa",
    "run_offer_trigger",
    "listed_items",
    "seed_held_item",
    "seed_inline_item",
    "semantic_types",
    "store",
    "stored_item",
    "update_offer_of",
]
