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
"""The proposal a CASE_MANAGER answers carries the Reporter's Offer as received.

The rendering of the parsed proposal has no ``proof``, so the ``Offer`` in its
``inReplyTo`` is taken from the body as received (SIG-01-004, ADR-0222).
"""

import json
from dataclasses import dataclass
from typing import Any, cast

import pytest

from vultron.core.models.events.case_proposal import (
    CreateCaseProposalReceivedEvent,
)
from vultron.core.use_cases.received.case_proposal.create import (
    _with_offer_as_received,
)

_RENDERED_OFFER: dict[str, Any] = {
    "type": "Offer",
    "id": "https://reporter.example/o/1",
}
_RENDERED: dict[str, Any] = {
    "type": "CaseProposal",
    "id": "https://vendor.example/proposals/1",
    "inReplyTo": _RENDERED_OFFER,
}
_RECEIVED_OFFER: dict[str, Any] = {
    **_RENDERED_OFFER,
    "proof": {"type": "DataIntegrityProof"},
}


@dataclass
class _Request:
    """The two members of the event the splice reads."""

    received_evidence: str | None

    def received_body(self) -> dict[str, Any]:
        assert self.received_evidence is not None
        body: dict[str, Any] = json.loads(self.received_evidence)
        return body


def _spliced(evidence: dict[str, Any] | None) -> dict[str, Any]:
    request = _Request(None if evidence is None else json.dumps(evidence))
    return _with_offer_as_received(
        dict(_RENDERED), cast(CreateCaseProposalReceivedEvent, request)
    )


@pytest.mark.spec("SIG-01-004")
@pytest.mark.parametrize(
    "evidence",
    [
        {"object": {"inReplyTo": _RECEIVED_OFFER}},
        {"object_": {"in_reply_to": _RECEIVED_OFFER}},
    ],
    ids=["aliases", "field-names"],
)
def test_the_offer_is_taken_as_received(evidence: dict[str, Any]):
    assert _spliced(evidence)["inReplyTo"] == _RECEIVED_OFFER


@pytest.mark.spec("SIG-01-004")
@pytest.mark.parametrize(
    "evidence",
    [
        None,
        {"object": "https://vendor.example/proposals/1"},
        {"object": {"inReplyTo": "https://reporter.example/o/1"}},
    ],
    ids=["no-received-body", "proposal-by-id", "offer-by-id"],
)
def test_without_a_received_offer_the_rendering_is_kept(
    evidence: dict[str, Any] | None,
):
    assert _spliced(evidence) == _RENDERED
