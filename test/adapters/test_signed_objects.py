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
"""Every object an actor writes carries its author's proof (SIG-01-005).

The outbox signs each object its actor wrote at the activity's own level
before it signs the activity, so the object can be lifted out and checked
on its own.  Another author's object, and an actor profile, are left as
they are: the first travels with its own author's proof, the second is the
sender's assertion, vouched for by the activity's proof.
"""

import json
from typing import Any

import pytest
from pydantic import BaseModel

from test.support.objects import authored_at, make
from vultron.adapters.outbox_sealed_body import signed_outbound_body
from vultron.wire.as2 import signing
from vultron.wire.as2.factories import (
    add_report_to_case_activity,
    recommend_actor_activity,
    rm_submit_report_activity,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Organization
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

REPORTER = "https://reporter.example/actors/reporter"
MANAGER = "https://manager.example/actors/manager"
PEER = "https://peer.example/actors/peer"
CASE_ID = "https://manager.example/cases/signed-objects"


def _sealed(activity: BaseModel, owner: str) -> dict[str, Any]:
    body: dict[str, Any] = json.loads(signed_outbound_body(activity, owner))
    return body


def _key_of(actor: str) -> str:
    return signing.seeded_signing_key(actor).public_key_multibase


@pytest.mark.spec("SIG-01-005")
def test_an_own_object_carries_its_authors_proof() -> None:
    report = make(
        as_VulnerabilityReport, name="Report", attributed_to=REPORTER
    )
    offer = rm_submit_report_activity(
        report, to=MANAGER, actor=REPORTER, at=authored_at()
    )

    body = _sealed(offer, REPORTER)

    lifted = body["object"]
    assert lifted["proof"]["verificationMethod"] == signing.key_id_for(
        REPORTER
    )
    signing.verify(lifted, _key_of(REPORTER))
    signing.verify(body, _key_of(REPORTER))


@pytest.mark.spec("SIG-01-005")
def test_another_authors_object_and_a_profile_are_not_signed_by_the_sender() -> (
    None
):
    report = make(
        as_VulnerabilityReport, name="Report", attributed_to=REPORTER
    )
    add = add_report_to_case_activity(
        report=report, target=CASE_ID, actor=MANAGER, at=authored_at()
    )
    recommend = recommend_actor_activity(
        make(as_Organization, id_=PEER, name="Peer"),
        target=CASE_ID,
        actor=MANAGER,
        to=[REPORTER],
        at=authored_at(),
    )

    assert "proof" not in _sealed(add, MANAGER)["object"]
    assert "proof" not in _sealed(recommend, MANAGER)["object"]
