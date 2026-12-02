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
"""Reading a content offer's facts from its ledger snapshot (CM-34).

An offer's snapshot that names no sender, or whose ``Add`` carries no
record with an id, cannot be decided: the read raises rather than answer an
empty addressee or decide on no record.
"""

from typing import Any

import pytest

from vultron.core.models.case_content_offer import CASE_CONTENT_OFFER_KINDS
from vultron.core.services.case_content_offer import (
    _offered_record_id,
    _offerer_id,
)
from vultron.errors import VultronValidationError

_OFFER = "https://example.org/cases/c1/offers/o1"
_ITEM = next(iter(CASE_CONTENT_OFFER_KINDS.values()))


def test_the_offerer_is_the_snapshots_actor() -> None:
    snapshot = {"actor": {"id": "https://example.org/actors/finder"}}
    assert _offerer_id(snapshot, _OFFER) == "https://example.org/actors/finder"


@pytest.mark.parametrize("actor", [None, ""])
def test_a_snapshot_naming_no_sender_is_refused(actor: Any) -> None:
    with pytest.raises(VultronValidationError, match="names no sender"):
        _offerer_id({"actor": actor}, _OFFER)


@pytest.mark.parametrize(
    "add",
    [None, "https://example.org/adds/a1", {"type": "Add"}, {"object": None}],
    ids=["no-add", "add-by-id", "add-without-object", "object-none"],
)
def test_an_add_carrying_no_record_id_is_refused(add: Any) -> None:
    with pytest.raises(VultronValidationError, match="carries no"):
        _offered_record_id(_ITEM, {"object": add}, _OFFER)
