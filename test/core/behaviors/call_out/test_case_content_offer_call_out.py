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
"""The content offers' auto-admit call-out point and its bundles (CM-34-010).

The core bundle and its DETERMINISTIC floor, the explicit auto-admit
singleton, the STOCHASTIC twin in the simulation layer, and the inbox's
injection point for the three offer semantics.
"""

from collections.abc import Callable, Mapping

import pytest
from py_trees.behaviour import Behaviour

from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.call_out.bundles.case_content_offer import (
    CASE_CONTENT_OFFER_AUTO_ADMIT,
    CASE_CONTENT_OFFER_DETERMINISTIC,
    CaseContentOfferCallOutBundle,
)
from vultron.core.behaviors.call_out.capabilities.case_management import (
    AdmitCaseContentOfferCapability,
)
from vultron.core.models.events import MessageSemantics
from vultron.core.ports.datalayer import DataLayer

_OFFERS = (
    MessageSemantics.OFFER_VULNERABILITY_ITEM_TO_CASE,
    MessageSemantics.OFFER_CASE_REFERENCE_TO_CASE,
    MessageSemantics.OFFER_VULNERABILITY_ITEM_UPDATE,
)


def _inner(bundle: CaseContentOfferCallOutBundle) -> Behaviour:
    node = bundle.admit_offer_factory("AdmitCaseContentOffer")
    # The bundle base guards every factory (BT-18-011), so unwrap it.
    return getattr(node, "decorated", node)


@pytest.mark.spec("BT-23-008")
def test_the_deterministic_singleton_lives_in_core_and_holds_the_offer() -> (
    None
):
    """The floor: the default asks (CM-34-010)."""
    from vultron.core.behaviors.call_out.nodes import AlwaysFail

    assert (
        CASE_CONTENT_OFFER_DETERMINISTIC.__class__.__module__
        == "vultron.core.behaviors.call_out.bundles.case_content_offer"
    )
    assert isinstance(_inner(CASE_CONTENT_OFFER_DETERMINISTIC), AlwaysFail)
    assert isinstance(
        _inner(CASE_CONTENT_OFFER_DETERMINISTIC),
        AdmitCaseContentOfferCapability,
    )


@pytest.mark.spec("CM-34-010")
def test_the_auto_admit_singleton_admits() -> None:
    from vultron.core.behaviors.call_out.nodes import AlwaysSucceed

    assert isinstance(_inner(CASE_CONTENT_OFFER_AUTO_ADMIT), AlwaysSucceed)


@pytest.mark.spec("BT-23-009")
def test_the_stochastic_singleton_lives_in_the_simulation_layer() -> None:
    from vultron.demo.fuzzer.bundles.case_content_offer import (
        CASE_CONTENT_OFFER_STOCHASTIC,
    )
    from vultron.demo.fuzzer.case_management import AdmitCaseContentOffer

    assert isinstance(
        _inner(CASE_CONTENT_OFFER_STOCHASTIC), AdmitCaseContentOffer
    )


@pytest.mark.spec("BT-18-001")
def test_the_capability_declares_no_outputs_its_verdict_is_the_decision() -> (
    None
):
    from vultron.demo.fuzzer.case_management import AdmitCaseContentOffer

    assert AdmitCaseContentOffer.contract.outputs == {}
    assert issubclass(AdmitCaseContentOffer, AdmitCaseContentOfferCapability)


def test_the_inbox_injects_the_deterministic_bundle() -> None:
    """The injection point a deployment substitutes its policy at."""
    import vultron.adapters.driving.fastapi.inbox_port_factories as pf

    kwargs = pf._content_offer_port_factory(
        SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
    )

    assert kwargs == {"call_out": CASE_CONTENT_OFFER_DETERMINISTIC}


@pytest.mark.parametrize("semantics", _OFFERS, ids=lambda s: s.value)
def test_the_dispatcher_routes_each_offer_through_the_injection_point(
    semantics: MessageSemantics, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every inbound content offer reaches its use case with the bundle."""
    import vultron.adapters.driving.fastapi.inbox_handler as handler
    from vultron.adapters.driving.fastapi.inbox_port_factories import (
        _CONTENT_OFFER_SEMANTICS,
    )

    assert semantics in _CONTENT_OFFER_SEMANTICS
    seen: dict = {}

    def _capture(
        *,
        use_case_map: object,
        port_factories: Mapping[
            MessageSemantics, Callable[[DataLayer], object]
        ],
        **kwargs: object,
    ) -> object:
        seen.update(port_factories)
        return object()

    monkeypatch.setattr(handler, "get_dispatcher", _capture)
    handler.make_dispatcher()

    dl = SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id="https://test.example/api/v2/actors/test-actor",
    )
    assert seen[semantics](dl)["call_out"] is CASE_CONTENT_OFFER_DETERMINISTIC
