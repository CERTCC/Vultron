#!/usr/bin/env python

#  Copyright (c) 2026 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  ("Third Party Software"). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University
"""
Unit tests for vultron.errors — BtNodePreconditionError.

Spec coverage:
- ADR-0032 / BT-HELPER-01: BT node helpers raise BtNodePreconditionError
  instead of returning None; update() is the single try/except handler.
"""

from typing import Never

import pytest

from vultron.errors import (
    BtNodePreconditionError,
    Violation,
    VultronError,
    VultronValidationError,
)


def test_bt_node_precondition_error_is_vultron_error() -> None:
    """BtNodePreconditionError must inherit from VultronError (ADR-0032)."""
    assert issubclass(BtNodePreconditionError, VultronError)


def test_bt_node_precondition_error_is_exception() -> None:
    """BtNodePreconditionError must be a standard Exception subclass."""
    assert issubclass(BtNodePreconditionError, Exception)


def test_bt_node_precondition_error_can_be_raised_with_message() -> Never:
    """BtNodePreconditionError carries the message string (BT-HELPER-01)."""
    import re

    msg = "case 'abc' not in blackboard"
    with pytest.raises(BtNodePreconditionError, match=re.escape(msg)):
        raise BtNodePreconditionError(msg)


def test_bt_node_precondition_error_message_preserved() -> Never:
    """str(exc) returns the original message."""
    msg = "blackboard entry 'x' is not a VulnerabilityCase"
    with pytest.raises(BtNodePreconditionError) as exc_info:
        raise BtNodePreconditionError(msg)
    assert str(exc_info.value) == msg


def test_bt_node_precondition_error_is_catchable_as_vultron_error() -> Never:
    """BtNodePreconditionError is catchable as VultronError (ADR-0032)."""
    with pytest.raises(VultronError):
        raise BtNodePreconditionError("precondition failed")


def test_bt_node_precondition_error_supports_chained_cause() -> Never:
    """BtNodePreconditionError supports exception chaining via __cause__."""
    original = KeyError("missing_key")
    with pytest.raises(BtNodePreconditionError) as exc_info:
        raise BtNodePreconditionError("key missing") from original
    assert exc_info.value.__cause__ is original


def test_update_catches_bt_node_precondition_error() -> None:
    """update() pattern: helper raises, update() sets feedback_message and returns FAILURE.

    This is the canonical BT-HELPER-01 usage pattern from ADR-0032.
    The test uses a stub class with a ``feedback_message`` attribute to verify
    that the catch site assigns ``self.feedback_message = str(e)``, which is
    the mechanism BT infrastructure uses to surface failure reasons.
    """
    from py_trees.common import Status

    class _StubNode:
        feedback_message: str = ""

        def _helper_that_raises(self) -> str:
            raise BtNodePreconditionError("case not on blackboard")

        def update(self) -> Status:
            try:
                self._helper_that_raises()
                return Status.SUCCESS
            except BtNodePreconditionError as e:
                self.feedback_message = str(e)
                return Status.FAILURE

    node = _StubNode()
    status = node.update()
    assert status == Status.FAILURE
    assert node.feedback_message == "case not on blackboard"


# ---------------------------------------------------------------------------
# VultronValidationError violation list (EH-07-003)
# ---------------------------------------------------------------------------


class TestVultronValidationErrorViolations:
    """A multi-violation rejection carries its violations as structured data.

    EH-07-003: callers MUST NOT have to parse a joined message to recover the
    individual rules.  Follows ``DemoFailureError``'s shape (DEMOCI-01-003).
    """

    @staticmethod
    def _error() -> VultronValidationError:
        return VultronValidationError(
            "Refused write",
            violations=[
                Violation("rm is wrong", dimensions=("rm",)),
                Violation(
                    "the pair is impossible",
                    dimensions=("rm", "vf"),
                    derived=True,
                ),
            ],
        )

    @pytest.mark.spec("EH-07-003")
    def test_violations_are_available_without_parsing_the_message(
        self,
    ) -> None:
        error = self._error()

        assert [v.message for v in error.violations] == [
            "rm is wrong",
            "the pair is impossible",
        ]
        assert [v.dimensions for v in error.violations] == [
            ("rm",),
            ("rm", "vf"),
        ]

    @pytest.mark.spec("EH-07-004")
    def test_str_renders_every_violation(self) -> None:
        """EH-07-004: ``str()`` must show the whole set, not just the first.

        The HTTP layer uses ``str(exc)`` for the 422 ``message`` field, so a
        text-only consumer still sees everything.
        """
        rendered = str(self._error())

        assert "rm is wrong" in rendered
        assert "the pair is impossible" in rendered
        assert "2 violation(s)" in rendered
        assert "Refused write" in rendered

    def test_str_labels_each_violation_root_or_derived(self) -> None:
        rendered = str(self._error())

        assert "[root] rm is wrong" in rendered
        assert "[derived] the pair is impossible" in rendered

    def test_classification_defaults_to_root(self) -> None:
        assert Violation("m").classification == "root"
        assert Violation("m", derived=True).classification == "derived"

    def test_error_without_violations_renders_its_message_unchanged(
        self,
    ) -> None:
        """The single-error case is untouched — no summary line, no list."""
        assert str(VultronValidationError("plain message")) == "plain message"
        assert VultronValidationError("plain message").violations == ()

    def test_activity_id_still_works_positionally(self) -> None:
        """``violations`` is a third parameter; existing call sites are intact."""
        error = VultronValidationError("m", "urn:uuid:activity-1")
        assert error.activity_id == "urn:uuid:activity-1"
