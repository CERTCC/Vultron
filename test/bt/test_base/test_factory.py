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

import pytest

from vultron.bt.base.bt_node import ActionNode, BtNode, ConditionCheck
from vultron.bt.base.composites import FallbackNode, ParallelNode, SequenceNode
from vultron.bt.base.decorators import Invert, RepeatUntilFail
from vultron.bt.base.factory import (
    action_node,
    condition_check,
    fallback_node,
    fuzzer,
    invert,
    node_factory,
    parallel_node,
    repeat_until_fail,
    sequence_node,
)
from vultron.bt.base.fuzzer import FuzzerNode, WeightedSuccess


class MyTestCase(unittest.TestCase):
    def setUp(self) -> None:
        children = []
        for i in range(3):
            name = f"node{i}"
            docstr = f"docstr{i}"
            child = type(name, (BtNode,), {})
            child.__doc__ = docstr
            children.append(child)
        self.children = children

    def test_node_factory(self) -> None:
        for node_cls in [
            BtNode,
            ActionNode,
            ConditionCheck,
            FallbackNode,
            ParallelNode,
            SequenceNode,
            Invert,
            RepeatUntilFail,
            FuzzerNode,
        ]:
            name = "foo"
            docstr = "bar"

            children: tuple[type[BtNode], ...] = ()

            node = node_factory(node_cls, name, docstr, *children)

            # test that node is a subclass of node_cls
            assert issubclass(node, node_cls)
            assert name == node.__name__
            assert docstr == node.__doc__

            # can't test for instantiation here because some classes have requirements
            # we haven't met yet. We'll do those in the individual tests below.

    def test_sequence(self) -> None:
        for x in range(2):
            # throw an error if less than two children
            with pytest.raises(
                ValueError,
                match="SequenceNode should have at least two children",
            ):
                sequence_node("foo", "bar", *self.children[:x])

        node_cls = sequence_node("foo", "bar", *self.children)

        assert issubclass(node_cls, SequenceNode)
        assert node_cls.__name__ == "foo"
        assert node_cls.__doc__ == "bar"
        assert tuple(self.children) == node_cls._children

        assert isinstance(node_cls(), node_cls)

    def test_fallback(self) -> None:
        for x in range(1):
            # throw an error if less than one child
            with pytest.raises(
                ValueError,
                match=re.escape(
                    "FallbackNode should have at least one child (preferably 2)"
                ),
            ):
                fallback_node("foo", "bar", *self.children[:x])

        node_cls = fallback_node("foo", "bar", *self.children)

        assert issubclass(node_cls, FallbackNode)
        assert node_cls.__name__ == "foo"
        assert node_cls.__doc__ == "bar"
        assert tuple(self.children) == node_cls._children

        assert isinstance(node_cls(), node_cls)

    def test_invert(self) -> None:
        # invert should only take one child
        assert len(self.children) > 1
        with pytest.raises(
            ValueError, match="Invert decorator can only take one child"
        ):
            invert("foo", "bar", *self.children)

        # so let's just use the first child
        children = [
            self.children[0],
        ]
        node_cls = invert("foo", "bar", *children)

        assert issubclass(node_cls, Invert)
        assert node_cls.__name__ == "foo"
        assert node_cls.__doc__ == "bar"
        assert tuple(children) == node_cls._children

        assert isinstance(node_cls(), node_cls)

    def test_fuzzer(self) -> None:
        node_cls = fuzzer(WeightedSuccess, "foo", "bar")

        assert issubclass(node_cls, FuzzerNode)
        assert node_cls.__name__ == "foo"
        assert node_cls.__doc__ == "bar"

        assert isinstance(node_cls(), node_cls)

    def test_condition_check(self) -> None:
        def func(_: BtNode) -> bool:
            """bar"""
            return True

        node_cls = condition_check("foo", func)

        assert issubclass(node_cls, ConditionCheck)
        assert node_cls.__name__ == "foo"
        assert node_cls.__doc__ == "bar"
        assert func == node_cls.func

        assert isinstance(node_cls(), node_cls)

    def test_action_node(self) -> None:
        def func(_: BtNode) -> bool:
            """bar"""
            return True

        node_cls = action_node("foo", func)

        assert issubclass(node_cls, ActionNode)
        assert node_cls.__name__ == "foo"
        assert node_cls.__doc__ == "bar"

        assert isinstance(node_cls(), node_cls)

    def test_repeat_until_fail(self) -> None:
        assert len(self.children) > 1
        with pytest.raises(
            ValueError, match="RepeatUntilFail can only take one child"
        ):
            repeat_until_fail("foo", "bar", *self.children)

        # so let's just use the first child
        children = [
            self.children[0],
        ]
        node_cls = repeat_until_fail("foo", "bar", *children)

        assert issubclass(node_cls, RepeatUntilFail)
        assert node_cls.__name__ == "foo"
        assert node_cls.__doc__ == "bar"
        assert tuple(children) == node_cls._children

        assert isinstance(node_cls(), node_cls)

    def test_parallel_node(self) -> None:
        assert len(self.children) > 1
        for x in range(2):
            # throw an error if less than two children
            with pytest.raises(
                ValueError, match=r"at least two children|min_success must be"
            ):
                parallel_node("foo", "bar", 1, *self.children[:x])

        bad_values = [0, -1, None, "foo", len(self.children) + 1]
        for min_success in bad_values:
            with pytest.raises(
                ValueError,
                match="min_success must be a positive integer less than or equal",
            ):
                parallel_node("foo", "bar", min_success, *self.children)

        # no empty children
        with pytest.raises(
            ValueError,
            match="min_success must be a positive integer less than or equal",
        ):
            parallel_node("foo", "bar", 1, *[])

        for m in range(1, len(self.children) + 1):
            node_cls = parallel_node("foo", "bar", m, *self.children)

            assert issubclass(node_cls, ParallelNode)
            assert node_cls.__name__ == "foo"
            assert node_cls.__doc__ == "bar"
            assert tuple(self.children) == node_cls._children

            assert isinstance(node_cls(), node_cls)


if __name__ == "__main__":
    unittest.main()
