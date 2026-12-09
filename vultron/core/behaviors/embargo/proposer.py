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
"""Who proposed an embargo, read from the case's ledger (EP-09-002, CM-24).

The proposer of an embargo is named by the first
``invite_to_embargo_on_case`` entry that carries it: a proposal a participant
sent names it as ``actor``, and an Invite the CASE_MANAGER relayed on a
proposer's behalf names it in ``attributedTo`` (CM-24-002).  A relayed Invite
of the embargo, to a joiner (EP-09-011) or to a late accepter (EMB-17-003),
names the same proposer in ``attributedTo``.
"""

from typing import NamedTuple

from vultron.core.behaviors.sync.nodes._helpers import _extract_id_from_field
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.wire_keys import wire_key
from vultron.core.predicates.addressing import snapshot_actor_id

_INVITE_SEMANTIC_TYPE = MessageSemantics.INVITE_TO_EMBARGO_ON_CASE.value


class EmbargoProposal(NamedTuple):
    """Who proposed an embargo, and the request that proposed it.

    *request_id* is the proposer's own Invite when the entry is it; for an
    Invite the CASE_MANAGER relayed, it is the request that relay named in
    ``inReplyTo`` (CM-24-020).
    """

    proposer_id: str
    request_id: str | None


def _invite_entries_by_embargo(
    entries: list[CaseLedgerEntry],
) -> dict[str, list[CaseLedgerEntry]]:
    """Each embargo's ``invite_to_embargo_on_case`` entries, in ledger order."""
    by_embargo: dict[str, list[CaseLedgerEntry]] = {}
    for entry in entries:
        if entry.semantic_type != _INVITE_SEMANTIC_TYPE:
            continue
        embargo = _extract_id_from_field(entry.payload_snapshot.get("object"))
        if embargo is not None:
            by_embargo.setdefault(embargo, []).append(entry)
    return by_embargo


def embargo_proposal(
    entries: list[CaseLedgerEntry], embargo_id: str
) -> EmbargoProposal | None:
    """The proposer of *embargo_id* and its request, from the first Invite entry.

    *entries* is the case's ledger, oldest first.  The proposer is
    ``attributedTo`` when the entry names one, else ``actor``, both in the
    case's canonical spelling (OID-01-006).  ``None`` when no committed
    Invite carries the embargo: the CASE_MANAGER made it without a proposal,
    as it makes the protocol default at case creation (EP-04-002).
    """
    invites = _invite_entries_by_embargo(entries).get(embargo_id)
    if not invites:
        return None
    entry = invites[0]
    snapshot = entry.payload_snapshot
    attributed = snapshot_actor_id(snapshot.get(wire_key("attributed_to")))
    proposer = attributed or snapshot_actor_id(snapshot.get("actor"))
    if not proposer:
        return None
    request_id = (
        _extract_id_from_field(snapshot.get(wire_key("in_reply_to")))
        if attributed
        else entry.log_object_id
    )
    return EmbargoProposal(proposer, request_id or None)


def proposal_names_by_embargo(
    entries: list[CaseLedgerEntry],
) -> dict[str, frozenset[str]]:
    """The ids that name each embargo's proposal, from its Invite entries.

    *entries* is the case's ledger.  Every committed ``Invite`` carrying an
    embargo names its proposal: the proposer's own, and each one the
    CASE_MANAGER sent of it, as its relay (EP-09-002), to a joiner
    (EP-09-011) or as a re-invite (EMB-17-003), since the invitee holds that
    one and answers it.  An Invite the CASE_MANAGER sent on a proposer's
    behalf (it names one in ``attributedTo``) names, in ``inReplyTo``, the
    request it carries out (CM-24-020), and that request names the proposal
    too.  An embargo no committed Invite carries has no entry.
    """
    names: dict[str, frozenset[str]] = {}
    for embargo, invites in _invite_entries_by_embargo(entries).items():
        held: set[str] = set()
        for entry in invites:
            snapshot = entry.payload_snapshot
            held.add(entry.log_object_id)
            if snapshot_actor_id(snapshot.get(wire_key("attributed_to"))):
                request_id = _extract_id_from_field(
                    snapshot.get(wire_key("in_reply_to"))
                )
                if request_id:
                    held.add(request_id)
        names[embargo] = frozenset(held)
    return names


__all__ = ["EmbargoProposal", "embargo_proposal", "proposal_names_by_embargo"]
