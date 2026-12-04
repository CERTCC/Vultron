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
from collections.abc import Sequence

import vultron.bt.report_management.transitions as rmt
from vultron.bt.base.composites import FallbackNode
from vultron.bt.base.node_status import NodeStatus
from vultron.core.states.rm import RM


class MockState:
    q_rm: RM | None = None
    q_rm_history: list[RM] = []


class TestRMTransitions(unittest.TestCase):
    def setUp(self) -> None:
        pass

    def tearDown(self) -> None:
        pass

    def _test_rm_transition_factory(
        self,
        expect_success: Sequence[RM],
        end_state: RM,
        factory: type[FallbackNode],
    ) -> None:
        # Make sure the end state is in the list of expected success states
        if end_state not in expect_success:
            # The transitions hold their start states in a list.
            assert isinstance(expect_success, list)
            expect_success.append(end_state)

        # Expect failure for all other states
        expect_fail = [
            state for state in rmt.RM if state not in expect_success
        ]

        for state in expect_success:
            # set up the node
            node = factory()
            node.bb = MockState()
            assert node.bb is not None
            assert node.bb.q_rm is None
            node.bb.q_rm = state
            node.setup()
            assert node.bb.q_rm is not None

            assert node.tick() == NodeStatus.SUCCESS

        for state in expect_fail:
            # set up the node
            node = factory()
            node.bb = MockState()
            assert node.bb is not None
            assert node.bb.q_rm is None
            node.bb.q_rm = state
            node.setup()
            assert node.bb.q_rm is not None

            assert node.tick() == NodeStatus.FAILURE

    def test_q_rm_to_R(self) -> None:
        expect_success = rmt._to_R.start_states
        end_state = rmt._to_R.end_state
        factory = rmt.q_rm_to_R
        self._test_rm_transition_factory(expect_success, end_state, factory)

    def test_q_rm_to_I(self) -> None:
        expect_success = rmt._to_I.start_states
        end_state = rmt._to_I.end_state
        factory = rmt.q_rm_to_I
        self._test_rm_transition_factory(expect_success, end_state, factory)

    def test_q_rm_to_V(self) -> None:
        expect_success = rmt._to_V.start_states
        end_state = rmt._to_V.end_state
        factory = rmt.q_rm_to_V
        self._test_rm_transition_factory(expect_success, end_state, factory)

    def test_q_rm_to_D(self) -> None:
        expect_success = rmt._to_D.start_states
        end_state = rmt._to_D.end_state
        factory = rmt.q_rm_to_D
        self._test_rm_transition_factory(expect_success, end_state, factory)

    def test_q_rm_to_A(self) -> None:
        expect_success = rmt._to_A.start_states
        end_state = rmt._to_A.end_state
        factory = rmt.q_rm_to_A
        self._test_rm_transition_factory(expect_success, end_state, factory)

    def test_q_rm_to_C(self) -> None:
        expect_success = rmt._to_C.start_states
        end_state = rmt._to_C.end_state
        factory = rmt.q_rm_to_C
        self._test_rm_transition_factory(expect_success, end_state, factory)


if __name__ == "__main__":
    unittest.main()
