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


"""Each participant's next actions on the page: its options and the matching
good practices as one list, one group per participant (SHD-06-010).
"""

from __future__ import annotations

from collections.abc import Mapping

import streamlit as st

from vultron.measure.standing import StandingRecord
from vultron.shadow.dashboard import view
from vultron.shadow.dashboard.page.common import _table


def _show_next_actions(
    standing: StandingRecord, names: Mapping[str, str]
) -> None:
    """One group per participant, each with its list of next actions
    (:func:`~vultron.shadow.dashboard.view.participant_next_actions`).

    The page lays out what the view returns and computes nothing of its own.
    """
    st.subheader("Next actions")
    st.caption(view.NEXT_ACTIONS_NOTE)
    participants = [p.participant for p in standing.participants]
    if not participants:
        st.caption(view.NO_NEXT_ACTION)
        return
    for participant in participants:
        entries = view.participant_next_actions(standing, participant)
        label = view.next_actions_label(
            view.actor_label(participant, names), entries
        )
        with st.expander(label):
            _table(view.next_action_rows(entries, names), view.NO_NEXT_ACTION)
