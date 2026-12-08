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
(CM-36-007).  A reference offer passes on both of its markers (CM-05-028).
"""

from typing import cast

import pytest
from fastapi import BackgroundTasks

from test.support.content_offer import MARKER_PAIRS
from vultron.adapters.driving.fastapi.routers import trigger_content_offer
from vultron.adapters.driving.fastapi.routers.trigger_content_offer import (
    _supplied,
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
@pytest.mark.parametrize(("public", "discloses_vul"), MARKER_PAIRS)
def test_the_reference_route_passes_on_both_markers(
    monkeypatch: pytest.MonkeyPatch, public: bool, discloses_vul: bool
) -> None:
    """The route hands the trigger the markers its body states (ADR-0228)."""
    captured: list[object] = []

    def _run_trigger(request: object, **_: object) -> None:
        captured.append(request)

    monkeypatch.setattr(trigger_content_offer, "run_trigger", _run_trigger)
    body = OfferCaseReferenceToCaseRequest.model_validate(
        {
            "case_id": _CASE,
            "url": {"href": "https://example.org/advisories/a1"},
            "public": public,
            "discloses_vul": discloses_vul,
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
    assert (request.public, request.discloses_vul) == (public, discloses_vul)
    assert request.offered_fields["public"] is public
    assert request.offered_fields["discloses_vul"] is discloses_vul
