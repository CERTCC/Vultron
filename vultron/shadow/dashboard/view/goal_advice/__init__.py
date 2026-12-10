#!/usr/bin/env python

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


"""The goal-by-goal case advice as the page lays it out (ADR-0235).

One picker sets whose options are listed: the whole case's, or one
participant's (SHD-03-020).  Every view judges the options on the whole
case's desiderata.  The options come in the advice's groups: no harm,
trade-offs, neutral, then beaten, each beaten option naming what beats it
and on which desiderata (SHD-03-011).  Each option lists each desideratum's
state, with a zone and a mark for one in play, best state first
(SHD-03-010); and what has to go right, by who must act, with an "ask that
participant to take that action" entry in a participant's view
(SHD-03-012, SHD-03-018).

Each controller of the joint model is named by the participants that hold
it (SHD-03-021), and a desideratum of only shared events is shown in one
row per reading (SHD-03-022).  Exact likelihoods are shown only on request (SHD-03-023).
Nothing here judges, orders or scores an option: the rows keep the
advice's order.
"""

from vultron.shadow.dashboard.view.goal_advice.groups import (
    GoalGroupView,
    GoalOptionView,
    goal_group_views,
    no_options_text,
    whose_choices,
    whose_label,
)
from vultron.shadow.dashboard.view.goal_advice.naming import (
    Names,
    goal_code,
    goal_label,
    is_shared,
)
from vultron.shadow.dashboard.view.goal_advice.rows import (
    ShownGoal,
    ask_lines,
    fraction_text,
    goal_rows,
    needed_rows,
    shown_goals,
)
from vultron.shadow.dashboard.view.goal_advice.text import (
    CONCERN_LABELS,
    EVERY_VENDOR,
    EXACT_LIKELIHOODS,
    GOALS_NOTE,
    GROUP_EMPTY,
    GROUP_NOTES,
    GROUP_TITLES,
    NAMED_VENDORS,
    NO_CASE_OPTIONS,
    NO_OPTIONS,
    NOBODY_LABEL,
    NOTHING_NEEDED,
    WHOLE_CASE,
    WHOSE_OPTIONS,
)

__all__ = [
    "CONCERN_LABELS",
    "EVERY_VENDOR",
    "EXACT_LIKELIHOODS",
    "GOALS_NOTE",
    "GROUP_EMPTY",
    "GROUP_NOTES",
    "GROUP_TITLES",
    "NAMED_VENDORS",
    "NOBODY_LABEL",
    "NOTHING_NEEDED",
    "NO_CASE_OPTIONS",
    "NO_OPTIONS",
    "WHOLE_CASE",
    "WHOSE_OPTIONS",
    "GoalGroupView",
    "GoalOptionView",
    "Names",
    "ShownGoal",
    "ask_lines",
    "fraction_text",
    "goal_code",
    "goal_group_views",
    "goal_label",
    "goal_rows",
    "is_shared",
    "needed_rows",
    "no_options_text",
    "shown_goals",
    "whose_choices",
    "whose_label",
]
