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


"""The goal-by-goal case advice on the page (ADR-0235), beside the bands.

One picker sets whose options are listed: the whole case's or one
participant's (SHD-03-020).  A check box shows the exact likelihoods
(SHD-03-023).  Each pick is kept in session state for the case, so a
followed case, which draws the section anew for each reading, keeps it.
"""

from __future__ import annotations

from collections.abc import Mapping

import streamlit as st

from vultron.measure.advice import CaseGoals
from vultron.shadow.dashboard.page.common import _table
from vultron.shadow.dashboard.view import goal_advice as goal_view

#: The session key that keeps the picked participant, by case.
WHOSE_KEY = "goal_advice_whose"

#: The session key that keeps whether exact likelihoods are shown.
EXACT_KEY = "goal_advice_exact"

#: The widget keys, before their draw number: one run may draw the
#: section once per reading of a followed case.
WHOSE_WIDGET_KEY = "goal_advice_whose_picker"
EXACT_WIDGET_KEY = "goal_advice_exact_box"


def _keep(key: str, widget_key: str, case_id: str) -> None:
    """Keep the value the widget under *widget_key* now holds, for
    *case_id*."""
    st.session_state[key] = (case_id, st.session_state[widget_key])


def _kept[T](key: str, case_id: str, choices: tuple[T, ...], default: T) -> T:
    """The value kept under *key* for *case_id*, if it is one of
    *choices*; *default* otherwise."""
    kept = st.session_state.get(key)
    if kept is None or kept[0] != case_id or kept[1] not in choices:
        return default
    return kept[1]


def _pick_whose(
    goals: CaseGoals, names: Mapping[str, str], draw: int
) -> str | None:
    """Draw the picker for whose options are shown and return the pick."""
    choices = goal_view.whose_choices(goals)
    widget_key = f"{WHOSE_WIDGET_KEY}-{draw}"
    st.session_state[widget_key] = _kept(
        WHOSE_KEY, goals.case_id, choices, None
    )
    picked: str | None = st.selectbox(
        goal_view.WHOSE_OPTIONS,
        options=choices,
        format_func=lambda choice: goal_view.whose_label(choice, names),
        key=widget_key,
        on_change=_keep,
        args=(WHOSE_KEY, widget_key, goals.case_id),
    )
    return picked


def _pick_exact(case_id: str, draw: int) -> bool:
    """Draw the check box for exact likelihoods and return whether it is
    ticked."""
    widget_key = f"{EXACT_WIDGET_KEY}-{draw}"
    st.session_state[widget_key] = _kept(
        EXACT_KEY, case_id, (True, False), False
    )
    return st.checkbox(
        goal_view.EXACT_LIKELIHOODS,
        key=widget_key,
        on_change=_keep,
        args=(EXACT_KEY, widget_key, case_id),
    )


def _show_option(option: goal_view.GoalOptionView) -> None:
    with st.expander(f"{option.label} ({option.summary})"):
        for line in option.beaten_by:
            st.markdown(f"- {line}")
        if option.gives_up:
            st.markdown(f"Gives up: {option.gives_up}")
        _table(option.goals, "No desideratum.")
        st.markdown("**What has to go right**")
        _table(option.needed, goal_view.NOTHING_NEEDED)
        for line in option.asks:
            st.markdown(f"- {line}")


def _show_goal_advice(
    goals: CaseGoals | None, names: Mapping[str, str], draw: int = 0
) -> None:
    """The open options judged goal by goal, in the picked view (ADR-0235).

    The page lays out what :func:`~vultron.measure.advice.case_goals`
    returns and judges nothing of its own.
    """
    st.subheader("Case advice, goal by goal")
    if goals is None:
        return
    if goals.unjudged is not None:
        st.caption(goals.unjudged)
        return
    whose = _pick_whose(goals, names, draw)
    exact = _pick_exact(goals.case_id, draw)
    st.caption(goal_view.GOALS_NOTE)
    groups = goal_view.goal_group_views(goals, whose, names, exact)
    if not any(g.options for g in groups):
        st.caption(goal_view.no_options_text(whose))
        return
    for group in groups:
        st.markdown(f"**{group.title}**")
        st.caption(group.note)
        if not group.options:
            st.caption(group.empty)
        for option in group.options:
            _show_option(option)


__all__ = [
    "EXACT_KEY",
    "EXACT_WIDGET_KEY",
    "WHOSE_KEY",
    "WHOSE_WIDGET_KEY",
]
