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


"""Each participant's next actions on the page, run headless with
Streamlit's ``AppTest``: its options and the matching good practices as one
list (ADR-0235).

Spec: SHD-06-010.
"""

from __future__ import annotations

import pytest
from streamlit.testing.v1 import AppTest

from test.measure.history.builders import two_vendors_ledger
from test.shadow.dashboard._support import TIMEOUT, texts
from vultron.measure.standing import case_standing
from vultron.shadow.dashboard import view

_PAGE = """
from test.measure.history.builders import two_vendors_ledger
from vultron.measure.standing import case_standing
from vultron.shadow.dashboard.page.next_actions import _show_next_actions

_show_next_actions(case_standing(two_vendors_ledger().case_ledger()), {})
"""


@pytest.fixture(scope="module")
def next_actions_app() -> AppTest:
    at = AppTest.from_string(_PAGE, default_timeout=TIMEOUT).run()
    assert not at.exception
    return at


@pytest.mark.spec("SHD-06-010")
def test_each_participant_shows_its_options_and_good_practices_as_one_list(
    next_actions_app: AppTest,
) -> None:
    at = next_actions_app
    assert texts(at.subheader) == ["Next actions"]
    assert view.NEXT_ACTIONS_NOTE in texts(at.caption)
    standing = case_standing(two_vendors_ledger().case_ledger())
    expected = [
        view.next_action_rows(
            view.participant_next_actions(standing, p.participant), {}
        )
        for p in standing.participants
    ]
    assert len(at.expander) == len(standing.participants)
    assert any(expected), "every participant's list is empty"
    for group, rows in zip(at.expander, expected, strict=True):
        if not rows:
            assert view.NO_NEXT_ACTION in texts(group.caption)
            continue
        (frame,) = group.dataframe
        assert frame.value.columns.tolist() == [
            "Kind",
            "Action",
            "Vendor",
            "Why",
        ]
        assert frame.value.to_dict("records") == rows


_GAPPED_PAGE = """
from vultron.measure.standing import StandingGap, StandingRecord
from vultron.shadow.dashboard.page.next_actions import _show_next_actions

_show_next_actions(
    StandingRecord(
        case_id="c",
        end_confirmed=False,
        gap=StandingGap(missing_log_indices=[1]),
    ),
    {},
)
"""


@pytest.mark.spec("SHD-06-010")
def test_a_record_with_no_participants_says_so() -> None:
    at = AppTest.from_string(_GAPPED_PAGE, default_timeout=TIMEOUT).run()
    assert not at.exception
    assert texts(at.subheader) == ["Next actions"]
    assert view.NO_NEXT_ACTION in texts(at.caption)
    assert not at.expander
