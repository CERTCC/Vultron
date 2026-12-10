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

"""``embargo_proposal``: who proposed an embargo, and its request (CM-24).

Both are read from the case ledger, as are the ids that name the proposal
(``proposal_names_by_embargo``, MSM-07-040).
"""

from typing import Any

import pytest

from test.support.act_clock import ACT_AT
from vultron.core.behaviors.embargo.proposer import (
    EmbargoProposal,
    embargo_proposal,
    proposal_names_by_embargo,
)
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry

CASE_ID = "https://example.org/cases/proposer"
EMBARGO_ID = f"{CASE_ID}/embargo_events/e1"
MANAGER = "https://example.org/actors/case-manager"
VENDOR = "https://example.org/actors/vendor"


def _entry(
    index: int, semantic_type: str, snapshot: dict[str, Any]
) -> CaseLedgerEntry:
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=index,
            object_id=f"urn:entry:{index}",
            semantic_type=semantic_type,
            payload_snapshot=snapshot,
            prev_log_hash="0" * 64,
            received_at=ACT_AT,
        )
    )


def _invite(
    actor: str,
    attributed_to: str | None = None,
    in_reply_to: str | None = None,
) -> dict[str, Any]:
    snapshot: dict[str, Any] = {
        "type": "Invite",
        "actor": actor,
        "object": {"type": "EmbargoEvent", "id": EMBARGO_ID},
    }
    if attributed_to is not None:
        snapshot["attributedTo"] = attributed_to
    if in_reply_to is not None:
        snapshot["inReplyTo"] = in_reply_to
    return snapshot


@pytest.mark.spec("EMB-17-003")
def test_a_proposal_names_its_sender() -> None:
    entries = [
        _entry(0, "invite_to_embargo_on_case", _invite(VENDOR)),
        _entry(1, "invite_to_embargo_on_case", _invite(MANAGER, VENDOR)),
    ]
    # The request is the proposer's own Invite, the entry's object (CM-24-020).
    assert embargo_proposal(entries, EMBARGO_ID) == EmbargoProposal(
        VENDOR, "urn:entry:0"
    )


@pytest.mark.spec("EMB-17-003")
def test_a_relay_names_the_proposer_in_attributed_to() -> None:
    """A creation-time revision has only its relay (EP-04-011)."""
    entries = [
        _entry(
            0,
            "invite_to_embargo_on_case",
            _invite(MANAGER, VENDOR, in_reply_to="urn:proposal"),
        )
    ]
    # A relay names the request it carried out, which is the proposal's.
    assert embargo_proposal(entries, EMBARGO_ID) == EmbargoProposal(
        VENDOR, "urn:proposal"
    )


@pytest.mark.spec("EMB-17-003")
def test_an_embargo_no_invite_carries_has_no_proposer() -> None:
    """The protocol default is made without a proposal: the caller names
    the CASE_MANAGER (ADR-0152)."""
    entries = [
        _entry(0, "accept_invite_to_embargo_on_case", _invite(VENDOR)),
        _entry(
            1,
            "invite_to_embargo_on_case",
            {**_invite(VENDOR), "object": "urn:other-embargo"},
        ),
    ]
    assert embargo_proposal(entries, EMBARGO_ID) is None


@pytest.mark.spec("MSM-07-040")
def test_every_invite_of_the_embargo_names_its_proposal() -> None:
    """The proposer's Invite and each copy the CASE_MANAGER sent of it.

    Each invitee holds the copy sent to it and names that one, so a relay
    of a participant's proposal and a copy of the CASE_MANAGER's own each
    name the proposal.
    """
    entries = [
        _entry(0, "invite_to_embargo_on_case", _invite(VENDOR)),
        _entry(
            1,
            "invite_to_embargo_on_case",
            _invite(MANAGER, VENDOR, in_reply_to="urn:entry:0"),
        ),
        _entry(2, "invite_to_embargo_on_case", _invite(MANAGER)),
        _entry(
            3,
            "invite_to_embargo_on_case",
            {**_invite(MANAGER), "object": "urn:other-embargo"},
        ),
    ]
    assert proposal_names_by_embargo(entries)[EMBARGO_ID] == {
        "urn:entry:0",
        "urn:entry:1",
        "urn:entry:2",
    }


@pytest.mark.spec("MSM-07-040")
@pytest.mark.spec("CM-24-020")
def test_a_delegated_invite_and_its_request_both_name_the_proposal() -> None:
    """A creation-time revision's relay carries out the case proposal."""
    entries = [
        _entry(
            0,
            "invite_to_embargo_on_case",
            _invite(MANAGER, VENDOR, in_reply_to="urn:proposal"),
        )
    ]
    assert proposal_names_by_embargo(entries)[EMBARGO_ID] == {
        "urn:entry:0",
        "urn:proposal",
    }


@pytest.mark.spec("MSM-07-040")
def test_an_embargo_no_invite_carries_has_no_proposal_names() -> None:
    entries = [
        _entry(0, "accept_invite_to_embargo_on_case", _invite(VENDOR)),
        _entry(
            1,
            "invite_to_embargo_on_case",
            {**_invite(VENDOR), "object": "urn:other-embargo"},
        ),
    ]
    assert EMBARGO_ID not in proposal_names_by_embargo(entries)
