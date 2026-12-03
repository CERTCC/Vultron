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
"""The content-offer adapter methods' refusals (CM-34-004).

An answer or an admission reads the offer as this actor received it, so an
id held as some other activity, or an Offer that carries no item or
reference, is refused rather than answered.
"""

import pytest

from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
    content_offers,
)
from vultron.errors import VultronValidationError
from vultron.wire.as2.factories import recommend_actor_activity
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Add
from vultron.wire.as2.vocab.base.objects.object_types import as_Note

_CASE = "https://example.org/cases/c1"
_MANAGER = "https://example.org/actors/case-actor"
_OFFERER = "https://example.org/actors/finder"
_OFFER_ID = "https://example.org/activities/offer"


def _adapter_holding(
    monkeypatch: pytest.MonkeyPatch, held: as_Activity
) -> TriggerActivityAdapter:
    """An adapter whose store holds *held* as the received *_OFFER_ID*."""
    monkeypatch.setattr(
        content_offers,
        "read_received_as_received",
        lambda dl, activity_id, resource_type: held,
    )
    return TriggerActivityAdapter(
        SqliteDataLayer("sqlite:///:memory:", actor_id=_MANAGER)
    )


def test_an_id_held_as_another_activity_is_no_offer_to_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    held = make(
        as_Add,
        actor=_OFFERER,
        object_=make(as_Note, content="a note"),
        target=_CASE,
    )
    adapter = _adapter_holding(monkeypatch, held)

    with pytest.raises(VultronValidationError, match="not as an Offer"):
        adapter.held_offered_content(_OFFER_ID)


def test_an_offer_of_no_item_or_reference_has_no_offered_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    held = recommend_actor_activity(
        _MANAGER, target=_CASE, actor=_OFFERER, to=[_MANAGER], at=authored_at()
    )
    adapter = _adapter_holding(monkeypatch, held)

    with pytest.raises(
        VultronValidationError, match="no vulnerability item or case reference"
    ):
        adapter.held_offered_content(_OFFER_ID)
