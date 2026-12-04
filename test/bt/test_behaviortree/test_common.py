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
import enum
import logging
import unittest
from itertools import product

from vultron.bt import common as c
from vultron.bt.base.composites import FallbackNode
from vultron.bt.base.node_status import NodeStatus

logger = logging.getLogger()

logger.addHandler(logging.StreamHandler())


# logger.setLevel(logging.DEBUG)


class MockState:
    foo = 0
    foo_history: list[int] = []


class MockEnum(enum.IntEnum):
    A = 1
    B = 2
    C = 3
    D = 4
    E = 5


class MyTestCase(unittest.TestCase):
    def setUp(self) -> None:
        pass

    def tearDown(self) -> None:
        pass

    def test_to_end_state_factory(self) -> None:
        bb = MockState()

        for key, state in product("abcdefghij", MockEnum):
            xclass = c.to_end_state_factory(key, state)
            assert callable(xclass)

            x = xclass()
            assert key in x.name
            assert str(state) in x.name

            setattr(bb, key, 99999)
            histkey = f"{key}_history"
            setattr(bb, histkey, [])
            x.bb = bb

            assert getattr(x.bb, key) == 99999
            result = x.tick()
            assert result == NodeStatus.SUCCESS
            assert state == getattr(x.bb, key)
            assert state in getattr(x.bb, histkey)

    def test_make_check_state(self) -> None:
        bb = MockState()

        for key, state in product("abcdefghij", MockEnum):
            xclass = c.state_in(key, state)
            assert callable(xclass)

            x = xclass()
            assert key in x.name
            assert str(state) in x.name

            x.bb = bb
            # check that it returns false / FAILURE when false
            setattr(bb, key, 99999)
            assert not x.func()
            assert x.tick() == NodeStatus.FAILURE

            # check that it returns true / SUCCESS when true
            setattr(bb, key, state)
            assert x.func()
            assert x.tick() == NodeStatus.SUCCESS

    def test_make_state_change(self) -> None:
        bb = MockState()
        start_states = list(MockEnum)

        for key, end_state in product("abcdefghij", MockEnum):
            with self.subTest(key=key, end_state=end_state):
                transition = c.EnumStateTransition(
                    start_states=start_states, end_state=end_state
                )
                xclass = c.state_change(key, transition)
                assert callable(xclass)
                assert xclass.__name__ != "Node"
                assert key in xclass.__name__
                x = xclass()

                assert isinstance(x, FallbackNode)
                assert key in x.name
                assert str(end_state) in x.name

                x.bb = bb
                x.setup()

                setattr(bb, key, 99999)
                histkey = f"{key}_history"
                setattr(bb, histkey, [])

                result = x.tick()
                assert result == NodeStatus.FAILURE

                # make sure all the start states are allowed
                for i in range(15):
                    setattr(bb, key, i)
                    result = x.tick()
                    if i in start_states or i == end_state:
                        # node succeeds, transition allowed
                        assert result == NodeStatus.SUCCESS
                        assert end_state == getattr(bb, key)
                    else:
                        # node fails, transition disallowed, state does not change
                        assert result == NodeStatus.FAILURE
                        assert i == getattr(bb, key)


if __name__ == "__main__":
    unittest.main()
