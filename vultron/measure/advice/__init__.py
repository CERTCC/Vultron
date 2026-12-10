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

"""Case advice: each open option of a case judged goal by goal (ADR-0235).

:mod:`.goals` and :mod:`.judgment` judge each open option desideratum by
desideratum: its state, likelihood zone and move mark on each, which options
it beats, whether it is a no-harm option, and what has to go right
(:func:`judge_options`); :mod:`.options` lists the open options;
:mod:`.needed` names who controls each event still needed, and each
option; a participant's answer to its own embargo Invite is an option too
(#6677), and each embargo Invite is a goal of its invitee
(:mod:`.invite_goals`, #7043); :mod:`.views`
judges one case's options once and picks whose are listed in each view
(:func:`case_goals`); and :mod:`.hindsight` grades the step a ledger entry
took by the options open before it, as its hindsight mark (#6672).
The advice ranks no option by one case score.
"""

from vultron.measure.advice.goals import (
    GAINING_MOVES,
    LIKELY_ABOVE,
    LOSING_MOVES,
    UNLIKELY_BELOW,
    CompareRank,
    GoalJudgment,
    GoalRank,
    Mark,
    Move,
    Zone,
    goal_move,
    judge_goal,
    judge_invite,
    mark,
    zone,
)
from vultron.measure.advice.hindsight import (
    HindsightMark,
    NarrativeMark,
    hindsight_mark,
)
from vultron.measure.advice.invite_goals import (
    INVITE_ANSWER_CHANCE,
    GoalEvent,
    GoalKey,
    InviteEvent,
    InviteGoal,
    invite_goals,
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
    case_goal_keys,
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
    invite_needed,
    needed_events,
    option_controller,
    participant_controller,
    vendor_controller,
)
from vultron.measure.advice.options import (
    CHANCE_EVENTS,
    Option,
    is_chance_option,
    joint_options,
    open_options,
    option_after,
    option_label,
    owner_row,
)
from vultron.measure.advice.premises import (
    PREMISE_TEXT,
    TAKEN_AS_GIVEN,
    Premise,
    asserted_goals,
    given_text,
)
from vultron.measure.advice.views import (
    COORDINATOR_ROLES,
    NO_VENDOR,
    CaseGoals,
    case_goals,
)

__all__ = [
    "AdvisedJudgment",
    "Ask",
    "BeatenBy",
    "CHANCE_EVENTS",
    "COORDINATOR",
    "COORDINATOR_ROLES",
    "CaseGoals",
    "CaseJudgment",
    "Concern",
    "Controller",
    "ControllerKind",
    "GAINING_MOVES",
    "GROUP_ORDER",
    "CompareRank",
    "GoalEvent",
    "GoalJudgment",
    "GoalKey",
    "GoalRank",
    "INVITE_ANSWER_CHANCE",
    "InviteEvent",
    "InviteGoal",
    "PREMISE_TEXT",
    "Premise",
    "TAKEN_AS_GIVEN",
    "asserted_goals",
    "given_text",
    "Group",
    "HindsightMark",
    "LIKELY_ABOVE",
    "LOSING_MOVES",
    "Mark",
    "Move",
    "NOBODY",
    "NO_VENDOR",
    "NarrativeMark",
    "NeededEvent",
    "Option",
    "OptionJudgment",
    "UNLIKELY_BELOW",
    "Viewer",
    "Zone",
    "advise_judgments",
    "beats",
    "better_on",
    "case_desiderata",
    "case_goal_keys",
    "case_goals",
    "compare_judgments",
    "controller",
    "controls",
    "goal_move",
    "hindsight_mark",
    "holds",
    "invite_goals",
    "invite_needed",
    "is_chance_option",
    "is_neutral",
    "is_no_harm",
    "judge_each",
    "judge_goal",
    "judge_invite",
    "judge_option",
    "joint_options",
    "judge_options",
    "mark",
    "needed_events",
    "open_options",
    "option_controller",
    "option_after",
    "option_label",
    "owner_row",
    "participant_controller",
    "vendor_controller",
    "view_judgments",
    "zone",
]
