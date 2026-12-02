#  Copyright (c) 2023 Carnegie Mellon University and Contributors.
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


import unittest
from itertools import product

import pytest

import vultron.core.states.cs as s


class MyTestCase(unittest.TestCase):
    def setUp(self) -> None:
        vfd = ["vfd", "Vfd", "VFd", "VFD"]
        pxa = ["pxa", "Pxa", "pXa", "pxA", "PXa", "pXA", "PxA", "PXA"]

        self.states = [a + b for (a, b) in product(vfd, pxa)]

        assert len(self.states) == 32

    @pytest.mark.spec("CSB-17-001")
    def test_state_string_to_enums(self) -> None:
        for state_string in self.states:
            vf, d, pxa = s.state_string_to_enums(state_string)
            assert state_string[:2] == vf.name
            assert state_string[2:3] == d.name
            assert state_string[3:] == pxa.name

    @pytest.mark.spec("CSB-17-001")
    def test_state_string_to_enum2(self) -> None:
        for state_string in self.states:
            result = s.state_string_to_enum2(state_string)
            # for each character in state string, check that the string value matches
            for i, c in enumerate(state_string):
                assert c == str(result[i])

    @pytest.mark.spec("CSB-17-001")
    def test_CS_vfdpxa(self) -> None:
        for state_string in self.states:
            vf_str = state_string[:2]
            d_str = state_string[2:3]
            pxa_str = state_string[3:]

            cs = getattr(s.CS, state_string)
            assert state_string == cs.name

            vf = getattr(s.CS_vf, vf_str)
            assert vf_str == vf.name
            assert vf == cs.value.vf_state
            assert vf_str == cs.value.vf_state.name

            d = getattr(s.CS_d, d_str)
            assert d_str == d.name
            assert d == cs.value.d_state
            assert d_str == cs.value.d_state.name

            pxa = getattr(s.CS_pxa, pxa_str)
            assert pxa_str == pxa.name
            assert pxa == cs.value.pxa_state
            assert pxa_str == cs.value.pxa_state.name


if __name__ == "__main__":
    unittest.main()
