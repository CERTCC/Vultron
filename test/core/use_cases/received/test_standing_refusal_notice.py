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
"""Who the sender guard's refusal notice answers (CLP-05-006, CLP-05-010).

The node's own read of the roster, case by case: end-to-end runs are in
``test_refusal_notice.py``, and a closed participant's silence in
``actor/test_ownership.py::test_a_closed_transferees_answer_is_refused``.
"""

import pytest

from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.datalayer_sqlite.engine import fresh_memory_url
from vultron.core.behaviors.case.nodes.standing_refusal_notice import (
    EmitStandingRefusalNoticeNode,
)
from vultron.errors import VultronWiringError
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

from .conftest import seed_case_participant

_MANAGER = "https://example.org/actors/case-manager-standing"
_CASE = "https://example.org/cases/standing-notice"
_PARTICIPANT = "https://example.org/actors/participant-standing"
_STRANGER = "https://example.org/actors/stranger-standing"


def _node(
    dl: SqliteDataLayer | None, case_id: str | None
) -> EmitStandingRefusalNoticeNode:
    node = EmitStandingRefusalNoticeNode()
    node.datalayer = dl
    node._case_id = case_id
    return node


def _store() -> SqliteDataLayer:
    dl = SqliteDataLayer(
        fresh_memory_url("standing-notice"), actor_id=_MANAGER
    )
    case = make(as_VulnerabilityCase, id_=_CASE, attributed_to=_MANAGER)
    seed_case_participant(dl, case, _PARTICIPANT)
    dl.create(case)
    return dl


@pytest.mark.spec("CLP-05-010")
def test_a_listed_participant_is_owed_the_notice() -> None:
    assert _node(_store(), _CASE)._owed_notice(_PARTICIPANT)


@pytest.mark.spec("CLP-05-006")
@pytest.mark.parametrize(
    ("case_id", "sender"),
    [
        (_CASE, _STRANGER),
        ("https://example.org/cases/not-held", _PARTICIPANT),
        (None, _PARTICIPANT),
    ],
    ids=["off-the-roster", "case-not-held", "no-case"],
)
def test_no_other_sender_is_owed_it(case_id: str | None, sender: str) -> None:
    """A case the store does not hold, or none at all, lists no one."""
    assert not _node(_store(), case_id)._owed_notice(sender)


def test_no_datalayer_is_a_wiring_fault() -> None:
    """A refusal arm raises rather than answer without reading (ARCH-15-001)."""
    with pytest.raises(VultronWiringError, match="no DataLayer"):
        _node(None, _CASE)._owed_notice(_PARTICIPANT)
