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
"""Missing ids raise where they are read, never pass on as ``""`` (#3889).

Each helper here replaced a blank-string fallback.  A value this actor's
own state or run must hold raises an internal error when it is missing
(BT-HELPER-01, ARCH-15-002, ADR-0223); a value whose absence is meaningful
stays ``None`` (CS-08-001).
"""

from dataclasses import dataclass

import pytest

from test.support.objects import make
from vultron.core.behaviors.call_out.answer import CallOutAnswer
from vultron.core.behaviors.call_out.errors import CallOutContractError
from vultron.core.behaviors.helpers import executing_actor_id
from vultron.core.models._helpers import reference_id
from vultron.core.models.report import VulnerabilityReport
from vultron.core.predicates.addressing import snapshot_sender_id
from vultron.errors import (
    VultronOwnStateError,
    VultronRefusalError,
    VultronWiringError,
)

ACTOR = "https://example.org/actors/vendor"


@dataclass
class _Node:
    """The two attributes a node exposes to ``executing_actor_id``."""

    name: str
    actor_id: str | None


@pytest.mark.spec("ARCH-15-002")
def test_executing_actor_id_reads_the_run_actor() -> None:
    node = _Node(name="Probe", actor_id=ACTOR)
    assert executing_actor_id(node) == ACTOR


@pytest.mark.spec("ARCH-15-002")
@pytest.mark.parametrize("actor_id", [None, ""], ids=["none", "blank"])
def test_executing_actor_id_raises_a_wiring_fault_without_one(
    actor_id: str | None,
) -> None:
    """No run actor is the composition's fault, never the sender's."""
    node = _Node(name="Probe", actor_id=actor_id)
    with pytest.raises(VultronWiringError, match="Probe") as raised:
        executing_actor_id(node)
    assert not isinstance(raised.value, VultronRefusalError)


@pytest.mark.spec("ARCH-15-002")
@pytest.mark.parametrize(
    ("actor", "expected"),
    [(ACTOR, ACTOR), (f"{ACTOR}/", ACTOR), ({"id": ACTOR}, ACTOR)],
    ids=["bare-id", "trailing-slash", "inline-actor"],
)
def test_snapshot_sender_id_reads_a_recorded_actor(
    actor: object, expected: str
) -> None:
    assert snapshot_sender_id({"id": "urn:uuid:act", "actor": actor}) == (
        expected
    )


@pytest.mark.spec("ARCH-15-002")
@pytest.mark.parametrize(
    "snapshot",
    [{"id": "urn:uuid:act"}, {"id": "urn:uuid:act", "actor": "  "}],
    ids=["absent", "blank"],
)
def test_snapshot_sender_id_raises_an_own_state_fault_without_one(
    snapshot: dict[str, object],
) -> None:
    """A recorded entry always names its actor, so none is our own fault."""
    with pytest.raises(VultronOwnStateError, match="urn:uuid:act") as raised:
        snapshot_sender_id(snapshot)
    assert not isinstance(raised.value, VultronRefusalError)


def test_reference_id_reads_a_string_or_an_object() -> None:
    report = make(
        VulnerabilityReport,
        id_="https://example.org/reports/r1",
        content="a vul",
    )
    assert reference_id("https://example.org/reports/r0") == (
        "https://example.org/reports/r0"
    )
    assert reference_id(report) == "https://example.org/reports/r1"


def test_a_no_answer_gives_its_reason() -> None:
    assert CallOutAnswer.no("not today").no_reason == "not today"


@pytest.mark.parametrize(
    "answer",
    [CallOutAnswer.yes(), CallOutAnswer.error("backend down")],
    ids=["yes", "error"],
)
def test_only_a_no_answer_has_a_reason(answer: CallOutAnswer) -> None:
    with pytest.raises(CallOutContractError, match="carries no reason"):
        _ = answer.no_reason
