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

import vultron.bt.report_management.conditions as rmc
from vultron.bt.base.bt_node import ConditionCheck
from vultron.bt.base.composites import FallbackNode
from vultron.bt.base.decorators import Invert
from vultron.bt.base.node_status import NodeStatus
from vultron.bt.states import ActorState
from vultron.core.states.rm import RM


class MyTestCase(unittest.TestCase):
    def _test_generic_rm_in_state(
        self, cls: type[ConditionCheck], state: RM
    ) -> None:
        node = cls()
        node.bb = ActorState()

        assert "q_rm" in node.name
        assert state.value in node.name

        for rm_state in RM:
            node.bb.q_rm = rm_state

            node.tick()

            if rm_state == state:
                # success when they agree
                assert node.status == NodeStatus.SUCCESS
            else:
                # failure when they disagree
                assert node.status == NodeStatus.FAILURE

    def _test_generic_rm_not_in_state(
        self, cls: type[Invert], state: RM
    ) -> None:
        node = cls()
        node.bb = ActorState()

        for rm_state in RM:
            node.bb.q_rm = rm_state

            node.tick()

            if rm_state != state:
                # success when they disagree
                assert node.status == NodeStatus.SUCCESS
            else:
                # failure when they agree
                assert node.status == NodeStatus.FAILURE

    def test_rm_in_state_start(self) -> None:
        self._test_generic_rm_in_state(rmc.RMinStateStart, RM.START)

    def test_rm_in_state_closed(self) -> None:
        self._test_generic_rm_in_state(rmc.RMinStateClosed, RM.CLOSED)

    def test_rm_in_state_received(self) -> None:
        self._test_generic_rm_in_state(rmc.RMinStateReceived, RM.RECEIVED)

    def test_rm_in_state_invalid(self) -> None:
        self._test_generic_rm_in_state(rmc.RMinStateInvalid, RM.INVALID)

    def test_rm_in_state_valid(self) -> None:
        self._test_generic_rm_in_state(rmc.RMinStateValid, RM.VALID)

    def test_rm_in_state_deferred(self) -> None:
        self._test_generic_rm_in_state(rmc.RMinStateDeferred, RM.DEFERRED)

    def test_rm_in_state_accepted(self) -> None:
        self._test_generic_rm_in_state(rmc.RMinStateAccepted, RM.ACCEPTED)

    def test_rm_not_in_state_start(self) -> None:
        self._test_generic_rm_not_in_state(rmc.RMnotInStateStart, RM.START)

    def test_rm_not_in_state_closed(self) -> None:
        self._test_generic_rm_not_in_state(rmc.RMnotInStateClosed, RM.CLOSED)

    def _test_generic_multi_state_check(
        self, cls: type[FallbackNode], states: list[RM]
    ) -> None:
        node = cls()
        node.bb = ActorState()

        for rm_state in RM:
            node.bb.q_rm = rm_state

            node.tick()

            if rm_state in states:
                # success when they agree
                assert node.status == NodeStatus.SUCCESS
            else:
                # failure when they disagree
                assert node.status == NodeStatus.FAILURE

    def test_rm_in_state_deferred_or_accepted(self) -> None:
        self._test_generic_multi_state_check(
            rmc.RMinStateDeferredOrAccepted, [RM.DEFERRED, RM.ACCEPTED]
        )

    def test_rm_in_state_received_or_invalid(self) -> None:
        self._test_generic_multi_state_check(
            rmc.RMinStateReceivedOrInvalid, [RM.RECEIVED, RM.INVALID]
        )

    def test_rm_in_state_start_or_closed(self) -> None:
        self._test_generic_multi_state_check(
            rmc.RMinStateStartOrClosed, [RM.START, RM.CLOSED]
        )

    def test_rm_in_state_valid_or_deferred_or_accepted(self) -> None:
        self._test_generic_multi_state_check(
            rmc.RMinStateValidOrDeferredOrAccepted,
            [RM.VALID, RM.DEFERRED, RM.ACCEPTED],
        )


if __name__ == "__main__":
    unittest.main()
