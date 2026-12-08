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

import re
import unittest
from collections.abc import Callable
from itertools import product
from typing import Any

# noinspection PyProtectedMember
import vultron.bt.messaging.inbound._behaviors.cs_messages as vmc
from vultron.bt.base.bt_node import ConditionCheck
from vultron.bt.base.composites import SequenceNode
from vultron.bt.base.node_status import NodeStatus
from vultron.bt.messaging.states import MessageTypes, MessageTypes as Mt
from vultron.core.states.cs import CS


class MockMsg:
    msg_type: Mt | None = None


def mock_emit(*args: object) -> None:
    pass


class MockState:
    current_message: MockMsg | None = None
    q_cs: CS | None = None
    name: str = "Foo"
    emit_func: Callable[[Any], Any] = mock_emit
    msg_history: list = []
    msgs_emitted_this_tick: list = []
    incoming_messages: list = []
    q_cs_history: list = []


class MyTestCase(unittest.TestCase):
    def test_handle_cp(self) -> None:
        self._test_loop(vmc._HandleCp, Mt.CP, "...P..")

    def test_handle_ca(self) -> None:
        self._test_loop(vmc._HandleCa, Mt.CA, ".....A")

    def test_handle_cx(self) -> None:
        """
        Test that the _HandleCx node transitions to the correct state based on the
        current message type and the current
        case state.
        """
        cls = vmc._HandleCx
        expect_success_on = Mt.CX
        pattern = "...PX."  # pX is not usually valid because X implies P, so we should see a transition to P as well

        self._test_loop(cls, expect_success_on, pattern)

    def _test_loop(
        self,
        cls: type[SequenceNode],
        expect_success_on: MessageTypes,
        pattern: str,
    ) -> None:
        for msg_type, q_cs in product(Mt, CS):
            with self.subTest(
                cls=cls,
                msg_type=msg_type,
                q_cs=q_cs,
                expect_success_on=expect_success_on,
                pattern=pattern,
            ):
                # set up the node
                node = self._build_and_tick(cls, msg_type, q_cs)

                if node.bb.current_message.msg_type == expect_success_on:
                    assert node.status == NodeStatus.SUCCESS
                    assert re.search(pattern, node.bb.q_cs.name), (
                        f"{cls} {msg_type} {q_cs} {expect_success_on} {pattern}"
                    )
                else:
                    assert node.status == NodeStatus.FAILURE
                    assert q_cs == node.bb.q_cs

    def _build_and_tick(
        self,
        cls: type[SequenceNode | ConditionCheck],
        msg_type: MessageTypes,
        q_cs: CS,
    ) -> ConditionCheck | SequenceNode:
        node = cls()
        node.bb = MockState()
        msg = MockMsg()
        msg.msg_type = msg_type
        node.bb.current_message = msg
        node.bb.q_cs = q_cs
        assert node.status is None
        node.tick()
        return node

    def test_handle_cv_cf_cd(self) -> None:
        """
        Test that the _HandleCv, _HandleCf, and HandleCd nodes do not transition states.
        """
        for expect_success_on, cls in zip(
            [Mt.CV, Mt.CF, Mt.CD],
            [vmc._HandleCv, vmc._HandleCf, vmc._HandleCd],
            strict=False,
        ):
            for msg_type, q_cs in product(Mt, CS):
                with self.subTest(
                    cls=cls,
                    msg_type=msg_type,
                    q_cs=q_cs,
                    expect_success_on=expect_success_on,
                ):
                    # set up the node
                    node = self._build_and_tick(cls, msg_type, q_cs)

                    # CV doesn't change the case state
                    assert q_cs == node.bb.q_cs

                    if node.bb.current_message.msg_type == expect_success_on:
                        assert node.status == NodeStatus.SUCCESS
                    else:
                        assert node.status == NodeStatus.FAILURE


if __name__ == "__main__":
    unittest.main()
