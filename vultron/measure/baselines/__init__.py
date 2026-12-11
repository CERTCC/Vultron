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
over the current model: the one-vendor joint model, or the two-vendor one
for the desideratum that relates two vendors (ADR-0182, ADR-0234), solved
exactly with no sampling.  The package reads :mod:`vultron.core.states` and
nothing else of the protocol, and writes nothing (CEH-01-001, CEH-01-002).

* :mod:`~vultron.measure.baselines.walk` — the walk as an absorbing Markov
  chain: :func:`frequency` for one query, :func:`implies` for whether one
  query implies another, :class:`ChanceValues` for a query's value from
  any :class:`WalkPrefix`, not only the start, and :class:`ExpectedCounts`
  for the expected totals of counts a walk adds up.
* :mod:`~vultron.measure.baselines.case_state` — the six-event case-state
  model of the 2021 report, with its per-history and prefix probabilities;
  no measure takes chance from it.
* :mod:`~vultron.measure.baselines.report_2021` — the 2021 report's
  baselines of its twelve desiderata, beside their current ones
  (:func:`baseline_comparisons`), for the pages that show them.
* :mod:`~vultron.measure.baselines.joint` — the one-vendor and two-vendor
  joint models, built from the RM, CS and EM tables and the composite
  invariants, with the optional defensive facts of ADR-0228.
* :mod:`~vultron.measure.baselines.catalog` — the shape of a desideratum:
  its theme, origin, model and query, and which vendors it fits.
* :mod:`~vultron.measure.baselines.desiderata` — every desideratum with its
  theme, its model and its baseline.
* :mod:`~vultron.measure.baselines.completion` — the vendor's completion
  goal as desiderata of the catalog (ADR-0229).
* :mod:`~vultron.measure.baselines.implication_search` — the implication pairs
  (:func:`implications`), and :func:`count_once`.
* :mod:`~vultron.measure.baselines.vendor_scope` — the desiderata of a
  vendor's scope (:func:`scope_desiderata`), the one list case advice, the
  case scores and the case shadow tool all read.
* :mod:`~vultron.measure.baselines.values` — each vendor's desiderata
  values from any point of a joint walk (:func:`desiderata_values`), and a
  step's expected change (:func:`expected_change`); the chance each scope is
  entered (:func:`scope_chances`), and the expected outcome that counts a
  scope never entered as met (:func:`expected_outcomes`,
  :func:`outcome_change`).
* :mod:`~vultron.measure.baselines.consent` — embargo consent and joining
  added to a joint model, and the path preferences' chance values: the
  expected counts of a walk (:func:`path_counts`).
* :mod:`~vultron.measure.baselines.render` — the Markdown tables the
  Measuring CVD pages print.
