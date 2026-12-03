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
from typing import ClassVar

import vultron.bt.base.fuzzer as btz
from vultron.bt.base import bt
from vultron.bt.base.bt_node import (
    ActionNode,
    BtNode,
    ConditionCheck,
    CountTicks,
)
from vultron.bt.base.composites import FallbackNode, SequenceNode
from vultron.bt.base.decorators import Invert
from vultron.bt.base.fuzzer import WeightedSuccess
from vultron.bt.base.node_status import NodeStatus


class MockState(dict):
    #: The flag the tests set to see the blackboard is shared.
    foo: bool


def func_true() -> bool:
    return True


def func_false() -> bool:
    return False


class MyTestCase(unittest.TestCase):
    def setUp(self) -> None:
        # reset the object counter
        BtNode._objcount = 0

    def tearDown(self) -> None:
        pass

    def test_ConditionCheck2(self) -> None:
        cc = ConditionCheck()
        cc.bb = MockState()

        cc.func = func_true
        result = cc._tick()
        assert result == NodeStatus.SUCCESS

        cc.func = func_false
        result = cc._tick()
        assert result == NodeStatus.FAILURE

    def test_add_child(self) -> None:
        parent = BtNode()
        child = BtNode()

        assert child.parent is None
        assert child not in parent.children
        parent.add_child(child)
        assert parent == child.parent
        assert child in parent.children
        assert child.indent_level == parent.indent_level + 1

    def test_state_follows_parent(self) -> None:
        parent = BtNode()
        child = BtNode()
        parent.bb = MockState()

        assert isinstance(parent.bb, MockState)
        assert not isinstance(child.bb, MockState)
        parent.add_child(child)
        assert isinstance(parent.bb, MockState)
        assert isinstance(child.bb, MockState)
        assert parent.bb == child.bb

    def test_setup(self) -> None:
        class MyTree(bt.BehaviorTree):
            bbclass = MockState

        tree = MyTree()
        root = BtNode()

        n = 10
        root._children = [BtNode for _ in range(10)]

        assert len(root.children) == 0
        root.add_children()
        assert n == len(root.children)

        assert isinstance(tree.bb, MockState)

        tree.bb.foo = True
        assert hasattr(tree.bb, "foo")
        assert tree.bb.foo

        tree.add_root(root)

        # only root should get the blackboard so far
        assert isinstance(root.bb, MockState)
        assert hasattr(root.bb, "foo")
        assert root.bb.foo

        for node in root.children:
            assert node.bb is None
            assert not hasattr(node.bb, "foo")

        tree.setup()

        # now everything should have it
        for node in root.children:
            assert isinstance(node.bb, MockState)
            assert tree.bb == node.bb
            assert hasattr(node.bb, "foo")
            assert node.bb.foo

    def test_add_children(self) -> None:
        parent = BtNode()
        n = 10
        children = [BtNode for i in range(n)]

        assert not parent.children
        parent._children = children
        parent.add_children()
        assert n == len(parent.children)

        for child_cls, child_inst in zip(
            children, parent.children, strict=False
        ):
            assert isinstance(child_inst, child_cls)
            assert child_inst.indent_level == parent.indent_level + 1

    def test_count_ticks(self) -> None:
        c = CountTicks()
        for i in range(1000):
            assert i == c.counter
            c.tick()

        c = CountTicks()
        c.counter = 374
        for i in range(374, 450):
            assert i == c.counter
            c.tick()

    def test_always_succeed(self) -> None:
        s = btz.AlwaysSucceed()
        for _i in range(1000):
            assert s.tick() == NodeStatus.SUCCESS

    def test_always_fail(self) -> None:
        s = btz.AlwaysFail()
        for _i in range(1000):
            assert s.tick() == NodeStatus.FAILURE

    def test_always_running(self) -> None:
        s = btz.AlwaysRunning()
        for _i in range(1000):
            assert s.tick() == NodeStatus.RUNNING

    def test_btnode_objcount(self) -> None:
        # We expect that there is exactly one _objcount shared across all
        # subclasses of BtNode. This test creates a bunch of BtNodes and checks
        # that the _objcount is incremented correctly.

        n = 100
        assert BtNode._objcount == 0
        for i in range(n):
            assert i == BtNode._objcount
            BtNode()
            assert i + 1 == BtNode._objcount

    def test_btnode_objcount_subclasses(self) -> None:
        # We expect that there is exactly one _objcount shared across all
        # subclasses of BtNode. This test creates a nested set of subclasses of
        # BtNode and checks that the _objcount is incremented correctly.
        def subclass(cls: type[BtNode]) -> type[BtNode]:
            class Foo(cls):
                pass

            return Foo

        depth = 100  # this is way deeper than we probably ever need to go
        assert BtNode._objcount == 0
        subcls = subclass(BtNode)
        for i in range(depth):
            assert i == BtNode._objcount
            # instantiate it
            subcls()
            assert i + 1 == BtNode._objcount

            # go one deeper
            subcls = subclass(subcls)

        assert depth == BtNode._objcount

    def test_bt_node_to_graph(self) -> None:
        class G(BtNode):
            pass

        class F(BtNode):
            _children = (G,)

        class E(BtNode):
            pass

        class D(BtNode):
            pass

        class C(BtNode):
            _children = (E, F)

        class B(BtNode):
            pass

        class A(BtNode):
            _children = (B, C, D)

        # +-- a
        #     |-> b
        #     |-> c
        #     |   |-> e
        #     |   L-> f
        #     |       L-> g
        #     L-> d

        root = A()

        graph = root.to_graph()

        assert len(graph.nodes) == 7
        nodes = {n[0]: n for n in graph.nodes}

        for ch in "ABCDEFG":
            assert ch in nodes

        assert len(graph.edges) == 6

        edges = ["AB", "AC", "AD", "CE", "CF", "FG"]
        for edge in edges:
            u = nodes[edge[0]]
            v = nodes[edge[1]]

            assert (u, v) in graph.edges


