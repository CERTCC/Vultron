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

"""Pure predicates over actor identifiers and activity addressing.

The inbox adapter canonicalises ``receiving_actor_id`` to the actor's full
URI, but the ids a sender writes into ``to``/``cc`` arrive as written.  Exact
string comparison therefore fails for an Offer that *was* delivered to this
actor whenever the sender spelled the id with a trailing slash (HP-09-001,
#2667).

Normalisation deliberately stops at the trailing slash.  A bare slug such as
``vendor`` names an actor under *some* authority, not necessarily this one, so
matching it against a full URI would accept mail addressed to another host's
``vendor``.

Import constraints
------------------
This module MUST NOT import from ``vultron.core.behaviors``,
``vultron.core.use_cases``, or ``vultron.core.services``.
"""

from collections.abc import Iterable, Mapping

# Defined in ``vultron.primitives`` so the wire extractor and the received
# event model can use them too (ARCH-22-001, OID-01-007); re-exported here,
# where core's addressing predicates have always been imported from.
from vultron.errors import VultronOwnStateError
from vultron.primitives import normalise_actor_id, same_actor_id

__all__ = [
    "PARTICIPANTS_COLLECTION_SEGMENT",
    "distinct_recipients",
    "is_addressed_to",
    "participants_collection_case_id",
    "normalise_actor_id",
    "participant_id_for_actor",
    "same_actor_id",
    "snapshot_actor_id",
    "snapshot_sender_id",
]


def participant_id_for_actor(
    actor_participant_index: Mapping[str, str], actor_id: str
) -> str | None:
    """Return the participant id *actor_participant_index* holds for *actor_id*.

    The keys are compared with :func:`same_actor_id`, so a key written with a
    trailing slash still names *actor_id*.  ``None`` means the actor has no
    participant in the index, as ``dict.get`` would say.
    """
    return next(
        (
            participant_id
            for key, participant_id in actor_participant_index.items()
            if same_actor_id(key, actor_id)
        ),
        None,
    )


def is_addressed_to(actor_id: str, recipients: Iterable[str]) -> bool:
    """Return True when *actor_id* appears among *recipients*.

    Membership uses :func:`same_actor_id`, so a recipient written with a
    trailing slash still addresses *actor_id*.
    """
    target = normalise_actor_id(actor_id)
    return any(normalise_actor_id(r) == target for r in recipients)


#: The last path segment of a case's participants collection,
#: ``{case_id}/participants``: the one collection address Vultron senders use
#: to reach every participant of a case at once (IE-11-002).
PARTICIPANTS_COLLECTION_SEGMENT = "participants"


def participants_collection_case_id(address: str) -> str | None:
    """The case whose participants collection *address* names, or ``None``.

    ``{case_id}/participants`` (with or without a trailing slash) names the
    participants of ``case_id``; a participant's own id,
    ``{case_id}/participants/{slug}``, and every other address name no
    collection.  Whether the address names a case the receiver holds, and
    whether the receiver belongs to it, is the caller's question.
    """
    base, sep, last = normalise_actor_id(address).rpartition("/")
    if not sep or not base or last != PARTICIPANTS_COLLECTION_SEGMENT:
        return None
    return base


def distinct_recipients(recipients: Iterable[str | None]) -> list[str]:
    """Return the actors *recipients* names, once each, in order.

    Ids are normalised with :func:`normalise_actor_id`, so two spellings that
    differ only by a trailing slash count once; ``None`` and empty ids are
    dropped.  The invitee of an ``Invite(EmbargoEvent)`` is its sole ``to``
    recipient (EP-09-010): it has one exactly when this returns one id.
    """
    return list(dict.fromkeys(normalise_actor_id(r) for r in recipients if r))


def snapshot_actor_id(value: object) -> str | None:
    """Return the actor id an activity snapshot field names, normalised.

    A ledger entry's ``payloadSnapshot`` is the activity as the sender wrote
    it (OID-01-006), so an actor id read from it (``actor``,
    ``attributedTo``, a ``target`` actor, an inline participant's
    ``attributedTo``) may carry a trailing slash.  Read it through here when
    it is then looked up, compared with a stored id or stored, so it has the
    spelling the receiver's records use.

    *value* is a bare id, an inline object as stored (``{"id": ...}``) or an
    object with ``id_``.  ``None`` means it names no actor: absent, blank, or
    not an id at all — never the ``str()`` of an object.
    """
    if isinstance(value, str):
        raw: object = value
    elif isinstance(value, Mapping):
        raw = value.get("id") or value.get("id_")
    else:
        raw = getattr(value, "id_", None) or getattr(value, "id", None)
    if not isinstance(raw, str) or not raw.strip():
        return None
    return normalise_actor_id(raw) or None


def snapshot_sender_id(payload_snapshot: Mapping[str, object]) -> str:
    """The sender a recorded ledger entry's ``payloadSnapshot`` names.

    Read it through here, not :func:`snapshot_actor_id`, where the snapshot
    is one this actor's ledger holds: a recorded entry always names its
    actor (the canonical-entry check refuses one that does not), so a
    missing one is a fault in this actor's own records, never a blank id to
    log or compare (BT-HELPER-01, ARCH-15-002).

    Raises:
        VultronOwnStateError: The snapshot names no actor.  Internal, not a
            refusal: nothing the sender of the current message sent is at
            fault (ADR-0223).
    """
    actor_id = snapshot_actor_id(payload_snapshot.get("actor"))
    if actor_id is None:
        raise VultronOwnStateError(
            f"recorded activity {payload_snapshot.get('id')!r} names no actor"
            " in its payloadSnapshot"
        )
    return actor_id
