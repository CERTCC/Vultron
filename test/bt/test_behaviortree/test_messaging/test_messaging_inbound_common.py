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
#
#  See LICENSE for details

import unittest
from collections import deque
from typing import Any, cast

from pydantic import BaseModel

from vultron.bt.base.bt_node import ActionNode
from vultron.bt.base.node_status import NodeStatus
from vultron.bt.messaging.inbound._behaviors.common import (
    LogMsg,
    PopMessage,
    PushMessage,
    UnsetCurrentMsg,
)


class MockState:
    current_message: object | None = None
    incoming_messages: deque[MockMsg] = deque()
    msgs_received_this_tick: list[MockMsg] = []


class MockMsg(BaseModel):
    msg_type: str = "gloop"


# The tests give each node a fake blackboard its type does not declare.
def _node(node: ActionNode) -> Any:  # noqa: ANN401 - see comment above
    return cast(Any, node)


class MyTestCase(unittest.TestCase):
    def setUp(self) -> None:
        pass

    def tearDown(self) -> None:
        pass

    def test_pop_message_fails_if_current_message_set(self) -> None:
        pm = _node(PopMessage())
        assert isinstance(pm, ActionNode)

        # fail if current_message is already set
        pm.bb = MockState()
        pm.bb.current_message = 1
        assert pm.bb.current_message is not None
        assert pm._tick() == NodeStatus.FAILURE

    def test_pop_message_fails_when_incoming_empty(self) -> None:
        pm = _node(PopMessage())
        assert isinstance(pm, ActionNode)

        pm.bb = MockState()
        assert pm.bb.current_message is None
        # incoming messages is a deque
        # empty deque evaluates as False
        assert not pm.bb.incoming_messages
        # ticking pm must therefore fail
        assert pm._tick() == NodeStatus.FAILURE

    def test_pop_message_succeeds(self) -> None:
        pm = _node(PopMessage())
        assert isinstance(pm, ActionNode)

        msg = MockMsg()
        pm.bb = MockState()
        pm.bb.incoming_messages.append(msg)
        assert pm.bb.current_message is None
        # incoming messages is a deque
        r = pm._tick()

        # check for success
        assert r == NodeStatus.SUCCESS

        # check post-conditions
        # message is now current message
        assert msg == pm.bb.current_message

    def test_pop_message_fifo(self) -> None:
        pm = _node(PopMessage())
        pm.bb = MockState()

        # test FIFO
        messages = [MockMsg(msg_type=x) for x in "abcdefg"]
        pm.bb.incoming_messages.extend(messages)
        for msg in messages:
            pm.bb.current_message = None

            r = pm._tick()
            assert r == NodeStatus.SUCCESS
            assert msg == pm.bb.current_message

    def test_push_message_succeeds_if_no_current_message(self) -> None:
        pm = _node(PushMessage())
        pm.bb = MockState()

        assert pm.bb.current_message is None
        r = pm._tick()
        assert r == NodeStatus.SUCCESS

    def test_push_message_succeeds_if_current_message(self) -> None:
        pm = _node(PushMessage())
        pm.bb = MockState()

        assert pm.bb.current_message is None
        assert len(pm.bb.incoming_messages) == 0

        messages = list("abcdefghijklmnopqrstuvwxyz")

        for msg in messages:
            pm.bb.current_message = msg
            r = pm._tick()
            assert r == NodeStatus.SUCCESS
            assert pm.bb.current_message is None
        assert len(pm.bb.incoming_messages) == len(messages), (
            pm.bb.incoming_messages
        )

        # push message puts it back on the queue for next time
        messages.reverse()
        for msg in messages:
            m = pm.bb.incoming_messages.popleft()
            assert msg == m

        assert len(pm.bb.incoming_messages) == 0, pm.bb.incoming_messages

    def test_unset_current_msg(self) -> None:
        node = _node(UnsetCurrentMsg())
        node.bb = MockState()
        msg = MockMsg()
        assert node.bb.current_message is None
        node.bb.current_message = msg
        assert msg == node.bb.current_message

        assert node.status is None

        node.tick()

        assert node.status == NodeStatus.SUCCESS
        assert node.bb.current_message is None

    def test_log_msg(self) -> None:
        node = _node(LogMsg())
        node.bb = MockState()
        msg = MockMsg()
        assert node.bb.current_message is None
        node.bb.current_message = msg
        assert msg == node.bb.current_message

        assert len(node.bb.msgs_received_this_tick) == 0
        assert node.status is None

        node.tick()

        # node should succeed
        assert node.status == NodeStatus.SUCCESS
        # current message should not change
        assert msg == node.bb.current_message
        # but the message type should be logged
        assert len(node.bb.msgs_received_this_tick) == 1
        assert msg.msg_type == node.bb.msgs_received_this_tick[-1]


if __name__ == "__main__":
    unittest.main()
