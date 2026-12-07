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

"""Only a ``VultronRefusalError`` leaving a tree is a refusal (BTND-09-004).

``BTBridge`` reports every other exception that leaves a node as internal, a
``VultronError`` that is not a refusal included, so a received handler raises
on it instead of refusing the sender's message (ADR-0223).
"""

import py_trees
import pytest
from py_trees.common import Status

from test.support.act_runner import run_tree
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge
from vultron.errors import (
    BtNodePreconditionError,
    VultronAlreadyExistsError,
    VultronConfigError,
    VultronError,
    VultronInvalidStateTransitionError,
    VultronNotFoundError,
    VultronOwnRecordMissingError,
    VultronOwnStateError,
    VultronProjectionError,
    VultronRefusalError,
    VultronValidationError,
)
from vultron.wire.as2.errors import VultronParseValidationError

_ACTOR = "https://test.example/actors/error-sides"


class _RaiseNode(py_trees.behaviour.Behaviour):
    """Raise the error it was given when it ticks."""

    def __init__(self, error: Exception) -> None:
        super().__init__(name="Raise")
        self._error = error

    def update(self) -> Status:
        raise self._error


@pytest.fixture
def bridge() -> BTBridge:
    return BTBridge(
        datalayer=SqliteDataLayer("sqlite:///:memory:", actor_id=_ACTOR)
    )


@pytest.mark.spec("BTND-09-004")
@pytest.mark.parametrize(
    "error",
    [
        VultronConfigError("the setting is unusable"),
        VultronProjectionError("the replica lacks an object"),
        VultronError("a domain error with no side of its own"),
        VultronOwnStateError("this actor's own state breaks a precondition"),
        VultronOwnRecordMissingError("VulnerabilityCase", "urn:case:own"),
        VultronAlreadyExistsError("the store already holds the id"),
    ],
    ids=lambda e: type(e).__name__,
)
def test_an_escaping_non_refusal_vultron_error_is_internal(
    bridge: BTBridge, error: Exception
) -> None:
    result = run_tree(bridge, tree=_RaiseNode(error), actor_id=_ACTOR)

    assert result.status is Status.FAILURE
    assert result.internal_error is True
    assert type(error).__name__ in (result.feedback_message or "")


@pytest.mark.spec("BTND-09-004")
@pytest.mark.parametrize(
    "error",
    [
        VultronValidationError("the request is invalid"),
        VultronNotFoundError("VulnerabilityCase", "urn:case:missing"),
        VultronInvalidStateTransitionError("not from this state"),
        BtNodePreconditionError("the act's precondition is unmet"),
        VultronParseValidationError("the body fails its schema"),
    ],
    ids=lambda e: type(e).__name__,
)
def test_an_escaping_refusal_is_a_refusal(
    bridge: BTBridge, error: VultronRefusalError
) -> None:
    result = run_tree(bridge, tree=_RaiseNode(error), actor_id=_ACTOR)

    assert result.status is Status.FAILURE
    assert result.internal_error is False