class TestMermaidPrefixMap(unittest.TestCase):
    def setUp(self) -> None:
        BtNode._objcount = 0

    def test_prefix_map_exists_on_btnode(self) -> None:
        assert hasattr(BtNode, "_mermaid_prefix_map")
        assert isinstance(BtNode._mermaid_prefix_map, dict)

    def test_prefix_map_covers_known_prefixes(self) -> None:
        pfx_map = BtNode._mermaid_prefix_map
        # Each known prefix used by base node types must be in the map
        for prefix in (">", "^", "z", "a", "c", "?"):
            assert prefix in pfx_map

    def test_to_mermaid_sequence_with_action_and_condition(self) -> None:
        class MyCondition(ConditionCheck):
            def func(self) -> bool:
                return True

        class MyAction(ActionNode):
            def func(self) -> bool:
                return True

        class MySeq(SequenceNode):
            _children = (MyCondition, MyAction)

        root = MySeq()
        output = root.to_mermaid()

        # Verify preamble and postamble
        assert output.startswith("```mermaid\nflowchart TD\n")
        assert output.endswith("\n```")

        # Verify prefix symbols are applied
        assert "&rarr; MySeq" in output  # SequenceNode ">"
        assert "#11052; MyCondition" in output  # ConditionCheck "c"
        assert "#9648; MyAction" in output  # ActionNode "a"

        # Verify no raw prefix strings remain in node labels
        for line in output.splitlines():
            if "[" in line and "]" in line:
                label_start = line.index("[")
                label_end = line.rindex("]")
                label = line[label_start:label_end]
                assert ">_" not in label
                assert "a_" not in label
                assert "c_" not in label

    def test_to_mermaid_fallback_and_invert(self) -> None:
        class MyCondition(ConditionCheck):
            def func(self) -> bool:
                return True

        class MyInvert(Invert):
            _children = (MyCondition,)

        class MyFallback(FallbackNode):
            _children = (MyCondition, MyInvert)

        root = MyFallback()
        output = root.to_mermaid()

        assert "? MyFallback" in output  # FallbackNode "?"
        assert "#8645; MyInvert" in output  # Invert "^"
        assert "#11052; MyCondition" in output  # ConditionCheck "c"

    def test_to_mermaid_weighted_success(self) -> None:
        class MyAction(ActionNode):
            def func(self) -> bool:
                return True

        class MyWeighted(WeightedSuccess):
            pass

        class MySeq(SequenceNode):
            _children = (MyAction, MyWeighted)

        root = MySeq()
        output = root.to_mermaid()

        assert "#127922; MyWeighted" in output  # WeightedSuccess "z"

    def test_to_mermaid_snapshot(self) -> None:
        class MyCondition(ConditionCheck):
            def func(self) -> bool:
                return True

        class MyAction(ActionNode):
            def func(self) -> bool:
                return True

        class MySeq(SequenceNode):
            _children = (MyCondition, MyAction)

        root = MySeq()
        expected = (
            "```mermaid\n"
            "flowchart TD\n"
            '  MySeq_1["&rarr; MySeq"]\n'
            '  MyCondition_2["#11052; MyCondition"]\n'
            "  MySeq_1 --> MyCondition_2\n"
            '  MyAction_3["#9648; MyAction"]\n'
            "  MySeq_1 --> MyAction_3\n"
            "```"
        )
        assert expected == root.to_mermaid()

    def test_to_mermaid_leftright_flag(self) -> None:
        class MyCondition(ConditionCheck):
            def func(self) -> bool:
                return True

        class MySeq(SequenceNode):
            _children = (MyCondition,)

        root = MySeq()
        output = root.to_mermaid(topdown=False)
        assert "flowchart LR" in output
        assert "flowchart TD" not in output

    def test_subclass_can_override_prefix_map(self) -> None:
        # fixname() uses the *containing node's* _mermaid_prefix_map,
        # so overriding the map on a non-leaf node changes how it renders
        # its own children's names.
        class MyCondition(ConditionCheck):
            def func(self) -> bool:
                return True

        class CustomSeq(SequenceNode):
            _mermaid_prefix_map: ClassVar[dict[str, str]] = dict(
                BtNode._mermaid_prefix_map
            )
            _mermaid_prefix_map["c"] = "CHECK: "
            _children = (MyCondition,)

        root = CustomSeq()
        output = root.to_mermaid()

        # CustomSeq's overridden map is used when rendering child labels
        assert "CHECK: MyCondition" in output
        # Root's own ">" prefix still resolves correctly
        assert "&rarr; CustomSeq" in output


if __name__ == "__main__":
    unittest.main()
