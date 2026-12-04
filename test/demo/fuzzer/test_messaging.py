"""Tests for vultron.demo.fuzzer.messaging."""

import py_trees
import pytest

from test.support.call_out import tick_call_out
from vultron.demo.fuzzer.base import UniformSucceedFail
from vultron.demo.fuzzer.call_out_point import ComposerCallOutPoint
from vultron.demo.fuzzer.messaging import FollowUpOnErrorMessage


class TestFollowUpOnErrorMessage:
    """Tests for FollowUpOnErrorMessage."""

    def test_is_behaviour(self) -> None:
        """Must be a py_trees Behaviour."""
        node = FollowUpOnErrorMessage()
        assert isinstance(node, py_trees.behaviour.Behaviour)

    def test_has_docstring(self) -> None:
        """Must have a non-empty docstring (BT-16-007)."""
        assert FollowUpOnErrorMessage.__doc__
        assert FollowUpOnErrorMessage.__doc__.strip()

    def test_name_defaults_to_class_name(self) -> None:
        """Default name must be the class name."""
        node = FollowUpOnErrorMessage()
        assert node.name == "FollowUpOnErrorMessage"

    def test_name_custom(self) -> None:
        """Custom name must be respected."""
        node = FollowUpOnErrorMessage(name="custom")
        assert node.name == "custom"

    def test_update_returns_status(self) -> None:
        """update() must return a valid py_trees Status."""
        node = FollowUpOnErrorMessage()
        node.setup()
        status = tick_call_out(node)
        assert status in (
            py_trees.common.Status.SUCCESS,
            py_trees.common.Status.FAILURE,
        )

    def test_base_type(self) -> None:
        """Must subclass UniformSucceedFail (p=0.50)."""
        assert issubclass(FollowUpOnErrorMessage, UniformSucceedFail)

    def test_success_rate(self) -> None:
        """Success rate must be 0.50."""
        assert FollowUpOnErrorMessage.success_rate == pytest.approx(0.5)

    def test_is_composer_call_out_point(self) -> None:
        """Must subclass ComposerCallOutPoint (BT-18-001)."""
        assert issubclass(FollowUpOnErrorMessage, ComposerCallOutPoint)

    def test_output_keys_declared(self) -> None:
        """Must declare followup_message_artifact output key (BT-18-001)."""
        assert (
            "followup_message_artifact"
            in FollowUpOnErrorMessage.contract.outputs
        )

    def test_output_key_type_is_str(self) -> None:
        """Output key type must be str (BT-18-002)."""
        assert (
            FollowUpOnErrorMessage.contract.outputs[
                "followup_message_artifact"
            ]
            is str
        )

    def test_docstring_has_blackboard_contract(self) -> None:
        """Docstring must include BT-18-001 blackboard contract section."""
        declaration = FollowUpOnErrorMessage.declaration()
        assert declaration is not None
        assert declaration.__module__.startswith("vultron.core.")
        assert "Blackboard contract" in (declaration.__doc__ or "")
