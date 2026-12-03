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
"""A received status naming an unknown state is the sender's fault.

The extractor coerces each state dimension of a received ``CaseStatus`` or
``ParticipantStatus`` from its wire string.  A string the state enum does not
hold is the sender's data, so it raises ``VultronParseValidationError``, which
the inbox rejects with the reason.  A bare ``KeyError`` or ``ValueError``
would leave the extraction node as the receiver's own crash (BTND-09-004).
"""

from collections.abc import Callable
from enum import Enum

import pytest

from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.wire.as2.errors import VultronParseValidationError
from vultron.wire.as2.extractor._builders.statuses import (
    _coerce_d,
    _coerce_em,
    _coerce_pxa,
    _coerce_rm,
    _coerce_vf,
    _received_cvd_roles,
)

_COERCERS: list[tuple[Callable[[object], object], type[Enum]]] = [
    (_coerce_em, EM),
    (_coerce_pxa, CS_pxa),
    (_coerce_rm, RM),
    (_coerce_vf, CS_vf),
    (_coerce_d, CS_d),
]
_IDS = [enum.__name__ for _, enum in _COERCERS]


@pytest.mark.spec("BTND-09-004")
@pytest.mark.parametrize(("coerce", "enum"), _COERCERS, ids=_IDS)
def test_an_unknown_state_name_is_a_parse_error(coerce, enum) -> None:
    with pytest.raises(
        VultronParseValidationError, match=rf"Unknown {enum.__name__} value"
    ):
        coerce("NOT_A_STATE")


@pytest.mark.parametrize(("coerce", "enum"), _COERCERS, ids=_IDS)
def test_a_known_state_name_is_coerced(coerce, enum) -> None:
    member = next(iter(enum))
    assert coerce(member.name) is member


def test_an_em_state_value_is_coerced_too() -> None:
    assert _coerce_em(EM.ACTIVE.value) is EM.ACTIVE


@pytest.mark.spec("BTND-09-004")
@pytest.mark.parametrize(
    "raw", ["not-a-role", ["vendor", 7], 7], ids=["name", "item", "shape"]
)
def test_an_unreadable_role_is_a_parse_error(raw: object) -> None:
    with pytest.raises(VultronParseValidationError, match="cvd_role"):
        _received_cvd_roles(raw)


def test_known_roles_are_read() -> None:
    assert _received_cvd_roles(["vendor"]) == [CVDRole.VENDOR]
