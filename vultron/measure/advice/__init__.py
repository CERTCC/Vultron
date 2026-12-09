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

"""Case advice: each open option of a case in a band by its outcome shifts
(ADR-0200), and judged goal by goal (ADR-0235).

:mod:`.shifts` reads each vendor's outcome shift from the walk of ADR-0182;
:mod:`.bands` puts the options in bands and layers and marks them; and
:mod:`.case` reads a case's standing record into the typed
:class:`CaseAdvice` the case shadow tool shows (ADR-0190); and
:mod:`.hindsight` grades the step a ledger entry took by the advice open
before it, as its hindsight mark (#6672).  :mod:`.goals` and
:mod:`.judgment` judge each open option desideratum by desideratum: its
state, likelihood zone and move mark on each, which options it beats, whether
it is a no-harm option, and what has to go right (:func:`judge_options`);
:mod:`.views` judges one case's options once and picks whose are listed in
each view (:func:`case_goals`).
They sit beside the bands, which stay until the new comparison is checked.
The advice ranks no option by one case score.
"""

from vultron.measure.advice.bands import (
    BAND_ORDER,
    Band,
    Harm,
    OptionAdvice,
    Part,
    advise,
    band,
    deciding_parts,
    deepest_layer,
    dominates,
    harms,
    layers,
)
from vultron.measure.advice.case import (
    BAND_COLOUR_MAPS,
    CHANCE_EVENT,
    COORDINATOR_ROLES,
    DOMINATED_BY_HARM_FREE,
    HARM_NOTE,
    HELP_TEXT,
    KEEPS_EVERY_STATE,
    AdvisedOption,
    BandAdvice,
    CaseAdvice,
    ColourMap,
    UnbandedOption,
    VendorHarm,
    VendorShift,
    case_advice,
    unbanded_reason,
)
from vultron.measure.advice.goals import (
    GAINING_MOVES,
    LIKELY_ABOVE,
    LOSING_MOVES,
    LOWERING_MARKS,
    RAISING_MARKS,
    UNLIKELY_BELOW,
    GoalJudgment,
    GoalRank,
    Mark,
    Move,
    Zone,
    judge_goal,
    mark,
    zone,
)
from vultron.measure.advice.hindsight import (
    HindsightMark,
    NarrativeMark,
    hindsight_mark,
)
from vultron.measure.advice.judgment import (
    GROUP_ORDER,
    AdvisedJudgment,
    BeatenBy,
    CaseJudgment,
    Group,
    OptionJudgment,
    advise_judgments,
    beats,
    better_on,
    case_desiderata,
    compare_judgments,
    controls,
    is_neutral,
    is_no_harm,
    judge_each,
    judge_option,
    judge_options,
    view_judgments,
)
from vultron.measure.advice.needed import (
    COORDINATOR,
    NOBODY,
    Ask,
    Concern,
    Controller,
    ControllerKind,
    NeededEvent,
    Viewer,
    controller,
    holds,
    needed_events,
    vendor_controller,
)
from vultron.measure.advice.shifts import (
    CHANCE_EVENTS,
    ScopeParts,
    ScopeShift,
    chance_values,
    open_options,
    option_shifts,
    outcome_shift,
    scope_shift,
)
from vultron.measure.advice.views import NO_VENDOR, CaseGoals, case_goals

__all__ = [
    "GAINING_MOVES",
    "LOSING_MOVES",
    "BAND_COLOUR_MAPS",
    "BAND_ORDER",
    "CHANCE_EVENT",
    "CHANCE_EVENTS",
    "COORDINATOR",
    "COORDINATOR_ROLES",
    "DOMINATED_BY_HARM_FREE",
    "GROUP_ORDER",
    "HARM_NOTE",
    "HELP_TEXT",
    "KEEPS_EVERY_STATE",
    "LIKELY_ABOVE",
    "LOWERING_MARKS",
    "NOBODY",
    "NO_VENDOR",
    "RAISING_MARKS",
    "UNLIKELY_BELOW",
    "AdvisedJudgment",
    "AdvisedOption",
    "Ask",
    "Band",
    "BandAdvice",
    "BeatenBy",
    "CaseAdvice",
    "CaseGoals",
    "CaseJudgment",
    "ColourMap",
    "Concern",
    "Controller",
    "ControllerKind",
    "GoalJudgment",
    "GoalRank",
    "Group",
    "Harm",
    "HindsightMark",
    "Mark",
    "Move",
    "NarrativeMark",
    "NeededEvent",
    "OptionAdvice",
    "OptionJudgment",
    "Part",
    "ScopeParts",
    "ScopeShift",
    "UnbandedOption",
    "VendorHarm",
    "VendorShift",
    "Viewer",
    "Zone",
    "advise",
    "advise_judgments",
    "band",
    "beats",
    "better_on",
    "case_advice",
    "case_desiderata",
    "case_goals",
    "compare_judgments",
    "chance_values",
    "controller",
    "controls",
    "deciding_parts",
    "deepest_layer",
    "dominates",
    "harms",
    "hindsight_mark",
    "holds",
    "is_neutral",
    "is_no_harm",
    "judge_each",
    "judge_goal",
    "judge_option",
    "judge_options",
    "layers",
    "mark",
    "needed_events",
    "open_options",
    "option_shifts",
    "outcome_shift",
    "scope_shift",
    "unbanded_reason",
    "vendor_controller",
    "view_judgments",
    "zone",
]
