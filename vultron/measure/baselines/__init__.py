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

"""Exact chance baselines for the CVD desiderata (ADR-0182).

Each desideratum takes its chance frequency ``f_d`` from the indifference walk
over the smallest model that holds its events, solved exactly with no
sampling.  The package reads :mod:`vultron.core.states` and nothing else of
the protocol, and writes nothing (CEH-01-001, CEH-01-002).

* :mod:`~vultron.measure.baselines.walk` — the walk as an absorbing Markov
  chain: :func:`frequency` for one query, :func:`implies` for whether one
  query implies another, and :class:`ChanceValues` for a query's value from
  any :class:`WalkPrefix`, not only the start.
* :mod:`~vultron.measure.baselines.case_state` — the six-event case-state
  model, with per-history and from-a-prefix probabilities for scoring an
  incomplete sequence.
* :mod:`~vultron.measure.baselines.joint` — the one-vendor and two-vendor
  joint models, built from the RM, CS and EM tables and the composite
  invariants.
* :mod:`~vultron.measure.baselines.desiderata` — every desideratum with its
  model, its baseline, and the implication pairs; and the desiderata of a
  vendor's scope (:func:`scope_desiderata`), the one list case advice, the
  case scores and the case shadow tool all read.
* :mod:`~vultron.measure.baselines.values` — each vendor's desiderata
  values from any point of a joint walk (:func:`desiderata_values`), and a
  step's expected change (:func:`expected_change`); the chance each scope is
  entered (:func:`scope_chances`), and the expected outcome that counts a
  scope never entered as met (:func:`expected_outcomes`,
  :func:`outcome_change`).
* :mod:`~vultron.measure.baselines.render` — the Markdown tables the
  Measuring CVD pages print.
"""

from vultron.measure.baselines.case_state import (
    CASE_STATE_MODEL,
    CaseStateModel,
    completion_probabilities,
    history_probability,
    prefix_probability,
    step_probability,
)
from vultron.measure.baselines.desiderata import (
    EXTENDED,
    NEAR_EQUAL_RATIO,
    ORIGINAL,
    SCOPE_GROUPS,
    Desideratum,
    Group,
    Implication,
    ModelName,
    baseline,
    case_state_query,
    desideratum_by_notation,
    implications,
    ordered_cs_events,
    scope_desiderata,
)
from vultron.measure.baselines.joint import (
    ONE_VENDOR_MODEL,
    RM_EVENTS,
    TWO_VENDOR_MODEL,
    EmbargoEnd,
    Event,
    EventKind,
    JointModel,
    JointState,
    VendorPath,
)
from vultron.measure.baselines.values import (
    VendorDesideratum,
    case_model,
    desiderata_values,
    expected_change,
    expected_outcomes,
    outcome_change,
    scope_chances,
    vendor_desiderata,
)
from vultron.measure.baselines.walk import (
    ChanceModel,
    ChanceReading,
    ChanceValues,
    Ordering,
    OrderingQuery,
    Step,
    StepRef,
    WalkNeverEndsError,
    WalkPrefix,
    expected_outcome,
    find_step,
    frequency,
    implies,
    ordering,
    reachable_ends,
    replay,
    take_step,
)

__all__ = [
    "CASE_STATE_MODEL",
    "EXTENDED",
    "NEAR_EQUAL_RATIO",
    "ONE_VENDOR_MODEL",
    "ORIGINAL",
    "RM_EVENTS",
    "SCOPE_GROUPS",
    "TWO_VENDOR_MODEL",
    "CaseStateModel",
    "ChanceModel",
    "ChanceReading",
    "ChanceValues",
    "Desideratum",
    "EmbargoEnd",
    "Event",
    "EventKind",
    "Group",
    "Implication",
    "JointModel",
    "JointState",
    "ModelName",
    "Ordering",
    "OrderingQuery",
    "Step",
    "StepRef",
    "VendorDesideratum",
    "VendorPath",
    "WalkNeverEndsError",
    "WalkPrefix",
    "baseline",
    "case_model",
    "case_state_query",
    "completion_probabilities",
    "desiderata_values",
    "desideratum_by_notation",
    "expected_change",
    "expected_outcome",
    "expected_outcomes",
    "find_step",
    "frequency",
    "history_probability",
    "implications",
    "implies",
    "ordered_cs_events",
    "ordering",
    "outcome_change",
    "prefix_probability",
    "reachable_ends",
    "replay",
    "scope_chances",
    "scope_desiderata",
    "step_probability",
    "take_step",
    "vendor_desiderata",
]
