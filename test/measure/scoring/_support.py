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

"""Score a vendor's scope on its one-vendor walk after a hand-built history."""

from collections.abc import Iterable

from vultron.measure.baselines import ONE_VENDOR_MODEL, Event, replay
from vultron.measure.scoring import ScopeScore, scope_parts, walk_score


def scope_after(steps: Iterable[Event], vendor: str) -> ScopeScore:
    """*vendor*'s scope, each part scored on the one-vendor walk after
    *steps*."""
    prefix = replay(ONE_VENDOR_MODEL, list(steps))
    parts = scope_parts()
    return ScopeScore(
        end=walk_score(prefix, parts.end, (vendor,)),
        embargo=walk_score(prefix, parts.embargo, (vendor,)),
    )
