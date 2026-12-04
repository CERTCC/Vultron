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

"""The edge's actor-reference resolution (ADR-0032, BT-25-009).

A trigger use case reads no store before its tree runs, so the edge turns the
route's actor reference into the actor's full id, as it does the case
reference (``test_case_reference.py``).
"""

from collections.abc import Iterator

import pytest

from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    reset_datalayer,
)
from vultron.adapters.driving.fastapi.actor_reference import (
    with_full_actor_id,
)
from vultron.core.use_cases.triggers.requests import EngageCaseTriggerRequest
from vultron.errors import VultronNotFoundError
from vultron.wire.as2.vocab.base.objects.actors import as_Service

_ACTOR = "https://example.org/actors/vendor"
_SHORT = "vendor"
_CASE = "https://example.org/cases/VU:42"


@pytest.fixture
def dl() -> Iterator[SqliteDataLayer]:
    reset_datalayer(_ACTOR)
    store = SqliteDataLayer("sqlite:///:memory:", actor_id=_ACTOR)
    store.clear_all()
    store.create(make(as_Service, id_=_ACTOR, name="Vendor"))
    yield store
    store.close()
    reset_datalayer(_ACTOR)


def test_a_full_id_request_is_kept(dl: SqliteDataLayer) -> None:
    request = EngageCaseTriggerRequest(actor_id=_ACTOR, case_id=_CASE)
    assert with_full_actor_id(request, dl) is request


def test_a_short_id_is_promoted_to_the_full_id(dl: SqliteDataLayer) -> None:
    request = EngageCaseTriggerRequest(actor_id=_SHORT, case_id=_CASE)
    resolved = with_full_actor_id(request, dl)
    assert type(resolved) is EngageCaseTriggerRequest
    assert resolved.actor_id == _ACTOR
    assert resolved.case_id == _CASE
    assert request.actor_id == _SHORT


def test_an_unknown_actor_is_not_found(dl: SqliteDataLayer) -> None:
    """The 404 the trigger use case raised before it read no store."""
    stranger = "https://example.org/actors/stranger"
    request = EngageCaseTriggerRequest(actor_id=stranger, case_id=_CASE)
    with pytest.raises(VultronNotFoundError) as raised:
        with_full_actor_id(request, dl)
    assert str(raised.value) == f"Actor '{stranger}' not found."
