#  Copyright (c) 2023-2025 Carnegie Mellon University and Contributors.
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
from enum import Enum

import vultron.core.case_states.patterns.cvss31 as cvss
from vultron.core.case_states.hypercube import CVDmodel


class MyTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.model = CVDmodel()

    def tearDown(self) -> None:
        pass

    def test_find_matches(self) -> None:
        for patterndict in [cvss.CVSS_31_E_, cvss.CVSS_31_RL_]:
            for state in self.model.states:
                result = cvss.find_matches(state, patterndict)
                # result should always be a list of non-zero length of strings of non-zero length
                assert isinstance(result, list)
                for item in result:
                    assert isinstance(item, Enum)

    def test_cvss_31(self) -> None:
        for state in self.model.states:
            result = cvss.cvss_31(state)
            # result should always be a list of non-zero length of strings of non-zero length
            assert isinstance(result, list)
            for item in result:
                assert isinstance(item, Enum)

    def test_cvss_exploitation_state(self) -> None:
        for state in self.model.states:
            result = cvss.find_matches(state, cvss.CVSS_31_E_)
            # if A in state, then Exploitation: Active should be in result
            if "A" in state:
                assert cvss.CVSS_31_E.HIGH in result
                assert cvss.CVSS_31_E.FUNCTIONAL in result
            elif "X" in state:
                assert cvss.CVSS_31_E.HIGH in result
                assert cvss.CVSS_31_E.FUNCTIONAL in result
                assert cvss.CVSS_31_E.PROOF_OF_CONCEPT in result
            else:
                assert cvss.CVSS_31_E.UNPROVEN in result
                assert cvss.CVSS_31_E.NOT_DEFINED in result

                assert cvss.CVSS_31_E.PROOF_OF_CONCEPT not in result
                assert cvss.CVSS_31_E.FUNCTIONAL not in result
                assert cvss.CVSS_31_E.HIGH not in result


if __name__ == "__main__":
    unittest.main()