"""

from vultron.measure.baselines.case_state import (
    CASE_STATE_MODEL,
    CaseStateModel,
    history_probability,
    prefix_probability,
    step_probability,
)
from vultron.measure.baselines.catalog import (
    Desideratum,
    ModelName,
    Origin,
    Theme,
    fits_vendor,
)
from vultron.measure.baselines.completion import (
    DEPLOYER_OWN_COMPLETION,
    DEPLOYER_OWN_COMPLETION_EVENTS,
    PUBLIC_COMPLETION,
    PUBLIC_COMPLETION_EVENTS,
    VENDOR_LEARNED_FIRST,
    VENDOR_OWN_COMPLETION,
    VENDOR_OWN_COMPLETION_EVENTS,
    completion_query,
)
from vultron.measure.baselines.consent import (
    REVISION_MODEL,
    SEATED_INVITEE_MODEL,
    STUB_INVITEE_MODEL,
    ConsentEvent,
    ConsentKind,
    ConsentModel,
    ConsentState,
    ConsentStep,
    Invitee,
    Join,
    PathCounts,
    RevisionOutcome,
    Row,
    WalkEvent,
    path_count_values,
    path_counts,
)
from vultron.measure.baselines.defenses import (
    EVERY_DEFENSE,
    NO_DEFENSES,
    OPTIONAL_EVENTS,
    Availability,
    Defense,
    Defenses,
    defense_events,
    defenses_of,
)
from vultron.measure.baselines.desiderata import (
    CATALOG,
    DEFENSIVE,
    EXTENDED,
    ORIGINAL,
    Sides,
    baseline,
    desideratum_by_notation,
    ordered_cs_events,
    sides,
)
from vultron.measure.baselines.events import EmbargoEnd, Event, EventKind
from vultron.measure.baselines.implication_search import (
    NEAR_EQUAL_RATIO,
    Implication,
    count_once,
    implications,
)
from vultron.measure.baselines.joint import (
    ONE_VENDOR_CORE_MODEL,
    ONE_VENDOR_MODEL,
    RM_EVENTS,
    TWO_VENDOR_MODEL,
    JointModel,
    JointState,
    VendorPath,
    path_violations,
)
from vultron.measure.baselines.report_2021 import (
    BaselineComparison,
    baseline_comparisons,
    case_state_query,
    report_2021_baselines,
)
from vultron.measure.baselines.values import (
    VendorDesideratum,
    case_model,
    desiderata_readings,
    desiderata_values,
    expected_change,
    expected_outcomes,
    outcome_change,
    scope_chances,
    vendor_desiderata,
)
from vultron.measure.baselines.vendor_scope import (
    CONTESTED,
    FIX_FIRST,
    scope_desiderata,
)
from vultron.measure.baselines.walk import (
    ChanceModel,
    ChanceReading,
    ChanceValues,
    ExpectedCounts,
    FirstOf,
    ModelSize,
    Ordering,
    OrderingQuery,
    Step,
    StepRef,
    WalkNeverEndsError,
    WalkPrefix,
    conditional_value,
    expected_counts,
    expected_outcome,
    find_step,
    frequency,
    implies,
    join_queries,
    model_size,
    ordering,
    reachable_ends,
    reachable_outcomes,
    reachable_states,
    replay,
    take_step,
)

__all__ = [
    "CASE_STATE_MODEL",
    "CATALOG",
    "CONTESTED",
    "DEFENSIVE",
    "FIX_FIRST",
    "EVERY_DEFENSE",
    "EXTENDED",
    "DEPLOYER_OWN_COMPLETION",
    "DEPLOYER_OWN_COMPLETION_EVENTS",
    "PUBLIC_COMPLETION",
    "PUBLIC_COMPLETION_EVENTS",
    "VENDOR_LEARNED_FIRST",
    "VENDOR_OWN_COMPLETION",
    "VENDOR_OWN_COMPLETION_EVENTS",
    "NEAR_EQUAL_RATIO",
    "NO_DEFENSES",
    "ONE_VENDOR_CORE_MODEL",
    "ONE_VENDOR_MODEL",
    "OPTIONAL_EVENTS",
    "ORIGINAL",
    "REVISION_MODEL",
    "RM_EVENTS",
    "SEATED_INVITEE_MODEL",
    "STUB_INVITEE_MODEL",
    "TWO_VENDOR_MODEL",
    "Availability",
    "BaselineComparison",
    "CaseStateModel",
    "ChanceModel",
    "ChanceReading",
    "ChanceValues",
    "ConsentEvent",
    "ConsentKind",
    "ConsentModel",
    "ConsentState",
    "ConsentStep",
    "Defense",
    "Defenses",
    "Desideratum",
    "EmbargoEnd",
    "Event",
    "EventKind",
    "ExpectedCounts",
    "Implication",
    "Invitee",
    "Join",
    "JointModel",
    "JointState",
    "ModelName",
    "ModelSize",
    "FirstOf",
    "Ordering",
    "OrderingQuery",
    "Origin",
    "PathCounts",
    "RevisionOutcome",
    "Row",
    "Sides",
    "Step",
    "StepRef",
    "Theme",
    "VendorDesideratum",
    "VendorPath",
    "WalkEvent",
    "WalkNeverEndsError",
    "WalkPrefix",
    "baseline",
    "baseline_comparisons",
    "case_model",
    "case_state_query",
    "conditional_value",
    "count_once",
    "defense_events",
    "defenses_of",
    "desiderata_readings",
    "desiderata_values",
    "completion_query",
    "desideratum_by_notation",
    "fits_vendor",
    "expected_change",
    "expected_counts",
    "expected_outcome",
    "expected_outcomes",
    "find_step",
    "frequency",
    "history_probability",
    "implications",
    "implies",
    "join_queries",
    "model_size",
    "ordered_cs_events",
    "ordering",
    "outcome_change",
    "path_violations",
    "path_count_values",
    "path_counts",
    "prefix_probability",
    "reachable_ends",
    "reachable_outcomes",
    "reachable_states",
    "replay",
    "report_2021_baselines",
    "scope_chances",
    "scope_desiderata",
    "sides",
    "step_probability",
    "take_step",
    "vendor_desiderata",
]
