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

import vultron.bt.embargo_management.conditions as emc
from vultron.bt.base.bt_node import ConditionCheck
from vultron.bt.base.composites import FallbackNode
from vultron.bt.base.node_status import NodeStatus
from vultron.core.states.em import EM


class MockState:
    q_em: EM | None = None


class TestEmbargoManagementConditions(unittest.TestCase):
    def setUp(self) -> None:
        self.emstates = tuple(EM)
        self.checks = {
            EM.NONE: emc.EMinStateNone,
            EM.PROPOSED: emc.EMinStateProposed,
            EM.ACTIVE: emc.EMinStateActive,
            EM.REVISE: emc.EMinStateRevise,
            EM.EXITED: emc.EMinStateExited,
        }

    def tearDown(self) -> None:
        pass

    def test_q_em_in_whatever(self) -> None:
        for expect_success, check in self.checks.items():
            c = check()
            c.bb = MockState()
            c.bb.q_em = expect_success
            assert c.tick() == NodeStatus.SUCCESS, (
                f"State {expect_success} should have succeeded"
            )

            expect_fails = [x for x in self.emstates if x != expect_success]
            for state in expect_fails:
                c.bb.q_em = state
                assert c.tick() == NodeStatus.FAILURE, (
                    f"State {state} should have failed"
                )

    def test_em_in_state_active(self) -> None:
        """Test that the EMinStateActive node is instantiated with the correct state

        Returns:

        """
        cls = emc.EMinStateActive
        should_succeed = (EM.ACTIVE,)

        self._test_in_state(cls, should_succeed)

    def test_em_in_state_none(self) -> None:
        """Test that the EMinStateNone node is instantiated with the correct state

        Returns:

        """
        cls = emc.EMinStateNone
        should_succeed = (EM.NONE,)

        self._test_in_state(cls, should_succeed)

    def _test_in_state(
        self,
        cls: type[ConditionCheck | FallbackNode],
        expected_states: tuple[EM] | tuple[EM, EM] | tuple[EM, EM, EM],
    ) -> None:
        for state in EM:
            node = cls()
            node.bb = MockState()
            node.bb.q_em = state

            node.tick()

            if state in expected_states:
                assert node.status == NodeStatus.SUCCESS
            else:
                assert node.status == NodeStatus.FAILURE

    def test_em_in_state_proposed(self) -> None:
        """Test that the EMinStateProposed node is instantiated with the correct state

        Returns:

        """
        cls = emc.EMinStateProposed
        should_succeed = (EM.PROPOSED,)

        self._test_in_state(cls, should_succeed)

    def test_em_in_state_revise(self) -> None:
        """Test that the EMinStateRevise node is instantiated with the correct state

        Returns:

        """
        cls = emc.EMinStateRevise
        should_succeed = (EM.REVISE,)

        self._test_in_state(cls, should_succeed)

    def test_em_in_state_exited(self) -> None:
        """Test that the EMinStateExited node is instantiated with the correct state

        Returns:

        """
        cls = emc.EMinStateExited
        should_succeed = (EM.EXITED,)

        self._test_in_state(cls, should_succeed)

    def test_em_in_state_active_or_revise(self) -> None:
        """Test that the FallbackNode is instantiated with the correct children

        Returns:

        """
        node = emc.EMinStateActiveOrRevise
        expected_states = (EM.ACTIVE, EM.REVISE)

        self._test_in_state(node, expected_states)

    def test_em_in_state_none_or_exited(self) -> None:
        """Test that the FallbackNode is instantiated with the correct children

        Returns:

        """
        node = emc.EMinStateNoneOrExited
        expected_states = (EM.NONE, EM.EXITED)

        self._test_in_state(node, expected_states)

    def test_em_in_state_propose_or_revise(self) -> None:
        """Test that the FallbackNode is instantiated with the correct children

        Returns:

        """
        node = emc.EMinStateProposeOrRevise
        expected_states = (EM.PROPOSED, EM.REVISE)

        self._test_in_state(node, expected_states)

    def test_em_in_state_none_or_proposed_or_revise(self) -> None:
        """Test that the FallbackNode is instantiated with the correct children

        Returns:

        """
        node = emc.EMinStateNoneOrProposeOrRevise
        expected_states = (EM.NONE, EM.PROPOSED, EM.REVISE)

        self._test_in_state(node, expected_states)


if __name__ == "__main__":
    unittest.main()
