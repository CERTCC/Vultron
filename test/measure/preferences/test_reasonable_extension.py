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
"""The reasonable extension of the terms check (VP-14-016, ADR-0230).

While some vendor's fix is not ready, an extension that a quorum of
participants agreed to is reasonable, so the Case Owner accepting it is
marked good. The terms check reads the quorum share from a parameter; this
prototype sets it to one (``notes/embargo-terms.md`` § "The reasonable
extension"). The check is built (CEH-09); the parameter is not yet.
"""

from fractions import Fraction

import pytest

from vultron.measure import preferences


@pytest.mark.xfail(
    strict=True,
    reason="VP-14-016: the terms check has no quorum share yet. Tracked by #7123.",
)
@pytest.mark.spec("VP-14-016")
def test_the_quorum_share_defaults_to_every_counted_participant() -> None:
    assert vars(preferences).get("EXTENSION_QUORUM_SHARE") == Fraction(1)
