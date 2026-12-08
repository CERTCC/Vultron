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
"""Every id a deployment mints is unique, and a prefix keeps its authority (OID-01-002).

The one minter, ``new_object_id`` (OID-01-004), draws a fresh version-4 UUID
for each id.  Within a deployment no two minted ids are equal; across
deployments, an id minted under a deployment's base URI keeps that URI's
authority, so ids of two deployments cannot meet even if their UUIDs did.
"""

from urllib.parse import urlsplit

import pytest

from test.support.objects import make
from vultron.core.models._helpers import URN_UUID_PREFIX, new_object_id
from vultron.core.models.report import VulnerabilityReport
from vultron.wire.as2.vocab.base.objects.object_types import as_Note

#: Enough draws that a minter repeating itself, or reusing a counter, shows.
_DRAWS = 5000

_DEPLOYMENT_A = "https://vendor.example/api/v2/objects"
_DEPLOYMENT_B = "https://coordinator.example/api/v2/objects"


@pytest.mark.spec("OID-01-002")
def test_no_two_minted_ids_are_equal() -> None:
    minted = [new_object_id() for _ in range(_DRAWS)]

    assert len(set(minted)) == _DRAWS
    assert all(id_.startswith(URN_UUID_PREFIX) for id_ in minted)


@pytest.mark.spec("OID-01-002")
def test_objects_built_without_an_id_each_get_a_different_one() -> None:
    """Core and wire models both mint through the same minter."""
    reports = [
        make(VulnerabilityReport, attributed_to="https://example.org/a")
        for _ in range(200)
    ]
    notes = [make(as_Note, content="n") for _ in range(200)]
    ids = [r.id_ for r in reports] + [n.id_ for n in notes]

    assert len(set(ids)) == len(ids)


@pytest.mark.spec("OID-01-002")
def test_an_id_minted_under_a_deployment_base_keeps_its_authority() -> None:
    """The deployment's authority is part of the id, so it tells ids apart."""
    from_a = [new_object_id(prefix=_DEPLOYMENT_A) for _ in range(500)]
    from_b = [new_object_id(prefix=_DEPLOYMENT_B) for _ in range(500)]

    assert {urlsplit(i).netloc for i in from_a} == {"vendor.example"}
    assert {urlsplit(i).netloc for i in from_b} == {"coordinator.example"}
    assert len(set(from_a)) == len(from_a)
    assert set(from_a).isdisjoint(from_b)
