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
"""The path preferences of a case, counted from its event history (ADR-0182).

A path preference is about the shape of a history rather than the order of
two events, so it is a count or a ratio, never a score against chance
(``docs/topics/measuring_cvd/embargo_desiderata.md``).  The two hindsight
indicators below are the exception: each reads the order of two events, but
neither is a desideratum, so neither has a chance baseline either (ADR-0229).

* :mod:`~vultron.measure.preferences.model` — the typed counts: one record
  for each participant and one for the case.
* :mod:`~vultron.measure.preferences.count` — :func:`path_preferences`, which
  reads them from a :class:`~vultron.measure.history.CaseEventHistory`, and
  the case's deployers from the states the same walk reached.
* :mod:`~vultron.measure.preferences.attacks` — the two attack indicators
  and their readings, :func:`case_deployers` among them.

One is judged against a limit: the outlive goal (ADR-0226,
:class:`EmbargoOutlive`), whether an embargo in force at public awareness, a
public exploit or observed attacks ended within the protocol default allowance
(:data:`EMBARGO_OUTLIVE_ALLOWANCE`) after the first status reporting it.

One is a record, not a count: each embargo that public awareness or a public
exploit reached while it was in force is one :class:`EmbargoBreach` of the
case, with its evidence and what each status said about it, side by side.

Two are hindsight indicators, not desiderata (ADR-0229): whether attacks were
observed after each report closure (:class:`AttacksAfterClose`), and after
every deployer of the case had deployed (:class:`AttacksAfterDeployment`).
An attack succeeds only on a system without the fix, so either shows a
vulnerable system somewhere, and neither is a fault of the closer.
"""

from vultron.measure.preferences.attacks import (
    AttacksAfterClose,
    AttacksAfterDeployment,
    AttackTiming,
    DeploymentUndefined,
    case_deployers,
)
from vultron.measure.preferences.breach import BREACH_SIGNALS, EmbargoBreach
from vultron.measure.preferences.count import path_preferences
from vultron.measure.preferences.model import (
    EMBARGO_OUTLIVE_ALLOWANCE,
    CasePathCounts,
    DurationUndefined,
    EmbargoDuration,
    EmbargoOutlive,
    ParticipantPathCounts,
    PathPreferences,
)

__all__ = [
    "BREACH_SIGNALS",
    "EMBARGO_OUTLIVE_ALLOWANCE",
    "AttackTiming",
    "AttacksAfterClose",
    "AttacksAfterDeployment",
    "CasePathCounts",
    "DeploymentUndefined",
    "DurationUndefined",
    "EmbargoBreach",
    "EmbargoDuration",
    "EmbargoOutlive",
    "ParticipantPathCounts",
    "PathPreferences",
    "case_deployers",
    "path_preferences",
]
