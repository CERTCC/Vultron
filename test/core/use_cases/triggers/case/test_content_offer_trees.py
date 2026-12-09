#!/usr/bin/env python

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
"""The content, product and participant-move triggers read no store before
their trees run (BT-25-009).

Each trigger's use case only copies its request and builds its tree: the
actor, the case and every admission check are lookup nodes at the front of
the tree, ahead of the case clock decisions, and a miss keeps the trigger's
own not-found or refused result.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, NoReturn, cast

import py_trees
import pytest

from test.support.act_runner import run_in_act
from test.support.content_offer import (
    CASE_ID,
    CVE_ID,
    HELD_ITEM_ID,
    OFFERER_ID,
)
from test.support.objects import make
from test.support.products import PRODUCT_ID, VENDOR_RECORD
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.behaviors.act_key_scope import unscoped
from vultron.core.behaviors.case.nodes.content_offer_lookups import (
    BuildItemUpdateOfferNode,
    BuildOfferedItemNode,
    BuildOfferedReferenceNode,
    FindOpenContentOfferNode,
    RequireActiveOffererNode,
    RequireAdmissibleContentOfferNode,
)
from vultron.core.behaviors.case.nodes.product_offer_lookups import (
    BuildOfferedProductNode,
    BuildProductUpdateOfferNode,
    RequireCombinableOfferedProductNode,
    RequireCombinableProductUpdateNode,
    RequireVendorRecordNode,
)
from vultron.core.behaviors.case.nodes.product_status_lookup import (
    RequireAdmissibleProductStatusNode,
)
from vultron.core.behaviors.trigger_lookups import (
    RequireExecutingActorNode,
    RequireExecutingActorRoleNode,
    RequireTriggerCaseNode,
)
from vultron.core.models.actor import VultronOrganization
from vultron.core.models.case_reference import (
    CaseReferenceLink,
    CaseReferenceVisibility,
)
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.core.use_cases.triggers._base import SvcActivityTriggerBase
from vultron.core.use_cases.triggers.case import (
    SvcAcceptCaseContentOfferUseCase,
    SvcAddProductStatusUseCase,
    SvcOfferCaseReferenceToCaseUseCase,
    SvcOfferProductToParticipantUseCase,
    SvcOfferProductUpdateUseCase,
    SvcOfferVulnerabilityItemToCaseUseCase,
    SvcOfferVulnerabilityItemUpdateUseCase,
    SvcReinstateParticipantUseCase,
    SvcRejectCaseContentOfferUseCase,
    SvcRemoveParticipantUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptCaseContentOfferTriggerRequest,
    AddProductStatusTriggerRequest,
    OfferCaseReferenceToCaseTriggerRequest,
    OfferProductToParticipantTriggerRequest,
    OfferProductUpdateTriggerRequest,
    OfferVulnerabilityItemToCaseTriggerRequest,
    OfferVulnerabilityItemUpdateTriggerRequest,
    ReinstateParticipantTriggerRequest,
    RejectCaseContentOfferTriggerRequest,
    RemoveParticipantTriggerRequest,
)
from vultron.errors import VultronNotFoundError, VultronWiringError

_OFFER_ID = f"{CASE_ID}/offers/item"
_MOVED_ID = "https://example.org/actors/moved"


def _requests(actor_id: str, case_id: str) -> dict[str, tuple[type, Any]]:
    """Each trigger, with a request whose shape it takes."""
    return {
        "offer-item": (
            SvcOfferVulnerabilityItemToCaseUseCase,
            OfferVulnerabilityItemToCaseTriggerRequest(
                actor_id=actor_id,
                case_id=case_id,
                name="Use after free",
                ids=[CVE_ID],
            ),
        ),
        "offer-reference": (
            SvcOfferCaseReferenceToCaseUseCase,
            OfferCaseReferenceToCaseTriggerRequest(
                actor_id=actor_id,
                case_id=case_id,
                url=CaseReferenceLink(href="https://example.org/patches/w"),
                visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
            ),
        ),
        "offer-item-update": (
            SvcOfferVulnerabilityItemUpdateUseCase,
            OfferVulnerabilityItemUpdateTriggerRequest(
                actor_id=actor_id,
                case_id=case_id,
                item_id=HELD_ITEM_ID,
                ids=[CVE_ID],
            ),
        ),
        "offer-product": (
            SvcOfferProductToParticipantUseCase,
            OfferProductToParticipantTriggerRequest(
                actor_id=actor_id,
                case_id=case_id,
                participant_id=VENDOR_RECORD,
                name="Widget 2.1",
            ),
        ),
        "offer-product-update": (
            SvcOfferProductUpdateUseCase,
            OfferProductUpdateTriggerRequest(
                actor_id=actor_id,
                case_id=case_id,
                product_id=PRODUCT_ID,
                name="Widget 2.2",
            ),
        ),
        "accept-offer": (
            SvcAcceptCaseContentOfferUseCase,
            AcceptCaseContentOfferTriggerRequest(
                actor_id=actor_id, case_id=case_id, offer_id=_OFFER_ID
            ),
        ),
        "reject-offer": (
            SvcRejectCaseContentOfferUseCase,
            RejectCaseContentOfferTriggerRequest(
                actor_id=actor_id, case_id=case_id, offer_id=_OFFER_ID
            ),
        ),
        "add-product-status": (
            SvcAddProductStatusUseCase,
            AddProductStatusTriggerRequest.model_validate(
                {
                    "actor_id": actor_id,
                    "case_id": case_id,
                    "participant_id": VENDOR_RECORD,
                    "product_id": PRODUCT_ID,
                    "vulnerability_item_id": HELD_ITEM_ID,
                    "product_status": ["known_affected"],
                }
            ),
        ),
        "remove-participant": (
            SvcRemoveParticipantUseCase,
            RemoveParticipantTriggerRequest(
                actor_id=actor_id,
                case_id=case_id,
                participant_actor_id=_MOVED_ID,
            ),
        ),
        "reinstate-participant": (
            SvcReinstateParticipantUseCase,
            ReinstateParticipantTriggerRequest(
                actor_id=actor_id,
                case_id=case_id,
                participant_actor_id=_MOVED_ID,
            ),
        ),
    }


_TRIGGERS = list(_requests(OFFERER_ID, CASE_ID))

#: The lookups each trigger's tree runs, in order, after the actor and the
#: case lookups.
_ADMISSION_LOOKUPS: dict[str, list[type]] = {
    "offer-item": [RequireActiveOffererNode, BuildOfferedItemNode],
    "offer-reference": [RequireActiveOffererNode, BuildOfferedReferenceNode],
    "offer-item-update": [RequireActiveOffererNode, BuildItemUpdateOfferNode],
    "offer-product": [
        RequireActiveOffererNode,
        RequireVendorRecordNode,
        BuildOfferedProductNode,
        RequireCombinableOfferedProductNode,
    ],
    "offer-product-update": [
        RequireActiveOffererNode,
        BuildProductUpdateOfferNode,
        RequireCombinableProductUpdateNode,
    ],
    "accept-offer": [
        RequireExecutingActorRoleNode,
        FindOpenContentOfferNode,
        RequireAdmissibleContentOfferNode,
    ],
    "reject-offer": [RequireExecutingActorRoleNode, FindOpenContentOfferNode],
    "add-product-status": [RequireAdmissibleProductStatusNode],
    "remove-participant": [],
    "reinstate-participant": [],
}


class _UnreadableStore:
    """A store any use of which fails the test: the use case only holds it."""

    def __getattr__(self, name: str) -> NoReturn:
        raise AssertionError(f"the use case read the store: .{name}")


def _use_case(
    trigger: str,
    dl: object,
    actor_id: str = OFFERER_ID,
    case_id: str = CASE_ID,
) -> SvcActivityTriggerBase:
    use_case_class, request = _requests(actor_id, case_id)[trigger]
    trigger_port: object = (
        TriggerActivityAdapter(dl)
        if isinstance(dl, SqliteDataLayer)
        else object()
    )
    return use_case_class(
        dl,
        request,
        trigger_activity=trigger_port,
        clock=SystemClock(),
        **use_case_ports(cast(CaseOutboxPersistence, dl)),
    )


def _built_tree(
    use_case: SvcActivityTriggerBase,
) -> py_trees.behaviour.Behaviour:
    """The tree *use_case* runs, set up as ``execute()`` sets it up."""
    use_case._at = datetime(2026, 12, 4, tzinfo=UTC)
    use_case._captured = {}
    use_case._result_out = {}
    use_case._prepare()
    use_case._factory = use_case._trigger_activity  # type: ignore[assignment]
    return use_case._composed_tree()


@pytest.mark.spec("BT-25-009")
@pytest.mark.parametrize("trigger", _TRIGGERS)
def test_the_use_case_reads_no_store_to_build_its_tree(trigger: str) -> None:
    """``_prepare()`` copies the request; the tree finds everything else."""
    _built_tree(_use_case(trigger, _UnreadableStore()))


@pytest.mark.spec("BT-25-009", "BT-15-003")
@pytest.mark.parametrize("trigger", _TRIGGERS)
def test_every_admission_check_is_a_lookup_ahead_of_the_clock_decisions(
    trigger: str,
) -> None:
    """The actor, the case, then the trigger's own checks, in order, all
    before the case clock decisions, so a refused request changes nothing."""
    root = _built_tree(_use_case(trigger, _UnreadableStore()))

    *lookups, rest = root.children
    assert [type(unscoped(node)) for node in lookups] == [
        RequireExecutingActorNode,
        RequireTriggerCaseNode,
        *_ADMISSION_LOOKUPS[trigger],
    ]
    assert rest.name.startswith("CaseClockDecisionsThen")


def _store_without_the_case() -> SqliteDataLayer:
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=OFFERER_ID)
    dl.create(make(VultronOrganization, id_=OFFERER_ID, name="Finder"))
    return dl


@pytest.mark.spec("BT-25-009")
@pytest.mark.parametrize("trigger", _TRIGGERS)
def test_an_unknown_actor_is_not_found_and_nothing_is_queued(
    trigger: str,
) -> None:
    dl = _store_without_the_case()
    stranger = "https://example.org/actors/stranger"

    with pytest.raises(VultronNotFoundError, match="Actor"):
        run_in_act(_use_case(trigger, dl, actor_id=stranger))

    assert dl.outbox_list() == []


@pytest.mark.spec("BT-25-009")
@pytest.mark.parametrize("trigger", _TRIGGERS)
def test_an_unknown_case_is_not_found_and_nothing_is_queued(
    trigger: str,
) -> None:
    dl = _store_without_the_case()

    with pytest.raises(VultronNotFoundError, match="VulnerabilityCase"):
        run_in_act(_use_case(trigger, dl))

    assert dl.outbox_list() == []


_FIELDS: list[tuple[Callable[[], Any], dict[str, object]]] = [
    (
        lambda: OfferProductUpdateTriggerRequest(
            actor_id=OFFERER_ID,
            case_id=CASE_ID,
            product_id=PRODUCT_ID,
            beginning_product_reference=PRODUCT_ID,
        ),
        {"name": None, "beginning_product_reference": PRODUCT_ID},
    ),
    (
        lambda: OfferVulnerabilityItemUpdateTriggerRequest(
            actor_id=OFFERER_ID,
            case_id=CASE_ID,
            item_id=HELD_ITEM_ID,
            name="Renamed",
        ),
        {"name": "Renamed", "ids": [], "vul_notes": []},
    ),
]


@pytest.mark.spec("CM-34-007", "CM-36-007")
@pytest.mark.parametrize(("request_of", "expected"), _FIELDS)
def test_an_update_request_offers_only_the_fields_it_supplies(
    request_of: Callable[[], Any], expected: dict[str, object]
) -> None:
    """The seeded ``/offered_fields`` name nothing the request left out."""
    assert request_of().offered_fields == expected


@pytest.mark.parametrize(
    ("trigger", "read"),
    [
        ("offer-item", "_offered_record"),
        ("accept-offer", "_recorded_offer"),
    ],
)
def test_a_result_read_with_nothing_found_is_a_wiring_fault(
    trigger: str, read: str
) -> None:
    """Only a run whose tree found the record or offer reads it."""
    use_case = _use_case(trigger, _UnreadableStore())
    _built_tree(use_case)

    with pytest.raises(VultronWiringError, match="the tree"):
        getattr(use_case, read)()
