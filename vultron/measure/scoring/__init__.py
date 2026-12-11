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

"""Desiderata scores of each vendor's scope, complete or not (ADR-0182).

The first measure that reads the per-vendor sequences
(:mod:`vultron.measure.sequences`), which score nothing themselves
(CEH-05-008).  It takes chance only from :mod:`vultron.measure.baselines`,
never from a second walk, and every desideratum from the one-vendor model
(ADR-0234).  It validates through :mod:`vultron.core.states.cs_invariants`,
never the legacy ``vultron.core.case_states`` package.

* :mod:`~vultron.measure.scoring.model` — the scored terms and walks, with
  their expected, best and worst scores, and one vendor's.
* :mod:`~vultron.measure.scoring.record` — the case event history read as
  the joint models' events: when each first occurred, and the joint state
  the case stands in.
* :mod:`~vultron.measure.scoring.scope` — each vendor's scope, scored on its
  one-vendor walk, in an end part and an embargo part (ADR-0200).
* :mod:`~vultron.measure.scoring.case` — :func:`score_case`, every scope of
  a case, with the vendors' unweighted median and spread.
"""

from vultron.measure.scoring.case import (
    AcrossVendors,
    CaseScoreSummary,
    score_case,
)
from vultron.measure.scoring.model import (
    PartScore,
    ScopeScore,
    TermScore,
    UnscoredScope,
    VendorScore,
    WalkScore,
)
from vultron.measure.scoring.record import (
    RECORDED_DEFENSE_EVENTS,
    CaseRecord,
    NotAJointStateError,
    exit_end,
    joint_state_problems,
    recorded_defenses,
    recorded_vendor_path,
    vendor_deploys,
)
from vultron.measure.scoring.scope import (
    ScopeDesiderata,
    scope_parts,
    vendor_scope,
    walk_score,
)

__all__ = [
    "RECORDED_DEFENSE_EVENTS",
    "AcrossVendors",
    "CaseRecord",
    "CaseScoreSummary",
    "NotAJointStateError",
    "PartScore",
    "ScopeDesiderata",
    "ScopeScore",
    "TermScore",
    "UnscoredScope",
    "VendorScore",
    "WalkScore",
    "exit_end",
    "joint_state_problems",
    "recorded_defenses",
    "recorded_vendor_path",
    "score_case",
    "scope_parts",
    "vendor_deploys",
    "vendor_scope",
    "walk_score",
]
