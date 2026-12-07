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
"""A participant is one addressable actor with one inbox, however many cases.

The app receives activities at one endpoint only, the inbox of the actor
its path names, so no case has an inbox of its own (PCR-04-003).  An actor
that creates two cases is still the one actor in its store, named by its
one id in both cases and in both ``Create`` activities, and neither case
carries an address of its own (PCR-01-001).
"""

from collections.abc import Iterable, Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from starlette.routing import BaseRoute

from test.support.act_runner import run_in_act
from test.support.objects import make
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.datalayer_sqlite.engine import fresh_memory_url
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.driving.fastapi.app import create_app
from vultron.adapters.driving.fastapi.routers.actors._routes.mailbox import (
    post_actor_inbox,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.use_case_result import CaseResult
from vultron.core.use_cases.triggers.case import SvcCreateCaseUseCase
from vultron.core.use_cases.triggers.requests import CreateCaseTriggerRequest
from vultron.wire.as2.vocab.base.objects.actors import as_Service

#: Every actor type a store can hold a record of.
_ACTOR_TYPES = ("Application", "Group", "Organization", "Person", "Service")
_FINDER = "https://example.org/actors/finder"


def _api_routes(routes: Iterable[BaseRoute]) -> Iterator[APIRoute]:
    """Every ``APIRoute`` leaf, through included routers."""
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
            continue
        nested: Iterable[BaseRoute] | None = getattr(
            getattr(route, "original_router", None), "routes", None
        ) or getattr(route, "routes", None)
        if nested is not None:
            yield from _api_routes(nested)


@pytest.fixture
def app() -> FastAPI:
    return create_app(docs_url=None, openapi_url=None)


@pytest.mark.spec("PCR-04-003")
def test_the_only_receiving_endpoint_is_the_actors_inbox(app: FastAPI) -> None:
    """Every ``POST`` route that takes an activity in is the actor inbox, and
    its path names the actor and nothing else: no case, no second inbox."""
    posts = [
        r for r in _api_routes(app.routes) if "POST" in (r.methods or set())
    ]
    inboxes = [
        r for r in posts if r.path.rstrip("/").lower().endswith("inbox")
    ]
    receiving = [r for r in posts if r.endpoint is post_actor_inbox]

    assert receiving, "the actor inbox route is not mounted"
    assert inboxes == receiving
    for route in receiving:
        assert route.path.rstrip("/").endswith("/{actor_id:path}/inbox")
        assert [p.name for p in route.dependant.path_params] == ["actor_id"]


def _create_case(dl: SqliteDataLayer, actor_id: str, name: str) -> CaseResult:
    return run_in_act(
        SvcCreateCaseUseCase(
            dl,
            CreateCaseTriggerRequest(
                actor_id=actor_id, name=name, content=name, to=[_FINDER]
            ),
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
            clock=SystemClock(),
        )
    )


def _actors(dl: SqliteDataLayer) -> dict[str, dict[str, Any]]:
    return {
        type_: dl.by_type(type_)
        for type_ in _ACTOR_TYPES
        if dl.count_all().get(type_)
    }


@pytest.mark.spec("PCR-01-001")
def test_an_actor_in_two_cases_is_still_one_addressable_actor() -> None:
    vendor = make(as_Service, name="Vendor")
    with SqliteDataLayer(
        fresh_memory_url("one-actor-identity"), actor_id=vendor.id_
    ) as dl:
        dl.create(vendor)
        actors_before = _actors(dl)

        created = [
            _create_case(dl, vendor.id_, n) for n in ("first", "second")
        ]

        assert _actors(dl) == actors_before, "an actor was created per case"
        cases = [dl.read(str(result.case_id)) for result in created]
        assert len({case.id_ for case in cases if case is not None}) == 2
        for case, result in zip(cases, created, strict=True):
            assert isinstance(case, VulnerabilityCase)
            assert list(case.actor_participant_index) == [vendor.id_]
            assert result.activity is not None
            assert result.activity["actor"] == vendor.id_
            assert "inbox" not in case.model_dump(by_alias=True)
            assert "outbox" not in case.model_dump(by_alias=True)
