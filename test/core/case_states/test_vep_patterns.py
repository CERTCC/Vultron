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

import vultron.core.scoring.vep
from vultron.core.case_states.hypercube import CVDmodel
from vultron.core.case_states.patterns import vep


class MyTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.model = CVDmodel()

    def tearDown(self) -> None:
        pass

    def test_vep(self) -> None:
        for state in self.model.states:
            result = vep.vep(state)
            # result should always be a list of non-zero length of strings of non-zero length
            assert isinstance(result, list)
            assert len(result) > 0
            for item in result:
                assert isinstance(item, vultron.core.scoring.vep.VEP)


if __name__ == "__main__":
    unittest.main()
