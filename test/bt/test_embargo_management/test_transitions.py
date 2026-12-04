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

import vultron.bt.embargo_management.transitions as emt
from vultron.bt.base.composites import FallbackNode
from vultron.bt.base.node_status import NodeStatus
from vultron.core.states.em import EM


class MockState:
    q_em: EM | None = None
    q_em_history: list[EM] = []


class TestEMTransitions(unittest.TestCase):
    def setUp(self) -> None:
        pass

    def tearDown(self) -> None:
        pass

    def _test_em_transition_factory(
        self,
        expect_success: Sequence[EM],
        end_state: EM,
        factory: type[FallbackNode],
    ) -> None:
        # Make sure the end state is in the list of expected success states
        if end_state not in expect_success:
            # The transitions hold their start states in a list.
            assert isinstance(expect_success, list)
            expect_success.append(end_state)

        # Expect failure for all other states
        expect_fail = [state for state in EM if state not in expect_success]

        for state in expect_success:
            # set up the node
            node = factory()
            node.bb = MockState()
            assert node.bb is not None
            assert node.bb.q_em is None
            node.bb.q_em = state
            node.setup()
            assert node.bb.q_em is not None

            assert node.tick() == NodeStatus.SUCCESS, state

        for state in expect_fail:
            # set up the node
            node = factory()
            node.bb = MockState()
            assert node.bb is not None
            assert node.bb.q_em is None
            node.bb.q_em = state
            node.setup()
            assert node.bb.q_em is not None
            assert node.tick() == NodeStatus.FAILURE, state

    def test_q_em_to_P(self) -> None:
        expect_success = emt._to_P.start_states
        end_state = emt._to_P.end_state
        factory = emt.q_em_to_P
        self._test_em_transition_factory(expect_success, end_state, factory)

    def test_q_em_to_A(self) -> None:
        expect_success = emt._to_A.start_states
        end_state = emt._to_A.end_state
        factory = emt.q_em_to_A
        self._test_em_transition_factory(expect_success, end_state, factory)

    def test_q_em_to_R(self) -> None:
        expect_success = emt._to_R.start_states
        end_state = emt._to_R.end_state
        factory = emt.q_em_to_R
        self._test_em_transition_factory(expect_success, end_state, factory)

    def test_q_em_R_to_A(self) -> None:
        expect_success = emt._R_to_A.start_states
        end_state = emt._R_to_A.end_state
        factory = emt.q_em_R_to_A
        self._test_em_transition_factory(expect_success, end_state, factory)

    def test_q_em_to_X(self) -> None:
        expect_success = emt._to_X.start_states
        end_state = emt._to_X.end_state
        factory = emt.q_em_to_X
        self._test_em_transition_factory(expect_success, end_state, factory)


if __name__ == "__main__":
    unittest.main()
