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

"""Tests for the case-creation helper's proposal arguments.

A received proposal passed as ``event`` already fixes the proposal's
shape, so a shaping flag passed beside it would be silently ignored; the
helper refuses the combination instead.
"""

import pytest

from test.support.case_creation import (
    accept_case_proposal,
    case_proposal_event,
)


def test_a_policy_flag_beside_an_event_is_refused() -> None:
    """``event`` with ``with_policy`` raises instead of being ignored."""
    with pytest.raises(ValueError, match="event already fixes the proposal"):
        accept_case_proposal(event=case_proposal_event(), with_policy=True)


def test_a_public_exploit_flag_beside_an_event_is_refused() -> None:
    """``event`` with ``exploit_public`` raises instead of being ignored."""
    with pytest.raises(ValueError, match="event already fixes the proposal"):
        accept_case_proposal(event=case_proposal_event(), exploit_public=True)
