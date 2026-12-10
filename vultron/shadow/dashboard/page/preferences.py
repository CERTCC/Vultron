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

"""The path preferences: each participant's embargo Invites, the case's
embargo, how long it outlived each public signal against the allowance, each
report closure against the closer's completion events, and its embargo
breaches, each with what every status said about it.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta

import streamlit as st

from vultron.measure.preferences import PathPreferences
from vultron.shadow.dashboard import view
from vultron.shadow.dashboard.minimap import markdown_literal
from vultron.shadow.dashboard.page.common import _table


def _show_path_preferences(
    preferences: PathPreferences,
    names: Mapping[str, str],
    allowance: timedelta,
) -> None:
    """*preferences* under their own heading, the outlive goal judged
    against *allowance*.

    Names, evidence titles and links come from the case's source, so every
    line drawn as Markdown is escaped first: an image in one would have the
    browser fetch an outside URL.
    """
    st.subheader("Path preferences")
    st.markdown("**Embargo Invites**")
    _table(view.invite_rows(preferences.participants, names), "None.")
    st.caption(view.INVITES_NOTE)
    case = preferences.case
    st.markdown("**Embargo**")
    for line in view.embargo_lines(case, names):
        st.markdown(f"- {markdown_literal(line)}")
    st.markdown("**Embargo against public signals**")
    st.caption(view.allowance_line(allowance))
    _table(view.outlive_rows(case.outlive), view.NO_OUTLIVE)
    if case.outlive:
        st.caption(view.OUTLIVE_NOTE)
    st.markdown("**Report closures**")
    _table(view.closure_rows(preferences.closures, names), view.NO_CLOSURE)
    if preferences.closures:
        st.caption(view.CLOSURES_NOTE)
    st.markdown("**Embargo breaches**")
    if not case.embargo_breaches:
        st.caption(view.NO_BREACH)
        return
    st.caption(view.BREACHES_NOTE)
    for breach in case.embargo_breaches:
        st.markdown(markdown_literal(view.breach_line(breach)))
        _table(view.perspective_rows(breach, names), "None.")
        evidence = view.evidence_lines(breach)
        if evidence:
            st.caption(markdown_literal("Evidence: " + "; ".join(evidence)))


__all__: list[str] = []
