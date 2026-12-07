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
"""The content-offer trigger lookups' refusals, node by node (BT-25-009).

The trigger tests run each refusal end to end; these pin the branches a
well-formed request cannot reach: a record its own rules refuse, and a
ledger entry that contradicts itself.
"""

import logging

import pytest

from test.core.behaviors.bt_harness import BTTestScenario
from test.support.objects import make
from vultron.core.behaviors.act_inputs import tree_inputs
from vultron.core.behaviors.act_keys import OFFERED_FIELDS, OFFERED_RECORD
from vultron.core.behaviors.case.nodes import content_offer_lookups
from vultron.core.behaviors.case.nodes.content_offer_lookups import (
    BuildOfferedItemNode,
    FindOpenContentOfferNode,
    RequireAdmissibleContentOfferNode,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.errors import VultronValidationError

ACTOR_ID = "https://example.org/actors/vendor"


@pytest.fixture
def case(bt_scenario: BTTestScenario) -> VulnerabilityCase:
    stored = make(VulnerabilityCase, name="Case", attributed_to=ACTOR_ID)
    bt_scenario.seed(stored)
    return stored


def test_a_build_node_declares_its_fields_seeded_and_its_record_published() -> (
    None
):
    """The runner seeds the request's fields; the node is the record's one
    source in the tree (BT-25-011)."""
    sources = tree_inputs(BuildOfferedItemNode({})).sources

    assert set(sources) == {OFFERED_FIELDS, OFFERED_RECORD}


@pytest.mark.spec("BT-25-009")
def test_a_record_its_own_rules_refuse_is_refused(
    bt_scenario: BTTestScenario, case: VulnerabilityCase
) -> None:
    out: dict[str, object] = {}

    result = bt_scenario.run(
        BuildOfferedItemNode(out),
        case_id=case.id_,
        offered_fields={"ids": "not a list"},
    )

    bt_scenario.assert_failure(result)
    error = out["error"]
    assert isinstance(error, VultronValidationError)
    assert "the offered vulnerability item is not valid" in str(error)
    assert "offered_record" not in out


@pytest.mark.spec("SL-03-001")
@pytest.mark.parametrize(
    "lookup", [FindOpenContentOfferNode, RequireAdmissibleContentOfferNode]
)
def test_a_ledger_entry_that_contradicts_itself_is_a_fault(
    lookup: type[FindOpenContentOfferNode | RequireAdmissibleContentOfferNode],
    bt_scenario: BTTestScenario,
    case: VulnerabilityCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A recorded offer naming no sender is refused, and logged at WARNING,
    by each lookup that reads the offer from the ledger."""

    def _contradicts_itself(*_args: object) -> None:
        raise VultronValidationError("the recorded offer names no sender")

    monkeypatch.setattr(
        content_offer_lookups, "recorded_content_offer", _contradicts_itself
    )
    out: dict[str, object] = {}

    with caplog.at_level(logging.DEBUG, logger="vultron"):
        result = bt_scenario.run(
            lookup(out),
            case_id=case.id_,
            offer_id=f"{case.id_}/offers/o-1",
        )

    bt_scenario.assert_failure(result)
    assert isinstance(out["error"], VultronValidationError)
    assert [
        r.getMessage()
        for r in caplog.records
        if r.name.endswith(f".{lookup.__name__}")
        and r.levelno >= logging.WARNING
    ] != []
