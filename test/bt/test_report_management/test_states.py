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
from collections.abc import Sequence

import pytest

from vultron.core.states.rm import (
    RM,
    RM_ACTIVE,
    RM_CLOSABLE,
    RM_UNCLOSED,
)


class MyTestCase(unittest.TestCase):
    @pytest.mark.spec("RMB-01-001")
    def test_rm_enum(self) -> None:
        assert len(RM) > 0

        for medname in [
            "START",
            "RECEIVED",
            "INVALID",
            "VALID",
            "DEFERRED",
            "ACCEPTED",
            "CLOSED",
        ]:
            shortname = medname[0]
            assert hasattr(RM, shortname), f"RM does not have {shortname}"
            assert medname == getattr(RM, shortname).value, (
                f"RM.{shortname} does not have value {medname}"
            )

            assert hasattr(RM, medname), f"RM does not have {medname}"
            assert medname == getattr(RM, medname).value, (
                f"RM.{medname} does not have value {medname}"
            )

            longname = f"REPORT_MANAGEMENT_{medname}"
            assert hasattr(RM, longname), f"RM does not have {longname}"
            assert medname == getattr(RM, longname).value, (
                f"RM.{longname} does not have value {medname}"
            )

    def _test_convenience_aliases(
        self,
        alias: tuple[RM, RM, RM, RM]
        | tuple[RM, RM, RM, RM, RM, RM]
        | tuple[RM, RM, RM],
        values: Sequence[RM],
    ) -> None:
        for s in RM:
            if s in values:
                assert s in alias
            else:
                assert s not in alias

    @pytest.mark.spec("RMB-14-001")
    @pytest.mark.spec("RMB-14-004")
    def test_closable(self) -> None:
        self._test_convenience_aliases(RM_CLOSABLE, (RM.R, RM.I, RM.D, RM.A))

    def test_unclosed(self) -> None:
        self._test_convenience_aliases(
            RM_UNCLOSED, (RM.S, RM.R, RM.I, RM.V, RM.D, RM.A)
        )

    def test_active(self) -> None:
        self._test_convenience_aliases(RM_ACTIVE, (RM.R, RM.V, RM.A))


if __name__ == "__main__":
    unittest.main()
