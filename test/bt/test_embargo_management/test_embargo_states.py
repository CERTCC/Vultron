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

from vultron.core.states.em import EM


class TestEmbargoStates(unittest.TestCase):
    def setUp(self) -> None:
        pass

    def tearDown(self) -> None:
        pass

    def test_embargo_states(self) -> None:
        assert EM.NONE is EM.NONE
        assert EM.NONE is EM.N
        assert EM.PROPOSED is EM.P
        assert EM.ACTIVE is EM.A
        assert EM.REVISE is EM.R
        assert EM.EXITED is EM.X

    def test_embargo_state_names(self) -> None:
        assert EM.N.name == "NONE"
        assert EM.P.name == "PROPOSED"
        assert EM.A.name == "ACTIVE"
        assert EM.R.name == "REVISE"
        assert EM.X.name == "EXITED"


if __name__ == "__main__":
    unittest.main()
