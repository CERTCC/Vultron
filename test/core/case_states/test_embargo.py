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


import unittest

import pytest

import vultron.core.case_states.hypercube as sg
import vultron.core.case_states.patterns.embargo as mb
from vultron.errors import StateValidationError


class MyTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.model = sg.CVDmodel()

    def tearDown(self) -> None:
        pass

    def test_reject_bogus_states(self) -> None:
        funcs = [mb.can_start_embargo, mb.embargo_viable]
        bogus_states = ["abbso", "abs", "absd", "absdx", "absdxa", "absdpxa"]
        for func in funcs:
            for state in bogus_states:
                with pytest.raises(StateValidationError):
                    func(state)

    def test_embargo_viable(self) -> None:
        m = self.model

        # walk all the states and check the embargo_viable function
        for state in m.states:
            if "pxa" in state:
                assert mb.embargo_viable(state)
            else:
                assert not mb.embargo_viable(state)

    def test_can_start_embargo(self) -> None:
        m = self.model

        # walk all the states and check the can_start_embargo function
        for state in m.states:
            if "dpxa" in state:
                assert mb.can_start_embargo(state)
            else:
                assert not mb.can_start_embargo(state)


if __name__ == "__main__":
    unittest.main()
