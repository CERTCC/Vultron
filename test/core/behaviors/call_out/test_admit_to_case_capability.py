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
"""The shared shape of an admit-to-case decision (#7212).

``AdmitToCaseCapability`` is a base, not a capability: the roster does not
list it, each subclass is its own declaration, and the base refuses a
subclass whose verdict is not the whole decision.
"""

import pytest
from py_trees.ports import PortInformation

from vultron.core.behaviors.call_out.capabilities import (
    capability_declarations,
)
from vultron.core.behaviors.call_out.capabilities.case_management import (
    AdmitCaseContentOfferCapability,
    AdmitToCaseCapability,
)
from vultron.core.behaviors.call_out.capabilities.status_authorization import (
    VerifyPublicStateEvidenceCapability,
)
from vultron.core.behaviors.call_out.capability import CapabilityShape

_ADMISSIONS = (
    AdmitCaseContentOfferCapability,
    VerifyPublicStateEvidenceCapability,
)


def test_the_base_is_not_a_capability() -> None:
    assert AdmitToCaseCapability.declaration() is None
    assert AdmitToCaseCapability not in capability_declarations()


@pytest.mark.spec("BT-18-021")
@pytest.mark.parametrize("declaration", _ADMISSIONS, ids=lambda c: c.__name__)
def test_each_admission_is_its_own_declaration(declaration: type) -> None:
    assert issubclass(declaration, AdmitToCaseCapability)
    assert declaration.declaration() is declaration
    assert declaration in capability_declarations()
    assert declaration.shape is CapabilityShape.EVALUATOR
    assert declaration.contract.outputs == {}
    assert declaration.contract.refusal_fields == {}


@pytest.mark.spec("BT-18-007")
@pytest.mark.parametrize("attribute", ["OUTPUT_PORTS", "REFUSAL_PORTS"])
def test_an_admission_that_writes_ports_is_refused(attribute: str) -> None:
    with pytest.raises(TypeError, match="admit-to-case decision"):
        type(
            "AdmitWithPorts",
            (AdmitToCaseCapability,),
            {attribute: {"verdict": PortInformation(data_type=str)}},
        )


@pytest.mark.spec("BT-18-007")
def test_an_admission_with_its_own_reason_key_is_refused() -> None:
    with pytest.raises(TypeError, match="admit-to-case decision"):
        type(
            "AdmitWithOwnReason",
            (AdmitToCaseCapability,),
            {"REFUSAL_REASON_KEY": "own_reason"},
        )
