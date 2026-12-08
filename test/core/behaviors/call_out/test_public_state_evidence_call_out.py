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

"""Tests for the public-state evidence call-out bundle (CM-34-012).

The core bundle and its DETERMINISTIC ceiling, the explicit keep-on-status
singleton, the STOCHASTIC twin in the simulation layer, and the use case's
injection point.
"""

from types import SimpleNamespace
from typing import Any

import pytest
from py_trees.behaviour import Behaviour

from test.support.act_runner import run_in_act
from vultron.core.behaviors.call_out.bundles.public_state_evidence import (
    PUBLIC_STATE_EVIDENCE_DETERMINISTIC,
    PUBLIC_STATE_EVIDENCE_KEPT_ON_STATUS,
    PublicStateEvidenceCallOutBundle,
)
from vultron.core.behaviors.call_out.capabilities.case_management import (
    LiftPublicStateEvidenceCapability,
)
from vultron.core.behaviors.call_out.nodes import AlwaysFail, AlwaysSucceed


def _inner(bundle: PublicStateEvidenceCallOutBundle) -> Behaviour:
    node = bundle.lift_evidence_factory("LiftPublicStateEvidence")
    # The bundle base guards every factory (BT-18-011), so unwrap it.
    return getattr(node, "decorated", node)


@pytest.mark.spec("BT-23-002")
@pytest.mark.spec("BT-23-008")
@pytest.mark.spec("CM-34-013")
def test_the_deterministic_singleton_lives_in_core_and_lifts() -> None:
    """The ceiling: this codebase's default adds the evidence."""
    assert (
        PUBLIC_STATE_EVIDENCE_DETERMINISTIC.__class__.__module__
        == "vultron.core.behaviors.call_out.bundles.public_state_evidence"
    )
    node = _inner(PUBLIC_STATE_EVIDENCE_DETERMINISTIC)
    assert isinstance(node, AlwaysSucceed)
    assert isinstance(node, LiftPublicStateEvidenceCapability)


@pytest.mark.spec("CM-34-012")
def test_the_keep_on_status_singleton_declines() -> None:
    assert isinstance(_inner(PUBLIC_STATE_EVIDENCE_KEPT_ON_STATUS), AlwaysFail)


@pytest.mark.spec("BT-23-009")
def test_the_stochastic_singleton_lives_in_the_simulation_layer() -> None:
    from vultron.demo.fuzzer.bundles.public_state_evidence import (
        PUBLIC_STATE_EVIDENCE_STOCHASTIC,
    )
    from vultron.demo.fuzzer.case_management import LiftPublicStateEvidence

    assert isinstance(
        _inner(PUBLIC_STATE_EVIDENCE_STOCHASTIC), LiftPublicStateEvidence
    )


@pytest.mark.spec("BT-18-001")
def test_the_capability_declares_no_outputs_its_verdict_is_the_decision() -> (
    None
):
    from vultron.demo.fuzzer.case_management import LiftPublicStateEvidence

    assert LiftPublicStateEvidence.contract.outputs == {}
    assert issubclass(
        LiftPublicStateEvidence, LiftPublicStateEvidenceCapability
    )


@pytest.mark.parametrize(
    "given",
    [None, PUBLIC_STATE_EVIDENCE_KEPT_ON_STATUS],
    ids=["default", "kept-on-status"],
)
def test_the_use_case_hands_its_bundle_to_the_tree(
    given: PublicStateEvidenceCallOutBundle | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A deployment substitutes its policy at the use case; with none the
    tree keeps its default."""
    import vultron.core.use_cases.received.status as status_module

    seen: dict[str, Any] = {}

    class _Stop(Exception):
        pass

    def _capture(**kwargs: Any) -> None:
        seen.update(kwargs)
        raise _Stop

    monkeypatch.setattr(status_module, "add_participant_status_tree", _capture)
    use_case = status_module.AddParticipantStatusToParticipantReceivedUseCase(
        dl=object(),  # type: ignore[arg-type]
        request=SimpleNamespace(case_id="urn:case"),  # type: ignore[arg-type]
        sync_port=object(),  # type: ignore[arg-type]
        wire_render_port=object(),  # type: ignore[arg-type]
        evidence_call_out=given,
    )

    with pytest.raises(_Stop):
        run_in_act(use_case)

    expected = given or PUBLIC_STATE_EVIDENCE_DETERMINISTIC
    assert seen["evidence_call_out"] is expected
