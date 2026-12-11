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
"""The content offer routes pass on what a body states.

An update changes only the fields its sender supplies, so a field the body
leaves to its default must not reach the trigger request as one it set
(CM-36-007).  A reference offer passes on its visibility (CM-05-028).
"""

from typing import Any, cast

import pytest
from fastapi import BackgroundTasks, HTTPException, status

from test.support.content_offer import (
    KINDS,
    OFFERER_ID,
    run_offer_trigger,
    store,
)
from vultron.adapters.driving.fastapi.errors import domain_error_translation
from vultron.adapters.driving.fastapi.routers import trigger_content_offer
from vultron.adapters.driving.fastapi.routers.trigger_content_offer import (
    _supplied,
)
from vultron.core.models.case_reference import (
    CVE_REFERENCE_TAG_RELS,
    CaseReferenceLink,
    CaseReferenceVisibility,
)
from vultron.core.ports.datalayer import DataLayer
from vultron.core.ports.trigger_dispatcher import TriggerDispatcher
from vultron.core.use_cases.triggers.request_bodies import (
    OfferCaseReferenceToCaseRequest,
    OfferProductUpdateRequest,
)
from vultron.core.use_cases.triggers.requests import (
    OfferCaseReferenceToCaseTriggerRequest,
    OfferProductUpdateTriggerRequest,
)

_ACTOR = "https://example.org/actors/vendor"
_CASE = "https://example.org/cases/c1"
_PRODUCT = f"{_CASE}/participants/vendor/products/1"


@pytest.mark.spec("CM-36-007")
def test_an_update_body_passes_on_only_the_fields_it_sets() -> None:
    body = OfferProductUpdateRequest.model_validate(
        {
            "case_id": _CASE,
            "product_id": _PRODUCT,
            "product_identification_helper": {
                "purls": ["pkg:generic/example/widget@2.4.1"]
            },
        }
    )

    request = OfferProductUpdateTriggerRequest.model_validate(
        _supplied(body, _ACTOR)
    )

    assert request.actor_id == _ACTOR
    assert request.model_fields_set == {
        "actor_id",
        "case_id",
        "product_id",
        "product_identification_helper",
    }
    assert request.product_identification_helper == (
        body.product_identification_helper
    )


@pytest.mark.spec("CM-05-028")
@pytest.mark.parametrize("visibility", list(CaseReferenceVisibility), ids=str)
def test_the_reference_route_passes_on_the_visibility(
    monkeypatch: pytest.MonkeyPatch, visibility: CaseReferenceVisibility
) -> None:
    """The route hands the trigger the visibility its body states (ADR-0228)."""
    captured: list[object] = []

    def _run_trigger(request: object, **_: object) -> None:
        captured.append(request)

    monkeypatch.setattr(trigger_content_offer, "run_trigger", _run_trigger)
    body = OfferCaseReferenceToCaseRequest.model_validate(
        {
            "case_id": _CASE,
            "url": {"href": "https://example.org/advisories/a1"},
            "visibility": visibility.value,
        }
    )

    trigger_content_offer.trigger_offer_case_reference_to_case(
        _ACTOR,
        body,
        cast(BackgroundTasks, None),
        dispatcher=cast(TriggerDispatcher, None),
        actor_dl=cast(DataLayer, None),
    )

    (request,) = captured
    assert isinstance(request, OfferCaseReferenceToCaseTriggerRequest)
    assert request.visibility is visibility
    assert request.offered_fields["visibility"] is visibility


@pytest.mark.spec("CM-34-015")
@pytest.mark.spec("CM-34-016")
def test_the_reference_trigger_answers_an_ambiguous_reference_422() -> None:
    """A ``public_not_disclosing`` reference tagged ``exploit`` cannot be
    built, so the trigger's refusal is answered 422 with the reason, and
    nothing is queued."""
    (reference_kind,) = [kind for kind in KINDS if kind.name == "reference"]
    dl = store(OFFERER_ID)

    with pytest.raises(HTTPException) as raised, domain_error_translation():
        run_offer_trigger(
            dl,
            reference_kind,
            OFFERER_ID,
            visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
            url=CaseReferenceLink(
                href="https://example.org/exploits/w",
                rel=[CVE_REFERENCE_TAG_RELS["exploit"]],
            ),
        )

    assert raised.value.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    message = cast(dict[str, Any], raised.value.detail)["message"]
    assert "mark it 'public_disclosing'" in message
    assert "drop the 'exploit' tag" in message
    assert dl.outbox_list() == []


_PUBLISHER = "https://vendor.example/actors/vendor"


@pytest.mark.spec("CM-05-030")
@pytest.mark.parametrize(
    "publisher", [_PUBLISHER, None], ids=["stated", "none"]
)
def test_the_reference_route_passes_on_the_publisher(
    monkeypatch: pytest.MonkeyPatch, publisher: str | None
) -> None:
    """The route hands the trigger the publisher its body states, and none
    when it states none: the offerer is never read in its place."""
    captured: list[object] = []

    def _run_trigger(request: object, **_: object) -> None:
        captured.append(request)

    monkeypatch.setattr(trigger_content_offer, "run_trigger", _run_trigger)
    body = OfferCaseReferenceToCaseRequest.model_validate(
        {
            "case_id": _CASE,
            "url": {"href": "https://example.org/advisories/a1"},
            "visibility": "private",
            **({} if publisher is None else {"attributed_to": publisher}),
        }
    )

    trigger_content_offer.trigger_offer_case_reference_to_case(
        _ACTOR,
        body,
        cast(BackgroundTasks, None),
        dispatcher=cast(TriggerDispatcher, None),
        actor_dl=cast(DataLayer, None),
    )

    (request,) = captured
    assert isinstance(request, OfferCaseReferenceToCaseTriggerRequest)
    assert request.attributed_to == publisher
    assert request.offered_fields["attributed_to"] == publisher


@pytest.mark.spec("CM-05-031")
@pytest.mark.spec("CM-34-016")
@pytest.mark.parametrize("tag", ["mitigation", "signature"])
def test_the_reference_trigger_answers_a_public_defense_with_no_publisher_422(
    tag: str,
) -> None:
    """A public mitigation or detection stating no publisher cannot be
    built, so the trigger's refusal is answered 422 with the reason, and
    nothing is queued."""
    (reference_kind,) = [kind for kind in KINDS if kind.name == "reference"]
    dl = store(OFFERER_ID)

    with pytest.raises(HTTPException) as raised, domain_error_translation():
        run_offer_trigger(
            dl,
            reference_kind,
            OFFERER_ID,
            visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
            url=CaseReferenceLink(
                href="https://example.org/workarounds/w",
                rel=[CVE_REFERENCE_TAG_RELS[tag]],
            ),
        )

    assert raised.value.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    message = cast(dict[str, Any], raised.value.detail)["message"]
    assert "states no publisher" in message
    assert "'attributedTo'" in message
    assert dl.outbox_list() == []
