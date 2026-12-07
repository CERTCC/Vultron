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
"""The proposal a CASE_MANAGER answers is handed on exactly as received.

The proposal is another actor's object, so the reply embeds the JSON it had
in the signed ``Create``, the Reporter's ``Offer`` with its proof included,
never the rendering of the parsed copy (SIG-01-004, ADR-0222).
"""

import json
from dataclasses import dataclass
from typing import Any, cast

import pytest

from vultron.core.models.events.case_proposal import (
    CreateCaseProposalReceivedEvent,
)
from vultron.core.use_cases.received.case_proposal.create import (
    _proposal_as_received,
)

_RENDERED: dict[str, Any] = {
    "type": "CaseProposal",
    "id": "https://vendor.example/proposals/1",
    "inReplyTo": {"type": "Offer", "id": "https://reporter.example/o/1"},
}
#: The proposal as it sat in the signed Create, keys the rendering lacks
#: and the Reporter's proof on its Offer included.
_RECEIVED: dict[str, Any] = {
    "id": "https://vendor.example/proposals/1",
    "type": "CaseProposal",
    "summary": "as the proposer wrote it",
    "inReplyTo": {
        "type": "Offer",
        "id": "https://reporter.example/o/1",
        "proof": {"type": "DataIntegrityProof"},
    },
}


@dataclass
class _Request:
    """The two members of the event the read uses."""

    received_evidence: str | None

    def received_body(self) -> dict[str, Any]:
        assert self.received_evidence is not None
        body: dict[str, Any] = json.loads(self.received_evidence)
        return body


def _handed_on(evidence: dict[str, Any] | None) -> dict[str, Any]:
    request = _Request(None if evidence is None else json.dumps(evidence))
    return _proposal_as_received(
        dict(_RENDERED), cast(CreateCaseProposalReceivedEvent, request)
    )


@pytest.mark.spec("SIG-01-004")
@pytest.mark.parametrize(
    "evidence",
    [{"object": _RECEIVED}, {"object_": _RECEIVED}],
    ids=["alias", "field-name"],
)
def test_the_proposal_is_handed_on_exactly_as_received(
    evidence: dict[str, Any],
) -> None:
    """The proposal is another actor's object: the reply embeds the JSON
    it had in the signed Create, never the rendering (ADR-0222)."""
    assert _handed_on(evidence) == _RECEIVED


@pytest.mark.spec("SIG-01-004")
@pytest.mark.parametrize(
    "evidence",
    [
        None,
        {"object": "https://vendor.example/proposals/1"},
        {"object": {**_RECEIVED, "id": "https://vendor.example/proposals/2"}},
    ],
    ids=["no-received-body", "proposal-by-id", "another-proposal"],
)
def test_without_the_received_proposal_the_rendering_is_kept(
    evidence: dict[str, Any] | None,
) -> None:
    assert _handed_on(evidence) == _RENDERED
