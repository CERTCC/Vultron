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

"""Fixtures the action-rule tests share."""

from __future__ import annotations

from types import MappingProxyType

import pytest

from test.measure.action_rules.builders import TEST_BLIND_SPOT
from vultron.measure.action_rules import blind_spots


@pytest.fixture
def open_blind_spot(monkeypatch: pytest.MonkeyPatch) -> int:
    """:data:`TEST_BLIND_SPOT`, opened as a blind spot for one test."""
    monkeypatch.setattr(
        blind_spots,
        "OPEN_BLIND_SPOTS",
        MappingProxyType({TEST_BLIND_SPOT: "a blind spot a test opens"}),
    )
    return TEST_BLIND_SPOT
