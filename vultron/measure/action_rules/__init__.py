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
"""Action rules across CS, RM, EM and PEC, authored and generated, compared
(ADR-0216); each authored rule a good practice or an expectation (ADR-0235).

* :mod:`.model` — one vendor's position, the pattern language, and the
  authored rule with its roles, action and desiderata.
* :mod:`.authored` — the authored table: each ``CS_ACTION_RULES`` pair
  carried over, narrowed where another machine changes what it is.
* :mod:`.kinds` — each authored rule is a good practice or an expectation
  (ADR-0235), and the good practices that match a position.
* :mod:`.expectations` — each expectation checked against the goal-by-goal
  judgement at every valid position of one vendor its pattern matches.
* :mod:`.verdicts` — each option's band for one vendor, read from case advice:
  for a live case's vendors, and for every valid position of one vendor.
* :mod:`.generated` — those bands grouped into generated rules.
* :mod:`.goals` — the path preferences a rule may name in place of
  desiderata: the terms goal.
* :mod:`.terms` — a live case's terms marks at one point, which a
  terms-goal rule is judged on.
* :mod:`.compare` — the comparison, position by position; :mod:`.results`
  its five results.
* :mod:`.report` — the comparison over every valid position of one vendor,
  rule by rule, for the generated docs page.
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
from vultron.measure.action_rules.compare import (
    compare_point,
    compare_points,
    rule_option,
    undecided_reason,
)
from vultron.measure.action_rules.expectations import (
    ExpectationResult,
    NamedGoal,
    Outcome,
    check_expectation,
    check_expectations,
    expectation_results,
    suite_failures,
)
from vultron.measure.action_rules.generated import (
    ConditionalBranch,
    ConditionalVerdict,
    GeneratedRule,
    conditional_verdicts,
    conditionals_from,
    generated_rules,
    option_role,
    rules_from,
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
    changes_state,
    expectations,
    good_practices,
    matching_practices,
    reads_unobservable,
    resolve_action,
    rule_kind,
)
from vultron.measure.action_rules.model import (
    ACTION_OPTIONS,
    ANY_ROLE,
    NO_STATE_ACTIONS,
    SCORED_MACHINES,
    AuthoredRule,
    ConsentReading,
    Machine,
    MatchStatus,
    PatternMatch,
    Position,
    ProposalConsent,
    RulePattern,
    SourcePair,
    case_advice_desiderata,
    cs_action_pairs,
    desideratum_name,
    machine_of,
    option_names,
    trigger_of,
)
from vultron.measure.action_rules.numbering import (
    RuleNumbers,
    rule_label,
    rule_number,
)
from vultron.measure.action_rules.results import (
    CONSENT_UNDECIDED,
    FLAGGED,
    FORCED_STEP,
    NO_STATE_CHANGE,
    NO_TERMS_DECISION,
    NOT_MEASURED,
    TERMS_UNDECIDED,
    DesideratumShift,
    PointComparison,
    ResultKind,
    RuleResult,
)
from vultron.measure.action_rules.terms import TermsReading, made_from
from vultron.measure.action_rules.verdicts import (
    VENDOR,
    OptionVerdict,
    VendorPoint,
    VendorScore,
    case_points,
    case_positions,
    open_desiderata,
    point_at,
    point_prefix,
    vendor_points,
    vendor_score,
    vendor_verdicts,
)

__all__ = [
    "ACTION_OPTIONS",
    "ANY_ROLE",
    "AuthoredRule",
    "CONSENT_UNDECIDED",
    "ConditionalBranch",
    "ConditionalVerdict",
    "ConsentReading",
    "ExpectationResult",
    "DesideratumShift",
    "FLAGGED",
    "FORCED_STEP",
    "GeneratedRule",
    "Machine",
    "MatchStatus",
    "NON_VENDOR",
    "NOT_MEASURED",
    "NOT_THE_OWNER",
    "NO_STATE_ACTIONS",
    "NO_STATE_CHANGE",
    "NO_TERMS_DECISION",
    "NamedGoal",
    "OPEN_BLIND_SPOTS",
    "OUTLIVE_GOAL",
    "OptionVerdict",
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
    "SCORED_MACHINES",
    "SourcePair",
    "TERMS_DECISIONS",
    "TERMS_GOAL",
    "TERMS_UNDECIDED",
    "TermsReading",
    "VENDOR",
    "VendorPoint",
    "VendorScore",
    "authored_rules",
    "case_advice_desiderata",
    "case_points",
    "case_positions",
    "changes_state",
    "check_expectation",
    "check_expectations",
    "compare_point",
    "compare_points",
    "conditional_verdicts",
    "conditionals_from",
    "cs_action_pairs",
    "desideratum_name",
    "expectation_results",
    "expectations",
    "generated_rules",
    "good_practices",
    "distinct_keys",
    "group_positions",
    "key_of",
    "patterns_for",
    "machine_of",
    "made_from",
    "matching_practices",
    "open_desiderata",
    "option_names",
    "option_role",
    "point_at",
    "point_prefix",
    "resolve_action",
    "reads_unobservable",
    "rule_kind",
    "rule_label",
    "rule_number",
    "rule_option",
    "rules_from",
    "suite_failures",
    "trigger_of",
    "undecided_reason",
    "vendor_points",
    "vendor_score",
    "vendor_verdicts",
]
