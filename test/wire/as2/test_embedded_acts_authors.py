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

"""How the embedded-act walk reads an object's author and signer.

An object of an authored type names its author in ``attributedTo``, and its
signer is the actor its proof's key names (SIG-03-006).  Each helper refuses
what names no single author or signer, so no check can pass on a guess.
"""

from typing import Any

import pytest

from vultron.core.models._helpers.inbound import (
    DATA_INTEGRITY_CONTEXT,
    without_proofs,
)
from vultron.wire.as2.embedded_acts import (
    is_act,
    named_author,
    proof_signer,
    signed_by_its_author,
)
from vultron.wire.as2.errors import VultronProofInvalidError

AUTHOR = "https://reporter.example/actors/reporter"
OTHER = "https://owner.example/actors/owner"
AS2 = "https://www.w3.org/ns/activitystreams"


def _report(**extra: Any) -> dict[str, Any]:
    return {
        "type": "VulnerabilityReport",
        "id": "https://reporter.example/reports/r1",
        "attributedTo": AUTHOR,
        **extra,
    }


def _proof(signer: str) -> dict[str, Any]:
    return {"type": "DataIntegrityProof", "verificationMethod": signer}


@pytest.mark.spec("SIG-03-006")
def test_an_authored_object_naming_an_actor_is_not_an_act() -> None:
    assert not is_act(_report(actor=OTHER))
    assert is_act({"type": "Offer", "actor": OTHER})


@pytest.mark.spec("SIG-03-006")
def test_an_author_spelled_twice_is_refused() -> None:
    with pytest.raises(VultronProofInvalidError, match="more than once"):
        named_author(_report(attributed_to=OTHER))


@pytest.mark.spec("SIG-03-006")
@pytest.mark.parametrize(
    "attributed_to", [AUTHOR, [AUTHOR], {"id": AUTHOR}, [{"id": AUTHOR}]]
)
def test_one_author_by_id_is_read(attributed_to: object) -> None:
    assert named_author(_report(attributedTo=attributed_to)) == AUTHOR


@pytest.mark.spec("SIG-03-006")
def test_an_object_of_another_type_names_no_author() -> None:
    assert named_author({"type": "CaseStatus", "attributedTo": AUTHOR}) is None


@pytest.mark.spec("SIG-02-001")
@pytest.mark.parametrize("method", [AUTHOR, f"#{AUTHOR}", f"{AUTHOR}#"])
def test_a_key_id_naming_no_actor_is_refused(method: str) -> None:
    with pytest.raises(VultronProofInvalidError, match="names no actor"):
        proof_signer(_report(proof=_proof(method)))


@pytest.mark.spec("SIG-01-006")
def test_only_an_object_its_author_signed_is_its_authors() -> None:
    assert signed_by_its_author(_report(proof=_proof(f"{AUTHOR}#key-1")))
    assert not signed_by_its_author(_report(proof=_proof(f"{OTHER}#key-1")))
    assert not signed_by_its_author(_report(proof=_proof(AUTHOR)))
    assert not signed_by_its_author(_report())


@pytest.mark.spec("MV-11-010")
def test_a_signed_object_loses_only_the_proof_context() -> None:
    listed = without_proofs(
        _report(**{"@context": [AS2, DATA_INTEGRITY_CONTEXT], "proof": {}})
    )
    alone = without_proofs(
        _report(**{"@context": DATA_INTEGRITY_CONTEXT, "proof": {}})
    )

    assert listed["@context"] == [AS2]
    assert "@context" not in alone
    assert "proof" not in listed
    assert "proof" not in alone


@pytest.mark.spec("MV-11-010")
def test_an_unsigned_object_keeps_its_context() -> None:
    unsigned = _report(**{"@context": [AS2, DATA_INTEGRITY_CONTEXT]})

    assert without_proofs(unsigned)["@context"] == [
        AS2,
        DATA_INTEGRITY_CONTEXT,
    ]
