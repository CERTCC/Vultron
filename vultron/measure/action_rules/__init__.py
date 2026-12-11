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
"""Action rules across CS, RM, EM and PEC: each authored rule a good practice
or an expectation (ADR-0235), and each terms-goal rule judged on its terms
mark (ADR-0230).

* :mod:`.model` — one vendor's position, the pattern language, and the
  authored rule with its roles, action and desiderata.
* :mod:`.authored` — the authored table: each ``CS_ACTION_RULES`` pair
  carried over, narrowed where another machine changes what it is.
* :mod:`.covered` — the carried-over expectations that the desiderata they
  name already state, recorded in place of the authored table, and checked.
* :mod:`.kinds` — each authored rule is a good practice or an expectation
  (ADR-0235), and the good practices that match a position.
* :mod:`.walk` — the positions a rule is read at: a live case's vendors,
  and every valid position of one vendor in the one-vendor model.
* :mod:`.expectations` — each expectation checked against the goal-by-goal
  judgement at every valid position of one vendor its pattern matches.
* :mod:`.grouping` — positions grouped into patterns, as the expectations
  page states them.
* :mod:`.premises` — the premises the chance model leaves out, under which
  a rule asserts a desideratum rather than have it checked (ADR-0240).
* :mod:`.blind_spots` — the open issues of the chance model's blind spots
  that a rule may cite.
* :mod:`.goals` — the path preferences a rule may name in place of
  desiderata: the terms goal.
* :mod:`.terms` — a live case's terms marks at one point, which a
  terms-goal rule is judged on; :mod:`.terms_check` the judgement,
  position by position, and :mod:`.results` its results.
* :mod:`.pages` — the command that rebuilds the generated docs fragments
  (``uv run action-rules-docs``).

Everything here reads; nothing fires a trigger or writes (CEH-01-002),
except the command of :mod:`.pages`, which writes only the docs fragments.
"""

from vultron.measure.action_rules.authored import (
    NON_VENDOR,
    NOT_THE_OWNER,
    OUTLIVE_GOAL,
    authored_rules,
)
from vultron.measure.action_rules.blind_spots import OPEN_BLIND_SPOTS
from vultron.measure.action_rules.covered import (
    CoveredRule,
    covered_pairs,
    covered_results,
    covered_rules,
    is_covered,
)
from vultron.measure.action_rules.desiderata import (
    Claim,
    case_advice_desiderata,
    defense_goals,
    desideratum_name,
)
from vultron.measure.action_rules.expectations import (
    ExpectationResult,
    Outcome,
    check_expectation,
    check_expectations,
    expectation_results,
    suite_failures,
)
from vultron.measure.action_rules.goals import (
    TERMS_DECISIONS,
    TERMS_GOAL,
    PathPreference,
)
from vultron.measure.action_rules.grouping import (
    PositionKey,
    distinct_keys,
    group_positions,
    key_of,
    patterns_for,
)
from vultron.measure.action_rules.kinds import (
    RuleKind,
    asserted_goals,
    changes_state,
    expectations,
    good_practices,
    matching_practices,
    reads_unobservable,
    resolve_action,
    rule_kind,
)
from vultron.measure.action_rules.model import (
    ANY_ROLE,
    AuthoredRule,
    ConsentReading,
    MatchStatus,
    PatternMatch,
    Position,
    ProposalConsent,
    RulePattern,
    SourcePair,
    cs_action_pairs,
)
from vultron.measure.action_rules.named_goals import NamedGoal
from vultron.measure.action_rules.numbering import (
    RuleNumbers,
    rule_label,
    rule_number,
)
from vultron.measure.action_rules.options import (
    ACTION_OPTIONS,
    DEFENSE_OPTION_EVENTS,
    DETECTION_PUBLICATIONS,
    MITIGATION_PUBLICATIONS,
    NO_STATE_ACTIONS,
    SCORED_MACHINES,
    Machine,
    machine_of,
    option_names,
    trigger_of,
)
from vultron.measure.action_rules.premises import AssertedGoal
from vultron.measure.action_rules.results import (
    CONSENT_UNDECIDED,
    FLAGGED,
    FORCED_STEP,
    NO_STATE_CHANGE,
    NO_TERMS_DECISION,
    TERMS_UNDECIDED,
    PointComparison,
    ResultKind,
    RuleResult,
)
from vultron.measure.action_rules.terms import TermsReading, made_from
from vultron.measure.action_rules.terms_check import (
    check_case,
    check_position,
)
from vultron.measure.action_rules.walk import (
    VENDOR,
    WALK_NUMBERS,
    case_positions,
    open_desiderata,
    walk_options,
    walk_position,
    walk_prefixes,
)

__all__ = [
    "AssertedGoal",
    "asserted_goals",
    "ACTION_OPTIONS",
    "DEFENSE_OPTION_EVENTS",
    "DETECTION_PUBLICATIONS",
    "MITIGATION_PUBLICATIONS",
    "ANY_ROLE",
    "CONSENT_UNDECIDED",
    "FLAGGED",
    "FORCED_STEP",
    "NO_STATE_ACTIONS",
    "NO_STATE_CHANGE",
    "NO_TERMS_DECISION",
    "NON_VENDOR",
    "NOT_THE_OWNER",
    "OUTLIVE_GOAL",
    "SCORED_MACHINES",
    "TERMS_DECISIONS",
    "TERMS_GOAL",
    "TERMS_UNDECIDED",
    "VENDOR",
    "WALK_NUMBERS",
    "AuthoredRule",
    "Claim",
    "ConsentReading",
    "CoveredRule",
    "ExpectationResult",
    "Machine",
    "MatchStatus",
    "NamedGoal",
    "Outcome",
    "PathPreference",
    "PatternMatch",
    "PointComparison",
    "Position",
    "PositionKey",
    "ProposalConsent",
    "ResultKind",
    "RuleKind",
    "RuleNumbers",
    "RulePattern",
    "RuleResult",
    "SourcePair",
    "authored_rules",
    "case_advice_desiderata",
    "case_positions",
    "changes_state",
    "check_case",
    "check_expectation",
    "check_expectations",
    "check_position",
    "covered_pairs",
    "covered_results",
    "covered_rules",
    "cs_action_pairs",
    "defense_goals",
    "desideratum_name",
    "distinct_keys",
    "expectation_results",
    "expectations",
    "good_practices",
    "group_positions",
    "is_covered",
    "key_of",
    "machine_of",
    "matching_practices",
    "open_desiderata",
    "option_names",
    "patterns_for",
    "reads_unobservable",
    "resolve_action",
    "rule_kind",
    "rule_label",
    "rule_number",
    "suite_failures",
    "trigger_of",
    "walk_options",
    "walk_position",
    "walk_prefixes",
]
