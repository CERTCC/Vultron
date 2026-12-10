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
"""The open issues that track a blind spot of the chance model (SHD-05-042).

An authored rule cites one of :data:`OPEN_BLIND_SPOTS`, or none
(:data:`OpenBlindSpot`).  When an issue here closes, its entry goes, and a
rule that still cites it is refused, so a failed expectation never rests on
a closed issue.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Annotated

from pydantic import AfterValidator, Field

EMBARGO_BLIND_SPOT = 7245
"""The open issue for the blind spot the embargo rules stand on: the chance
model cannot see that starting, accepting or extending an embargo protects
``D≺P`` (spike #6492, SHD-05-042)."""

OPEN_BLIND_SPOTS: Mapping[int, str] = MappingProxyType(
    {
        EMBARGO_BLIND_SPOT: (
            "the chance model cannot see that starting, accepting or"
            " extending an embargo protects the fix deployed before public"
        ),
    }
)
"""The open blind-spot issues, and what each blind spot is."""


def require_open_blind_spot(issue: int) -> int:
    """*issue*, refused unless it is an open blind-spot issue.

    Raises:
        ValueError: *issue* is not in :data:`OPEN_BLIND_SPOTS`.
    """
    if issue not in OPEN_BLIND_SPOTS:
        raise ValueError(
            f"#{issue} is not an open blind-spot issue"
            f" ({', '.join(f'#{n}' for n in OPEN_BLIND_SPOTS)}); a rule"
            " cites a blind spot only while its issue is open"
        )
    return issue


OpenBlindSpot = Annotated[
    int, Field(gt=0), AfterValidator(require_open_blind_spot)
]
"""An issue number that :func:`require_open_blind_spot` admits."""

__all__ = [
    "EMBARGO_BLIND_SPOT",
    "OPEN_BLIND_SPOTS",
    "OpenBlindSpot",
    "require_open_blind_spot",
]
