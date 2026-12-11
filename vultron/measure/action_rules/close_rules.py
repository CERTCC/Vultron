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
"""The close-case rules: each claims that it breaks the vendor's completion
goal nowhere it matches (ADR-0229, SHD-05-048).

A close once the work is done moves no desideratum, so a close rule claims
no desideratum it serves; its reason stays housekeeping (D16 on #6676).
"""

from __future__ import annotations

from vultron.core.scoring.potential_actions import Actions
from vultron.core.states.rm import RM_CLOSABLE
from vultron.measure.action_rules.carry import carry
from vultron.measure.action_rules.model import AuthoredRule

COMPLETION_GOAL: tuple[str, ...] = ("F_i≺C_i", "P, Ex≺C_i")
"""The vendor's completion goal, by the plain names of its two desiderata
(ADR-0229, CEH-13-004): its own completion events before its close, and
public awareness and the embargo exit before its close in the cases where it
learned of the vul before the public.  The close rules name each part, so
the expectations page shows which one a close breaks."""


def close_rule(source: str, unless: str | None) -> AuthoredRule:
    """The close-case rule carried from *source*: ``rm.close`` wherever it
    exists, with the housekeeping reason (D16), monitoring for *unless* if
    given, claiming it breaks :data:`COMPLETION_GOAL` nowhere."""
    reason = "Housekeeping: no action required"
    if unless is not None:
        reason = f"{reason} (unless monitoring for {unless})"
    return carry(
        source,
        Actions.CLOSE_CASE,
        action="rm.close",
        rm=frozenset(RM_CLOSABLE),
        reason=reason,
        breaks_none=COMPLETION_GOAL,
    )
