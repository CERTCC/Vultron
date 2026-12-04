#  Copyright (c) 2023 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  (“Third Party Software”). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University
#
#  See LICENSE for details

import unittest

from vultron.core.states.rm import (
    RM,
    RM_ACTIVE,
    RM_CLOSABLE,
    RM_UNCLOSED,
)


class MyTestCase(unittest.TestCase):
    def setUp(self) -> None:
        pass

    def tearDown(self) -> None:
        pass

    def test_report_management_states(self) -> None:
        assert RM.START is RM.S
        assert RM.RECEIVED is RM.R
        assert RM.INVALID is RM.I
        assert RM.VALID is RM.V
        assert RM.DEFERRED is RM.D
        assert RM.ACCEPTED is RM.A
        assert RM.CLOSED is RM.C

    def test_report_management_state_names(self) -> None:
        assert RM.S.name == "START"
        assert RM.R.name == "RECEIVED"
        assert RM.I.name == "INVALID"
        assert RM.V.name == "VALID"
        assert RM.D.name == "DEFERRED"
        assert RM.A.name == "ACCEPTED"
        assert RM.C.name == "CLOSED"

    def test_rm_closable(self) -> None:
        assert RM.S not in RM_CLOSABLE
        assert RM.R in RM_CLOSABLE

        assert RM.I in RM_CLOSABLE

        assert RM.V not in RM_CLOSABLE

        assert RM.D in RM_CLOSABLE
        assert RM.A in RM_CLOSABLE

        assert RM.C not in RM_CLOSABLE

    def test_rm_unclosed(self) -> None:
        assert RM.S in RM_UNCLOSED
        assert RM.R in RM_UNCLOSED
        assert RM.I in RM_UNCLOSED
        assert RM.V in RM_UNCLOSED
        assert RM.D in RM_UNCLOSED
        assert RM.A in RM_UNCLOSED

        assert RM.C not in RM_UNCLOSED

    def test_rm_active(self) -> None:
        assert RM.S not in RM_ACTIVE

        assert RM.R in RM_ACTIVE

        assert RM.I not in RM_ACTIVE

        assert RM.V in RM_ACTIVE

        assert RM.D not in RM_ACTIVE

        assert RM.A in RM_ACTIVE

        assert RM.C not in RM_ACTIVE


if __name__ == "__main__":
    unittest.main()
